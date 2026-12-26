"""从已有读数做全套本地复验，缺少证据时退出。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HOME=Path(__file__).resolve().parents[1]
GROUPS={"case01","case02","case03","case04","model","learning"}


def checked_page(folder):
    summary=folder/"summary.json"
    page=folder/"index.html"
    # 这里只能读取正式流程的输出。缺失、空内容和不完整结果都不能由启动脚本补齐。
    data=json.loads(summary.read_text(encoding="utf8"))
    tests=data.get("tests") if isinstance(data,dict) else None
    if not (isinstance(tests,dict) and set(tests)==GROUPS
            and data.get("ok") is True and data.get("passed")==data.get("total")==len(GROUPS)
            and data.get("external_calls")==0 and all(isinstance(row,dict) and row.get("passed") is True
            and isinstance(row.get("result"),dict) and row["result"] for row in tests.values())):
        raise ValueError("复算结果不全或存在未通过的项目")
    content=page.read_text(encoding="utf8")
    if not (content.startswith("<!DOCTYPE html>") and content.rstrip().endswith("</html>")
            and all(f'id="case{i}"' in content for i in range(1,5)) and 'id="log"' in content):
        raise ValueError("页面内容缺失")
    return page


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--open",action="store_true",help="在本人电脑上打开生成的本地页面")
    args=p.parse_args()
    if sys.version_info<(3,12):
        raise ValueError("请使用 Python 3.12 或更高版本")
    runs=HOME/"runs"
    if runs.is_symlink() or runs.is_junction():
        raise ValueError("输出目录不能为链接")
    runs.mkdir(exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix=datetime.now().strftime("verify-%Y%m%d-%H%M%S-"),dir=runs))
    print("本次独立目录",folder,flush=True)
    cmd=[sys.executable,"-X","utf8"]
    tests=subprocess.run(cmd+["-m","unittest","discover","-s","tests"],cwd=HOME,
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf8")
    with (folder/"tests.txt").open("x",encoding="utf8") as f:
        f.write(tests.stdout)
    print(tests.stdout,flush=True)
    if tests.returncode or "Ran 0 tests" in tests.stdout or "Ran " not in tests.stdout:
        raise ValueError("自动化测试失败或未收集到用例")
    out=folder/"final"
    subprocess.run(cmd+["mentor.py","--out",str(out),"verify"],cwd=HOME,check=True)
    page=checked_page(out)
    print("验收页面",page,flush=True)
    if args.open:
        if sys.platform!="win32":
            raise ValueError("仅 Windows 支持自动打开页面，请使用上方路径")
        os.startfile(str(page))


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError,subprocess.CalledProcessError) as err:
        print("停止验收，保留已生成的输出。",err,file=sys.stderr)
        sys.exit(2)
