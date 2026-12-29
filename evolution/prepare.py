"""Export immutable Flask release inputs from an existing local Git repository."""

import argparse
import io
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .sample import PINS, checksum, encode, pack, read_sample


def git(repo: Path, *args: str, data=b"") -> bytes:
    command = ["git", "--no-replace-objects", "-C", str(repo), *args]
    result = subprocess.run(command, input=data, capture_output=True)
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or f"Git 无法执行 {args[0]}")
    return result.stdout


def history(repo: Path, pins: dict) -> list[dict]:
    base, *ends = pins.values()
    membership = {}
    for tag in list(pins)[1:]:
        ids = git(repo, "rev-list", "--no-merges", f"{base}..{pins[tag]}")
        for sha in ids.decode("ascii").splitlines():
            membership.setdefault(sha, []).append(tag)

    # Include side histories. The analysis decides which releases to compare.
    log = git(repo, "log", "--no-merges", "--no-renames", "--no-notes",
              "--no-show-signature", "--no-ext-diff", "--no-textconv",
              "--diff-algorithm=myers", "--format=%H %cs", "--numstat", "-z",
              *ends, "^" + base, "--")
    rows = {}
    current = None
    for part in log.split(b"\0"):
        if not part:
            continue
        if re.fullmatch(rb"[a-f0-9]{40} \d{4}-\d{2}-\d{2}", part):
            sha, day = part.decode("ascii").split()
            if sha not in membership or sha in rows:
                raise ValueError("提交集合不一致或存在重复记录")
            current = {"sha": sha, "day": day, "seen_in": membership[sha], "changes": []}
            rows[sha] = current
        else:
            if current is None:
                raise ValueError("文件变更缺少提交头")
            added, removed, path = part.lstrip(b"\n").split(b"\t", 2)
            current["changes"].append({
                "path": path.decode("utf-8"), "added": None if added == b"-" else int(added),
                "deleted": None if removed == b"-" else int(removed),
            })
    if rows.keys() != membership.keys():
        raise ValueError("变更记录与版本可达集合不一致")
    return [rows[key] for key in sorted(rows)]


def snapshot(repo: Path, sha: str) -> dict[str, bytes]:
    entries = git(repo, "ls-tree", "-rz", sha, "--", "src/flask/", "LICENSE.txt", "LICENSE.rst")
    paths = {}
    for line in entries.split(b"\0"):
        if not line:
            continue
        meta, name = line.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if mode in (b"100644", b"100755") and kind == b"blob" and (
                name.endswith(b".py") or name in (b"LICENSE.txt", b"LICENSE.rst")):
            paths[name.decode("utf-8")] = oid
    query = b"".join(oid + b"\n" for oid in paths.values())
    stream = io.BytesIO(git(repo, "cat-file", "--batch", data=query))
    files = {}
    for path, oid in paths.items():
        actual, kind, length = stream.readline().split()
        content = stream.read(int(length))
        if (actual != oid or kind != b"blob" or len(content) != int(length)
                or stream.read(1) != b"\n"):
            raise ValueError(f"无法核对源码对象 {path}")
        files[path] = content
    return files


def prepare(repo: Path, out: Path, pins=PINS):
    if os.path.lexists(out):
        raise ValueError(f"输出路径已存在，请另选文件名 {out}")
    if git(repo, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("采集需要完整仓库")
    for tag, sha in pins.items():
        actual = git(repo, "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}").decode().strip()
        if actual != sha:
            raise ValueError(f"标签 {tag} 与固定提交不一致")
    files = {"history.json": encode(history(repo, pins))}
    for tag, sha in pins.items():
        for name, data in snapshot(repo, sha).items():
            files[f"snapshots/{tag}/{name}"] = data

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        archive = Path(tmp) / "sample.zip"
        pack(archive, files, pins)
        sample = read_sample(archive, pins)
        archive.rename(out)
    return sample


def main(argv=None):
    parser = argparse.ArgumentParser(description="从本地 Flask 仓库采集可离线复核的样本")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/flask.zip"))
    args = parser.parse_args(argv)
    try:
        sample = prepare(args.repo, args.out)
        print(f"版本 {len(sample.tags)}，候选提交 {len(sample.history)}，"
              f"源码快照文件 {sum(map(len, sample.sources.values()))}")
        print(f"SHA-256 {checksum(args.out.read_bytes())}  {args.out}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"采集未完成，{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
