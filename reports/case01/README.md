# Case 01 · 把 C1 的两段引线合计缩短 11.176 mm

[等比例对照与晶体窗口](controller.html) · [逐段数据](comparison.json) · [原理图](schematic.png) · [基准板](base.png) · [优化板](modified.png) · [锁定反例](locked.png)

2026-12-23 在嘉立创 EDA 专业版 4.1.78 的全离线副本上完成。STM32F103C8T6，LQFP48，16 件、80 个焊盘。按[设计意图](../../examples/case01.json)核对 48 个必接端点与 32 个明确不接的 GPIO。9 个网络在原理图原生网表、PADS 文本网表、PCB 焊盘与实际铜连通四个环节分别复验。

## 改了什么

锁定 U1、调试排针 J1 和电源排针 J2。只允许 C1 沿 Y 轴平移并缩短原来的两条末端走线。先对三组数字去耦排序，再以 120、180、220 mil 为本样板的候选位移。1 mil = 0.0254 mm。三档预计合计长度分别为 11.178656、8.130656、6.098656 mm。只写入最后一档，未改线宽、网名、角度和保护状态。

| 核对内容 | 基准重开 | 改版重开 |
|---|---:|---:|
| C1 原点，mil | (1158.4, −1250) | (1158.4, −1030) |
| C1.1 到 U1.24 的 VDD33，mm | 8.636802 | 3.048802 |
| C1.2 到 U1.23 的 GND，mm | 8.637854 | 3.049854 |
| 两端合计，mm | 17.274656 | 6.098656 |
| C2 对 U1.36 / U1.35，mm | 8.384656 | 8.384656 |
| C3 对 U1.48 / U1.47，mm | 8.892656 | 8.892656 |
| 全板走线，mm | 203.613167 | 192.437167 |
| 过孔 | 12 | 12 |
| 物理连通、原生违规明细 | 9/9、0 | 9/9、0 |

改版命令内部计时 173.16 秒，含基准读取、生成、保存、另开会话及复验。沿实际顶层线段中心线测量，遇到未支持的平面、分支或断口即停。底层并联地铜未折算长度。缩短约 64.7% 是两条引线合计的几何变化。不能由此推断阻抗、噪声、EMC 或实板表现。

### 接受和拒绝的依据

- 5 个设计文件在源目录与备份中逐一比对，改动前后摘要一致。候选保存、重开后再核对文件、几何、锁定清单、丝印位置与电气条件。仅 1 个器件和 2 个末段发生许可变化，新增问题 0。
- 在另一份副本锁定 C1，实机同时锁定其 2 个焊盘。重开确认仅这三处锁标志改变。新提案生成、旧提案重放均在编辑前被拒绝。设置反例 1 次，之后优化写入 0 次。测试不是解锁操作。
- 飞针表有 86 行，6 个通孔各重复一次。逐脚核对 80 个焊盘及 6 处插件钻孔。32 个 NC 的独立 NET 编号不得重复或占用真实信号。底层 GND 的导出矩形覆盖时钟观察窗。J1.3 的独立泪滴须在地脚引线处单独核实。以上为制造文件检查，未做实际飞针或打样。
- 首次导出仅返回末件，PADS 完整，重新打开后正常。程序仅允许补读一次，禁止重复画图。修正图框、5 单位网格、标注与锁定顺序及相邻接口字样的轮廓归属。首轮把泪滴也按矩形解析，失败后依据导出文件区分并从已关闭样板重算，无需重画。

## 工程依据和待复核项

1. 依 [ST DS5319 Rev 20 图 8](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf#page=26)核实 LQFP48。外接稳压 3.3 V 由 J2.1 输入，J2.2 接地。J1 自定义 SWD 顺序为 VTREF、SWDIO、GND、SWCLK。VTREF 只供调试器检测目标电压，不能同时从两处供电。BOOT0 和 PB2 由两只 10 kΩ 下拉，NRST 经 100 nF 到地，使用内部上拉。无备用电池，VBAT 接 VDD33 并加 C10。
2. C1、C2、C3、C10 均为 100 nF。按 [AN2586 Rev 8 第 2.2 节和第 6.4 节](https://www.st.com/resource/en/application_note/an2586-stm32-hardware-design-guidelines-stmicroelectronics.pdf#page=8)，主电源 C4 从 4.7 µF 候选换为标称 10 µF 的 [C19702](https://datasheet.lcsc.com/lcsc/2304140030_Samsung-Electro-Mechanics-CL10A106KP8NNNC_C19702.pdf)，仍要核对直流偏压与实际容量。通用指南给 VDDA 的小电容为 100 nF，本型号按[器件手册图 40](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf#page=78)用 C5 10 nF 和 C6 1 µF。
3. 晶体 [X50328MSB2GI](https://www.lcsc.com/product-detail/C115962.html) 为 8 MHz、标称负载 20 pF、两端 5032。另核过同频同标称负载的 [X49SM8MSD2SC](https://www.lcsc.com/product-detail/C12674.html)，封装较大，不能原位替换。依据 [DS5319 的 HSE 特性](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf#page=52)和 [AN2867 Rev 25](https://www.st.com/resource/en/application_note/an2867-oscillator-design-guide-for-stm8afals-and-stm32-microcontrollers-stmicroelectronics.pdf#page=45)，两只相等的 20 pF 负载电容串联等效 10 pF，加上暂估 10 pF 杂散电容，仅作为起始方案。未测实际杂散、起振裕量、频偏、驱动功率和温漂。
4. 在 U1.5、U1.6、X1、C8、C9 相关六个时钟焊盘中心围成的观察窗，NRST、VDD33 共 6 个非地邻线段进入或擦过边界，两版相同。建议人工检查复位跳变、模拟供电及回流，结合实测再判断是否绕行。窗口是本例定位工具，不是强制净距。根据 [ES096 Rev 15](https://www.st.com/resource/en/errata_sheet/CD00190234-.pdf)还须复核实物修订号，本例不启用 LSE。主机供电能力、实际电流、固件和实板功能未验。

## 如何复验

首行直接计算三份脱敏读数，可独立运行。后续命令需按[首页](../../README.md)配置全离线客户端。输出须为新目录。stm-plan 不启动 EDA。

```powershell
py -3 -X utf8 mentor.py --out runs/replay01 stm-check
py -3 -X utf8 mentor.py --out runs/m-seed stm-seed
py -3 -X utf8 mentor.py --out runs/m-placed stm-place runs/m-seed
py -3 -X utf8 mentor.py --out runs/m-base stm-route runs/m-placed
py -3 -X utf8 mentor.py --out runs/m-plan stm-plan runs/m-base
py -3 -X utf8 mentor.py --out runs/m-opt stm-optimize runs/m-base
py -3 -X utf8 mentor.py --out runs/m-locked stm-lock runs/m-base
```

每个写入步骤都以全新工程或上一步已关闭的副本为起点。以 decision.json 的 accepted 和 selected 判断是否采纳。若没有完整记录，请保留现场并先读 events.jsonl，写入不明时不能重发。