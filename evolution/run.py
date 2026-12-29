"""Run the available analyses against one sample and validate their handoff."""

import argparse
import json
import os
import sys
from collections import Counter
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from .join import relate
from .sample import PROJECT, checksum, read_sample

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo.json"


def module(name):
    full = f"evolution.{name}"
    return import_module(full) if find_spec(full) is not None else None


def ensure(valid, message):
    if not valid:
        raise ValueError(message)


def integer(number, minimum=0):
    return type(number) is int and number >= minimum


def source_path(path):
    return isinstance(path, str) and path.startswith("src/flask/") and path.endswith(".py")


def check_activity(data, tags):
    periods = data["periods"]
    ensure(all(isinstance(data[k], list) for k in ("periods", "hotspots", "pairs")),
           "activity 的三组结果均应为列表")
    ensure([(p["start"], p["end"]) for p in periods] == list(zip(tags, tags[1:])),
           "activity.periods 需要按相邻版本顺序排列")
    for p in periods:
        counts = [p[k] for k in ("joint", "source", "commits")]
        ensure(all(integer(n) for n in counts) and counts == sorted(counts),
               "区间计数须满足 0 ≤ 同改 ≤ 源码 ≤ 提交")
    paths = set()
    for row in data["hotspots"]:
        path = row["path"]
        ensure(source_path(path) and path not in paths and integer(row["commits"], 1),
               "activity.hotspots 需要唯一源码路径和正整数提交数")
        paths.add(path)
    pairs = set()
    for row in data["pairs"]:
        left, right = row["left"], row["right"]
        ensure(left in paths and right in paths and left < right and
               (left, right) not in pairs and integer(row["commits"], 1),
               "activity.pairs 中的路径对或计数无效")
        pairs.add((left, right))


def check_structure(data, tags):
    versions = data["versions"]
    ensure(all(isinstance(data[k], list) for k in ("versions", "functions", "moves")),
           "structure 的三组结果均应为列表")
    ensure([v["tag"] for v in versions] == list(tags), "structure.versions 需要与样本版本一致")
    counts, high, locations = Counter(), Counter(), set()
    for row in data["functions"]:
        tag = row["tag"]
        ensure(tag in tags and source_path(row["path"]) and isinstance(row["name"], str)
               and row["name"].strip() and integer(row["line"], 1) and integer(row["score"], 1),
               "structure.functions 中的版本、位置或分值无效")
        counts[tag] += 1
        high[tag] += row["score"] >= 10
        locations.add((tag, row["path"], row["name"], row["line"], row["score"]))
    for v in versions:
        tag = v["tag"]
        ensure(integer(v["functions"]) and integer(v["high"]) and
               (v["functions"], v["high"]) == (counts[tag], high[tag]),
               f"{tag} 的函数总数或高分函数数与明细不一致")
    for row in data["moves"]:
        ensure((row["start"], row["end"]) in zip(tags, tags[1:]) and
               row["from_path"] != row["to_path"], "迁移候选应跨路径、相邻版本")
        for tag, side in ((row["start"], "from"), (row["end"], "to")):
            ensure((tag, row[side + "_path"], row[side + "_name"], row[side + "_line"],
                    row["score"]) in locations, "迁移候选无法定位至函数明细")


def run(path: Path | None, out: Path, require_all=False):
    ensure(not os.path.lexists(out), f"输出目录已存在，请另选目录 {out}")
    if path is None:
        ensure(not require_all, "演示数据不能用于最终验收")
        report = json.loads(DEMO.read_text(encoding="utf-8"))
        ensure(report["demo"] is True, "演示数据缺少标记")
    else:
        sample = read_sample(path)
        report = {"demo": False, "project": PROJECT, "tags": list(sample.tags),
                  "sample_sha256": checksum(path.read_bytes()),
                  "candidates": len(sample.history),
                  "snapshot_files": sum(map(len, sample.sources.values()))}
    pending = []
    for name, validate in (("activity", check_activity), ("structure", check_structure)):
        if path is not None:
            analysis = module(name)
            if analysis is None:
                pending.append(name)
                report[name] = None
                continue
            report[name] = analysis.analyze(sample)
        validate(report[name], report["tags"])

    if not pending:
        report["comparison"] = relate(report["activity"], report["structure"], report["tags"][-1])
    viewer = module("viewer")
    if viewer is None:
        pending.append("viewer")
    if require_all and pending:
        raise ValueError("尚未接入 " + ", ".join(pending))
    report["missing"] = pending
    output = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    html = None
    if not pending:
        html = viewer.render(report)
        ensure(isinstance(html, str) and "<html" in html.lower() and "</html>" in html.lower(),
               "viewer.render 应返回完整 HTML 文档")

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        (stage / "report.json").write_text(output, encoding="utf-8", newline="\n")
        if html is not None:
            (stage / "index.html").write_text(html, encoding="utf-8", newline="\n")
        stage.rename(out)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="联合运行 Flask 演化分析模块")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sample", type=Path, help="由 evolution.prepare 生成的 ZIP 文件")
    source.add_argument("--demo", action="store_true", help="用演示数据独立调试页面")
    parser.add_argument("--out", required=True, type=Path, help="新的输出目录")
    parser.add_argument("--require-all", action="store_true", help="要求三个模块均可运行")
    args = parser.parse_args(argv)
    try:
        report = run(args.sample, args.out, args.require_all)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError) as exc:
        print(f"运行未完成，{exc}", file=sys.stderr)
        return 2
    print(report["project"], "→".join(report["tags"]))
    if not report["demo"]:
        print(f"候选提交 {report['candidates']}，源码快照文件 {report['snapshot_files']}")
    if "comparison" in report:
        stats = report["comparison"]
        print(f"可比较路径 {stats['n']}，Spearman {stats['rho']}")
    print(args.out / "report.json")
    if report["missing"]:
        print("待接入", ", ".join(report["missing"]))
    else:
        print(args.out / "index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
