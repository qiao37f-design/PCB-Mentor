# PCB-Mentor · 智绘 PCB

**v1.1.0-preview.4**　完整解压 Windows x64 便携包，保留 `resources` 和全部配套网页，双击 **智绘PCB.exe**。先试样板，无需安装 Python、打开编辑器或提供密钥。[环境要求](docs/Windows安装.md) · [桌面操作卡](docs/桌面使用.md) · [Codex 操作说明](SKILL.md)

## 先用一分钟对比一块断线板和补线板

1. 点 **版本对比**，选「断线修复后还剩什么」，保持两个限制条件为空，点 **对比样板**。
2. 点 **查看差异图表**，找出增加的线段。原生违规明细由 2 条变为 0 条。
3. 打开 **量测改前** 和 **量测改后**，两边都看 BUS_B 上 J1 的 2 脚到 R3 的 2 脚。改前找不到完整的直线通路，补回后平面中心线长 15.961577 mm。[读数如何核对](reports/flow/README.md)

## 按手头的问题选入口

| 想做什么 | 在哪里操作 | 怎样读结果 |
|---|---|---|
| 检查第一版板 | 我的工程 → 试读断线样板 → 引脚与焊盘 / 量测走线 | 网名一致也可能断线。[量测范围](reports/paths/README.md) |
| 查看改版是否超出计划 | 版本对比 → 料号换了，走线变了吗 → 计划只换料填 D1 | 实际换的是 R1。点图表核查新旧料号。[改版案例](reports/revision/README.md) |
| 自己生成一块板 | 指示灯设计 → 运行分析 → 新建 EDA 工程 | 需专业版全离线环境。点「量测验收板」查看生成时的走线，编辑后重新只读检查。 |
| 看信号和电源的变化 | 顶栏信号与电源练习，或单独打开同名 HTML | 调参数、拖曲线。仅演算理想模型，不读取实板。[公式](docs/专项练习.md) · [截图](reports/lab/README.md) |
| 看两家模型如何回答 | 双模型对照 → 查看新版同题记录 | [历史六题](reports/astra/index.html)对应 3865325，未考查本轮新功能。本机复核和带入案例使用更早回执。 |

检查真实工程时，先关闭并选择已授权的独立目录副本。两份版本都要核实来源未变，才给出对比结论。量测沿用本次读数。编辑后请重读，附加页缺失时仅检查相应副本，无需重建工程。

**想看模型怎样提议并复核一次改版**，可以这样试。

1. 在「主控去耦」点 **运行分析**，查看 C1 两端走线合计缩短 11.176 mm。首次体验也可以点「跟着做」。
2. 改选 **165 mil**，再算一次。缩短量变成 8.382 mm。点 **对照原板** 找到原位置。
3. 勾选 **锁定 C1**，检查移动被拦截。点右上角 **一键验收**，查看六组核心复核和四个多层对照。

想检验 AI 的判断，可点「双模型对照 → 本机复核」，展开 M03 查看早期越权，再用合规的原回答复算。想检查自己的板，可先点「我的工程 → 试读断线样板」，核对 8 组网名匹配时为什么还有两项连接错误。[参赛候选的实测与范围](reports/guided/README.md)。

[新手操作卡](docs/桌面使用.md) · [参赛候选的 115 秒演示](reports/guided/PCB-Mentor-rc3.mp4) · [参赛候选证据](reports/guided/README.md) · [实机生成记录](reports/desktop/README.md) · [比赛目标逐项核验](docs/比赛验收.md)

默认复核历史模型提案和保存重开的真实样板读数。右上角「模型提案」可切换为手动粘贴或单次在线服务。只有用户明确选择实机任务并确认后，才会打开选定副本或请求新建工程。真实改版与复验范围见[项目目标](PROJECT_BRIEF.md)、[路线图](ROADMAP.md)和[测试记录](TEST_REPORT.md)。

只想看操作手册时，双击便携程序旁的 `图文使用手册.html`。也可在源码目录执行 `py -3 -X utf8 scripts/handbook.py runs/manual/index.html` 生成单文件手册。输出位置如已存在，请换一个新文件名。

## 从源码运行

**一次复验全部 15 项**　安装 Python 3.12 或以上版本并确保能直接运行 Node.js，在源码根目录执行 `py -3 -B -X utf8 scripts/regression.py`。命令会新建独立记录目录，详见[离线复验](docs/离线复验.md)。

离线练习可用 `py -3 -X utf8 mentor.py lab`。要复算自己保存的输入，在 `lab` 后加 `--input 文件路径.json`。需要指定输出时，把 `--out 新目录` 放在 `lab` 之前。

源码归档不带已编译的 Windows 程序。Windows 用户安装 Python 3.12 或以上版本后，即可双击 **验收.cmd** 运行自动化测试并查看本地交互报告，也可按[桌面构建步骤](docs/Windows安装.md)生成便携包。实机操作需要专业版全离线环境和本机元件库。未经复核请勿生产或通电。

```powershell
py -3 -X utf8 scripts/accept.py
py -3 -X utf8 mentor.py verify
```

两条命令可单独使用。第一条在 runs 下保留每次测试记录及 final/index.html，第二条只做六组离线复验。查看[用户手册](docs/用户手册.md)和[两轮 Gemini 实测](reports/gemini/README.md)。

#嘉立创EDA AI生态热身赛

**V2 多层开发版** 的 [六、八层对照报告](reports/case05/README.md) 单独验收，原 rc.1 参赛候选保留在本地提交 `d8f5d83`。运行 `py -3 -X utf8 mentor.py --out runs/stack-review stack-check` 生成多层示意和局部补铜前后对照图。实际介质叠构与制造适用性待确认。

参见 [Windows 安装](docs/Windows安装.md)、[排查方法](docs/故障排查.md)和 [Codex 入口](SKILL.md)。

## 先看案例

[早期 96 秒命令行及案例演示](reports/demo/PCB-Mentor.mp4) · [操作与真实回执](reports/demo/README.md) · [比赛目标逐条验收](docs/比赛验收.md) · [开发架构](docs/架构.md) · [扩展手册](docs/开发手册.md) · [依赖与许可](docs/依赖与许可.md)

| 本地复现命令 | 核对的结果 | 实机建板说明 |
|---|---|---|
| `py -3 -X utf8 mentor.py stm-check` | C1 两端合计 17.274656 → 6.098656 mm。9/9 连通，锁定拒绝两次 | [主控](reports/case01/README.md) |
| `py -3 -X utf8 mentor.py adc-check` | 连续、2.032 mm 主干跨隙和证据不足三种结论 | [采集](reports/case02/README.md) |
| `py -3 -X utf8 mentor.py benchmark` | 缺陷检出 5/5，阴性误报 0/6，半修拒绝，完整修复 1/1 | [缺陷](reports/case03/README.md) |
| `py -3 -X utf8 mentor.py indicator-check` | 两版分别为 1 和 2 kΩ，物理连接 3/3，违规为零 | [指示板](reports/case04/README.md) |
| `py -3 -X utf8 scripts/paired.py` | OpenAI Codex 与 Gemini 同版本同题回放各 6/6，另保留初次两项拒绝 | [真实问答与边界](reports/model/README.md) |

表中命令均不联网，不重新向模型提问，也不启动编辑器。实机步骤会创建新的可编辑工程。当前版本仅支持登记的电路、布局和局部操作，未验证任意项目的自动布通率。风险与后续工作见[演进路线](ROADMAP.md)。

## 只读自检

在 Windows 下使用已安装的嘉立创 EDA 专业版和 Python 3.12 以上版本。在本仓库根目录打开 PowerShell。以下命令无需 npm 或购买模型额度。

```powershell
py -3 -X utf8 mentor.py doctor
py -3 -X utf8 -m unittest discover -s tests -v
py -3 -X utf8 mentor.py library 0603WAF1001T5E ADS1115IDGSR
```

也可执行 `.\scripts\check.ps1`。安装位置不同请在子命令前指定 `--exe '安装目录\lceda-pro.exe'`。doctor 未连接时只验证静态命令。library 使用新建的全离线空白窗口，查询系统库并关闭，匹配时需复核完整厂家型号和供应商编号。

## 新建与重新打开

在专业版全离线模式下，将环境变量 `PCB_MENTOR_PROJECTS` 设为当前客户端真实的默认工程目录。也可以在子命令前传 `--projects`。创建接口无法指定任意路径，因此先在默认目录创建一个 PM- 随机名的离线空白底稿，关闭后只在新输出目录的 design 子目录继续。默认目录中的空白工程不会删除。既有目录一律拒绝覆盖。

```powershell
$env:PCB_MENTOR_PROJECTS = Read-Host "嘉立创EDA专业版默认工程目录"
py -3 -X utf8 mentor.py --out runs/connection connection
py -3 -X utf8 mentor.py --out runs/connected layout runs/connection
```

第一条测试创建三只电阻，预期 3 件、6 焊盘、BUS_A 和 BUS_B 各 3 端点，四组网络检查均匹配，故意不连接时准确检出六个断开焊盘。第二条复制这块板、移动电阻并锁定 R3、生成板框和走线，预期两网接通，原生检查无明细。输出目录有完整原始数据，不要上传。重复运行换新目录。

使用 `py -3 -X utf8 mentor.py --out runs/read read "已授权且已经关闭的工程索引.eprj3"` 可只读核验单板单页副本，不打开原件。当前接口按索引文件名与工程友好名相等校验。

## 离线查看正常与异常样本

首选 `py -3 -X utf8 mentor.py --out runs/metrics benchmark` 复算五项缺陷、权限、受阻拒绝、局部修改与回退对照。[Case 03 报告与完整实机步骤](reports/case03/README.md)含编辑器原图和未采纳方案。备份重开证据在实际测试档案中，离线复算不会再次打开 EDA。

不需要安装 EDA 即可复算以下记录。这两个 JSON 是实机重开后的数据，已去掉工程和封装库身份。程序从数据计算结果。

```powershell
py -3 -X utf8 mentor.py --out runs/good review examples/connected.json
py -3 -X utf8 mentor.py --out runs/open review examples/open.json
```

正常样板应有 2/2 必连网、0 条原生违规、4 段线合计 18.288 mm 和 1 个过孔，退出码 0。缺少板框的未布线样板应为 0/2、六条原生断开，退出码 3。输出目录中包含中文 review.md 与机器可读的 review.json。输入或操作异常用退出码 2。支持的几何范围见[已连接报告](reports/review-connected/review.md)和[断路报告](reports/review-open/review.md)。

![编辑器导出的两层样板](reports/layout-1219/board.png)

上图使用本机嘉立创 EDA 直接导出，仅作读数复核。此样板未做上电和生产验证。

## 从中文需求生成两层板

在已配置的全离线环境下运行 `py -3 -X utf8 mentor.py --out runs/led indicator`。先从[设计输入](examples/indicator.json)核对适用范围。[指示板验证及另一种输入](reports/case04/README.md)含原理图、板图和飞针证据。

## 知识和经验

运行 `py -3 -X utf8 mentor.py knowledge 去耦` 搜索资料。运行 `py -3 -X utf8 mentor.py --out runs/history learn-demo` 在独立文件中复验核准、冲突、禁用、回退及候选变化。见[操作与边界](knowledge/README.md)。

## 四层采集板的参考铜检查

运行 `py -3 -X utf8 mentor.py --out runs/ref-demo adc-check`，打开输出中的 projection.html 核对主干、缺口和接口尾段。[实机复现与范围](reports/case02/README.md)给出两份独立副本及缺层序反例。

## 主控去耦实测

`py -3 -X utf8 mentor.py --out runs/demo01 stm-check` 可独立复算。打开输出中的 controller.html 核对三组路径和时钟区域。[实机输入、限制及复现步骤](reports/case01/README.md)包括锁定拒绝测试。

## 模型与三种模式

从 [Codex 入口](SKILL.md) 开始，运行 `py -3 -X utf8 mentor.py model-check` 离线复核 [六份宿主回答及新增 165 mil 实机改版](reports/model/README.md)。教学只读、协作核对已审提案、自主限于已授权的独立副本。[Gemini 可选接入](docs/Gemini.md) 默认只做本机协议自测，不影响其他功能。
