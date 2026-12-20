# Case 03　已知缺陷、局部改版与回退

2026-12-19 至 20 日，Windows，嘉立创 EDA 专业版 4.1.78，全离线。用本项目自建的无源测试板，两个网络，4 件 8 焊盘。先登记[目标与条件](../../examples/faults.json)，再建立板。每项在独立副本执行一次注入，保存后换隐藏会话采证。[初次测试与复测](attempts.json)和[当前复算](final/metrics.json)都可查阅。

## 结果

| 目标 | 实际定位及解释 | 原生 DRC 明细 |
|---|---|---:|
| [F1 越界](F1.json) | R1 实体左边超出 19.496 mil，位移另引起两网断开 | 5 |
| [F2 重叠](F2.json) | 顶层 R1 与 R2 的实体矩形交叠 1354.076 mil²，铜仍连通 | 0 |
| [F3 断路](F3.json) | BUS_B 线段少 85 mil，R3.2 单独成组。原理图与 PCB 上的网名都正确 | 2 |
| [F4 误接](F4.json) | BUS_A 与 BUS_B 在顶层 (329.7, −447.5) mil 接触 | 1 |
| [F5 线宽](F5.json) | 顶层 BUS_A，R1 至 R2 段实测 4 mil，当前工程规则 5 至 100 mil | 1 |
| [F6 锁定](attempts.json) | J1 移动在预检被拒，写入 0 次。授权未锁定 R1 的相应预检通过 | 不属于板级 DRC |

目标检出 5/5，漏检 0/5，权限拦截 1/1，正常对照触发 0/6。正常对照来自同一[基准板](base.json)的 5 个检查与 1 个放行请求。统计样本小且人为设置。F1 的间距和断线、F3 的两条原生错误、F4 的间距及 F5 的规则违规是同一注入的伴生证据，各项只计命中一次。F2 的原生零报告说明只看原生检查会漏掉这次装配干涉。未在无关工程或物理硬件上验证。

| [原始基准图](base.png) | [越界](F1.png) | [重叠](F2.png) |
|---|---|---|
| ![基准](base.png) | ![越界板](F1.png) | ![重叠板](F2.png) |
| [断路](F3.png) | [误接](F4.png) | [细线](F5.png) |
| ![断路板](F3.png) | ![短接板](F4.png) | ![细线板](F5.png) |

## 如何选择改版

1. [完整补线](repair.json)只延长 BUS_B 末段 2.159 mm。必连网络从 1/2 变成 2/2，原生明细从 2 降为 0，新增问题 0。1 个允许修复的样本成功 1 次。保留[图](repair.png)。
2. [半程补线](rejected.json)只增加 1.0795 mm，重开仍报两条原断线，拒绝。首次新问题算法按错误坐标另计 1 条，位置随线端变化。改为按原生规则、网络和对象判别，[中断恢复复验](recovered.json)及离线复算均为新增 0。原 F3 不动，重新打开备份的隔离副本，复查几何差异为空、原有两条错误保留。失败试验不计作修复成功。
3. [受阻样板](barrier.json)只允许延长 BUS_B 末段。BUS_A 从 (270.3, −710) 到 (365, −710) mil 遮挡直线路径，两线中心相交，几何间距指标 −10 mil，当前线间距下限 4.0157 mil。建测试支路一次，修复写入为零。重开备份核对通过。修改范围明确禁止绕行或换层。[实机图](barrier.png)。
4. [平移对照](compact.json)预测三个候选，R3 向上 40、80、120 mil。最短的 [120 mil 版](compact-initial.png)在初版几何和 DRC 检查中通过。人工看图后，增加了 [GTO 丝印复核](silk-reassessment.json)。其中 R3 的 15 个文字外轮廓点进入 R2.1 焊盘包围框，撤销首次推荐。现选 80 mil，R3 从 (300, −755) 移至 (300, −675) mil，仅两条端线变化，锁定 J1 不动。总长由 31.923154 mm 降为 27.859154 mm，过孔保持零，两网均连通，原生错误和新增项均为零，GTO 复核无位号压焊盘风险。

![经丝印复核的 80 mil 位移](compact.png)

每一份证据保存实际桥接版本、导出摘要、开始结束时间、操作耗时及来源文件的哈希值。原件与备份每次 5/5 文件一致。电气和装配不合格时不按长度打分。所有线长采用铜线中心线之和，未补入焊盘内路径、过孔筒或飞线。负间距指标仅表示几何交叠。

## 实际失败与处理

- 起初直接比较 JSON 导致 F1 把 11.999999999999993 和 12 当成不同值。仅对数值尾差做同一化，重新注入 F1 通过。
- 创建 F4 支线会使编辑器把原干线分成两段。逐段核对原干线端点、宽度、层及网络，只有与预登记分支完全等效才通过。另建 F4 复测通过。
- 先把 R3 移到线段内部再按原标识改线时，编辑器拒绝。未收到成功回执后停止，回读确认副本 5 个磁盘文件不变。改为先缩短两线再平移，重开核对实际改动。
- J1 孔径接口返回 3.937，关闭文件封装值及飞针表为 39.37 mil，钻孔表为 1.0 mm。只对这个工程逐孔核对，保留原读数，不能给所有接口乘十。
- 顶层正片文字轮廓检查限于已验证导出格式。正片外框保守筛查可能要求人工复核，未把丝印裁剪或工厂能力当成已验证事实。Gerber 语法依据 [Ucamco 规范 2021.11](https://www.ucamco.com/files/downloads/file_en/451/gerber-layer-format-specification-revision-2021-11_en.pdf#page=28) 中的区域和极性命令。

## 复验

直接运行 `py -3 -X utf8 mentor.py --out runs/metrics benchmark` 复算已存的脱敏实机读数。它不连接编辑器。实际运行环境设置见[主说明](../../README.md)，将下面的输出父目录换为新路径。每条命令结束先检查退出码，异常时保留现场，不要重复写入。

```powershell
py -3 -X utf8 mentor.py --out runs/seed fault-seed
py -3 -X utf8 mentor.py --out runs/base fault-base runs/seed
py -3 -X utf8 mentor.py --out runs/trials faults runs/base
py -3 -X utf8 mentor.py --out runs/fix repair runs/trials/F3
py -3 -X utf8 mentor.py --out runs/half repair runs/trials/F3 --negative-control
py -3 -X utf8 mentor.py --out runs/blocked barrier runs/trials/F3
py -3 -X utf8 mentor.py --out runs/shift compact runs/base
```

负对照的命令返回 0 表示拒绝与回退的测试符合预期。检查 decision.json 中的 accepted 与 selected 决定哪份工程可以使用。实际运行目录以记录的命令为准，目录均相对于专用临时区。
