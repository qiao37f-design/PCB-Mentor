# 工程资料和经验管理

[20 个调研主题](topics.json)记录资料入口、查阅位置和需确认的输入。[工程规则](../rules/engineering.json)含版本、适用条件、算法、例外、级别、验证状态和复查方法。修改资料后运行测试，规则文本只供检索与解释，执行器按当前工程和代码判断。资料误差、工艺变更及产品修订需重新核查。

[多层板与集线器复盘](../docs/模块布局与课程复核.md)列出模块与器件的先后顺序、晶体保护区、隔直前后分段、真实过孔和泪滴检查。通过 `mentor.py knowledge TUSB8041` 查阅器件条件，不能跨型号照搬参数。

## 可复验的经验

```powershell
py -3 -X utf8 mentor.py knowledge 去耦
py -3 -X utf8 mentor.py --out runs/history learn-demo
py -3 -X utf8 mentor.py memory runs/history/experience.sqlite recall case03:R0603:2L:4.1.78
py -3 -X utf8 mentor.py memory runs/history/experience.sqlite history
py -3 -X utf8 mentor.py memory runs/history/experience.sqlite compare examples/case03/base.json examples/case03/compact.json Agent "复核上移后的走线变化"
```

数据库仅保留在本机。演示记录来自两版独立工程，程序复算 80 mil 和 40 mil 的授权平移，分别缩短 4.064 mm 和 2.032 mm。核准、禁用、启用和回退后重新运行候选筛选，当前生效的是 80 mil 第一版。详见[事件记录](../reports/learning/history.json)。可将 `--experiences runs/history/experience.sqlite` 传给 compact，程序仅使用与板卡和工艺匹配的活动记录。位号压焊盘、网络错误和其他硬性检查优先。

## 私人记录

```powershell
py -3 -X utf8 mentor.py memory runs/notes.sqlite init
py -3 -X utf8 mentor.py memory runs/notes.sqlite propose 备注1 case03:R0603:2L:4.1.78 用户偏好 "在这份教学板上只尝试小位移" "演示输入，待本人复核" --max-shift-mil 40
py -3 -X utf8 mentor.py memory runs/notes.sqlite history
```

先创建父目录。可选类别为工程知识、用户偏好、成功案例或失败案例。新记录状态为待验证，重复名称建立新版本。本人看过历史后按 `memory 数据库 review 名称 版本 动作 理由` 选择人工核准、禁用、启用、撤销或回退。撤销不可重新启用，回退只指向已核准的更早版本。测试核准只认两项已有严格证据的样板经验。其他内容需要独立审阅。命令只操作本机库，不包含多人身份认证或模型训练。

个人项目数据、原因和经验库文件不要入库或上传。compare 只比较设计意图相同的快照，输出移动、线段、过孔、两个版本的网络端点、原生错误分组和审查结果。
