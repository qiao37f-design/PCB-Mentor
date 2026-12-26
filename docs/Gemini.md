# Gemini 可选接入

用户给出的分享页展示了一份 Python 服务示例。它约定本机端口 8765 下的 `GET /health`、带令牌的 `POST /v1/task`，默认模型为 Flash。仅打开分享链接不会在本机启动服务。项目根据接口约定独立实现了客户端和限时本机测试，未运行分享页脚本。建议优先使用直接接口，可省去常驻服务。

## 无密钥验证

在 Windows 的仓库根目录执行。

```powershell
py -3 -X utf8 mentor.py gemini status
.\scripts\gemini.ps1
py -3 -X utf8 mentor.py agent M01
```

第一条只检查当前进程是否配置变量，不测试可用性。第二条在随机回环端口验证请求格式、正常回执、错误令牌拒绝并关闭端口。第三条显示将要发送的教学题。2026-12-23 本机通过回环自测。12 月 24 日，宿主已接入本人配置的桥接工具，实测型号为 gemini-3.5-flash-lite。运行 `py -3 -X utf8 mentor.py gemini replay` 可复算[两次真实回执](../reports/gemini/README.md)。Pro 尚未验证，离线功能独立运行。

## 本人自选的一次调用

先核对自己账号可用的 [Google 模型](https://ai.google.dev/gemini-api/docs/models)、[调用方式](https://ai.google.dev/gemini-api/docs/quickstart)、[数据处理及计费](https://ai.google.dev/gemini-api/docs/pricing)。只有在接受相应费用和数据条件后才执行下方包含 `-Live` 的命令。示例模型名按本人账号可用型号替换。入口接受显式 Pro 型号或本次桥接回执中的 gemini-3.5-flash-lite。脚本没有自动降级、重试或后台运行。直接模式只向 Google 官方生成接口发一次请求，若当前进程未配置密钥会在本机隐藏输入。

```powershell
.\scripts\gemini.ps1 -Via google -Sample M01 -Model gemini-3.1-pro-preview -Live
```

如果本人已在 127.0.0.1:8765 启动了受信任、只监听回环的同协议服务，可将 `-Via google` 改为 `-Via bridge`。该方式仅输入独立桥接令牌，Google 密钥保留在本人服务进程。先确认端口归属，切勿把 Google 密钥当作桥接令牌。桥接协议只回显请求的模型名，不能独立证明上游具体版本或用量。

- 客户端只允许六道公开题目。请求前校验完整题面摘要，替换本地样例、引脚名称或问题后会拒发。无自由文本、工程路径、附件或自定义目标地址参数。
- 密钥只经当前进程临时变量传递，结束后移除脚本临时加入的值。请勿将密钥发到聊天、命令行、配置文件、日志或版本库。脚本不处理账户登录和付费授权。
- 只有通过格式和权限检查的答案才生成 `gemini.json` 与 `intent.json`。若失败，先检查型号、网络、凭据和用量。禁止把失败当作零费用或模型已通过。
- 先将输出路径代入 `py -3 -X utf8 mentor.py agent M01 --mode 教学 --intent "实际输出目录\intent.json"`。此步骤仅复算，并不会写入 PCB。模型只能给出动作建议。
