# 正式测试记录

2026-12-17 启动检查时无正式案例成绩。测试只使用全离线编辑器和本项目自建的独立工程。外部练习中的结果不计入本表。

## 2026-12-18 · 环境与导入的首轮结果

- `py -3 -X utf8 mentor.py doctor` 验证了本机帮助、版本和四组命令。见[实测输出](reports/environment.json)。npm 不在当前路径。临时隐藏窗口版本匹配，系统库查询成功，近似搜索须逐项校验。
- `py -3 -X utf8 -m unittest discover -s tests` 通过 12 项离线测试。含异常网表、会话归属、状态不明时禁止重放、路径与文件隔离。未计入实机通过数。
- 12 月 17 日以 Client.seed 创建空白底稿，副本显式新建 Schematic2。18 日冷启动首次只读工程树在 114750 ms 超时，关闭自建窗口，原件 7/7 文件未变化。新副本读回两张原理图，标识与建图时匹配。
- 首次读取物料扩展属性拿不到料号，在放置后、保存前停止，原始 7/7 文件无变化。改用本机 ISCH_PrimitiveComponent.getState_SupplierId。三件导入初试的原理图引脚 6/6 匹配，但重复命名产生两条 ONENETNAME 警告。内存有 3 个器件，保存返回真，关闭后原生 PCB 文件只有 31980 字节，重开无器件且有 Netlist Error。该分支失败。

## 2026-12-19 · V0.1 通过

12 月 18 日的分步重测消除了两个重复网络名警告。导入后另读板并单独保存，再关闭重开，三只电阻和六个未连焊盘均在。第一次 connection 只有检索和关闭记录，不作为通过。19 日冷启动的首次只读查询在 114750 ms 超时。另一次空窗口查询出现 type 空值，已让系统库查询独立于当前工程树。冷启动预热路径新增后需另测。

14:25:13–14:28:10，以连接中的 4.1.78.34f5b8d9 执行 `py -3 -X utf8 mentor.py --out <本机独立验收目录>/connect4 connection`，退出码 0。[记录与复现命令](reports/connection-1219.json)含输入、前后摘要、输出和窗口核对。四个不同自建会话全部关闭。七个文件摘要一致，原理图 0 条违规，原生 PCB 检查 1 组 6 条未连，逐一对应六个焊盘，符合预先定义的负对照。没有把未布线样板计作参赛案例。

同日另一隔离板保存前遇到位号参数类型错误。保留现场，新建只读副本重开，4 段线、1 个过孔、一个闭合框，R3 锁定，实际 DRC 明细为空，原件和备份摘要相符。修复传参后另测。离线几何、网表、保护测试合计 19 项通过。

## 2026-12-19 · V0.2 与 V0.3

- 14:28–14:30，在正式仓库运行 `py -3 -X utf8 mentor.py --out <本机独立验收目录>/layout2 layout <本机独立验收目录>/connect4`，实机退出码 0。检查 R3 锁定、一个闭合板框、两层、三个器件、六个焊盘、四段走线及一个通孔。重开后两网连通、中心线长 18.288 mm，原生无错误，四组连接表均 2/2。七个源文件和备份保持一致。[结果](reports/layout-1219/result.json) · [源摘要](reports/layout-1219/source-hashes.json) · [原生视图](reports/layout-1219/board.png)。
- 分别运行 `py -3 -X utf8 mentor.py --out reports/review-connected review examples/connected.json` 和对应 open 负例。已连样板返回 0，未布线样板按约定返回 3。两者的网表都匹配，铜图元结果从 0/2 变为 2/2。生成了[通过报告](reports/review-connected/review.md)与[拒绝报告](reports/review-open/review.md)。这是离线复算。
- 14:33，故障实验的独立四器件原理图与 PCB 重开通过，初态无走线，8 个断开焊盘。首次器件查询异常，换用完整型号复查后通过，严格核对封装和料号。
- 19:30，系统冷启动打开空白会话时返回 BRIDGE_NOT_READY，未返回会话 ID，未写工程。检查桥接版本与零活动会话后另开副本。新增预热保护的两条测试为模拟。运行 `py -3 -X utf8 -m unittest discover -s tests`，27 项离线测试全部通过。

## 2026-12-19 至 20 日 · V0.4

[实机记录、失败样例与命令](reports/case03/README.md)和[复算](reports/case03/final/metrics.json)。fault-seed、fault-base、faults、repair、compact、barrier 在 4.1.78 上取得各自的关闭、重开和摘要证据。第一次批测的 F1 和 F4 检出但单变量校验失败，修正比较方式后分别在全新副本复测。5/5 板级检出、1/1 权限拒绝，0/6 正常对照误报。原件每次 5/5 文件未改。完整补线后 2 条原生错误降至零，半程补线被拒。另一次中断的半程候选用 recover-negative 只读重开，原来的 2 条错误仍在，新增 0，回退差异为空。

首版 compact 的平移 120 mil 方案表面合格，复看图像并逐字形核对 GTO 发现文字压到 R2.1。追加丝印预检，重跑 compact 后移动 80 mil，修改两段线，锁不变，DRC 0 → 0，缩短 4.064 mm。[证据](reports/case03/compact.json)。`py -3 -X utf8 -m unittest discover -s tests` 共 50 项离线测试通过。没有仿真或实物结论。

## 2026-12-21 · V0.5

[Case 04 两个工程与复现](reports/case04/README.md)。20 日 indicator 一键新建，全链两次分别读到 C21190、C22975，7 条线、0 过孔、14.843751 mm、零错接漏接、零原生错误。每份 5 个来源文件未变。21 日回查 2 mA 的关闭记录、摘要、飞针表，未重发写入。缺参退出 2，未建输出。离线测试 58 项通过。

## 2026-12-22 · V0.6

运行 py -3 -X utf8 -m unittest discover -s tests 共 66 项通过。运行 mentor.py --out runs/experience-v06 learn-demo，memory recall 和 compare 实测从新库读回第一版，比较一处移动、两段线、零过孔变化。[7 次事件和对照](reports/learning/history.json)展示候选序列 80、80、80、40、80、40、80 mil。自动核准分别取自 [80 mil](reports/case03/compact.json) 及 [40 mil](reports/case03/compact40.json) 的实测证据。禁用、回退及差异为本地软件验证，不代表模型训练。

## 0.7 · 四层采集板

[Case 02 实机和复现](reports/case02/README.md)。4.1.78 自建两版均为 9/9，0 条原生违规。U1.10 至 R1.2 全长 10.625362 mm，分别测得 0 和 2.032 mm 缺口。另有接口段 2.032 mm 在两版均需复核。去除层序证据的离线反例为待确认。`py -3 -X utf8 -m unittest discover -s tests` 通过 77 项。最初测试错误假定第二内层有实心电源铜区，按实际走线改为额外注入一个铜区并确认被拒绝。制造包和快照结果一致。

## 0.8 · 2026-12-23

[主控板实机、原理图及重开数据](reports/case01/README.md)。基准、改版、锁定板共三份。9/9 网络，0 条原生违规，缩短 11.176 mm，3 个锁定器件和晶体路径未变。真实锁定 C1 的副本上拒绝生成及重放。飞针 86 行对应 80 脚。泪滴在独立正片区，未作为 GND 矩形处理。按实际重开数据纠正未用脚单独编号和附属焊盘锁，均保留失败分支。`py -3 -X utf8 -m unittest discover -s tests` 通过 98 项。未实测芯片、晶体或电源性能。

## V0.9 · 2026-12-23

`py -3 -X utf8 -m unittest discover -s tests` 112 项通过，14.294 秒，其中 14 项为新增模式、越权与接口测试。`mentor.py --out runs/replay-host1 model-check` 复算 6/6 宿主提案和保存的实机结果。`agent M01 --cap 165` 预估 8.892656 mm，改为 160 后旧审批退出 2。自主 165 mil 副本重新打开，9/9 必连网，DRC 0 → 0，实测缩短 8.382 mm，未新增问题。[问答、原始读数与复现](reports/model/README.md)。`scripts/gemini.ps1` 本机协议及拒绝对照通过，外部调用零次。Gemini Pro 和 DeepSeek 未实测。

## V0.9.5 · 2026-12-26 汇总

- 12 月 23 日通过 `agent M05 --mode 自主 --intent reports/model/replies/M05.json --apply` 创建独立新板，重开 3/3 连通、0 条 DRC、7 段走线、5 份设计文件一致。见[实测](reports/model/autoLED.json)。放置前预测 14.846291 mm，放置后实测 14.843751 mm。R1.2 横坐标从预估 229.6 变为 229.7 mil，按实测重建 7 段逐一核对通过。
- 12 月 24 日 `py -3 -X utf8 scripts/accept.py` 在 Windows 11、Python 3.14.3 实际运行 132 项通过，6 组复算通过，复算用时 5.326 秒。Chrome 独立会话点击 11 个控件全部切换正确，宽度 360、390、768、950、1280 px 未发现水平溢出。U1.6 标签移开并复查。未模拟通过记录。
- `py -3 -X utf8 mentor.py gemini replay` 两批原始回执合规 4/6 与 6/6。见[真实失败和第二轮](reports/gemini/README.md)。模型写工程次数为零。测试脚本会拒绝缺失报告、只有通过数字的摘要及既有输出。

## 1.0.0-rc.1 · 2026-12-26

`py -3 -X utf8 scripts/accept.py` 初跑 135 项中有 1 项失败。Windows 在错误令牌自测时出现 ConnectionResetError。改为先限长读完本机测试请求，完成认证前不处理正文，保留错误令牌必须收到 HTTP 403 的断言。增加长正文拒绝后正常连接的回归。40 次独立本机协议自测全部通过。重跑 136 项通过，单测 21.544 秒，6 组离线复算 16.111 秒，外部调用 0。耗时受系统负载影响。

同一组公开题在 0ce4a51 程序执行 12 次只读教学调用，结果见[同版本记录](reports/model/paired-report.json)。`reports/demo/PCB-Mentor.mp4` 可全片解码。验收参数和镜头见[视频说明](reports/demo/README.md)。早期记录的本机目录已脱敏，命令中的 `<本机独立验收目录>` 表示当时的临时根目录，复现可改用新的 runs 子目录。

### 指标口径

- 分母为每块样板预期的必连网数。网表与焊盘集合全等、物理铜单组连通、无异网短接分别判定。声明不连接的独立脚不进入必连网分母。实机报告中给出原生违规明细数。
- 检出、漏检按 5 个预登记单缺陷的命中结果统计。误报按 6 项正常对照统计，单独核算锁定拦截。修复成功 1/1 只含允许且可达的 F3 目标，不把负对照、权限拒绝及不可达请求计为成功。
- 线长按支持的走线中心线累加，过孔按物理对象计数。新增问题按实际规则和对象辨认。关键网络要求逐条核对，不用加权分抵消违规。模型计费未取得独立上游用量，记为未知。

## 2026-12-26 · 候选解压与原生工程抽查

提交 d8f5d83 的源码包独立解压后 `py -3 -X utf8 scripts/accept.py` 通过 136 项和 6 组复算，`py -3 -X utf8 scripts/paired.py` 复算通过。连通样板返回 0，开路负例返回 3。在独立浏览器实例检查解压页 11 个切换按钮、1280/950/768/390/360 像素宽度。另对 20 份本地工程归档做完整性核对，再抽查 165 mil 版主控。`mentor.py --out runs/package-reread26 read <解压索引>` 以专业版 4.1.78 打开副本。与保存版对比五个文件摘要完全一致，16 元件、80 焊盘、90 段走线、12 过孔，`describe` 四项通过，几何连通 9/9，DRC 为空，`state_delta` 为空。实际编辑器重开抽查为一份。

## 2026-12-26 · Case 05 与 V2 多层验证

专业版 4.1.78，全离线。六、八层机械底板分别重开。实测正常布线、跨隙对照各两次，八层另成功修复一次。四份导出目录重提取与离线证据逐字段比对一致。正常主干缺口 0，缺口对照 2.032 mm，修复后 0，接口未覆盖始终 2.032 mm。只新增 4.0257984 mm² 地铜，9/9 连通，DRC 无明细。10 个插件孔 API 读数偏差保留。首次补铜前的只读树请求超时，确认无编辑、已关闭及摘要一致后另建副本。六层补充对照自动检测跨隙。完整条件、命令、差异和未知项见 [Case 05](reports/case05/README.md)。

`py -3 -X utf8 scripts/accept.py` 于 15:27 输出 runs/verify-20261226-152735-r8q4wppr。163 项离线测试 31.386 秒通过，其中多层测试 27 项。原 6 组复算 18.870 秒全通过。无外部模型调用。独立浏览器核查报告共 14 条逻辑层、两幅投影、一段橙色缺口，320 至 1280 像素八种宽度无溢出。无物理叠构、仿真或实物结论。

## 2026-12-27 · 桌面程序首次贯通

- `py -3 -X utf8 scripts/accept.py`，独立目录 verify-20261227-011111-iqmwrajt。183 项单测通过，耗时 47.540 s。原六组复算 6/6，15.994 s，外部调用零次。新增 11 项工作流及 9 项模型权限测试均为软件验收，不算厂商在线测试。
- `py -3 -X utf8 scripts/build_windows.py --out "runs/便携 试验A"` 后 `py -3 -X utf8 scripts/smoke_windows.py "runs/便携 试验A"`。随包 Python 3.14.11，核心 6/6、多层 4 项和 6 种条件均通过。早期 native-alpha-1 缺 reports/gemini/a.json、b.json 导致 5/6，已固定清单。
- `py -3 -X utf8 scripts/build_windows.py --qa --out runs/ui-test-02` 后运行独立内部测试窗口，25 个界面节点通过。ui-test-01 在模型对话框发现按钮未绑定，已修复。测试窗口真实调用桌面工作进程，没有点击付费确认。测试程序不进入正式分发包。
- 2026-12-26 晚，本机 Python 经 `-m src.studio.worker` 执行 build 和 inspect。新建 2 mA 样板 C22975，3 器件、6 焊盘、7 段线、3/3 连通、0 短路、0 DRC 明细。保存重开无差异，原件 5 文件摘要不变，8 次会话全部收回，无未确认写入。见 [分阶段证据](reports/desktop/led-readback.json)。
- `gemini_task` 真实返回 M01 后由手动提案入口验证 165 mil，减少 8.382 mm。模型为 gemini-3.5-flash-lite，非 Pro，未验证 DeepSeek 在线。未做仿真、打样、上电或量产验证。

## 2026-12-27 · v1.0.0-rc.2 本地交付验证

- `py -3 -X utf8 scripts/accept.py` 在 verify-20261227-013316-vwc12qr9 收集 189 个测试，49.870 s 全通过。6/6 核心验收，15.824 s。另用 `py -3 -X utf8 scripts/paired.py` 对原同题记录复算，GPT-6 和 gemini-3.5-flash-lite 各 6/6，未新增实时调用。
- `py -3 -X utf8 scripts/build_windows.py --out runs/rc2-portable-test`，随后 `py -3 -X utf8 scripts/pack_windows.py runs/rc2-portable-test runs/rc2-portable-test.zip`。189 个交付文件，15,084,387 字节，SHA-256 为 `ab444cb7fe0a45322534b3a64b21e95c371cb296be2943f11c4f4186b3256373`。在全新中文目录解压通过，使用内置 Python 完成 6 组、4 项多层和 6 个交互条件。交付目录回读与源目录完全一致。文件数与测试数恰好相同，分别统计。
- `scripts/build_windows.py --qa --out runs/ui-test-04` 得到 32 个窗口状态，21 个显式条件检查，确认 7 组进度、三种宽度、拒绝后重试及验收弹窗。启动正式应用测试副本，以 Windows UI 自动化单击「运行分析」，取得 11.176 mm，已关闭本次测试窗口。初次隐藏启动没有可访问控件，将自建测试窗口放到屏幕外后完成验证。
- 随包运行时从中文路径执行本机 doctor、build、inspect。4 mA 设计使用 C21190，1 kΩ，3/3 网，0 短路和 0 DRC 明细。5 份文件的独立编辑副本与验收版本一致。7 个隐藏会话全部收回，0 次未确认写入。见[独立读回数据](reports/desktop/portable-led-readback.json)。可见编辑交接只做模拟回执测试，用户本人窗口未自动打开。
- `scripts/demo_windows.py` 合成影片，首版因 PNG 像素格式切换在 57.041667 到 71 s 出现帧间断，弃用。改用统一 RGB 格式，最后用 ui-test-04 重录的 22 组画面在 film29c 输出。FFprobe 确认 95 s、24 fps、1920×1080、2,280 帧，最大相邻间隔 0.041667 s。无音轨。影片 SHA-256 为 `9006d14c1f9041261a617fedfb46b8126b319d0b7e445b29efe2f23650fa5639`。
- 工程状态、API 限制和安装环境见[桌面记录](reports/desktop/README.md)。未在第二台电脑测试，未使用真实 DeepSeek 密钥，未上传、打样、采购或验证实物。

## 2026-12-27　v1.0.0-rc.3 桌面易用性与工程复核

命令 `py -3 -X utf8 scripts/accept.py` 在 runs/verify-20261227-110314-gmgimws4 运行 210 项，72.308 秒通过。核心 6/6 用时 14.516 秒。scripts/paired.py 对两家各 6/6。单独的 mentor.py --out runs/stack-review34 stack-check 四项通过。脚本假设全部依赖已按文档准备。详见[新版测试记录](reports/guided/README.md)。

ui-test-07 运行同一内部测试程序两次。首次 56 个画面，46 道显式检查，三种窗口尺寸均无页面横向滚动。第二次 57 个画面，额外复核旧摘要未恢复编辑权限。用隔离浏览器检查离线 F3 网名表，按 BUS_B、R1、无匹配项、清空、390 像素宽及打印逐项通过。网名仍齐全的断线板需检查铜连接。合成边界与真实读数另见 tests/test_pinmap.py。

使用 runs/pin-beta-1 的自带工作进程，只读打开两份自建工程的独立副本，输出 runs/pin-read34a。专业版 4.1.78 实测两层指示灯板 6 个、八层采集板 28 个端子网名一致，分别 3、9 网。两份原件各 5 个文件摘要不变，临时会话 2+1 均关闭。无未确认写入。早期错误摘要提取器假设 summary.json 有 offline 字段，已通过回读改用 external_calls，逐份对照现有 14 张素材，未覆盖。

## 2026-12-27 15:58 · v1.0.0-rc.3 便携版、图文手册与模型

- `py -3 -X utf8 scripts/accept.py` 在 runs/verify-20261227-155040-x8ckuhyi 下 218 项通过，89.139 秒。核心复算 6/6，16.141 秒，外部调用 0。另跑 scripts/paired.py 两家各 6/6，scripts/replay_guided.py 6/6 与 runs/stack-review35 四项多层。详见 [实测统计](reports/guided/portable.json)。
- 本版 Gemini 真实作答只算一轮六题，原文和工具输出在 [本版说明](reports/guided/README.md)。对话中生成的辅助文稿不计问答样本。初稿中未实测的自动切换和跨机结论均已移除。
- ui-test-08 记录 57 个状态、47 个直接核对。15 页单文件手册校验目录、弹窗、窄屏和 A4，含 12 张已核对的自建样例图。引导手册的八项新增测试包括图片摘要、防错表格、内容隔离、字符转义与六题工具重放。
- 运行 scripts/build_windows.py 和 scripts/pack_windows.py。全新中文目录解压后 195 份文件一致，八组分支和整体验证通过。正式应用在交付目录验证 220、165、锁定和 3/3 对照，再查帮助入口，正常退出。此轮没有启动真实 EDA，不重复计算 [此前读回](reports/guided/readback.json)。
- 演示修正 M03 画面和 165 mil 前后顺序，增加断线样板的网名复核。film35c 最终 115 秒、26 镜头、2,760 帧，FFmpeg 整片解码成功。未把剪辑当作通电、实时在线应答或连续绘板计时。

## 2026-12-27 16:03 · ec5d58f 源码解压复验

使用 git archive 导出本地提交 ec5d58fbf69804085b5dd0174be583c1be0570f8。解压后实有 313 份文件。Python 3.14.3 在新的中文含空格路径执行 scripts/accept.py，218 项耗时 80.009 秒全部通过。verify-20261227-160047-ove92ja9 核心 6/6，14.246 秒，外部调用 0。scripts/paired.py 两家各 6/6，mentor.py stack-check 四组，scripts/replay_guided.py 6/6。scripts/handbook.py 重建结果和便携版相同，视频与源码一致。源码包 SHA-256 为 38a2065a04300b6861f5accd3ddc09832afd1bee193bbb6b5be44b630bb2c6b5。主索引 5 份成品摘要复核通过。没有额外写入 EDA、发布视频或提交仓库。

## 2026-12-27 21:43　v1.1.0-preview.1 工程版本对比

本机专业版 4.1.78，实读自建样板 4 对，另用正式解压包内的工作进程重读 1 对。前四对 40 份来源文件和另测 10 份读取前后摘要一致。10 次和 2 次本轮隐藏会话分别全部核实关闭。第一次冷启动环境读取超时一次，未执行写板。见[完整复核](reports/revision/README.md)和[随包复读](reports/revision/portable.json)。

- py -3 -X utf8 scripts/replay_revisions.py 四组完整结果摘要一致，反向断线、R1 与 D1 计划、0.254 与 0.255 mm 边界通过。新增版本测试 36 项。实际几何、孔径、线段换向、DRC 同数量换位置和第二端、原件变化、授权缺失等都有反例。
- scripts/accept.py 首轮工作区 272 项中 test_package_list 的排序检查失败，修正五条新增资源的顺序后，桌面 13 项和全量 272 项、核心 6/6 通过。这里有 18 项单独开发中的理想模型测试，不计入本版源码。原始失败保留在 runs/verify-20261227-213902-sf5libka，复验 runs/verify-20261227-214125-6w9c6avq。
- scripts/build_windows.py --qa 两轮各 64 张界面记录、54 个明确核对项。四份实读差异表分别验证七档宽度、筛选、切换、打印完整性。两轮 scripts/handbook.py 16 页均无屏幕溢出，九档浏览器宽度及页脚间距通过。
- scripts/build_windows.py --out runs/portable37 和 scripts/pack_windows.py 在临时中文目录重新解压。200 文件，17,449,307 字节，SHA-256 69a6c2047aa1f78a3a1440d3e71720b7b1d272d46d76152ebe9ce0bf12db3b79。清单重排后重新核对 200 项内容及解压字节。正式程序用系统辅助功能实点「版本对比 → 对比样板」，确认换料标题与图表入口，正常退出。打开实际副本由随包工作进程直接验证。未测试第二台机器、实物、量产或在线 DeepSeek。

## 2026-12-28 08:04　预览版归档复核

重新检查昨日 dde30e974820cfbab516aef6eaa1562f0997291d 的 git archive，328 份文件，无 V3 实验目录。独立解压后 scripts/accept.py 254 项与核心 6/6 通过。scripts/paired.py、scripts/replay_guided.py、scripts/replay_revisions.py、scripts/handbook.py、mentor.py revision --example part --only-parts D1、mentor.py stack-check 共七条命令退出码均为零。错位任务的内部结论为 stop。手册与程序旁的成品相同。源码 SHA-256 5eccf81a43a6b34c4989b35d2648b53161d71aa6a842cfe38085a8e4f592cf59，重新验算程序包、源码包及五份报告共七份摘要均一致。未重新调用模型或编辑器。

## 2026-12-28　v1.1.0-preview.2 单板走线量测

- 运行 py -3 -X utf8 -m unittest discover -s tests -p "test_path*.py" 33 项、原引脚 12 项、手册 8 项通过。scripts/path_crosscheck.py 的 18 组合成检查通过，独立枚举 1,200 张小图 14,850 对端点，唯一 1,980，多路 7,666，无路 5,204。24 份教学快照的 1,155 对里唯一 630，无路 525。
- 修复初测中同心孔的首尾换层漏计、折线逐段舍入漏报、定位跳过极近点、歧义时说明误称唯一及筛选重置端点。示例三限制同时触发 stop。九组页面与脚本初始结果逐项一致，已测清空、非法输入、交换、点击、保存与打印。三份代表图检查九档宽度。17 页手册九档与打印布局通过。
- 独立 QA 窗口 55 项、65 张画面。更新版本号后，py -3 -X utf8 scripts/build_windows.py --out runs/portable39 和 scripts/pack_windows.py 通过。正式 ZIP 205 份、17,574,335 字节，SHA-256 为 421858088723f073874bf653616201153ddf8e5fae3d1ef0a1e325e1bcd3dbcd。解压后实点「我的工程 → 试读断线样板」，核实「量测走线」入口与提示，窗口退出码 0。浏览器交互单独验收。
- 正式解压包自带进程在专业版 4.1.78 两份自建独立副本执行 inspect。第一份空白会话 env 超时，核实身份并关闭，下一次只读探测及工程读取成功。A 共 3 开 3 关，B 1 开 1 关。各 5 份来源摘要保持一致。BUS_B 的 J1.2 至 R3.2，断线板原生违规 2，已读中心线顶点相距 2.159 mm。补线板默认打开 BUS_A，另选 BUS_B 得 15.961577 mm，整板违规 0。详见[脱敏摘要](reports/paths/editor.json)。未做实物、仿真、第二台电脑、参赛提交或对外发布。

## 2026-12-28　v1.1.0-preview.2 净源码复验

git archive 从 386532530ca782bebbfe832e12928cb38b9a7a7d 导出 341 份文件，不含专项练习、实机目录或私人工程。独立解压后 py -3 -X utf8 scripts/accept.py 287 项通过，核心 6/6。另运行 scripts/paired.py、scripts/replay_guided.py、scripts/replay_revisions.py、scripts/handbook.py、mentor.py revision --example part --only-parts D1、mentor.py stack-check、scripts/path_crosscheck.py、mentor.py paths --example break、fixed 及 stack 三条件反例，共 11 条命令返回 0。核对 stop、missing、15.961577 mm 和三项超限结果。手册逐字节相同。便携包内 138 份引擎文件对归档源码，98 份逐字节一致，40 份仅换行不同。源码 SHA-256 为 d9b21ef730eb360c3183c65c27d4ffb2a95df478762ca8009972ff693a465b0a。源码包、程序包和九份页面的 11 条摘要均复核一致。归档复算未调用在线模型或编辑器。

## 2026-12-28　v1.1.0-preview.3 离线信号与电源练习

工作区 py -3 -X utf8 scripts/accept.py 共 319 项通过，核心 6/6。scripts/lab_crosscheck.py 对照 204 组输入。scripts/replay_astra.py 逐题核对 3865325 时采集的两家真实首答，各 6/6。仅为六道公开教学题的离线复核，未据此判定量测或专项练习能力。

隔离窗口实读三页教学模型，前后共 60 处检查标记。发现快速说明漏算一份 HTML、窄窗口侧栏紧贴滚动条，以及旧答卷与新记录入口说明不清，已修正并重新编译。scripts/pack_windows.py 正式包 207 份文件，独立解压复验通过。最终随包网页在 Chrome 159 下三页各测 11 种宽度，三份打印文件各一页，6 份错误输入均拒绝。图文手册 19 页、9 种宽度通过。恢复后复查日志并实点解压程序「双模型对照」与「我的工程 → 试读断线样板」，两个新增入口可见、量测按钮和回图核对提示均出现，退出码 0。无新增 EDA 运行、仿真或实物测试。详见[测试记录](reports/lab/README.md)和[同题范围](reports/astra/README.md)。

## 2026-12-29　v1.1.0-preview.3 冻结复验

12 月 28 日 23:34，git archive 导出 e89495b3b625eef74ee2d6b09be07744c9faaf3e 的 378 份源码与证据文件。独立解压后 scripts/accept.py 319 项、核心 6/6，依次复核早期答卷、操作引导、版本差异、手册、换料错位、多层、走线量测和三组路径、scripts/lab_crosscheck.py、scripts/replay_astra.py、mentor.py lab 及 -m src.lab。共 15 条命令成功。保留 stop 与 missing 反例。138 份引擎文件对照源码有 40 份只差换行，其余一致。次日回读 15 份命令输出和 11 份摘要，另行校验配套视频附件。未重问模型或启动工程。源码 SHA-256 为 7264ed129dcbddb796ef0387af4d11dca5e486eeaeadb0d3d399850b9287ef9a。

## 2026-12-29　v1.1.0-preview.4 工程读数复用

开发机执行 py -3 -B -X utf8 scripts/regression.py，15/15 通过，含 343 项测试和核心 6 组。换料样板在 0.25400001 mm 输入下两侧各检出 7 段，D1 计划外正确发现 R1。19 页手册通过屏幕及打印检查。首轮界面检查可见量测入口，独立页超过原 10 秒导航等待，后续按本次目标页面分别核实回执。

### 版本对比的桌面实测

第二轮隔离窗口完成 65 项检查，退出 0。首屏从未滚动，按钮矩形完整位于容器内，中心命中按钮。换料与断线两对量测页各自核对目标导航标识、成功回执及页面读数，耗时依次为 5212、4800、2238、2319 ms。首轮只返回笼统失败，不能由首轮日志断定具体错误。正式包解压核对 207 份文件，独立练习 11 档无警告。

## 2026-12-29　v1.1.0-preview.4 独立复验完成

对 3294fcb 执行 git archive 并在独立中文目录解压，384 份源码文件与归档逐字节一致。运行 `py -3 -B -X utf8 scripts/regression.py`，15/15 均退出 0，含 343 项测试、核心 6/6、14,850 对随机图端点、24 份教学读数的 1,155 对端点、204 组理想模型参数。19 页公开手册与程序随附页一致。Windows 包 207 份逐文件相同，138 份引擎文件核对，其中 40 份仅换行差异。正式解压程序实际点击对比样板和试读断线样板，三个对比按钮可见，退出 0。另核对 9 个本地导航目标和 15 份摘要。

| 专业版 4.1.78 全离线实机任务 | 读取和关闭 | 核验结果 |
|---|---|---|
| 自建 F3 → 补线副本 | 每侧 1 个只读工程会话，各读原理图及 PCB 1 次。2 个会话均已关闭 | 两侧各 5 份来源摘要未变。DRC 2 → 0，BUS_B 从 J1.2 到 R3.2 由无完整路径变为 15.961577 mm。缺失值未当成零。 |
| 2 mA 指示板 | 2 个空白、4 个工程会话，创建 1 次，6 个会话全部关闭 | 保存、重开、可编辑副本的 5 份文件摘要一致。3 器件、6 焊盘网名全匹配、3/3 网络、0 短路、0 原生违规。LED_A 从 R1.2 到 D1.1 为 3.47472 mm。 |

复核时将两版和验收板的量测网络数据分别与同次原始读数重新构图的结果比较，并用重开记录独立核对 6 个引脚。附加报告未再次启动工程。会话数只统计任务本身，另有 4 次只读空白预检。上次工作中断后先读已有完成记录，没有重复建板。未验证实物或制造可行性。
