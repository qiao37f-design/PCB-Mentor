"""以原生孔径核对 API 的有限分辨率，再用精确动作清单检查原铜与新铜。"""
from copy import deepcopy
from src.eda.client import check, Refusal
from src.routing.local_geometry import number


def bind_native(board, native_vias):
    """只接收同名同层、完全绑定的过孔。校验返回的数值是否为原生值或其十分位舍入。"""
    try:
        data = deepcopy(board)
        original = data["vias"]
        check(set(native_vias) == {item["id"] for item in original} and len(native_vias) == len(original),
              "过孔编号与原生文件不完全对应")
        differences = []
        for item in original:
            raw = native_vias[item["id"]]
            check(item["net"] == raw["netName"] and item["locked"] is raw["locked"] and
                  item["type"] in (0, "NORMAL", "THROUGH") and not item.get("blind") and
                  raw["viaType"] == "NORMAL" and not raw.get("unusedInnerLayers")
                  and not raw.get("partitionId"), "不能确认通孔身份或跨层范围")
            for api, saved in (("x","centerX"),("y","centerY"),("hole","holeDiameter"),("diameter","viaDiameter")):
                first, exact = item[api], raw[saved]
                check(number(first) and number(exact), "缺少可靠的孔径或坐标")
                if first == exact:
                    continue
                check(abs(first-round(first,1))<=1e-9 and abs(first-exact)<=.05+1e-9,
                      "实时接口与原生过孔差异超出已知分辨率")
                differences.append(dict(id=item["id"],field=api,api=first,source=exact))
                item[api] = exact
            check(0 < item["hole"] < item["diameter"], "非法原生孔径或焊环")
        return data, differences
    except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError) as exc:
        raise Refusal("原生文件中的过孔绑定不完整") from exc
