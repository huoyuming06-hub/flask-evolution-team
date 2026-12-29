"""Portable inputs for the history and AST analyses. Never extract or run source."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

PROJECT = "pallets/flask"
PINS = {
    "2.0.0": "2f0c62f5e6e290843f03c1fa70817c7a3c7fd661",
    "2.1.0": "65b0eef303dfec6b7baa66ff34253e0285e1c3bf",
    "2.2.0": "b17bb9ed563ab2857c0db9a07ec4e6407404c7be",
    "2.3.0": "8728c3e4cd4e929a4327d917acd4b96c75f963d0",
    "3.0.0": "735a4701d6d5e848241e7d7535db898efb62d400",
    "3.1.0": "ab8149664182b662453a563161aa89013c806dc9",
}


@dataclass(frozen=True)
class Sample:
    tags: tuple[str, ...]
    history: list[dict]
    sources: dict[str, dict[str, bytes]]


def encode(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pack(target: Path, files: dict[str, bytes], pins=PINS):
    """Write in a fixed order with a fixed timestamp for reproducible archives."""
    manifest = {"format": 1, "project": PROJECT, "tags": list(pins), "pins": pins,
                "sha256": {name: checksum(data) for name, data in files.items()}}
    with ZipFile(target, "x") as archive:
        for name, data in sorted({**files, "manifest.json": encode(manifest)}.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=6)


def read_sample(path: Path, pins=PINS) -> Sample:
    try:
        with ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or "manifest.json" not in names:
                raise ValueError("样本清单缺失或含重复文件名")
            if sum(item.file_size for item in archive.infolist()) > 64 * 1024 * 1024:
                raise ValueError("样本超过 64 MiB 的读取限制")
            manifest = json.loads(archive.read("manifest.json"))
            if (manifest["format"] != 1 or manifest["project"] != PROJECT or
                    manifest["tags"] != list(pins) or manifest["pins"] != pins):
                raise ValueError("样本格式或版本与采集配置不符")
            expected = manifest["sha256"]
            if set(names) != set(expected) | {"manifest.json"}:
                raise ValueError("样本文件与清单不一致")
            files = {}
            for name, digest in expected.items():
                data = archive.read(name)
                if checksum(data) != digest:
                    raise ValueError(f"内容校验失败 {name}")
                files[name] = data
        history = json.loads(files["history.json"])
        if not isinstance(history, list):
            raise ValueError("提交记录应为列表")
        seen = set()
        tags = tuple(pins)
        for event in history:
            sha = event["sha"]
            membership = event["seen_in"]
            if (not re.fullmatch("[0-9a-f]{40}", sha) or sha in seen or
                    not membership or membership != [t for t in tags[1:] if t in membership]):
                raise ValueError("提交编号或可达版本列表无效")
            seen.add(sha)
            if not isinstance(event["changes"], list) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", event["day"]):
                raise ValueError("提交日期或文件变更列表无效")
            for change in event["changes"]:
                if not isinstance(change["path"], str) or not change["path"]:
                    raise ValueError("记录中缺少文件路径")
                nums = (change["added"], change["deleted"])
                if nums != (None, None) and not all(type(n) is int and n >= 0 for n in nums):
                    raise ValueError("增删行数应同时为空或非负整数")
        sources = {}
        for tag in tags:
            prefix = f"snapshots/{tag}/"
            sources[tag] = {key[len(prefix):]: data for key, data in files.items()
                            if key.startswith(prefix + "src/flask/") and key.endswith(".py")}
            if not sources[tag] or not any(prefix + name in files for name in ("LICENSE.txt", "LICENSE.rst")):
                raise ValueError(f"版本 {tag} 的源码或许可文件缺失")
        return Sample(tags, history, sources)
    except (BadZipFile, KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
        raise ValueError("样本压缩包或数据结构无效") from exc
