# Case 02 · 常规检查通过后，如何发现 SCL 跨地铜缺口

[局部投影对照](projection.html)　[复算记录](comparison.json)　[原理图](schematic.png)　[基准板](continuous.png)　[缺口板](gap.png)

## 结论

本机嘉立创 EDA 专业版 4.1.78，2026-12-22。两块板从同一个已重开的四层底稿派生，U1 为 ADS1115IDGSR。10 个器件，28 个焊盘，锁定 J1 至 J5。原理图、PADS 导出、PCB 网络、焊盘归属和物理连通均复核。两版均为 9/9 网络连通、9 个过孔、203.842012 mm 走线，原生 DRC 明细 0 项。飞针文件和 10 个插件孔已按导出数据复核，没有实际探针测试。

| 检查样本 | 顶层 SCL 主干 U1.10 → R1.2 | 结论 |
|---|---|---|
| 基准板 | 10.625362 mm，投影缺口 0 | 在已核对的第一内层地铜上连续 |
| 局部去铜板 | 同一条线，(1190, −560.6) 至 (1270, −560.6) mil | 跨隙 80 mil，即 2.032 mm |
| 去掉制造与层序证据 | 使用基准板读数，去掉判断依据 | 待确认，长度留空。软件反例，不计作第三块实机板 |

**接口尾段需复核。** 两版从 R1.2 通往 J3.1 都有 x=1580 至 1660 mil 的 80 mil 尾段超出参考铜边界。未将主干结果扩展到整条网。建议检查连接器附近的参考地和返回引脚，视接口方案扩大连续地铜或换线位，再重测。时钟跨隙可能使高频回流绕行，风险还与边沿和实际板层有关。

模拟输入走线与同层数字走线的最近边缘间隔实测为 SCL 对 AIN3 53.1 mil，SDA 对 AIN3 33.4 mil，ALERT 对 AIN0 33.4 mil。仅供人工结合源阻抗、速率与抗干扰需求检查，没有从距离推算转换误差。

## 检查依据及边界

1. 按 [TI ADS1115 数据手册 SBAS444E 表 4-1、9.1.1、11.1](https://www.ti.com/lit/ds/symlink/ads1115.pdf)核对管脚和供电。三个 2 kΩ 上拉均为教学输入，实际总线速率、负载和灌电流需另核。
2. 按 [TI SCAA082A 图 9、图 10](https://www.ti.com/lit/an/scaa082a/scaa082a.pdf#page=12)检查回流路径。明示层序为顶层、第一内层 GND、第二内层 VCC 走线、底层。核对编辑器启用的铜层和制造文件 GTL、G1、G2、GBL，比较 G1 正片矩形与重开铜区，并验证各铜区可达 U1.3。逐段投影、合并覆盖区间，返回未覆盖端点。只支持本案例已验证的直线和正片实心矩形。
3. 案例的[层管理](https://prodocs.lceda.cn/cn/pcb/tools-layer-manager/)与[工厂压合选型](https://jlcpcb.com/impedance)分开验收。本机物理叠层对象为空，规则名称仍含 Two Layers Board。没有证实介质顺序、厚度、阻抗、回流电流或制板能力。没有仿真或实物结论。
4. 首次布线在 ALERT 旁的地过孔留下两项间距违规。原因为走线对过孔的间距要求高于线对线要求。按读取的规则调整过孔中心并重新出板。未修改原生规则。

## 复现

仓库根目录执行，输出目录均需新建。第一条在没有 EDA 时也可独立使用，输出 comparison.json 和 projection.html。实机步骤需按[环境说明](../../README.md)配置全离线模式。

```powershell
py -3 -X utf8 mentor.py --out runs/ref-replay adc-check
py -3 -X utf8 mentor.py --out runs/ac-start adc-seed
py -3 -X utf8 mentor.py --out runs/ac-placed adc-place runs/ac-start
py -3 -X utf8 mentor.py --out runs/ac-a adc-route runs/ac-placed
py -3 -X utf8 mentor.py --out runs/ac-b adc-route runs/ac-placed --gap
py -3 -X utf8 mentor.py --out runs/ac-compare adc-check --normal runs/ac-a --gap runs/ac-b
```

`adc-route` 先核电气及导出文件，`adc-check` 单独判断参考面。对照实验命中预期代表检查程序找出风险，缺口板仍需改版。脱敏样本见 [examples/case02](../../examples/case02/)，[设计意图](../../examples/case02.json)列出保护对象和输入。未将本机原生工程或账号信息装入源码。
