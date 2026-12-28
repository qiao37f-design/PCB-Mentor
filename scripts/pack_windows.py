"""逐文件验证 Windows 便携程序并重新解压实测。任何一步失败都保留记录并中止。"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import argparse

from build_windows import ROOT, IMAGES, DEPS, bound_pages
from smoke_windows import main as smoke


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 512), b""):
            h.update(block)
    return h.hexdigest()


def check(value, message):
    if not value:
        raise ValueError(message)


def require_plain(path):
    check(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
          "发行目录不允许包含链接")


def audit_release(folder, deps):
    require_plain(folder)
    docs = dict(bound_pages().values())
    entries = {"智绘PCB.exe", "resources", "先读我.txt", *docs}
    check(folder.is_dir() and {p.name for p in folder.iterdir()} == entries, "需要完整、独立的便携程序目录")
    seen, hashes = set(), {}
    for p in sorted(folder.rglob("*")):
        require_plain(p)
        name = p.relative_to(folder).as_posix()
        key = name.casefold()
        check(key not in seen, "Windows 会混淆同名文件 " + name)
        seen.add(key)
        check(not any(s.casefold() in {"qa","private","runs","temp",".local","__pycache__"}
                      or s.casefold().startswith(".env") for s in Path(name).parts), "发现非发行目录或文件")
        if p.is_dir():
            continue
        check(p.is_file() and p.suffix.lower() not in {".eprj3",".eprj",".epcb2",".esch2",".ecfg",".db",".log"},
              "发现工程或私有数据")
        hashes[name] = digest(p)
    # 目录名称正确还不够。对照源码清单和发行依赖的真实原文，避免漏回执和夹带其他文件。
    expected = {"智绘PCB.exe","先读我.txt",*docs,"resources/mentor.ico","resources/web/catalog.json"}
    for item in (ROOT / "desktop/engine.txt").read_text(encoding="utf8").splitlines():
        name = "resources/engine/" + item
        expected.add(name)
        check(hashes.get(name) == digest(ROOT / item), "计算资源缺失或不匹配 " + item)
    for item in ("index.html","board.js","icons.js","app.css","practice.js","app.js"):
        name = "resources/web/" + item
        expected.add(name)
        check(hashes.get(name) == digest(ROOT / "desktop/web" / item), "界面资源缺失或不匹配 " + item)
    for key, source in IMAGES.items():
        name = f"resources/web/images/{key}.png"
        expected.add(name)
        check(hashes.get(name) == digest(ROOT / "reports" / (source+".png")), "板图缺失或不匹配")
    for package, sha in DEPS.items():
        check(digest(deps / package) == sha, "构建依赖摘要改变")
        with ZipFile(deps / package) as z:
            python = package.startswith("python-")
            for source in z.namelist():
                if not python and source not in ("LICENSE.txt","NOTICE.txt",
                        "lib/net462/Microsoft.Web.WebView2.Core.dll",
                        "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
                        "runtimes/win-x64/native/WebView2Loader.dll"):
                    continue
                name = "resources/" + ("runtime/" if python else "view/") + Path(source).name
                expected.add(name)
                data = b"python314.zip\n.\n../engine\n" if source=="python314._pth" else z.read(source)
                check(hashes.get(name) == sha256(data).hexdigest(), "运行库或许可缺失或不匹配 " + name)
    check(set(hashes) == expected, "交付内容与清单不符 " + str(sorted(expected ^ set(hashes))[:5]))
    for name, data in docs.items():
        check(hashes[name] == sha256(data).hexdigest(), name+" 与随附内容不匹配")
    check((folder / "先读我.txt").read_bytes() == b"\xef\xbb\xbf"+(ROOT / "desktop/START.txt").read_bytes(),
          "快速说明有变")
    from src.studio.boards import catalog
    from src.learning.store import topics
    data = dict(catalog(), library=topics())
    check(json.loads((folder / "resources/web/catalog.json").read_text(encoding="utf8")) ==
          json.loads(json.dumps(data)), "图形索引与教学数据不符")
    check((folder / "智绘PCB.exe").read_bytes()[:2] == b"MZ", "程序格式不符")
    return hashes


def pack(folder, target, deps):
    check(target.suffix.lower()==".zip" and not target.resolve().is_relative_to(folder.resolve()),
          "请将新 ZIP 放在程序目录之外")
    table = audit_release(folder, deps)
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=8) as z:
        for name in table:
            z.write(folder / name, name)
    with TemporaryDirectory(prefix="智绘 PCB 干净解压 ") as tmp, ZipFile(target) as z:
        check(z.namelist()==list(table) and z.testzip() is None, "压缩文件不完整")
        root = Path(tmp)
        z.extractall(root)
        check(audit_release(root, deps)==table, "解压内容不一致")
        smoke(root)
    sha = digest(target)
    with target.with_suffix(".sha256").open("x", encoding="utf8", newline="\n") as f:
        f.write(sha+"  "+target.name+"\n")
    print("解压复验通过", len(table), "文件", target.stat().st_size, "字节", sha)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("--deps", type=Path, default=ROOT / ".local/desktop-packages")
    args=p.parse_args()
    pack(args.folder, args.target, args.deps)
