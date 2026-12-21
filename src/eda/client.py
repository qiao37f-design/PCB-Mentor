"""官方 CLI 进程、会话所有权与隔离副本。只允许本次创建的隐藏窗口。"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime

HERE = Path(__file__).resolve().parent
DEFAULT = Path(os.getenv("LCEDA_PRO", r"D:\EDA-V4\lceda-pro\lceda-pro.exe"))


class Refusal(RuntimeError):
    """保留证据，中止本次操作。"""


def check(value, message):
    if not value:
        raise Refusal(message)


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def save(path, data):
    dst = Path(path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def fresh_dir(target):
    if not target:
        return Path(tempfile.mkdtemp(prefix="PCB-Mentor-")).resolve()
    root = Path(target).resolve()
    root.mkdir(parents=True, exist_ok=False)
    return root


def plain(path):
    p = Path(path).absolute()
    check(not any(k.is_symlink() or getattr(k, "is_junction", lambda: False)()
                  for k in [p, *p.parents]), "工程不能含符号链接或目录联接")
    return p.resolve(strict=True)


def manifest(directory):
    root = plain(directory)
    check(root.is_dir(), "需要独立的工程目录")
    result = {}
    for item in sorted(root.rglob("*")):
        p = plain(item)
        check(p.is_relative_to(root), "路径超出工程")
        if p.is_file():
            result[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    check(result, "空工程目录")
    return result


def clone(index, dest):
    """复制整个设计树，排除无关文件。原件只读，目录已存在时拒绝写入。"""
    p = plain(index)
    check(p.is_file() and p.suffix.lower() == ".eprj3", "需要 .eprj3 目录工程")
    before = manifest(p.parent)
    target = Path(dest).resolve()
    check(not target.is_relative_to(p.parent), "不能在源目录内创建候选")
    files = {n: v for n, v in before.items()
             if Path(n).suffix.lower() in {".eprj3", ".epcb2", ".esch2", ".ecfg", ".epan2"}}
    check([n for n in files if n.lower().endswith(".eprj3")] == [p.name], "索引不唯一")
    check(all(Path(n).suffix.lower() in {".txt", ".pdf", ".html", ".md"} for n in before.keys()-files.keys()),
          "存在未识别文件，避免遗漏依赖")
    target.mkdir(parents=True, exist_ok=False)
    for name in files:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p.parent / name, target / name)
    check(manifest(target) == files and manifest(p.parent) == before, "复制前后文件不一致")
    return target / p.name


def run_cli(exe, args, timeout=140):
    # 常驻进程可能继承管道。独立临时文件保证一次 CLI 结束后即可读取，不等待整个编辑器退出。
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.run([str(exe), *map(str, args)], stdout=out, stderr=err,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=timeout)
        out.seek(0)
        raw = out.read().decode("utf-8-sig")
    if "--help" in args:
        check(proc.returncode == 0 and raw.strip(), "CLI 帮助缺失")
        return raw
    check(raw.strip(), f"{args[0]} 没有 JSON 回执，退出码 {proc.returncode}")
    reply = json.loads(raw)
    if proc.returncode or reply.get("ok") is not True:
        raise Refusal(f"{args[0]} 失败 {str(reply.get('error'))[:550]}")
    return reply["value"]


def matches(row, path):
    if not row or row.get("headless") is not True:
        return False
    if path is None:
        return not row.get("path")
    return bool(row.get("path")) and Path(row["path"]).resolve() == path.resolve()


class Client:
    def __init__(self, output, exe=DEFAULT):
        self.exe = Path(exe).resolve()
        check(self.exe.name.lower() == "lceda-pro.exe" and self.exe.is_file(), "请指定官方 lceda-pro.exe")
        self.output = Path(output)
        self.events = []

    def call(self, *args):
        return run_cli(self.exe, args)

    def active(self):
        return {row["sessionId"]: row for row in self.call("session", "list") if row["status"] == "alive"}

    def record(self, **event):
        self.events.append(dict(at=now(), **event))
        with (self.output / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(self.events[-1], ensure_ascii=False) + "\n")

    def check_closed(self, src):
        state = self.call("doctor")
        if state["connected"]:
            check(state.get("versionMatch") is True, "版本不匹配")
            for row in self.active().values():
                if row.get("path"):
                    path=Path(row["path"]).resolve()
                    check(path not in {Path(src).resolve(),Path(src).resolve().parent}, "原工程仍在编辑器中打开")

    def prepare(self):
        """首次连接易受冷启动干扰，先在只读空窗口检查。一旦发出写请求，不会进入这里。"""
        if self.call("doctor")["connected"]:
            return
        for ordinal in range(2):
            try:
                with self.session() as win:
                    probe=win.step("env",budget=20000)
                    check(probe["offline"] and probe["empty"],"新会话不是全离线空白窗口")
                return
            except Refusal as exc:
                if ordinal:
                    raise
                if "BRIDGE_NOT_READY" in str(exc) and not self.events:
                    # 只读冷启动没有返回窗口标识时，绝不猜测或关闭已有窗口。
                    state=self.call("doctor")
                    check(state.get("connected") and state.get("versionMatch") and not self.active(),
                          "启动失败后存在未知会话或版本不匹配")
                    self.record(action="cold-bridge-not-ready",active=0)
                elif "REQUEST_TIMEOUT" in str(exc) and self.events and self.events[-1]["action"]=="close":
                    self.record(action="cold-read-timeout",closed=True)
                else:
                    raise

    @contextlib.contextmanager
    def session(self, index=None, *, write=False):
        doc = self.call("doctor")
        check(not doc["connected"] or doc.get("versionMatch") is True, "客户端和桥接版本不匹配")
        old = self.active() if doc["connected"] else {}
        args = ["open", "--headless", "true"]
        if index is not None:
            index = plain(index)
            check(index.is_relative_to(self.output.resolve()) and index.suffix.lower() == ".eprj3",
                  "只允许本轮隔离副本")
            check(not any(v.get("path") and Path(v["path"]).resolve() in {index,index.parent}
                          for v in old.values()), "副本正在使用")
            args.extend(["--path", index.as_posix()])
        new = self.call(*args)
        sid = new["sessionId"]
        check(sid and sid not in old and matches(new, index), "新会话身份不明")
        serial = hashlib.sha256(sid.encode()).hexdigest()[:12]
        win = Window(self, sid, index, write, serial)
        try:
            win.verify()
            state = self.call("doctor")
            for _ in range(5):
                if state.get("resultChannel"):
                    break
                time.sleep(0.5)
                state = self.call("doctor")
            check(all(state.get(k) is True for k in ("connected", "versionMatch", "resultChannel")),
                  "新会话的连接、版本或回传通道不可用")
            self.record(action="open", window=serial, bare=index is None, prior=len(old),
                        bridge=state["bridgeVersion"], write=write)
            yield win
        finally:
            win.verify()
            closed = self.call("session", "close", "--session", sid, "--destroy", "true")
            left = self.active()
            check(closed.get("status") == "closed" and sid not in left, "未确认隐藏会话关闭")
            self.record(action="close", window=serial, others_retained=len(set(left) & set(old)))

    def seed(self, projects):
        folder = plain(projects)
        name = "PM-" + uuid.uuid4().hex[:12]
        dest = folder / name / (name + ".eprj3")
        check(not dest.parent.exists(), "底稿名称冲突")
        self.record(action="seed-intent", name=name)
        with self.session(write=True) as win:
            check(win.step("env")["empty"], "不是空白窗口")
            result = win.step("new", name=name)
            check(result["created"] and result["name"] == name, "创建状态待核实")
        for _ in range(20):
            if dest.is_file():
                break
            time.sleep(.3)
        check(dest.is_file(), f"请核对客户端默认工程目录，已请求创建 {name}，不要重复执行")
        check(load(dest)["name"] == name, "底稿回读错误")
        self.check_closed(dest)
        # EDA 创建时可能附加正在使用的说明文档，仅复制并核验空白底稿的唯一索引。
        raw = plain(dest).read_bytes()
        check(not load(dest).get("boards"), "预期空白底稿")
        target = self.output / "design" / name / dest.name
        target.parent.mkdir(parents=True, exist_ok=False)
        with target.open("xb") as stream:
            stream.write(raw)
        check(target.read_bytes() == dest.read_bytes(), "底稿复制失败")
        self.record(action="seed", name=name, sha256=hashlib.sha256(raw).hexdigest())
        return target


READS = {"env", "lookup", "tree", "openSCH", "openPCB", "sch", "pcb", "probe", "pinInfo", "export",
         "view", "schematicView"}


class Window:
    def __init__(self, client, sid, index, writable, serial):
        self.cli, self.sid, self.index = client, sid, index
        self.write, self.serial = writable, serial
        self.context = {}
        self.uncertain = False

    def verify(self):
        row = self.cli.active().get(self.sid)
        check(matches(row, self.index) and row.get("origin") == "cli", "非本轮自建窗口，保留现场")

    def step(self, action, budget=115000, **kwargs):
        writing = action not in READS
        if writing:
            check(self.write and not self.uncertain, "禁止写入或重放状态未明的操作")
            self.verify()
            self.uncertain = True
        check(action not in {"new", "lookup", "env"} or self.index is None, "要求空白会话")
        check(action in {"new", "lookup", "env", "tree"} or self.context, "尚未确认图页与板卡")
        args = dict(action=action, context=self.context, data=kwargs)
        if self.index:
            args["expected"] = self.index.stem
        start = time.monotonic()
        received = False
        try:
            result = self.cli.call("invoke", "--session", self.sid, "--code-file",
                                   (HERE / "bridge.js").as_posix(), "--args",
                                   json.dumps(args, separators=(",", ":"), allow_nan=False),
                                   "--timeout", str(budget))
            check(isinstance(result, dict) and "error" not in result, f"{action} 回执不明确")
            if action != "tree":
                check(result.get("ready") is not False, "工程未就绪，不能将此结果用于决策")
            if writing:
                check(result.get("saved") is True, f"{action} 未确认保存")
                self.uncertain = False
            received = True
            return result
        finally:
            self.cli.record(action=action, window=self.serial, elapsed=round(time.monotonic()-start, 3),
                            received=received,unconfirmed=self.uncertain)

    def attach(self):
        for _ in range(15):
            tree = self.step("tree")
            if tree.get("ready") is True:
                self.context = tree["context"]
                return tree
            time.sleep(.55)
        raise Refusal("工程树未就绪，未执行写入")
