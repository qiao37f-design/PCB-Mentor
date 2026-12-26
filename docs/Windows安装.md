# Windows 安装与首次运行

## 先离线看案例

1. 将完整源代码解压到可写的本机独立目录。保留 examples、knowledge、rules、reports、scripts、src 和 tests 的相对位置。压缩包内不能直接运行。
2. 在 PowerShell 执行 `py -3 -V`。支持 Python 3.12 或以上版本，开发机实测为 3.14。缺少运行环境时可从 [Python 官方 Windows 下载页](https://www.python.org/downloads/windows/) 选择合适版本，请本人决定安装。离线核心仅使用标准库，无需安装其他 Python 包、Node、Git、模型或编辑器。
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
