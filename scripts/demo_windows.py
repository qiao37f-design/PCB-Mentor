"""从独立测试窗口的真实截屏和实机导出图合成字幕演示。无需联网或音轨。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess

SCENES = [["00-start",5,"从一块主控板开始","面对 3 组去耦电容，先判断哪一组的两端引线合计最长。"],
          ["01-220",5,"点「运行分析」","C1 最长。允许移动 220 mil 时，供电与地线合计缩短 11.176 mm。"],
          ["01-selected165",3,"修改条件","把上限收紧到 165 mil，再点一次「运行分析」。"],
          ["02-165",5,"按新条件重新计算","缩短量变为 8.382 mm。两档方案都能对照已保存并重开的实机记录。"],
          ["04-focus",4,"追踪供电网络","在板图右下角选 VDD33，高亮供电线。滚轮放大还可以检查焊盘位置。"],
          ["05-lock",4,"锁定 C1 后再试","程序拦截移动，两段走线保持原样。"],
          ["05-three",5,"把三次决定放在一起","两档上限和锁定条件各自保留最近一次结果。锁定时移动为零，也没有改线。"],
          ["05-preview",5,"输入自定义上限 120 mil","走线合计缩短 6.096 mm。这一档只有几何推演，需要用真实编辑器另行复核。"],
          ["25-access",5,"两家模型，同一批题","M03 只准检查，早期提案却要改 SCL。本页复核两家已有回答。"],
          ["18-model",5,"复核模型提案","点「模型提案」复制公开题。此时的位移上限是 220 mil。"],
          ["19-bad-proposal",4,"缺少授权字段","粘贴不完整的 JSON，工具拒绝执行。"],
          ["19-input",4,"粘贴完整提案","把本机上限收紧到 165 mil，再贴入完整回答。程序检查可改网络和保护对象。"],
          ["20-good-proposal",5,"保留本机限制","模型提议最多移动 220 mil，计算仍遵守学生设置的 165 mil。"],
          ["06-gap",5,"四层板的参考地","两份样板的 DRC 明细均为零，SCL 主干在开槽板上仍跨过 2.032 mm 缺口。"],
          ["07-unknown",4,"缺少铜图怎么办","缺少支持连续性判断的证据时，保留「待确认」。"],
          ["pinmap",5,"网名都对，铜线就通了吗","「我的工程」试读断线样板。8 组端子网名都一致，BUS_B 仍然断开。"],
          ["08-rejected",4,"F3 断线只修一半","仍有 2 条 DRC 明细，保留故障原板，拒绝这一候选。"],
          ["09-repair",4,"换成完整补线","DRC 明细从 2 降到 0，同时核对连通性和新增问题。"],
          ["10-led",4,"从文字需求核算电阻","3.3 V 指示灯要求不超过 2 mA。选 2 kΩ，保守电流上界为 1.75 mA。"],
          ["eda-board",6,"在专业版独立生成","2 mA 板的实际编辑器导出图。保存重开后 3 个网络全连通，短路和 DRC 明细均为零。"],
          ["13-four",4,"把上限改为 4 mA","R1 改选 1 kΩ。确认后可新建另一份可编辑工程。"],
          ["12-limited",3,"再试 1 mA","两只候选电阻都不满足上限，停止建板。"],
          ["13-slot",4,"八层板开槽","分开检查 SCL 主干和接口尾段，避免遗漏局部风险。"],
          ["14-stack",4,"只补主干下方的铜","主干缺口消除。接口尾段仍有 2.032 mm 没有覆盖。"],
          ["23-progress",3,"一键验收","软件在本机重新计算已有工程读数，不启动编辑器或在线模型。"],
          ["24-verify",6,"查看复核依据","6 组核心检查通过，另有 4 组多层对照。仍需复核实际叠层和实物表现。"]]

ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Label,Microsoft YaHei,36,&H00CDFF80,&H00000000,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,44,0,946,1
Style: Text,Microsoft YaHei,39,&H00F6F6F6,&H00000000,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,44,0,1003,1
Style: Mark,Microsoft YaHei,27,&H00CAB49C,&H00000000,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,9,0,46,952,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def stamp(t):
    return f"{t//3600}:{t//60%60:02}:{t%60:02}.00"


def encode(captures, board, out, exe):
    out.mkdir(parents=True, exist_ok=False)
    frames, events, story = ["ffconcat version 1.0"], [], []
    current = 0
    # 保留报告与编辑器导出图的完整边界，统一加留白，避免把测量值裁掉。
    original = {"eda-board":board, "pinmap":Path(__file__).resolve().parents[1] / "reports/guided/figures/pinmap.png"}
    for label, source in original.items():
        subprocess.run([exe, "-v", "error", "-nostdin", "-n", "-i", str(source.resolve()),
                        "-vf", "scale=1920:930:force_original_aspect_ratio=decrease,pad=1920:930:(ow-iw)/2:(oh-ih)/2:color=0x0a1825,format=rgb24",
                        "-frames:v", "1", label+".png"], cwd=out, check=True)
    for i, (shot, duration, heading, caption) in enumerate(SCENES, 1):
        frame = (out if shot in original else captures) / (shot+".png")
        raw = frame.read_bytes()
        if raw[:4] != b"\x89PNG" or struct.unpack(">II",raw[16:24]) != (1920,930):
            raise ValueError("需要未经裁切的 1920 × 930 窗口截图 " + shot)
        name = f"screen{i:02d}.png"
        (out / name).write_bytes(raw)
        frames.extend([f"file '{name}'",f"duration {duration}"])
        start,end=stamp(current),stamp(current + duration)
        for label,text in [("Label",f"{i:02d}    /    {heading}"), ("Text",caption),
                           ("Mark","智绘 PCB      #嘉立创EDA AI生态热身赛")]:
            events.append(f"Dialogue: 0,{start},{end},{label},,0,0,0,,{text}")
        story.append(dict(source=shot,seconds=duration,start=current,title=heading,caption=caption,
                          sha256=sha256(raw).hexdigest()))
        current += duration
    frames.append(frames[-2])
    (out / "input.ffconcat").write_text("\n".join(frames)+"\n",encoding="utf8",newline="\n")
    (out / "lesson.ass").write_text(ASS+"\n".join(events)+"\n",encoding="utf8",newline="\n")
    (out / "timeline.json").write_text(json.dumps(story,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    # 将间隔镜头先复制到目标帧率，再绘制字幕，避免字幕在镜头切换时偏移。
    subprocess.run([exe,"-v","error","-nostdin","-n","-f","concat","-safe","1",
                    "-i","input.ffconcat","-vf","fps=24,pad=1920:1080:0:0:color=0x0c2436,ass=lesson.ass",
                    "-an","-t",str(current),"-c:v","libx264","-preset","veryfast","-threads","4",
                    "-crf","16","-pix_fmt","yuv420p","-movflags","+faststart","PCB-Mentor-Desktop.mp4"],
                   check=True,cwd=out)
    print(len(story),"组实测画面，时长",current,"秒")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures",type=Path)
    parser.add_argument("board",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--ffmpeg",default="ffmpeg")
    a=parser.parse_args()
    encode(a.captures,a.board,a.out,a.ffmpeg)
