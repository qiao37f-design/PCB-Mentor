"""比较前分别读取两份已关闭的单板工程。保留两侧采集记录，整个期间复核两份来源。"""
from pathlib import Path

from src.eda.client import check, fresh_dir, load, manifest, plain, save
from src.eda.flow import inspect_copy


def indexes(before, after, destination):
    pair = [plain(f) for f in (before, after)]
    for index in pair:
        check(index.is_file() and index.suffix.lower() == ".eprj3",
              "请分别选择改前和改后的 .eprj3 工程索引")
        check(not Path(destination).resolve().is_relative_to(index.parent), "结果目录必须位于两份来源工程之外")
    x, y = pair
    check(not x.samefile(y) and not x.is_relative_to(y.parent) and not y.is_relative_to(x.parent),
          "需要两个分开的目录。请选择同一块板改前、改后的不同副本")
    return pair


def collect(before, after, destination, client_factory, progress):
    """只允许从当前指定的两个副本建立独立工作副本。不能重新信任历史会话或传入的原生回执。"""
    root = Path(destination)
    paths = indexes(before, after, root)
    clients = [client_factory(fresh_dir(root / phase)) for phase in ("before", "after")]
    for client, index in zip(clients, paths, strict=True):
        client.check_closed(index)
    initial = [manifest(p.parent) for p in paths]
    samples = []
    try:
        for side, client, index, files in zip(("改前", "改后"), clients, paths, initial, strict=True):
            progress("正在读取" + side + "副本，核对会话和文件摘要")
            check(manifest(index.parent) == files, side + "副本在等待期间发生变化，请停止并重新核对")
            client.prepare()
            inspect_copy(client, index)
            directory = client.output
            hashes = load(directory / "source-hashes.json")
            check(hashes["before"] == hashes["after"] == files, side + "副本摘要不一致")
            samples.append({"sch": load(directory / "sch.json"), "board": load(directory / "pcb.json")})
    finally:
        # 读取第二块板的期间第一块板也不能发生改变，否则不是同一次对照。
        final = [manifest(p.parent) for p in paths]
        proof = [dict(files=len(a), unchanged=a == b) for a, b in zip(initial, final, strict=True)]
        save(root / "pair-sources.json", proof)
        check(initial == final, "比较期间来源变化。已保留两次记录，不输出版本结论")
    progress("两侧来源摘要未变，核对物料、网络和规则检查")
    return samples, proof
