# Case 05 · 六层与八层采集板

[打开几何对照图](index.html) · [查看完整复算结果](summary.json) · [四份脱敏重开记录](../../examples/case05/)

## 观察与结论

2026-12-26，Windows，嘉立创 EDA 专业版 4.1.78，全离线，自建 ADS1115 教学板。六、八层各从同一个未布线的两层底稿另建机械基准。器件目标位置取自 [采集板布局约束](../../src/pcb/acquisition.py)，保护 J1 至 J5。未布线时两板各有 28 条原生连接错误。

| 样板 | 主干预期 | 重开后的实际结果 | 第一内层地铜块 | 逐层核对的过孔焊环 | 编辑回执耗时 |
|---|---|---|---:|---:|---:|
| 六层正常 | 连续 | 连续，缺口 0 mm | 7 | 54 | 14.405 s |
| 八层正常 | 连续 | 连续，缺口 0 mm | 7 | 72 | 6.689 s |
| 八层对照 | 跨隙 | 主干缺口 2.032 mm | 10 | 72 | 5.534 s |
| 八层补铜 | 恢复连续 | 连续，缺口 0 mm | 11 | 72 | 78.154 s |

四版均有 10 个器件、28 个焊盘、46 段线、9 个过孔。预期网络、原理图、板端及实际铜连接 9/9，原生设计规则检查（DRC）零明细，平面走线长合计 203.842012 mm。没有计入过孔竖向长度。原件、备份、保存重开分别核验。六层 G4 或八层 G6 实测各 9 段 VCC 电源线，G1 为局部实心地铜。所有内层均导出，预留层仍含过孔焊环。层数增加没有改变这份布线路径，不就此推断性能改善。

## 读图练习

浅绿色矩形来自第一内层 G1 制造图，深蓝线为 SCL 时钟主干。输入是 U1.10 到 R1.2 的实际线段、从 R1.2 到接口 J3.1 的尾段和接至 U1.3 的地铜区。主干长 10.625362 mm。主干未覆盖在 x 为 1190 至 1270 mil，接口未覆盖在 x 为 1580 至 1660 mil。1 mil 为 0.0254 mm。

先遮住补铜结果，预测只补橙色区域后紫色虚线会发生什么变化。两处未覆盖长度相同，位置不同。补回的区域为 80 × 78 mil，只增加 4.0257984 mm² 地铜。修复前的 10 片铜区及其身份均保留，其余图元未变。紫色接口尾段仍有 2.032 mm 未覆盖，应结合接口回流路径、异网间距和机械限制评估是否延伸参考铜、调整走线或保留现状。未经复核不自动拓展修改范围。

参考 [TI SCAA082A，2017 年修订，第 12 页图 9、图 10](https://www.ti.com/lit/an/scaa082a/scaa082a.pdf#page=12) 对回流路径的说明。这里检测走线中心线投影与局部地铜的关系。命中“跨隙风险”提示复核，不能从缺口长度换算干扰或 ADC 转换误差。

## 独立复现

在仓库根目录先运行第一条。无需网络、模型或编辑器，输出目录必须为新目录。第二条运行专项软件测试。

```powershell
py -3 -X utf8 mentor.py --out runs/stack-review stack-check
py -3 -X utf8 -m unittest discover -s tests -p "test_stack*.py"
```

实机流程先按 [Windows 环境](../../docs/Windows安装.md) 设置全离线环境并运行 doctor。以下均针对本工具自建的样板副本。仅在收到正确回执后继续，失败时查看事件和实际目录，禁止重发状态未明的写入。

```powershell
py -3 -X utf8 mentor.py --out runs/adc0 adc-seed
py -3 -X utf8 mentor.py --out runs/s6 adc-place runs/adc0 --layers 6
py -3 -X utf8 mentor.py --out runs/s8 adc-place runs/adc0 --layers 8
py -3 -X utf8 mentor.py --out runs/b6 adc-route runs/s6 --layers 6
py -3 -X utf8 mentor.py --out runs/b8 adc-route runs/s8 --layers 8
py -3 -X utf8 mentor.py --out runs/g8 adc-route runs/s8 --layers 8 --gap
py -3 -X utf8 mentor.py --out runs/f8 stack-patch runs/g8 --normal runs/b8
py -3 -X utf8 mentor.py --out runs/group stack-check --six runs/b6 --eight runs/b8 --gap runs/g8 --repair runs/f8
```

`stack-patch` 限八层教学负例，仅新增一片地铜。两份输入必须源于同一份机械底板。原板不变，超限或验证失败保留原版和现场。四组复核必须来自完整同批输入，不能把内置结果与新工程混用。退回上一版时继续使用原副本。

## 不能由本次结果推出的结论

- 按[图层管理器](https://prodocs.lceda.cn/cn/pcb/tools-layer-manager/)的启用层和导出铜图交叉核对逻辑层序。实际压合对象为空，继承规则名仍含 Two Layers Board。材料、厚度、阻抗、叠层加工能力均待确认。后续需按[厂商阻抗工具说明](https://jlcpcb.com/help/article/user-guide-to-the-jlcpcb-impedance-calculator)核对工艺和叠构。没有仿真或实物测试结论。
- 每板 10 个插件孔的接口原值为 3.937 mil，封装库和飞针为 39.37 mil，钻表为 1 mm。采用文件核对并报告差异。另核对 9 个过孔和 19 个通孔的唯一钻位。实心区宽度创建参数 0 回读成 0.2，边界另按闭合矩形核验。未知极性、单位或其他铜区形式停止判定。
- 第一次补铜尝试在只读工程树请求超时，确认没有 edit 事件，已核对关闭与摘要。第二次另建副本才执行修改。六层正常版一次图像读取耗时 3658.797 秒，收到有效回执。表中仅为各自编辑调用时间，不能据此估算总时长。

## 额外实机对照

在四组复核之后，再从六层基准执行 `adc-route runs/l6-place1 --layers 6 --gap`。新命令在重开后自动核对制造输出，并[保存详细读数](six-gap-check.json)。与六层正常版比较，来源相同，非目标图元不变。主干和尾段分别有 2.032 mm 未覆盖，9 网络连通、DRC 0、54 处过孔焊环和 19 个钻孔均已核对。该次额外对照独立计数，未并入四组离线验收。
