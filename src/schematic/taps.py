"""按实际引脚出线方向生成同名网络的分散接线，并逐一验证归属。"""
from src.eda.client import check,load,save
from src.eda.flow import HOME,create


def stubs(spec,parts):
    pins={c["ref"]+"."+v["n"]:v for c in parts for v in c["pins"]}
    check(len(pins)==sum(len(c["pins"]) for c in parts),"符号引脚有重复编号")
    expected={k for group in spec["nets"].values() for k in group}
    check(expected.isdisjoint(spec.get("unused",[])) and set(pins)==expected|set(spec.get("unused",[])),
          "引脚清单必须包括每一个连线或声明未用的端点")
    for label,name in spec["pin_names"].items():
        check(pins.get(label,{}).get("name")==name,"原理图库脚名与选型不符 "+label)
    wires=[]
    directions={0:(1,0),90:(0,1),180:(-1,0),270:(0,-1)}
    for net,members in spec["nets"].items():
        for label in members:
            p=pins[label]
            x,y=p["x"],p["y"]
            check(x%5==y%5==0,"端点未落在本案例 5 单位捕捉网格 "+label)
            check(p["direction"] in directions,"符号方向未支持 "+label)
            dx,dy=directions[p["direction"]]
            wires.append(dict(pin=label,net=net,lines=[[x,y,x+dx*55,y+dy*55]]))
    return wires


def seed(cli,projects,case):
    check(case in ("case01","case02"),"当前命令只允许已登记的测量案例")
    spec=load(HOME/"examples"/(case+".json"))
    check(all(c["x"]%5==c["y"]%5==0 for c in spec["parts"]),"器件原点未落在样板网格")
    path,result=create(cli,projects,spec,wire_builder=stubs)
    save(cli.output/"result.json",result)
    return result
