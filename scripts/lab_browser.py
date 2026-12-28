"""用开发机既有 Chrome、Node.js 检查默认示例。测试进程只打开本轮生成的文件。"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eda.client import save
from src.lab.model import read
from src.lab.report import build


def main():
    folder = build(out=ROOT / "runs" / ("lab39-ui-" + uuid.uuid4().hex[:10]))
    page = folder / "index.html"
    qa = folder / "qa"
    cmd = ["node", str(ROOT / "src/lab/qa/browser.cjs"), str(page), str(qa)]
    proc = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, encoding="utf8", check=True, timeout=180)
    result = json.loads(proc.stdout)
    # 浏览器生成的低阻、短路数据由独立的 Python 算法读回，避免只测到了下载按钮。
    source = qa / "pcb-lab.json"
    loaded = read(source)
    replay = build(source, folder / "replay")
    data = json.loads((replay / "results.json").read_text(encoding="utf8"))
    if (loaded != data["inputs"] or data["line"]["port"]["gamma"] != -1 or
            data["supply"]["peak"]["both_ohm"] <= 100):
        raise ValueError("下载参数与复验结果不符")
    result["page_sha256"] = hashlib.sha256(page.read_bytes()).hexdigest()
    result["python_replay"] = True
    result["scope"] = "本机离线浏览器，理想模型，未读取实际工程或硬件"
    save(folder / "browser-check.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(folder.relative_to(ROOT))


if __name__ == "__main__":
    main()
