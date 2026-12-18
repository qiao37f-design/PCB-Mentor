"""完成只读自检。不要把活动窗口路径、端点和用户偏好写入报告。"""
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
from .client import check, run_cli, now


def version(cmd):
    path = shutil.which(cmd)
    if not path:
        return None
    return subprocess.check_output([path, "--version"], timeout=12, text=True).strip()


def audit(exe):
    exe = Path(exe).resolve()
    check(exe.name.lower() == "lceda-pro.exe" and exe.is_file(), "缺少官方客户端，请给出 --exe")
    env = dict(at=now(), system=platform.platform(), python=sys.version.split()[0],
               sqlite=sqlite3.sqlite_version, git=version("git"), node=version("node"),
               npm=version("npm"), on_path=bool(shutil.which("lceda-pro")))
    help_text = run_cli(exe, ["--help"])
    env["editor"] = re.search(r"(?:JLCEDA|EasyEDA) Pro ([\w.]+)", help_text)[1]
    state = run_cli(exe, ["doctor"])
    env["bridge"] = {k:state.get(k) for k in ("connected", "versionMatch", "bridgeVersion", "resultChannel")}
    check(not state["connected"] or state["versionMatch"], "桥接与 CLI 不匹配，停止操作")
    env["commands"] = {}
    for args, keys in [(("session","list"), ["session"]), (("open",), ["--headless","--path"]),
                       (("invoke",), ["--session","--args","--code-file","--timeout"]),
                       (("doc","api"), ["--class-name","--method-name"])]:
        page = run_cli(exe,[*args, "--help"])
        env["commands"][" ".join(args)] = all(x in page for x in keys)
    env["create"] = run_cli(exe, ["doc","api","--class-name","DMT_Project",
                                   "--method-name","createProject"])["title"]
    check(all(env["commands"].values()), "本机命令参数与当前适配器不一致")
    if state["connected"]:
        env["active"] = sum(a["status"]=="alive" for a in run_cli(exe,["session","list"]))
    env["status"] = ("已验证桥接版本，空闲通道需在新窗口中复查" if state["connected"]
                     else "客户端未连接，仅验证了静态命令。运行案例时由 open 创建隐藏窗口")
    return env
