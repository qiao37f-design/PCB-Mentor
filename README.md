# PCB-Mentor · 智绘 PCB

智绘 PCB 面向电类学生和小型硬件团队。你可以核对原理图与焊盘的网名，量两点间的走线，再对比改版前后的物料、布线和设计规则检查结果。

**v1.1.0-preview.4** · [免安装体验](#免安装体验) · [从源码复算](#从源码复算) · [Windows 桌面构建](docs/Windows安装.md) · [Codex 操作说明](SKILL.md)

[用户手册](docs/用户手册.md) · [离线复验](docs/离线复验.md) · [桌面操作](docs/桌面使用.md) · [架构](docs/架构.md) · [测试记录](TEST_REPORT.md) · [更新记录](CHANGELOG.md)

## 免安装体验

1. 在仓库首页选 **Code → Download ZIP**，解压后双击根目录的 **双击体验.html**。在 GitHub 网页上点 HTML 文件名会看到源码。
2. 在差异表里搜索 `BUS_B`。违规明细从 2 条降到 0 条，为什么两块板上的网络名却相同？
3. 切到改前和改后，查看 J1 的 2 脚到 R3 的 2 脚。改前断线，长度未知。改后为 **15.961577 mm**。把长度上限先填 16，再填 15，观察哪一次超限，然后重置。

体验页可单独复制，在浏览器中离线使用。数据来自[保存的教学记录](reports/flow/README.md)，页面不会打开或改写你的工程。源码包不包含编译好的 Windows 桌面程序。

## 从源码复算

在完整源码根目录打开 PowerShell。需要 Python 3.12 或更高版本。这个示例只用标准库和仓库中的教学记录，无需安装 EDA、配置密钥或连接模型。若使用 `python` 或 `python3` 启动相同版本的解释器，请替换命令中的 `py -3`。

```powershell
py -3 -V
py -3 -B -X utf8 mentor.py --out runs/first revision --example fault
```

用浏览器打开新生成的三个文件。**重复运行时换一个新目录名**，避免覆盖上次的记录。

| 打开的文件 | 看哪里 |
|---|---|
| `runs/first/report.html` | 找 BUS_B，核对补回的线段和从 2 条降至 0 条的原生违规。 |
| `runs/first/before-paths/paths.html` | J1 的 2 脚至 R3 的 2 脚没有完整路径，长度未知。 |
| `runs/first/after-paths/paths.html` | 同一对端点的平面中心线长 15.961577 mm。可试填 16 mm、15 mm 两个假设上限，再点重置。 |

两边网名相同仍可能断线。改前长度未知，不能用零代入计算差值。[怎么核对两张量测页](reports/flow/README.md) · [量测范围](reports/paths/README.md)

## 再选一个问题复现

以下命令同样使用已保存的样板。报告与读数保存在各自的 `runs` 子目录中。

| 问题 | 复现命令 | 核对结果 |
|---|---|---|
| [主控去耦电容能移动多远](reports/case01/README.md) | `py -3 -X utf8 mentor.py --out runs/chip stm-check` | 打开 `controller.html`，C1 两端走线合计从 17.274656 缩短至 6.098656 mm。锁定后拒绝移动。 |
| [规则检查为零还要查什么](reports/case02/README.md) | `py -3 -X utf8 mentor.py --out runs/adc adc-check` | 打开 `projection.html`，检查 SCL 主干下方 2.032 mm 的参考地缺口。 |
| [只补一半会怎样](reports/case03/README.md) | `py -3 -X utf8 mentor.py --out runs/repair benchmark` | 在 `metrics.json` 中核对 5 个缺陷、6 个阴性对照、半修拒绝和完整修复。 |
| [指示灯限流条件变了怎么办](reports/case04/README.md) | `py -3 -X utf8 mentor.py --out runs/lamp indicator-check` | 对照 4 mA 与 2 mA 两组需求下的 1 kΩ、2 kΩ 选型和焊盘归属。 |
| [六层与八层板的参考铜](reports/case05/README.md) | `py -3 -X utf8 mentor.py --out runs/stack stack-check` | 打开 `index.html`，分别检查主干和尾段。 |
| [信号与电源练习](docs/专项练习.md) | `py -3 -X utf8 mentor.py --out runs/lab lab` | 打开 `index.html`，调参数看传输线、射频反射和去耦曲线。仅演算理想模型。 |

## 测试与验收

| 目标 | 在源码根目录运行 | 输出 |
|---|---|---|
| 快看六组核心复算 | `py -3 -X utf8 mentor.py --out runs/core verify` | `runs/core/index.html` 和 `summary.json` |
| 单元测试与核心复算 | `py -3 -B -X utf8 scripts/accept.py` | `runs/verify-*/tests.txt` 和 `final/index.html`。Windows 也可双击 `验收.cmd`。 |
| 完整离线复验 | `py -3 -B -X utf8 scripts/regression.py` | 另需能执行 `node`。按输出路径查看 `runs/regression-*/README.md` 和 `summary.json`。 |

[记录在案的预览版 4 复验](TEST_REPORT.md)使用提交 `3294fcb` 的源码，通过 343 项测试、6 组核心复算和完整流程的 15 步。后两者有重叠。检查自己的运行时，请以本次退出码和 [结果文件](docs/离线复验.md) 为准。真实编辑器和桌面窗口另行验收。

## 构建 Windows 桌面程序

需要 Windows x64、Python 3.12+、.NET Framework 的 x64 C# 编译器和 WebView2 运行时。先按 [构建步骤与依赖摘要](docs/Windows安装.md#可选的-windows-便携版构建) 将列明的两个官方依赖包原样放入 `.local/desktop-packages/`。构建脚本校验文件摘要，不自动下载依赖。

```powershell
py -3 -X utf8 scripts/build_windows.py --out runs/portable
py -3 -X utf8 scripts/smoke_windows.py runs/portable
```

打开 `runs/portable/智绘PCB.exe`，保留同目录的 `resources` 和配套网页。点「版本对比」，选「断线修复后还剩什么」，点「对比样板」。也可把换料样板的「计划只换料」填为 D1，看看实际换了 R1 时如何提醒。[版本对比](reports/revision/README.md) · [故障排查](docs/故障排查.md)

![预览版 4 桌面程序。换料样板的差异图和改前、改后量测入口](reports/flow/version-width.png)

只想看手册时，运行 `py -3 -X utf8 scripts/handbook.py runs/manual/index.html`，用浏览器打开生成的网页。

## 真实操作与适用范围

- **演示版本**。仓库保留 [115 秒参赛候选演示](reports/guided/PCB-Mentor-rc3.mp4) 与 [对应记录](reports/guided/README.md)，版本为 v1.0.0-rc.3。另有 [早期命令行演示](reports/demo/PCB-Mentor.mp4) 和 [画面来源](reports/demo/README.md)。当前版本操作见上方复现步骤。
- **工程读数**。实机使用嘉立创 EDA 专业版全离线模式，测试版本 4.1.78。只选已授权、已关闭的独立工程副本。两侧来源摘要保持不变才输出对比结论。量测复用本次读数，编辑后请重读。生成指示板后，附加报告取自成品重开时的记录。缺页可以只读补查，写入状态不明时先核实日志和工程。[实机记录](reports/desktop/README.md)
- **模型边界**。默认复核历史回答，程序另查对象和权限。[新版同题记录](reports/astra/README.md)采集于 `3865325`，六题结果只适用于当时的题目和范围。[早期拒绝记录](reports/model/README.md)和 [Gemini 两轮记录](reports/gemini/README.md) 保留供对照。在线服务是可选功能。
- **工程限制**。仅支持文档列出的电路、几何和局部操作。平面长度不计过孔纵深。未验证任意工程自动布通率、实物性能或制造适用性。原生工程、私人报告、运行输出和密钥不随源码提供。

## 仓库导览

| 入口 | 内容 |
|---|---|
| [mentor.py](mentor.py) · [src/](src/) | 命令行、工程读取、几何与规则检查、报告生成 |
| [desktop/](desktop/) · [scripts/](scripts/) | Windows 窗口、构建、打包与复验工具 |
| [examples/](examples/) · [reports/](reports/) | 脱敏教学输入、案例说明、实机读数与历史演示 |
| [tests/](tests/) · [开发手册](docs/开发手册.md) | 测试用例与扩展流程 |
| [knowledge/](knowledge/) · [rules/](rules/) | 规则来源、适用范围与经验复核 |

[项目目标](PROJECT_BRIEF.md) · [路线图](ROADMAP.md) · [比赛验收](docs/比赛验收.md) · [依赖与许可说明](docs/依赖与许可.md)

#嘉立创EDA AI生态热身赛
