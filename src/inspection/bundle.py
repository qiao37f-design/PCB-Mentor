"""从本项目自建样板生成可回放读数，不复制本机工程索引或库身份。"""
from src.eda.client import load,save,check,manifest,plain
from src.geometry.bodies import outlines
from src.geometry.drill import file_view
from .review import audit_board,report


def read_run(root):
    root=plain(root)
    paths=list((root/"design").rglob("*.eprj3"))
    check(len(paths)==1,"需要唯一的 .eprj3 工程")
    path=paths[0]
    matches=load(root/"design-hashes.json")
    check(matches["saved"]==matches["reopened"]==manifest(path.parent),"工程摘要变化，请重新读取")
    board,holes=file_view(path,load(root/"re-pcb.json"))
    sch=load(root/"re-sch.json")
    return dict(spec=load(root/"intent.json"),sch=sch,board=board,bodies=outlines(path,board),holes=holes)


def archive(root,target):
    """仅用于本地生成的公开案例读数。自建工程亦需逐份审查后再传播。"""
    data=read_run(root)
    for c in data["board"]["components"]:
        c["footprint"]={"name":c["footprint"]["name"]}
    data["source"]="实机关闭重开的离线数据，已移除封装库和工程标识"
    save(target,data)


def review(source,output):
    if source.is_file():
        data=load(source)
        kind="离线读数复算"
    else:
        data=read_run(source)
        kind="已保存工程与重开记录离线复核"
    result=audit_board(None,data["spec"],data["sch"],data["board"],data["bodies"])
    result["holes"]=data.get("holes",[])
    result["method"]=kind
    save(output/"review.json",result)
    report(result,output/"review.md")
    return {"ok":result["ok"],"method":kind,"codes":[i["code"] for i in result["findings"]],
            "connected":result["physical"]["matched"],"total":result["physical"]["total"],
            "drc":result["drc_details"],"length_mm":result["length_mm"],"vias":result["vias"]}
