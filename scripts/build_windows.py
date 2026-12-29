"""生成便携式 Windows x64 应用。编译只读取已校验的官方离线包，不安装或更新软件。"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

from tempfile import TemporaryDirectory
from desktop_icon import icon
from handbook import build as build_guide

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.learning.store import topics
from src.studio.boards import catalog
from src.lab.model import read as read_lab
from src.lab.report import render as render_lab


def bound_pages():
    pages = {"handbook": ("图文使用手册.html", build_guide().encode("utf8")),
             "lab": ("信号与电源练习.html", render_lab(read_lab()).encode("utf8"))}
    experience = ROOT / "双击体验.html"
    if experience.resolve() != experience:
        raise ValueError("只可使用已审查的独立文件")
    payload = experience.read_bytes()
    if sha256(payload).hexdigest() != "766c7bb394704ed9dbffbc0d6f24b9f99cfc871720e6f9a4fbd10724b10e0530":
        raise ValueError("体验页来源未核对，请先用 scripts/demo_page.py --check 复算并检查变动")
    pages["experience"] = (experience.name, payload)
    record = ROOT / "reports/astra/index.html"
    if record.is_file():
        if record.resolve() != record.absolute():
            raise ValueError("同题记录需来自固定文件")
        pages["answers"] = ("新版同题记录.html", record.read_bytes())
    return pages

DEPS = {
    "python-3.14.11-embed-amd64.zip":
        "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964",
    "microsoft.web.webview2.1.0.4443.33.nupkg":
        "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b"
}

IMAGES = dict(base="case01/base", modified="case01/modified", short="model/board165",
              locked="case01/locked", stmSch="case01/schematic", adcSch="case02/schematic",
              gap="case02/gap", continuous="case02/continuous", F3="case03/F3",
              rejected="case03/rejected", repair="case03/repair",
              led2="case04/2mA/board", led4="case04/4mA/board", ledSch="case04/4mA/schematic")


def output(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as fp:
        fp.write(data)


def components(deps, assets):
    files = []
    for name, expected in DEPS.items():
        path = deps / name
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(name + " 与锁定的发行摘要不一致")
        files.append(path)
    runtime, view = assets / "runtime", assets / "view"
    with ZipFile(files[0]) as z:
        for name in z.namelist():
            if Path(name).name != name:
                raise ValueError("嵌入包布局改变")
            data = z.read(name)
            if name == "python314._pth":
                data = b"python314.zip\n.\n../engine\n"
            output(runtime / name, data)
    with ZipFile(files[1]) as z:
        for name in ["LICENSE.txt", "NOTICE.txt", "lib/net462/Microsoft.Web.WebView2.Core.dll",
                     "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
                     "runtimes/win-x64/native/WebView2Loader.dll"]:
            output(view / Path(name).name, z.read(name))


def engine(assets):
    # 严格使用发行清单。即使本机工作区另有工程、日志或密钥，也不能被打入资源。
    payload = (ROOT / "desktop/engine.txt").read_text(encoding="utf8").splitlines()
    for name in payload:
        path = ROOT / name
        if (path.resolve() != path.absolute() or not path.resolve().is_relative_to(ROOT)
                or Path(name).parts[0] not in ("src", "examples", "rules", "knowledge", "reports")
                or (path.suffix not in {".py", ".js", ".html", ".json", ".png"}
                    and name not in {"reports/astra/instruction.txt", "reports/astra/openai.txt"})):
            raise ValueError("未允许的资源 " + name)
        if name.startswith("reports/astra/"):
            # 题面和回答只允许已登记的公开原件。文件名吻合仍须验证内容。
            from src.studio.astra import read_record
            data = read_record(path.parent, path.name).encode("utf8")
        else:
            data = path.read_bytes()
        output(assets / "engine" / name, data)


def web(assets):
    target = assets / "web"
    for name in ["index.html", "app.css", "icons.js", "board.js", "practice.js", "app.js"]:
        output(target / name, (ROOT / "desktop/web" / name).read_bytes())
    for key, source in IMAGES.items():
        output(target / "images" / (key + ".png"), (ROOT / "reports" / (source + ".png")).read_bytes())
    data = catalog()
    data["library"] = topics()
    output(target / "catalog.json", json.dumps(data, ensure_ascii=False, allow_nan=False,
                                              separators=(",", ":")).encode("utf8"))


def compile_window(assets, qa):
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    sources = ROOT / "desktop"
    app = assets.parent / ("内部测试.exe" if qa else "智绘PCB.exe")
    args = [str(compiler), "/nologo", "/target:winexe", "/platform:x64", "/codepage:65001", "/optimize+",
            "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.Web.Extensions.dll",
            "/win32manifest:" + str(sources / "app.manifest"), "/win32icon:" + str(assets / "mentor.ico"),
            "/out:" + str(app)]
    args += ["/r:" + str(assets / "view" / ("Microsoft.Web.WebView2." + key + ".dll"))
             for key in ("Core", "WinForms")]
    args += [str(sources / (f + ".cs")) for f in ["Program", "Studio", "Session", "Chooser", "RecentTasks"]]
    if qa:
        args.extend(["/define:QUALITY_TEST", str(sources / "qa/Capture.cs")])
    # 固定文件名、页面长度和摘要随程序编译，前端只允许按用途请求同版文件。
    with TemporaryDirectory(prefix="mentor-guide-") as temp:
        binding = Path(temp) / "Book.cs"
        lines = ["internal static class Book { internal static BoundPage Find(string op) { switch(op) {"]
        for op, (name, page) in bound_pages().items():
            output(assets.parent / name, page)
            lines.append(f'case "{op}": return new BoundPage({json.dumps(name)}, {len(page)}, "{sha256(page).hexdigest()}");')
        lines.append("default: return null; } } }")
        binding.write_text("\n".join(lines), encoding="ascii")
        subprocess.run(args + [str(binding)], check=True)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deps", type=Path, default=ROOT / ".local/desktop-packages")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--qa", action="store_true", help="只用于开发机的独立界面测试，禁止分发")
    args = parser.parse_args()
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    assets = folder / "resources"
    assets.mkdir()
    components(args.deps, assets)
    engine(assets)
    icon(assets / "mentor.ico")
    app = compile_window(assets, args.qa)
    web(assets)
    output(folder / "先读我.txt", b"\xef\xbb\xbf" + (ROOT / "desktop/START.txt").read_bytes())
    print("构建成功", app)


if __name__ == "__main__":
    main()
