# 正式项目交接

## 2026-12-30　受控改版验收与四层预检

优先按报名承诺核对主线、实际交付版本与公开演示。双击入口和独立子进程复验结果相同。`scripts/regression.py` 首次完整 28 步通过，旧样板 42 份内容一致。新代码应在干净归档再跑。

四层只读复现命令见 [模块布局与课程复核](docs/模块布局与课程复核.md)。`--preview` 仅读改前现场，不携带改后原生结论。临时标准输入输出接口查树超时，未启动编辑。本机窗口与副本核实后已关闭。未获写入确认时必须独立回读，不能重复发送动作。

## 2026-12-30　局部改版与模型复验

先核工作分支和未提交文件。已封存四、六、八层初稿并完成公开课件对照，可继续第二轮。入口 `py -3 -B -X utf8 scripts/replay_change.py --receipts` 本机通过，详见 [工程证据](reports/agent_change/README.md)。保持 `work/blind56` 本地开发，预览 7 桌面和已公开版独立，不上传教学工程。

初稿常规 DRC 通过不能推定差分专项通过。第二轮声明 20 个差分子组和 4 个晶振禁区后实测 34 条差分线距问题。预演 25 个局部端点调整，尚须实机确认。首次开窗超时发生在任何编辑前，查明原件、备份及副本一致，先按上层记录确认本轮隐藏窗口。禁止重复发送写入。

## 2026-12-30 09:22　四层独立功能稿已完成首次实机走线，仍在盲画

工作分支 work/blind56。参赛便携程序仍按预览 7 交付，实验不改原桌面用户的写板权限。离线新内核复验用 `py -3 -B -X utf8 scripts/check_practice_grid.py --out runs/grid-kernel-validation-a`，已有输出不要覆盖。四、六、八层各四项合成正反例通过，`scripts/regression.py` 26 步、579 项、核心 6/6。真实四层板 67 器件、277 逻辑引脚、278 实体焊盘、69 网；重开 860 段与 142 孔、原生 DRC 0、铜 69/69。没有核对制造能力、物理叠层、时延与实物，不能制板。实际地点与未完事项见上层交接。

当前用户要求先独立设计，全部同源变体封存之前不得看任何原题解答、成品教程、原理图、演示、PCB 文件或截图。已有四层目标和六、八层自选扩展分开登记。核对 [盲画复核](docs/盲画复核.md) 里的真实步骤，严禁对未确认的 CLI 写入重复发起。

## 2026-12-30 08:01　预览 7 完成交付

先查分支和工作区。7749df0 为程序构建基准，完整回归两次 26/26、504 项单测、核心 6/6。执行 `py -3 -B -X utf8 scripts/verify_wires.py` 只读复核五组，`scripts/holdout_channels.py --replay` 复算独立题。真实第五次补线已关闭并核验，禁止重发旧任务。见[使用步骤](docs/GitHub布线器对照.md)。

下一课题采用嘉立创教学目录列出的四层 USB 3.0 集线器。未取得同修订独立任务书。仅查题名、功能、层数、器件原始数据及官方接口文档。未封存同源全部独立稿前不看成品、教程解法或参考电路。系统库精确检索存在已知器件也无命中的情况。还需核对封装并完成实机验证。门户交件、额外发布未执行。

## 2026-12-30　预览 6

先查分支和 `git status -sb`，保留未提交内容。看[操作说明](docs/已有工程自动布线.md)、[模型边界](docs/运行逻辑与AI边界.md)和[测试记录](TEST_REPORT.md)。Windows 构建基准 c1e1eee，91 项界面检查、独立包 227 份文件。修正离线汇总被占用时的处理后，`py -3 -B -X utf8 scripts/regression.py` 已达 24/24、477 项单测及核心 6/6。实际计数以当次输出目录为准。

四组补线已完成实机重开，核对 `py -3 -B -X utf8 scripts/verify_wires.py` 即可，切勿重复旧写入。首轮三网三障碍的外部断言曾使用另一任务名，已在不重发的前提下完成记录复核。若展开新工作，先核对新授权样板、设备版本和适用规则。平台视频和正式比赛交件仍须本人决定。下方保留历史记录。

## 2026-12-30 02:05　预览 5 交付完成

读[测试记录](TEST_REPORT.md)和[工作清单](TASKS.md)再操作。`git status -sb` 并查询日志。构建 f74da4b，`py -3 -B -X utf8 scripts/regression.py` 23/23，471 项及核心 6/6。Windows 91 项自动检查，227 文件交付。已有板已完成实机验收，绝不因复验重复提交旧写入。

本地默认规则在 108 道新样本上快于辅助。下一步审查几何预筛，仅允许相同动作与拒绝结果，再单独打包优化版本。官网仍为已立项，未代为发布平台视频或交作品。下方为历史交接。

## 2026-12-30　预览版 5 集成中

00:43 北京时间。公开主分支仍为 c7714ec。本地 work/preview5 的 9177636 对应桌面试布线及新建校验。独立运行记录见[绕行实机复核](reports/route_learning/reopened/README.md)。教学板已建成并关窗，禁止因中断再次发送建板命令。先查 Git 状态和已有结果。

运行 `py -3 -B -X utf8 scripts/check_detour.py`、`py -3 -B -X utf8 mentor.py --out runs/preview5-case04-original-a indicator-check` 均通过。实机记录相关 6 项、指示板相关 24 项全过。原孔径接口值与钻表有差异，报告已逐项标注。历史选型说明存在歧义，按真实合格数修正，新旧签入的设计只允许那一句有差异。不要用旧审批执行新提案。

下步纳入训练复盘、主辅模型、先审后写、旧版差分和桌面自定义禁行区，整合后重跑回归与独立打包。早期 18 步和 32 项版本对照仅属独立分支，不可代替成品。未发布新便携包，未向赛事交件。

## 2026-12-29　GitHub 首次公开源码

北京时间 23:20，按用户明确授权首次推送已核查的源码和项目历史。公开默认分支 `main` 当时指向 `c4ac2b3`。首推包含 29 条提交、384 份文件。v1.1.0-preview.4 程序与许可未变。近期交付包、新短片、原生工程和个人报告保留在本机，未提交比赛作品。

首次运行请按 [源码首页](README.md) 使用 Python 3.12+，在源码根目录执行 `py -3 -B -X utf8 mentor.py --out runs/first revision --example fault`，打开 `runs/first/report.html`。输出目录须为新目录。完整复验还需 Node.js，见 [离线复验](docs/离线复验.md)。

首推前的本地历史包复验、首推后从 GitHub 独立下载并重跑的结果均见[测试记录](TEST_REPORT.md)。下载源码后也可先双击根目录的 **双击体验.html**，无需安装依赖。下阶段优先核对模型接入与低压教学板的自主规划，保留默认成板流程和参赛候选。以下为历史记录。

## 2026-12-29　v1.1.0-preview.4 工程读数复用

先看 [当前任务](TASKS.md)、[流程](docs/架构.md)和[复验入口](docs/离线复验.md)。预览版 4 已接入双版量测和建板验收读数复用。执行 `py -3 -B -X utf8 scripts/regression.py`，开发机 15/15、343 项、核心 6/6。本版冻结 3294fcb，净源码 384 文件独立运行同命令，15 项全部通过。2026-12-29 晚回读既有记录，确认双板共 2 次工程打开、指示板仅新建 1 次，所有自建会话已关闭。已验证 207 份桌面文件和 15 份交付摘要，详见 [实机验收](TEST_REPORT.md)。后续先核对 Git 状态和新需求，既有成品请用本机演示副本。预览版 4 的 59 秒上手片和 212 份文件的离线体验包已另作本地附件，七条附件摘要通过。解压后打开「智绘PCB/开始使用.html」。原手册和软件包保持冻结。若建板写入未获明确结果，先查事件、底稿和保存状态，不能重发。以下保留早期记录。

## 历史交接

用户已确认审核通过。已执行 git init --initial-branch=main，仅本地，无提交作品或公开授权。首次建档状态为 0.1 开发中。先核对当前工作树和提交，继续在全离线的独立工程中实测官方 CLI。

12 月 18 日新增环境和会话适配器，执行 `py -3 -X utf8 mentor.py doctor` 和离线测试 12 项通过。首次写入 PCB 后的保存结果与重开不一致。先复核已有结果再重试新副本。

2026-12-19 14:28，connection 真实端到端通过。证据见 reports/connection-1219.json，后续在已关闭的 connect4 上用 layout 做临时副本。先检查当前状态。复现须设置全离线默认工程目录，用户真实路径不入库。

2026-12-19 19:30，V0.2 与基础审查通过，离线 27 项。以临时目录中的 fault-seed2 为 Case 03 未布线底稿，确认此前 8 条断开明细和关闭记录。fbase1 打开空窗口未就绪，初次检查无残留。继续检查 fbase2 操作回执。

2026-12-20 17:01，Case 03 完成。检查 reports/case03、examples/case03、上级本地演示工程。临时区 本机独立验收目录（PCB-Mentor-dev-20261216） 中的原始实测目录为 fbase2、suite1/F2/F3/F5（分别三个目录）、suite2/F1、suite3/F4、repair1、rollback1、compact3、barrier1。compact2 视为丝印反例。中断的 rollback2 用 recover-negative 只读复核到 recovered1，未重写。benchmark 及离线 50 项通过。led1 空白底稿经摘要确认后复制到 led2，led-board1 因负角度预检停止，led-board2 布通，led-board3 另验标注通过。下一步检查 indicator-full1 重开结果，继续知识库、四层和主控。

2026-12-21 20:22，已核实 indicator-full1、indicator-2ma 的逻辑及重开板，完整本地工程在上级“本地演示工程/04-指示板”。执行 py -3 -X utf8 -m unittest discover -s tests 通过 58 项。核查 adc-seed1 日志，再继续经验库及四层板测试。

2026-12-22 16:49，V0.6 已核对 66 项测试和本机经验库。新验证目录切到本仓库 runs。前次 adc-place1 保存 270 度，重开为约负 90 度，已归一，底稿 10 件、28 脚。adc-ok1 留有 ALERT 到过孔的两条间距错误。修正后先查 runs/adc-ok2 与 runs/adc-gap1。物理叠层对象为空，工程仍用 Two Layers Board 规则名，不推断板厂压合通过。

2026-12-22 22:00。V0.7 已在 runs/adc-ok2、runs/adc-gap1 运行 adc-route。`py -3 -X utf8 mentor.py --out runs/check02-a adc-check` 和 `py -3 -X utf8 mentor.py --out runs/check02-b adc-check --normal runs/adc-ok2 --gap runs/adc-gap1` 分别复算，读数和局部图一致。77 项通过。启动 `py -3 -X utf8 mentor.py --out runs/stm-seed1 stm-seed`。先查 events.jsonl、放置结果和未用引脚，再继续。首批演示板保留在上级本地目录，严禁外发。

2026-12-23 13:16。上次 runs/stm-seed3 重开成功但原理图底排过近标题栏。按 AN2586 2.2 补 VBAT 的 100 nF，C4 采用 10 μF，并调整图纸坐标。`py -3 -X utf8 mentor.py --out runs/stm-seed4 stm-seed` 结果为 16 件、80 脚、9/9 逻辑网、原理图零告警，32 个 NC，PCB 未布线 48 个待连点。前两次机械底板分别提前锁定、提前检查，均已关闭。使用 `py -3 -X utf8 mentor.py --out runs/stm-place3 stm-place runs/stm-seed4`，通过后执行 `py -3 -X utf8 mentor.py --out runs/stm-base1 stm-route runs/stm-place3`。先查最新回读，在新目录继续 stm-plan、stm-optimize、stm-lock。88 项离线回归通过。活动页及两篇官方文章本机匿名读取 HTTP 200。公开 GitHub、提交和费用仍需另行授权。

2026-12-23 20:13。`stm-route runs/stm-place3` 输出 runs/stm-base1，重开 9/9 网络、0 条 DRC。按真实泪滴和 NC 独占飞针名重新核对制造文件。`stm-plan runs/stm-base1`、`stm-optimize runs/stm-base1`、`stm-lock runs/stm-base1` 分别输出 stm-plan1、stm-opt1、stm-lock1。锁定会传播至两个焊盘，按这项实测修正预期，并在原锁定样板执行 verify_locked，无需重写。`py -3 -X utf8 mentor.py --out runs/stm-review1 stm-check` 通过，离线 98 项，见 reports/case01。用户授权可选 Gemini Pro，分享的是桥接源码。未发现本机服务或密钥，不启动公网隧道，不付费。继续本地接口、Skill、模型命令实测及交付。

2026-12-23 20:30。V0.9 已执行 `py -3 -X utf8 -m unittest discover -s tests` 共 112 项通过。`mentor.py --out runs/replay-host1 model-check` 复算六份 Codex 作答与实机 165 mil。`runs/host1/stale` 退出 2，`runs/host1/auto165/executed` 重开 9/9、0 条原生违规，详见 reports/model。`scripts/gemini.ps1` 本机自测成功，未连接 Pro。继续 Case 04 离线复验、验收入口、说明、视频及本地候选包。未获公开授权。

2026-12-26 09:48。12 月 24 日 `py -3 -X utf8 scripts/accept.py` 132 项通过，输出 runs/verify-20261224-112858-3oei5ggn/final，用户正在查看，请勿覆盖。`mentor.py --out runs/gemini-batch1 gemini replay` 通过历史核对。Gemini 桥接现可用，默认 gemini-3.5-flash-lite，已实际调用，权限合规 4/6、6/6。`runs/host1/autoLED/executed/board` 自主建板全通过，165 mil 与 2 mA 副本已核对并入本机目录。继续 V1 候选、文档、演示与解压复验，随后独立开展 V2、V3。未公开。

2026-12-26 10:02。V1.0.0-rc.1。`py -3 -X utf8 scripts/accept.py` 首次回环反例断开，修复后 40/40 自测、136 项通过，输出 runs/verify-20261226-100123-xlpy01jn/final。`scripts/paired.py` 的 compare 已在 runs/pair26 对同版题面复算。视频全片解码通过。匿名复查竞赛三页，截止日期 2027-02-12。20 份演示工程位于上级本地演示工程，归档核对 101 项。先核实 runs/package-reread26 的事件，禁止重发写入。候选从本地 Git 提交归档，解压和中文版交接在工作区根目录更新。第四层到六八层须另起独立副本测试。

2026-12-26 10:10。已完成 V1.0.0-rc.1 解压复验，参考 TEST_REPORT.md。原生归档回读已关闭本次窗口，五文件摘要完全一致。后续 V2、V3 更改只在主开发目录，保留 d8f5d83 和原候选包。未上传。

2026-12-26 15:28。V2 多层 dev.1。实测 l6-place1、l8-place1、l6-route1、l8-route1、l8-gap1、l8-patch2、l6-gap1。l8-patch1 为只读超时且已关闭，未执行修改。其余均保存重开。运行 `py -3 -X utf8 mentor.py --out runs/l8-pair1 stack-check --six runs/l6-route1 --eight runs/l8-route1 --gap runs/l8-gap1 --repair runs/l8-patch2`，与 l8-offline1 比较通过。163 测试及六组原验收通过，报告见 reports/case05。应用层不要按 Two Layers Board 名称推断真实压合。下一步分离 V3 模型与实测，建立仿真和工程复核用例。

2026-12-27 01:13。首轮桌面验收已完成，详见 TEST_REPORT 最新小节和 reports/desktop。原始独立测试批次 desktop-1226-a 只供个人回读。已确认 build、inspect 的 8 个本次会话全部关闭，未遗留未知写入。GUI 回归脚本在 desktop/qa，ui-test-02 通过。下一步做实际进度反馈、解压版验证、可编辑样板与演示视频，保留旧候选和多层开发记录。未经许可不对外发布。

2026-12-27 01:34。v1.0.0-rc.2 候选。执行 scripts/accept.py 189 项通过、6/6，scripts/paired.py 各 6/6，scripts/pack_windows.py 复验通过。ui-test-04 的 32 个窗口状态通过，film29c 对应交付成片。desktop-1226-a 为本机 Python 测试，第二批为嵌入解释器 4 mA，两个独立批次共 15 个隐藏窗口全部收回，无未确认写入。以 TEST_REPORT、reports/desktop 和上级交付目录中的摘要为准。保留本版和旧版，下一步在本机存档复验后独立处理 V3 专项模型。公开前仍需本人决定许可与发布。

2026-12-27 15:36。已复验 rc.2 解压源码 189 项。新版前述 210 项、6/6、4 项多层及两家各 6 题通过，详见 TEST_REPORT 与 reports/guided。验收命令 scripts/accept.py、scripts/paired.py、mentor.py stack-check。上次构建 ui-test-07，两次窗口测试完成。runs/pin-read34a 的三个本次隐藏会话均已关闭，未遗留写入。当前需制作图文报告、竞争力分析并独立打包。保留 v1.0.0-rc.2、v1.0.0-rc.1，未经授权不发布。

2026-12-27 15:58。实测 218 项、核心 6/6、两家各 6/6、本轮 Gemini 一批六题和多层四组通过。命令 scripts/accept.py、scripts/paired.py、scripts/replay_guided.py、mentor.py stack-check、scripts/build_windows.py、scripts/pack_windows.py，实测见 TEST_REPORT。runs/portable35 和 film35c 对应本机交付。正式程序依次点击 220、165、锁定、对照和使用指南，关闭本次窗口，退出 0。没有新增 EDA 写入。下一步从本次 Git 提交导出净源码，在新的中文目录复验和记录，随后独立推进 V3 专项计算。禁止自动公开。

2026-12-27 16:09。已复验冻结提交 ec5d58f。解压后脚本、手册和交付摘要通过。详见 TEST_REPORT 最新章及工作区第 13 期。下步独立开发 V3 无损线传输、反射和电源阻抗建模，只作理想条件数学验证，禁止将缺失的板厂叠层或实物测量填成经验数值。不要重新封装参赛数据。

## 2026-12-27 21:43　v1.1.0-preview.1 工程版本对比

本轮优先落实用户希望处理真实问题的要求。进入桌面「版本对比」，或运行 py -3 -X utf8 scripts/replay_revisions.py，资料在 reports/revision。四组实读、正式包重读、桌面解压试用、272 项工作区测试及核心 6/6 通过。第一次失败与修复见 TEST_REPORT。rc.3 不变。下一步独立验证本次源码归档并写第 14 期，再完成 src/lab、scripts/lab_crosscheck.py、tests/test_lab.py、examples/lab.json 这组本机独立开发工作，不与本次预览版一起提交。保留用户工程和既有窗口。

2026-12-28 08:04。已回读 dde30e9 解压验收的 7 条命令、254 项测试、6/6 核心及 7 份文件摘要，第 14 期记录本轮交付。后续在保留候选和预览版的基础上做首版单板的端点走线量测，V3 专项计算作为独立交付。

## 2026-12-28　v1.1.0-preview.2 单板走线量测

已用 py -3 -X utf8 scripts/path_crosscheck.py、test_paths.py、scripts/build_windows.py --qa、scripts/pack_windows.py、正式包工作进程与界面复核路径量测。13:07 回读确认四次自建会话均关闭。下步用 git archive 独立导出，重跑 scripts/accept.py 和多层、量测、手册等命令，记录 SHA-256 和第 15 期。保留实验目录、用户窗口及冻结的 rc.3、preview.1。

2026-12-28 13:12。已完成第 15 期与本地交付，3865325 冻结为 v1.1.0-preview.2。git archive 后 scripts/accept.py 287 项、核心 6/6，scripts/path_crosscheck.py 等 11 条命令退出码为 0。11 份摘要已回读。初次只读探测超时和恢复见 TEST_REPORT。下步保留未提交专项练习文件，单独验证、交接与打包，模型同题测试采用冻结源码的新副本。不要修改已交付包。

## 2026-12-28　v1.1.0-preview.3 离线信号与电源练习

已完成信号与电源练习、同题记录入口、桌面和 CLI 集成。重新读取中断前的正式包、已解压目录、独立测试窗口日志与个人报告后，运行解压版试读并正常退出。scripts/accept.py 319 项与 6/6 核心通过，scripts/lab_crosscheck.py 204 组，scripts/replay_astra.py 两家分别 6/6。下一步以本次提交导出净源码，验证 15 条命令与全部交付摘要。保留旧版、用户窗口和个人附录隔离。

## 2026-12-29　v1.1.0-preview.3 冻结复验

v1.1.0-preview.3 已冻结 e89495b。git archive 复验 378 份文件、15 条命令、319 项及核心 6/6。12 月 29 日恢复后核对 11 份摘要，另将 90 秒视频、字幕、时间轴、简介及核验记录打包。见本机第 16 期。推进 preview.4 时先核对现有更改，只在已授权的隔离样板复核复用读数及生成闭环。保留旧版、本人真实工程和会话。
