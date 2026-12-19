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
