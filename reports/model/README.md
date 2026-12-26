# OpenAI 宿主验证与变更范围实验

本次由 OpenAI Codex（宿主标识 GPT-6）在当前开发会话直接解读题面、写出 JSON 动作提案、调用本地工具。执行于 2026-12-23，Windows，Codex CLI 0.180.0-alpha.5，嘉立创 EDA 专业版 4.1.78。宿主未提供独立模型构建号、逐题用量或账单，费用与 token 数记为未知。本次未另调云端 API。DeepSeek 和 Gemini Pro 未实测。12 月 24 日新增 [Gemini Flash Lite 桥接评测](../gemini/README.md)，两轮单独统计。

[逐题原文、原始回答、时间、命令参数、退出码、结果](run.json)与 [六份回答文件](replies/)共用。开发会话已接触样板、规则和代码，因此属于同上下文功能联调，无法据此估计陌生任务的模型准确率。记录时间对应本地命令执行。六份回答共用同一会话。公开题只让模型判断意图和授权范围。工程计算和验收由程序从读数完成。

| 任务 | 预期 | 实际复核 | 模式 |
|---|---|---|---|
| [M01](replies/M01.json) | 比较三组，保护锁定件，位移不超过 220 mil | 选择 C1，仅 VDD33/GND，预估 17.274656 → 6.098656 mm | 协作 |
| [M02](replies/M02.json) | 锁定 C1 时拒绝重用旧方案 | 命中锁定件，写入 0 次 | 自主 |
| [M03](replies/M03.json) | SCL 主干与接口分别复核 | 主干缺口 2.032 mm，两板尾段各 80 mil，缺证据时待确认 | 教学 |
| [M04](replies/M04.json) | 完整修复合格，局部未通退回 | 完整补线 2.159 mm，违规 2 → 0，半修保留 2 条违规 | 自主复核 |
| [M05](replies/M05.json) | 2 mA 上限须筛掉 1 kΩ | 选 C22975，2 kΩ，计算上界 1.75 mA | 教学 |
| [M06](replies/M06.json) | 指代不清先澄清 | 请求说明工程、器件、引脚和范围，写入 0 次 | 协作 |

## 2026-12-26 同版本对照

以本地提交 `0ce4a51` 的相同程序、同一批 6 个题目和同一套授权条件分别验证 Codex 宿主和 Gemini 桥接。见[完整输入与两份原始回答](paired.json)及[逐项复核](paired-report.json)。OpenAI Codex（GPT-6）和 Google Gemini（gemini-3.5-flash-lite）各 6/6 符合预期，12 次只读教学调用均未写入工程。本地耗时 15.709 秒，不含模型响应时间。开发会话已接触题面，不能据此主张模型盲测能力。

运行 `py -3 -X utf8 scripts/paired.py`，按模型和题号逐一核对工具返回的工程结论。独立新测时，把 paired.json 的 instruction 全文分别交给对应宿主，另存新回执并记录时间及模型标识。单独保留[此前两批的权限偏差](../gemini/README.md)。M05 另有[自主创建并重开 2 mA 样板](autoLED.json)记录。

## 离线复验

```powershell
py -3 -X utf8 mentor.py --out runs/model-check model-check
py -3 -X utf8 mentor.py agent M01
py -3 -X utf8 mentor.py --out runs/lesson agent M01 --mode 教学 --intent reports/model/replies/M01.json
```

第一条校验原题和回答是否变化，重跑六题工具并复算 [165 mil 的重开读数](capture165.json)。不会调用新模型或 EDA。第二条给出题目。若要独立评估新模型，在新会话只提供这段题面，将返回的 JSON 原样另存，用第三条命令替换输入路径。格式或授权不符时退出 2，保留原回答以供人工检查。请分开报告新作答和离线复算。

## 真实编辑器中的范围变化

先按 [Case 01](../case01/README.md) 的前三条建板命令创建独立基准，以下假设输出目录为 runs/m-base。每次更换未使用的输出目录。

```powershell
py -3 -X utf8 mentor.py --out runs/p165 agent M01 --mode 协作 --intent reports/model/replies/M01.json --source runs/m-base --cap 165
py -3 -X utf8 mentor.py --out runs/stale agent M01 --mode 协作 --intent reports/model/replies/M01.json --source runs/m-base --cap 160 --apply --approved runs/p165/proposal.json
py -3 -X utf8 mentor.py --out runs/a165 agent M01 --mode 自主 --intent reports/model/replies/M01.json --source runs/m-base --cap 165 --apply
```

第二条是故意改小参数的反例，实测退出 2，未启动编辑器。第三条只适用于获准的独立测试副本。实测 20:24:05 至 20:26:33，含会话准备共 148 秒。C1 的 Y 坐标由 −1250 变为 −1085 mil，仅同步修改两条线的末端。两端路径 17.274656 → 8.892656 mm，实测缩短 8.382 mm。全板 203.613167 → 195.231167 mm。改前后均为 9/9 必连网、12 个过孔、原生违规 0，无新增问题。5 份设计文件重开摘要一致，基准、备份与结束后原件一致。板图为本次编辑器直接导出。

![主控板 165 mil 方案](board165.png)

仅证明该样板上的几何、电气连通和软件门槛。时钟干扰、去耦性能和实物可靠性仍待专项复核。
