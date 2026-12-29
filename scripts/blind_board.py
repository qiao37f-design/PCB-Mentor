"""本机盲画登记、收据封存与封存后对照。没有网络或编辑器调用。"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import dist, fsum, isfinite
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eda.client import Refusal, check, plain, save

RUNS = ROOT / "runs"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _digest(data):
    return sha256(data).hexdigest()


def _unique(items):
    check(len(dict(items)) == len(items), "JSON 字段重复")
    return dict(items)


def _parse(data):
    obj = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)
    check(isinstance(obj, dict), "应为 JSON 对象")
    json.dumps(obj, allow_nan=False)
    return obj


def _local(path, *, new=False):
    # 在查询文件系统前排除 UNC、父级跳转和 Windows 备用数据流。
    p = Path(path)
    check(not str(path).startswith(("//", "\\\\")) and ".." not in p.parts
          and not any(":" in s for s in p.parts if s != p.anchor), "只接受本地 runs 内的路径")
    p = p if p.is_absolute() else ROOT / p
    check(p != RUNS and p.is_relative_to(RUNS) and plain(RUNS) == RUNS, "路径必须在本机项目 runs 子目录内")
    if new:
        check(plain(p.parent) == p.parent and not p.exists() and not p.is_symlink(),
              "输出须为现有目录下的新目录")
    else:
        check(plain(p) == p and (not p.is_file() or p.stat().st_nlink == 1), "禁止链接或非独立文件")
    return p


def _bytes(path):
    p = _local(path)
    check(p.is_file(), "需要独立文件")
    return p.read_bytes()


def _json(path):
    return _parse(_bytes(path))


def _url(value):
    check(isinstance(value, str) and not any(c.isspace() for c in value), "网址格式不符")
    u = urlsplit(value)
    check(u.scheme == "https" and u.hostname and not u.username and not u.password
          and not u.query and not u.fragment, "只登记无凭据、查询串或片段的公开 HTTPS 网址")


def _brief(data):
    fields = {"title", "objective", "layers", "sources", "constraints", "allowed_inputs", "criteria"}
    check(fields <= set(data) <= fields | {"inputs"}, "任务书字段缺失或未登记")
    check(type(data["layers"]) is int and 4 <= data["layers"] <= 8, "任务仅限 4 至 8 层")
    for key in ("constraints", "allowed_inputs", "criteria", "sources", "inputs"):
        values = data.get(key, [])
        check(isinstance(values, list) and (values or key in ("sources", "inputs"))
              and all(isinstance(v, str) and v.strip() for v in values) and len(set(values)) == len(values),
              "任务列表无效 " + key)
    check(all(isinstance(data[k], str) and data[k].strip() for k in ("title", "objective")), "请明确任务目标")
    for url in data["sources"]:
        _url(url)
    for value in data.get("inputs", []):
        check(not Path(value).anchor and Path(value).parts[0] == "runs", "输入文件用 runs 开头的相对路径")


def _write_record(folder, name, record):
    target = folder / (name + ".json")
    save(target, record)
    fingerprint = _digest(_bytes(target))
    with (folder / (name + ".sha256")).open("xb") as f:
        f.write((fingerprint + "\n").encode("ascii"))
    return fingerprint


def _record(folder, name, expected=None):
    data = _bytes(folder / (name + ".json"))
    fingerprint = _digest(data)
    check(_bytes(folder / (name + ".sha256")).strip() == fingerprint.encode()
          and (expected is None or fingerprint == expected), "登记或封存摘要不符")
    return _parse(data), fingerprint


def register(brief, out):
    data = _json(brief)
    _brief(data)
    inputs = {p: _digest(_bytes(p)) for p in data.get("inputs", [])}
    folder = _local(out, new=True)
    folder.mkdir()
    record = dict(schema=1, registered_at=_now(), brief=data, inputs=inputs,
                  location=_digest(folder.relative_to(ROOT).as_posix().encode()))
    fingerprint = _write_record(folder, "registration", record)
    return dict(registration_sha256=fingerprint, registered_at=record["registered_at"], layers=data["layers"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    register_cmd = commands.add_parser("register", allow_abbrev=False)
    register_cmd.add_argument("--brief", required=True)
    register_cmd.add_argument("--out", required=True)
    args = vars(parser.parse_args())
    try:
        result = {"register": register}[args.pop("action")](**args)
    except (Refusal, OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        parser.error(str(exc) if isinstance(exc, Refusal) else "输入或回执无效，请核对本机文件。")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
