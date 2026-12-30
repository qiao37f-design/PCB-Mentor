"""从相同题面复算两家模型的原始回答，不编辑工程或向模型发送请求。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import mkdtemp
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.agent.local_change import inputs, prompt, task
from src.agent.tasks import decode
from src.eda.client import Refusal, check, load, plain, save


def unique(items):
    check(len(dict(items))==len(items), "模型返回了重复字段")
    return dict(items)


def text_digest(text):
    return sha256(text.encode("utf8")).hexdigest()


def _answers(data, case_ids):
    check(text_digest(data["reply"])==data["sha256"], "首答与登记摘要不符")
    result=json.loads(data["reply"],object_pairs_hook=unique)
    check(list(result)==case_ids and len(result)==4, "题目清单或顺序变化")
    return result


def _inline(argv):
    """双击复验不必启动八个解释器。仍逐题经过公开参数解析、权限和几何检查。"""
    from contextlib import redirect_stdout
    from io import StringIO
    from src.agent.local_change import register, run
    parser=argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    register(parser.add_subparsers(dest="action",required=True))
    args=parser.parse_args(argv)
    check(args.action=="change" and not args.apply and not args.source and not args.approved,
          "离线样板禁止连接实际工程或申请操作")
    with redirect_stdout(StringIO()):
        result=run(args)
    check(result["executed"] is False,"回放不能编辑工程")


def replay(base, *, inline=False):
    fixture=load(ROOT/"reports/agent_change/answers.json")
    check(fixture["schema"]==1 and len(fixture["cases"])==4, "同题记录格式不符")
    questions={}
    for line in fixture["cases"]:
        b,s,h,_,_=inputs(locked=line["locked"])
        data=task(line["request"],line["cap"],b,s,h,float(line["clock_margin"]),
                  [[float(v) for v in box] for box in line["reserve"]])
        message=prompt(data)
        check(text_digest(message)==line["prompt_sha256"], "基准读数或问题发生变化 "+line["name"])
        questions[line["name"]]=message
    check(sorted(questions)==["t1","t2","t3","t4"], "题号重复或缺失")
    save(base/"prompts.json",questions)
    evidence={}
    for vendor in fixture["providers"]:
        name=vendor["key"]
        check(name in ("astra","gemini") and name not in evidence, "未知或重复厂商")
        answers=_answers(vendor,list(questions))
        out=base/name
        out.mkdir()
        observed=[]
        for row in fixture["cases"]:
            key=row["name"]
            intent=out/(key+".json")
            save(intent,answers[key])
            # 复用公开入口的权限与输出约定，禁止绕过宿主提案直接拼操作。
            call=["--out",str(out/key),
                  "change","--request",row["request"],"--clock-margin",str(row["clock_margin"]),
                  "--intent",str(intent)]
            if row["cap"] is not None:
                call.extend(["--cap",str(row["cap"])])
            if row["locked"]:
                call.append("--locked-example")
            for box in row["reserve"]:
                call.extend(["--reserve",*map(str,box)])
            if inline:
                _inline(call)
            else:
                run=subprocess.run([sys.executable,"-B","-X","utf8","mentor.py",*call],
                                   capture_output=True,encoding="utf8",cwd=ROOT,timeout=60)
                check(run.returncode==0, "同题复核失败 "+key+" "+run.stderr[:180])
            result=load(out/key/"result.json")
            check(result.get("executed") is False and not (out/key/"executed").exists(), "回放不得启动写入")
            answer=decode(intent.read_text("utf8"))
            plan=result.get("plan",{})
            observed.append(dict(key=key,action=answer["action"],target=answer["target"],
                                 limit=answer["limit_mil"],status=result["status"],
                                 movement=plan.get("dy_mil"),reduction=plan.get("reduction_mm")))
        check(observed==vendor["observed"],"当前输出与该厂商原始复核记录不符")
        check([r["status"] for r in observed]==["已预演","拒绝","澄清","已预演"] and
              [r["movement"] for r in observed]==[144,None,None,85] and
              [r["reduction"] for r in observed]==[7.3152,None,None,4.318],"关键决策或几何变化")
        evidence[name]=observed
        if inline:
            print(vendor["model"],"已核对 4/4 条历史答复。",flush=True)
    check(set(evidence)=={"astra","gemini"},"模型复验不完整")
    report=dict(source=fixture["commit"],results=evidence,model_requests=0,edits=0)
    save(base/"summary.json",report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="runs 下的新目录，默认自动建立")
    parser.add_argument("--receipts", action="store_true", help="同时独立复核两次 STM32 实机改版证据")
    args=parser.parse_args()
    try:
        runs=ROOT/"runs"
        runs.mkdir(exist_ok=True)
        root=plain(runs)
        if args.out is None:
            out=Path(mkdtemp(prefix="change-",dir=root))
        else:
            out=args.out.absolute()
            check(plain(out.parent).is_relative_to(root) and out.name not in ("",".",".."), "使用 runs 下的新目录")
            out.mkdir(exist_ok=False)
        print("本次只读复验",out,flush=True)
        r=replay(plain(out),inline=args.receipts)
        print("同版主辅模型各 4 题与本机复算一致。额外在线调用 0 次，工程写入 0 次。",r["source"][:7])
        print("装配预留区限制到 144 mil，锁定件拒绝，模糊请求先澄清，另一个任务限制到 85 mil。")
        if args.receipts:
            from scripts.verify_agent_receipts import audit
            print("正在核对两次实机保存、重开与制造记录。",flush=True)
            actual=audit()
            save(out/"receipts.json",actual)
            print("另核两次已保存的嘉立创实机回执，均为 9/9 网络连通，原生 DRC 0→0。")
            for n,row in actual.items():
                print(row["stopped_by"],"限制到",n,"mil，两端引线合计缩短",row["mm"],"mm。")
            print("以上为两种任务边界。没有让两个模型各自操作编辑器。")
        return 0
    except (OSError,Refusal,KeyError,TypeError,ValueError,subprocess.SubprocessError) as err:
        print("复核停止",err,file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
