# 本机训练、走线整理与 GitHub 对照

## 先在自己电脑上复验

在 Windows 版点「我的工程 → 本机训练」。程序用 480 个合成几何问题产生 3508 条候选，从同一问题的候选提取 2117 对排序偏好，通过 32 轮成对逻辑回归学七个系数。回归的任务是预测两条路线先检查哪一条。这组参数不生成电路，也不会获得写板权限。

打开本次报告，在独立的 192 题中逐题查看候选。最短优先首选命中 48 题，模型首选命中 110 题。前八个建议内有可行解的共 112 题。19 题没有候选，61 题候选全部被几何检查拒绝。这两个失败类别均保留在分母内。前八个建议足够覆盖本批模型候选中的可行题，搜索范围外仍可能有其他路径。

也可以从完整源码运行以下命令。重训时使用新的输出目录，产物不覆盖正在使用的模型。后两条分别重放 [144 道独立题](../reports/channel_eval/README.md)和[五次实机读数](../reports/wires/README.md)。

```powershell
py -3 -B -X utf8 scripts/train_hints.py --check --out runs/train-first
py -3 -B -X utf8 scripts/holdout_channels.py --replay
py -3 -B -X utf8 scripts/verify_wires.py
```

打开 `runs/train-first/report.html`，同目录的 `candidate.json` 是此次参数，`validation.json` 可以逐题复核。三个命令使用内置题或已去除个人标识的历史记录，无需连接云端或在编辑器中重发操作。

## 选择辅助前要知道什么

1. 默认按设计规则找路。勾选本机辅助后，先保留直连机会。在困难障碍间用[通道候选](../src/routing/channel_pass.py)和[本机模型](../src/routing/learned_hints.py)排定试探顺序。额外保留的 0.5 mil 是试探余量，原始净距规则始终生效。
2. 逐段核对候选，仅整理本轮新线。整理本身不能增加长度或段数，也不能碰已有铜。与另一种搜索得到的结果比较时仍可能较长。若通道试探不成立，原规则搜索仍可使用原定预算。
3. 保存前另行确认。保存后用新的嘉立创 EDA 会话核对原有线段和实际铜连通，再检查原生设计规则。训练、预演、实机回读的结果独立记录。

在额外的 144 题上，两种新模式均解出 120 题，正确拦住 24 题。三轮逐题中位数之和从 663.4211 降到 401.8646 毫秒，74 题单独看却更慢。成功题中 41 题变短、4 题变长、75 题等长。样本为自建双层几何，不能据此推断多层高速板的速度、电气质量或量产能力。

## 查过的开源实现

2026-12-30 核对的三个 GitHub 仓库均未归档。表内链接固定到查阅的提交。仅做源码与说明的功能对照，没有引入其代码、运行其程序或比较跨产品速度。使用时应另查对应版本和具体文件许可。

| 来源和范围 | 查到的做法 | 对智绘的影响 |
| --- | --- | --- |
| [Freerouting 架构](https://github.com/freerouting/freerouting/blob/19442cb5fbd9ecda0f4cd8338b02532419b0faae/docs/architecture.md#L533-L541) · [仓库许可 GPL-3.0](https://github.com/freerouting/freerouting/blob/master/LICENSE) | 布通与后续优化分阶段 | 先判断合法可行，再整理新线，失败可保留原案 |
| [KiCad 交互式路由优化器](https://github.com/KiCad/kicad-source-mirror/blob/a14f20a61faa961b0a09136a7037f73677adca96/pcbnew/router/pns_optimizer.cpp#L534-L659) · [该文件 GPL-3.0 或后续版本](https://github.com/KiCad/kicad-source-mirror/blob/a14f20a61faa961b0a09136a7037f73677adca96/pcbnew/router/pns_optimizer.cpp#L1-L22) | 合并冗余路径时核查碰撞 | 独立计算候选捷径，保持端点并重复验距。未实现推挤原线 |
| [tscircuit 自动布线器](https://github.com/tscircuit/tscircuit-autorouter/blob/a663b5945bef98c0cc0fe20a7ead2ad60b6f84e0/README.md#L54-L60) · [仓库许可 MIT](https://github.com/tscircuit/tscircuit-autorouter) | 等宽路线可单独做后处理 | 在批准的线宽、图层与本次改动范围内试探，不跨网络或跨层合并 |

下一项实测应当记录高密度焊盘、换层、差分与回流各自的证据。现有通道数据不能替代这些检查。
