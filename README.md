# PCB-Mentor · 智绘PCB

可复验、可回退的 PCB 局部改版助手，面向嘉立创 EDA 专业版。用户通过 Codex 提出目标，程序在授权副本中验证。参见[项目目标](PROJECT_BRIEF.md)、[路线图](ROADMAP.md)和[真实测试](TEST_REPORT.md)。

开发中。不得用未经复核的结果生产或通电。

#嘉立创EDA AI生态热身赛

## 只读自检

在 Windows 下使用已安装的嘉立创 EDA 专业版和 Python 3.12 以上版本。在本仓库根目录打开 PowerShell。以下命令无需 npm 或购买模型额度。

```powershell
py -3 -X utf8 mentor.py doctor
py -3 -X utf8 -m unittest discover -s tests -v
py -3 -X utf8 mentor.py library 0603WAF1001T5E ADS1115IDGSR
```

也可执行 `.\scripts\check.ps1`。安装位置不同请在子命令前指定 `--exe '安装目录\lceda-pro.exe'`。doctor 未连接时只验证静态命令。library 使用新建的全离线空白窗口，查询系统库并关闭，匹配时需复核完整厂家型号和供应商编号。
