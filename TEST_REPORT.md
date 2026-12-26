# 正式测试记录

2026-12-17 启动检查时无正式案例成绩。测试只使用全离线编辑器和本项目自建的独立工程。外部练习中的结果不计入本表。

## 2026-12-18 · 环境与导入的首轮结果

- `py -3 -X utf8 mentor.py doctor` 验证了本机帮助、版本和四组命令。见[实测输出](reports/environment.json)。npm 不在当前路径。临时隐藏窗口版本匹配，系统库查询成功，近似搜索须逐项校验。
- `py -3 -X utf8 -m unittest discover -s tests` 通过 12 项离线测试。含异常网表、会话归属、状态不明时禁止重放、路径与文件隔离。未计入实机通过数。
- 12 月 17 日以 Client.seed 创建空白底稿，副本显式新建 Schematic2。18 日冷启动首次只读工程树在 114750 ms 超时，关闭自建窗口，原件 7/7 文件未变化。新副本读回两张原理图，标识与建图时匹配。
- 首次读取物料扩展属性拿不到料号，在放置后、保存前停止，原始 7/7 文件无变化。改用本机 ISCH_PrimitiveComponent.getState_SupplierId。三件导入初试的原理图引脚 6/6 匹配，但重复命名产生两条 ONENETNAME 警告。内存有 3 个器件，保存返回真，关闭后原生 PCB 文件只有 31980 字节，重开无器件且有 Netlist Error。该分支失败。

## 2026-12-19 · V0.1 通过

12 月 18 日的分步重测消除了两个重复网络名警告。导入后另读板并单独保存，再关闭重开，三只电阻和六个未连焊盘均在。第一次 connection 只有检索和关闭记录，不作为通过。19 日冷启动的首次只读查询在 114750 ms 超时。另一次空窗口查询出现 type 空值，已让系统库查询独立于当前工程树。冷启动预热路径新增后需另测。

14:25:13–14:28:10，以连接中的 4.1.78.34f5b8d9 执行 `py -3 -X utf8 mentor.py --out D:/Temp/PCB-Mentor-dev-20261216/connect4 connection`，退出码 0。[记录与复现命令](reports/connection-1219.json)含输入、前后摘要、输出和窗口核对。四个不同自建会话全部关闭。七个文件摘要一致，原理图 0 条违规，原生 PCB 检查 1 组 6 条未连，逐一对应六个焊盘，符合预先定义的负对照。没有把未布线样板计作参赛案例。

同日另一隔离板保存前遇到位号参数类型错误。保留现场，新建只读副本重开，4 段线、1 个过孔、一个闭合框，R3 锁定，实际 DRC 明细为空，原件和备份摘要相符。修复传参后另测。离线几何、网表、保护测试合计 19 项通过。

## 2026-12-19 · V0.2 与 V0.3

- 14:28–14:30，在正式仓库运行 `py -3 -X utf8 mentor.py --out D:/Temp/PCB-Mentor-dev-20261216/layout2 layout D:/Temp/PCB-Mentor-dev-20261216/connect4`，实机退出码 0。检查 R3 锁定、一个闭合板框、两层、三个器件、六个焊盘、四段走线及一个通孔。重开后两网连通、中心线长 18.288 mm，原生无错误，四组连接表均 2/2。七个源文件和备份保持一致。[结果](reports/layout-1219/result.json) · [源摘要](reports/layout-1219/source-hashes.json) · [原生视图](reports/layout-1219/board.png)。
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
