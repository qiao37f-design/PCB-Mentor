"""智绘 PCB 的本地命令行入口。"""
import argparse
import json
import os
from pathlib import Path
import sys
import sqlite3
from src.eda.client import DEFAULT, Client, fresh_dir, save, Refusal
from src.eda.environment import audit
from src.eda.flow import connection, inspect_copy


def main():
    parser = argparse.ArgumentParser(description="智绘PCB · 用实际工程验证局部改动", allow_abbrev=False)
    parser.add_argument("--exe", type=Path, default=DEFAULT, help="专业版客户端完整路径")
    parser.add_argument("--out", type=Path, help="必须是新目录，默认使用临时目录")
    parser.add_argument("--projects", default=os.environ.get("PCB_MENTOR_PROJECTS"),
                        help="全离线客户端默认工程目录，只用于创建随机命名的空白底稿")
    sub = parser.add_subparsers(dest="command", required=True)
    from src.learning.cli import register
    register(sub)
    from src.agent.gemini import register as register_gemini
    register_gemini(sub)
    from src.agent.workflow import register as register_agent
    register_agent(sub)
    from src.agent.local_change import register as register_change
    register_change(sub)
    from src.studio.revisions import register as register_revision
    register_revision(sub)
    from src.studio.pathways import register as register_paths
    register_paths(sub)
    from src.studio.wiring import register as register_wire
    register_wire(sub)
    lab = sub.add_parser("lab", allow_abbrev=False, help="生成离线信号与电源练习，理想模型，不读取工程")
    lab.add_argument("--input", type=Path, help="教学参数 JSON，默认使用 examples/lab.json")
    sub.add_parser("verify",help="一键复算四个案例、模型记录和经验回退，输出本地交互报告")
    sub.add_parser("indicator-check",help="离线复算两种指示板的选型、网络与实际钻孔")
    sub.add_parser("model-check",help="复算本次 Codex 回答及 165 mil 实机证据，不连接模型")
    sub.add_parser("doctor", help="只读检测版本和命令")
    sub.add_parser("benchmark",help="离线复算 Case 03 已封存的重开读数")
    knowledge=sub.add_parser("knowledge",help="按术语、器件或规则编号查找工程资料")
    knowledge.add_argument("query",nargs="?",default="")
    sub.add_parser("learn-demo",help="用独立 SQLite 文件复核经验审查、拒绝、回退与设计差异")
    review = sub.add_parser("review", help="用重开记录或脱敏样本生成中文离线审查报告")
    review.add_argument("source",type=Path)
    sub.add_parser("connection", help="新建离线并联网络，验证保存、重开与六个未连焊盘")
    sub.add_parser("fault-seed", help="创建 Case 03 含测试端子的独立工程")
    for action,description in [("stm-plan","仅复算主控去耦候选，不启动 EDA"),
                               ("stm-optimize","只在主控基准副本调整指定去耦"),
                               ("stm-lock","建立目标锁定对照并复验拒绝")]:
        ctrl=sub.add_parser(action,help=description)
        ctrl.add_argument("source",type=Path)
        if action!="stm-lock":
            ctrl.add_argument("--limit",type=int,default=220,help="允许的最大位移，单位 mil")
    ctrlroute=sub.add_parser("stm-route",help="连接主控底板并复核三组去耦和实际底铜")
    ctrlroute.add_argument("source",type=Path)
    controller=sub.add_parser("stm-place",help="在两层主控副本中设置机械基准和锁定对象")
    controller.add_argument("source",type=Path)
    sub.add_parser("stm-check",help="复算主控基准、去耦改版和真实锁定板的三份读数")
    sub.add_parser("stm-seed",help="按 STM32F103C8T6 引脚和选型创建两层主控案例底稿")
    sub.add_parser("adc-seed",help="创建含采集器、上拉、去耦及接口的原理图和未布线 PCB")
    adc=sub.add_parser("adc-place",help="从 ADC 底稿建立独立的多层机械基准")
    adc.add_argument("source",type=Path)
    adc.add_argument("--layers",type=int,choices=(4,6,8),default=4,help="目标逻辑铜层数，默认 4")
    route=sub.add_parser("adc-route",help="布通多层采集案例或建立参考铜缺口对照")
    route.add_argument("source",type=Path)
    route.add_argument("--gap",action="store_true")
    route.add_argument("--layers",type=int,choices=(4,6,8),default=4,help="须与已重开底板一致")
    patch=sub.add_parser("stack-patch",help="仅对同源八层缺口样板的独立副本补一片 GND")
    patch.add_argument("source",type=Path,help="已重开的八层缺口对照")
    patch.add_argument("--normal",type=Path,required=True,help="同源正常版，用于确认修复范围")
    stack=sub.add_parser("stack-check",help="复算六、八层板及同源缺口、补铜对照")
    for option in ("six","eight","gap","repair"):
        stack.add_argument("--"+option,type=Path,help="可选，四份实机目录须一并提供")
    ref=sub.add_parser("adc-check",help="对比连续地铜、跨隙和缺资料三组，默认使用实机快照")
    ref.add_argument("--normal",type=Path)
    ref.add_argument("--gap",type=Path)
    led=sub.add_parser("indicator-seed",help="从明确的低压指示灯描述生成原理图并导入两层 PCB")
    led.add_argument("--request",help="采用样板机械定位，依照示例提供完整的中文电气要求")
    led.add_argument("--blank-from",type=Path,help="仅复制确认建成且关闭、从未绘制的同一空白底稿")
    build=sub.add_parser("indicator",help="一键生成低压指示板并重开复查")
    build.add_argument("--request",help="按案例明确提供受支持的电气要求")
    board=sub.add_parser("indicator-layout",help="在未布线的指示板副本上选布局、布线并复查")
    board.add_argument("source",type=Path)
    preview=sub.add_parser("indicator-plan",help="从两层指示板的重开记录离线搜索并对比走线")
    preview.add_argument("--ma",type=int,choices=(2,4),default=2,help="历史样板的电流上限，单位 mA")
    for command in (build,board):
        command.add_argument("--strategy",choices=("template","learned"),default="template",
                             help="按原样板走线，或显式选择 learned 搜索")
    for command in (preview,build,board):
        command.add_argument("--obstacle",nargs=4,action="append",type=float,
                             metavar=("X1","Y1","X2","Y2"),default=[],
                             help="仅搜索使用，额外走线禁行区左下和右上坐标，单位 mil，可重复")
    control=sub.add_parser("fault-base", help="布通 Case 03 正常对照并锁住 J1")
    control.add_argument("source",type=Path)
    compact=sub.add_parser("compact",help="只在正常 Case 03 副本中平移 R3 并缩短末端两线")
    compact.add_argument("source",type=Path)
    compact.add_argument("--experiences",type=Path,help="只读取本样板已核准的保守参数")
    compact.add_argument("--limit",type=int,choices=[40,80,120],default=120,help="本次授权的位移上限，单位 mil")
    barrier=sub.add_parser("barrier",help="在 F3 副本加入异网障碍，验证限定直连的写前拒绝和备份")
    barrier.add_argument("source",type=Path)
    recover=sub.add_parser("recover-negative",help="从 F3 半程补线已关闭的中断点只读复查，不重发写入")
    recover.add_argument("source",type=Path)
    recover.add_argument("trial",type=Path)
    faults=sub.add_parser("faults", help="在已验证正常底板的独立副本上逐一注入缺陷并重开检测")
    faults.add_argument("source",type=Path)
    faults.add_argument("--only",nargs="+",choices=["F1","F2","F3","F4","F5"])
    repair=sub.add_parser("repair",help="复验 Case 03 断线修复或受控失败回退")
    repair.add_argument("source",type=Path)
    repair.add_argument("--negative-control",action="store_true",help="仅针对测试板，故意保留间隙并验证回退")
    inspect = sub.add_parser("read", help="读取已关闭的授权 .eprj3 副本，输出原始检查结果")
    inspect.add_argument("index",type=Path)
    inspect.add_argument("--sch-view",nargs=4,type=float,metavar=("左","右","上","下"),
                         help="另取原理图指定区域的原生视图，使用编辑器图纸坐标")
    layout = sub.add_parser("layout", help="把 connection 样板的副本布通，换窗口验证并导出")
    layout.add_argument("source", type=Path, help="connection 输出目录")
    find = sub.add_parser("library", help="在独立隐藏会话查询系统器件库")
    find.add_argument("parts", nargs="+")
    args = parser.parse_args()
    if args.command in ("indicator","indicator-layout"):
        from src.pcb.indicator_search import options
        options(args.strategy,args.obstacle)
    if args.command in ("indicator-seed","indicator"):
        from src.schematic.indicator import design,generate
        from src.eda.flow import HOME
        from src.eda.client import load
        data=load(HOME/"examples/indicator.json")
        if args.request is not None:
            data["request"]=args.request
        spec=design(data)
    if args.command in ("indicator","indicator-layout") and args.strategy=="learned":
        # 先在本机样板上拒绝无效约束，避免为已知无解任务启动编辑器。
        from src.pcb.indicator_search import preflight
        if args.command=="indicator-layout":
            from src.pcb.indicator import source_design
            spec=source_design(args.source)
        preflight(spec["requirements"]["limit_ma"],obstacles=args.obstacle)
    if args.command == "doctor":
        result = audit(args.exe)
        if args.out:
            save(fresh_dir(args.out)/"environment.json", result)
    elif args.command=="lab":
        from src.lab.report import build
        folder = build(input_path=args.input, out=args.out)
        result = {"page": str(folder / "index.html"), "results": str(folder / "results.json"),
                  "scope": "理想模型教学练习，未读取工程或测量实物"}
    elif args.command=="paths":
        from src.studio.pathways import command
        result=command(args)
    elif args.command=="wire":
        from src.studio.wiring import command
        result=command(args)
    elif args.command=="revision":
        from src.studio.revisions import command
        result=command(args)
    elif args.command=="verify":
        from src.inspection.suite import verify as verify_all
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=verify_all(root)
    elif args.command=="indicator-plan":
        from src.pcb.indicator_search import preview as plan_indicator
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=plan_indicator(root,args.ma,obstacles=args.obstacle)
    elif args.command=="indicator-check":
        from src.inspection.case04 import replay as replay_indicator
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=replay_indicator(root)
    elif args.command=="model-check":
        from src.agent.replay import verify
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=verify(root)
    elif args.command=="change":
        from src.agent.local_change import run as run_change
        result=run_change(args)
    elif args.command=="agent":
        from src.agent.workflow import run as run_agent
        result=run_agent(args)
    elif args.command=="gemini":
        from src.agent.gemini import command
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=command(args,root)
    elif args.command=="stm-check":
        from src.inspection.case01 import replay as replay_stm
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=replay_stm(root)
    elif args.command=="stm-plan":
        from src.optimization.decoupling import review_plan
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=review_plan(args.source,args.limit,root)
    elif args.command=="stack-check":
        from src.inspection.case05 import run as stack_check
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=stack_check(root,args.six,args.eight,args.gap,args.repair)
    elif args.command=="adc-check":
        from src.inspection.case02 import run
        root=fresh_dir(args.out)
        print("本次输出",root)
        result=run(root,args.normal,args.gap)
    elif args.command=="memory":
        from src.learning.cli import manage
        result=manage(args)
    elif args.command=="knowledge":
        from src.learning.store import topics
        result=topics(args.query)
        if args.out:
            save(fresh_dir(args.out)/"knowledge.json",result)
    elif args.command=="learn-demo":
        from src.learning.demo import exercise
        root=fresh_dir(args.out)
        print("本次输出",root)
        result=exercise(root)
    elif args.command=="benchmark":
        from src.inspection.benchmark import replay
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=replay(root)
    elif args.command == "review":
        from src.inspection.bundle import review as review_board
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=review_board(args.source,root)
    else:
        root = fresh_dir(args.out)
        print("本次输出", root, flush=True)
        cli = Client(root, args.exe)
        cli.prepare()
        if args.command == "connection":
            result = connection(cli,args.projects)
        if args.command == "indicator-seed":
            result=generate(cli,args.projects,data,blank_from=args.blank_from)
        if args.command == "indicator":
            from src.pcb.indicator import full
            result=full(cli,args.projects,data,strategy=args.strategy,obstacles=args.obstacle)
        if args.command == "indicator-layout":
            from src.pcb.indicator import layout as board_layout
            result=board_layout(cli,args.source,strategy=args.strategy,obstacles=args.obstacle)
        if args.command == "fault-seed":
            from src.pcb.defects import prototype
            result = prototype(cli,args.projects)
        if args.command=="stm-optimize":
            from src.optimization.decoupling import optimize
            result=optimize(cli,args.source,args.limit)
        if args.command=="stm-lock":
            from src.optimization.decoupling import locked_trial
            result=locked_trial(cli,args.source)
        if args.command=="stm-route":
            from src.pcb.controller import route as controller_route
            result=controller_route(cli,args.source)
        if args.command == "stm-place":
            from src.pcb.controller import position
            result=position(cli,args.source)
        if args.command == "stm-seed":
            from src.schematic.taps import seed
            result=seed(cli,args.projects,"case01")
        if args.command == "adc-seed":
            from src.schematic.taps import seed
            result=seed(cli,args.projects,"case02")
        if args.command == "adc-place":
            from src.pcb.acquisition import position
            result=position(cli,args.source,args.layers)
        if args.command=="stack-patch":
            from src.optimization.reference import patch
            result=patch(cli,args.source,args.normal)
        if args.command=="adc-route":
            from src.pcb.acquisition import route as build_route
            result=build_route(cli,args.source,args.gap,args.layers)
        if args.command == "fault-base":
            from src.pcb.defects import reference
            result = reference(cli,args.source)
        if args.command == "compact":
            from src.optimization.compact import compact as optimize
            result=optimize(cli,args.source,args.experiences,args.limit)
        if args.command == "barrier":
            from src.optimization.barrier import exercise
            result=exercise(cli,args.source)
        if args.command == "recover-negative":
            from src.optimization.recover import reconcile
            result=reconcile(cli,args.source,args.trial)
        if args.command == "faults":
            from src.pcb.defects import suite
            result = suite(cli,args.source,args.only)
        if args.command == "repair":
            from src.optimization.repair import try_one
            result=try_one(cli,args.source,short_trial=args.negative_control)
        if args.command == "read":
            result = inspect_copy(cli,args.index,sch_bounds=args.sch_view)
            from src.inspection.pinmap import inspect as inspect_pins
            from src.eda.client import load as read_data
            result["pinmap"] = inspect_pins(read_data(root/"sch.json"), read_data(root/"pcb.json"), root)
        if args.command == "layout":
            from src.pcb.actions import run_layout
            result = run_layout(cli,args.source)
        if args.command == "library":
            result = {}
            with cli.session() as win:
                for q in args.parts:
                    result[q] = win.step("lookup", query=q)["items"]
            save(root/"catalog.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command=="review" and not result["ok"]:
        sys.exit(3)


if __name__ == "__main__":
    try:
        main()
    except (Refusal, OSError, ValueError, sqlite3.Error) as err:
        print("已停止，保留现场。", err, file=sys.stderr)
        sys.exit(2)
