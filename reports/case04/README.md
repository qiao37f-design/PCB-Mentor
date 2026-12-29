# Case 04　中文需求生成两层指示板

**2026-12-30 补充复核。** [新增 2 mA 成板记录](../route_learning/reopened/README.md)在教学禁行区下绕行并保存重开。下列两份原始记录使用固定模板，未加入该禁行区。旧版 2 mA 报告中的“两只”指参与比较的候选数量。只有 2 kΩ 满足该上限，选型表和实际用料正确。新报告分别显示候选数与合格数。

本机 Windows，嘉立创 EDA 专业版 4.1.78 全离线。2026 年 12 月 20 日实测，21 日独立复核。机械定位与输入来自[教学样板要求](../../examples/indicator.json)。解析器只支持该受限句式、单颗指定红灯、3.3 V ±5% 直流和固定排针。未覆盖其他任意中文电路需求。

| 输入上限 | 实际选型 | 保守电流上界 | 网表及铜连通 | 原生违规 | 证据 |
|---|---|---|---|---|---|
| 4 mA | 1 kΩ | 3.5 mA | 均 3/3 | 0 | [设计报告](4mA/indicator.md) · [实测](4mA/evidence.json) |
| 2 mA | 2 kΩ | 1.75 mA | 均 3/3 | 0 | [设计报告](2mA/indicator.md) · [实测](2mA/evidence.json) |

两版均为独立新建的可编辑工程。六个焊盘、电阻与 LED 串联、J1 保护、两孔钻径、飞针坐标、三处标注和重开图元分别核对。电流是设计计算上界，未测光强，不作实物或生产承诺。

![原理图](4mA/schematic.png)

![PCB](4mA/board.png)

## 复现

按[安装说明](../../README.md)配置全离线客户端。第一次使用默认样本，第二次换电流要求，第三次应在调用 EDA 前返回 2 并列出缺失参数。

```powershell
py -3 -X utf8 mentor.py --out runs/led4 indicator
py -3 -X utf8 mentor.py --out runs/led2 indicator --request "请设计一块两层红色 LED 指示灯板，输入 3.3 V ±5% DC，电流不超过 2 mA，采用 KT-0603R 和 2.54 mm 双针排针，1脚接正极，2脚接GND。"
py -3 -X utf8 mentor.py --out runs/missing indicator --request "画一块两层红色指示灯板，电流上限 4 mA"
```

先查 board/result.json 与 board/indicator.md，完整工程保存在 board/design 内。可单独运行 `py -3 -X utf8 mentor.py --out runs/check-led review examples/case04/4mA.json` 离线复算。4 mA 首次整链路测完后增加飞针检查与设计报告，已用原包补验。2 mA 包由新流程生成。初试中位号倒置已用官方属性接口修正，旋转焊盘约 −90° 的尾差也加入回归。

## 两组完整读数复算

`py -3 -X utf8 mentor.py indicator-check` 从原始物料、初始落点、两次独立制造输出和重开记录重建两个候选。两版均为 7 段线 14.843751 mm。R1.2 的 X 坐标由预测 229.6 变为实测 229.7 mil，投影估算多出 0.00254 mm。按实际端点重建的网络、层、宽度和坐标逐段完全一致。另用[自主入口](../model/autoLED.json)得到独立的第三份可编辑样板。
