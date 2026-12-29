# Windows 安装与首次运行

想先看一次断线修复，解压源码 ZIP，双击根目录的 **双击体验.html**。用浏览器体验断线、真实补线、指示板绕行和训练复盘，无需安装 Python 或 EDA。这个文件可以单独复制到其他目录。

源码仓库不附带编译好的 Windows 程序。自行计算样板数据可按[离线复算](#从源码先离线看案例)操作，需要桌面程序时请看[构建步骤](#可选的-windows-便携版构建)。

## 使用已构建的桌面程序

可直接使用构建输出目录，或将自行打包的 ZIP 完整解压到新的本地目录。请勿混用不同版本的文件。双击「智绘PCB.exe」，不要单独移动可执行文件。解压后的目录应同时看到 `resources`、`先读我.txt`、`图文使用手册.html`、`信号与电源练习.html`、`新版同题记录.html`、`双击体验.html`。可用浏览器直接打开手册，或在程序的「使用指南」中打开。从程序打开这些文件时，会核对同版文件长度与 SHA-256 摘要。要单独做理想模型练习，可在本机浏览器打开 `信号与电源练习.html`，这一步无需安装 Windows 程序。运行已构建的桌面版无需管理员权限或系统 Python。需要 Windows 10/11 x64、.NET Framework 4.8 和 Microsoft Edge WebView2 运行时。若运行时缺失，可本人从[微软 WebView2 下载页](https://developer.microsoft.com/microsoft-edge/webview2/)选择 x64 常青版。没有自动安装、自动升级或发布步骤。程序尚未进行发行者签名，请核实来源和随附摘要。

第一次点「跟着做」或「运行分析」。要查看全部实机记录复算结果，点右上角「一键验收」。见[桌面操作卡](桌面使用.md)。

## 从源码先离线看案例

1. 将完整源代码解压到可写的本机独立目录。保留 examples、knowledge、rules、reports、scripts、src 和 tests 的相对位置。压缩包内不能直接运行。
2. 在 PowerShell 执行 `py -3 -V`。支持 Python 3.12 或以上版本，开发机实测为 3.14。缺少运行环境时可从 [Python 官方 Windows 下载页](https://www.python.org/downloads/windows/) 选择合适版本，请本人决定安装。离线核心仅使用 Python 标准库，无需 Node.js、Git、在线模型或编辑器。完整的 [23 项复验](离线复验.md) 另需能直接执行的 `node` 命令。
3. 双击根目录的“验收.cmd”，或执行 `py -3 -X utf8 scripts/accept.py`。终端会给出实际路径，保存 tests.txt、final/summary.json 和 final/index.html。脚本不清理旧输出。若只有 python 命令，可将 `py -3 -X utf8` 改成经版本核对的 `python -X utf8`。
4. 仅需页面时执行 `py -3 -X utf8 mentor.py --out runs/view01 verify`。打开 runs/view01/index.html。具体读法见[用户手册](用户手册.md)。

## 接入正式编辑器

仅实机步骤需要 [嘉立创 EDA 专业版](https://lceda.cn/page/download)。本机验证版本为 4.1.78，适配器调用[官方命令行接口](https://prodocs.lceda.cn/cn/api/guide/cli.html)。不自动安装、升级或修改系统 PATH。

```powershell
.\scripts\check.ps1
py -3 -X utf8 mentor.py doctor
```

二选一。若安装位置不同，请将实际可执行文件路径传给 `py -3 -X utf8 mentor.py --exe "实际目录\lceda-pro.exe" doctor`，或在当前窗口使用下面的环境变量。PowerShell 策略若禁止脚本，直接用 Python 命令，无须修改策略。

```powershell
$env:LCEDA_PRO = Read-Host "专业版完整 exe 路径"
$env:PCB_MENTOR_PROJECTS = Read-Host "客户端全离线默认工程目录"
py -3 -X utf8 mentor.py doctor
```

使用全离线模式。需要已可用的指定元件库、可写的默认工程目录和临时目录。创建接口先在默认目录新建随机名底稿，后续操作在隔离副本进行。工具不会自动删除底稿。实机流程应在自己的独立工程上执行，禁止指向正在编辑或同步的目录。桥接版本不匹配、库料号缺失及锁定状态改变都会阻止后续操作。先阅读 [Case 04 建板步骤](../reports/case04/README.md)。

## 让 Codex 使用本项目

把解压后的完整项目目录作为工作区打开，要求 Codex 按根目录 [SKILL.md](../SKILL.md) 执行。也可在确认用户目录没有同名内容后，自行将完整目录组织为 `pcb-mentor/SKILL.md` 及其配套文件，并放入本人的技能目录。仅拷贝一个 Markdown 文件不包含运行程序。默认不外发。可选[模型工具说明](Gemini.md)。

需要版本管理时另用 Git。重制演示视频时使用本机浏览器和 FFmpeg，离线验收不依赖这两个工具生成素材。

## 可选的 Windows 便携版构建

构建环境为 Windows x64、Python 3.12+ 和系统 .NET Framework 的 x64 C# 编译器。程序用 .NET Framework 4.8 运行，开发时不需安装 Node 包。新建一个依赖目录，将以下两个官方文件原样放入 `.local/desktop-packages`。工具不会联网下载或升级，文件缺失或 SHA-256 不符时即停止。

| 文件 | SHA-256 |
|---|---|
| [python-3.14.11-embed-amd64.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip) | `52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964` |
| [microsoft.web.webview2.1.0.4443.33.nupkg](https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4443.33/microsoft.web.webview2.1.0.4443.33.nupkg) | `a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b` |

在仓库根目录使用全新输出名。

```powershell
py -3 -X utf8 scripts/build_windows.py --out runs/portable
py -3 -X utf8 scripts/smoke_windows.py runs/portable
py -3 -X utf8 scripts/pack_windows.py runs/portable runs/portable.zip
```

第二步直接运行包内解释器，检查六组核心、四项多层对照、引脚与焊盘样板、两家模型同题记录、指示板试布线和已有板自动补线等条件。第三步核对许可与资源、生成 ZIP、验证归档并在独立中文目录解压复验。只有全部通过才写出 .sha256。不同编译环境、构建时间和 ZIP 文件时间可造成不同的二进制摘要。验收时使用当前包对应的摘要。

如安装了 .NET SDK，可用 `dotnet nuget verify .local/desktop-packages/microsoft.web.webview2.1.0.4443.33.nupkg --all` 另行核验签名。项目外部依赖见[清单](依赖与许可.md)。
