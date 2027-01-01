"""Audit the fixed Flask sample and compare alternative file groupings offline.

The CLI shares only the input reader with the analysis. It never imports or
executes the Flask source files. It writes the extra results to standard output.
"""

import argparse
import ast
import hashlib
import json
import statistics as st
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from evolution.sample import PROJECT, read_sample


def require(ok, what):
    if not ok:
        raise ValueError("核对失败，" + what)


def midranks(values):
    """Average the first and last possible rank for a tied observation."""
    return [sum(y < x for y in values) + (1 + values.count(x)) / 2 for x in values]


def spearman(points):
    pairs = list(points)
    if len(pairs) < 2:
        return None
    x, y = zip(*pairs)
    if len(set(x)) < 2 or len(set(y)) < 2:
        return None
    if sys.version_info >= (3, 12):
        value = st.correlation(x, y, method="ranked")
    else:
        value = st.correlation(midranks(x), midranks(y))
    return round(value, 6)


def rank_test(points):
    """Re-rank after removing each observation in turn, keeping tied values."""
    omitted = {}
    for path in sorted(points):
        rho = spearman(v for k, v in points.items() if k != path)
        if rho is not None:
            omitted[path] = rho
    low = min(omitted, key=omitted.get, default=None)
    high = max(omitted, key=omitted.get, default=None)
    return {"n": len(points), "rho": spearman(points.values()),
            "omit_min": omitted.get(low), "omit_max": omitted.get(high),
            "omit_min_path": low, "omit_max_path": high}


def grouped_points(files, scores, pairs, metric=max):
    """Take a union of commit IDs but pool all functions for the score metric."""
    points = {p: (len(files.get(p, ())), metric(values))
              for p, values in scores.items() if values}
    used = set()
    for a, b in pairs:
        require(a != b and not used.intersection((a, b)), "路径对必须互不重叠")
        used.update((a, b))
        values = [*scores.get(a, ()), *scores.get(b, ())]
        require(values, "路径对缺少末版函数")
        points.pop(a, None)
        points.pop(b, None)
        points[a] = (len(files.get(a, set()) | files.get(b, set())), metric(values))
    return points


def scenarios(files, scores, pairs):
    """All combinations of the three disjoint Sans-IO splits in this study."""
    require(len(pairs) <= 3, "本实验只比较三个文件的拆分")
    rows = []
    for size in range(len(pairs) + 1):
        for subset in combinations(sorted(pairs), size):
            peak = grouped_points(files, scores, subset)
            typical = grouped_points(files, scores, subset, st.median)
            rows.append({"grouped": [a for a, b in subset], "n": len(peak),
                         "rho_max": spearman(peak.values()),
                         "rho_median": spearman(typical.values())})
    return rows


def review_history(sample, activity):
    """Invert the commit-to-files mapping and intersect sets for every pair."""
    tags = sample.tags
    ids = {t: {e["sha"] for e in sample.history if t in e["seen_in"]} for t in tags}
    end = ids[tags[-1]]
    files, tests, changes = defaultdict(set), set(), {}
    for e in sample.history:
        sha = e["sha"]
        if sha not in end:
            continue
        paths = {f["path"] for f in e["changes"] if f["path"].endswith(".py")}
        if any(p.startswith("tests/") for p in paths):
            tests.add(sha)
        sources = {p for p in paths if p.startswith("src/flask/")}
        if sources:
            changes[sha] = sources
        for path in sources:
            files[path].add(sha)

    assigned, direct, periods = set(), [], []
    for a, b in zip(tags, tags[1:]):
        direct.append(len(ids[b] - ids[a]))
        chosen = (ids[b] & end) - assigned
        assigned.update(chosen)
        periods.append({"start": a, "end": b, "commits": len(chosen),
                        "source": len(chosen & changes.keys()),
                        "joint": len(chosen & changes.keys() & tests)})
    excluded = {e["sha"] for e in sample.history} - end
    require(sorted(excluded) == activity["excluded"], "排除记录")
    require(assigned == end and periods == activity["periods"], "区间和同改")
    hotspots = [{"path": p, "commits": len(v), "with_tests": len(v & tests)}
                for p, v in sorted(files.items(), key=lambda r: (-len(r[1]), r[0]))]
    require(hotspots == activity["hotspots"], "热点路径和同改次数")
    pairs = {(a, b): len(files[a] & files[b]) for a, b in combinations(sorted(files), 2)
             if files[a] & files[b]}
    observed = {(r["left"], r["right"]): r["commits"] for r in activity["pairs"]}
    require(pairs == observed and len(pairs) == len(activity["pairs"]), "共同修改组合")
    widest = min(changes, key=lambda key: (-len(changes[key]), key))
    fewer = [len((files[a] & files[b]) - {widest}) for a, b in pairs]
    sensitivity = {"widest": widest, "width": len(changes[widest]),
                   "multi_commits": sum(len(s) > 1 for s in changes.values()),
                   "pairs_at_least_3": sum(n >= 3 for n in pairs.values()),
                   "remaining_pairs": sum(v >= 1 for v in fewer),
                   "remaining_at_least_3": sum(v >= 3 for v in fewer)}
    require(sensitivity == activity["sensitivity"], "剔除最大范围改动")
    return files, {"adjacent_raw": direct, "final_commits": len(assigned),
                   "source": len(changes), "joint": len(tests & changes.keys()),
                   "pairs": len(pairs), "remove_widest": sensitivity}


def review_locations(sample, structure):
    """Check locations independently. Scoring rules are tested in test_structure."""
    found = Counter()
    for tag, sources in sample.sources.items():
        for path, source in sources.items():
            for fn in ast.walk(ast.parse(source)):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                decorators = [ast.unparse(deco).split(".")[-1] for deco in fn.decorator_list]
                if "overload" not in decorators:
                    found[tag, path, fn.lineno, fn.name] += 1
    indexed = Counter((r["tag"], r["path"], r["line"], r["name"].split(".")[-1])
                      for r in structure["functions"])
    require(indexed == found, "函数名、行号和记录数")
    return sum(found.values())


def review(sample_path, report_path):
    result = json.loads(report_path.read_text(encoding="utf-8"))
    require(result["demo"] is False and result["missing"] == [], "需要完整的真实分析结果")
    require(hashlib.sha256(sample_path.read_bytes()).hexdigest() == result["sample_sha256"],
            "样本与报告不对应")
    sample = read_sample(sample_path)
    require(result["project"] == PROJECT and list(sample.tags) == result["tags"]
            and len(sample.history) == result["candidates"]
            and sum(map(len, sample.sources.values())) == result["snapshot_files"], "样本范围")
    files, report = review_history(sample, result["activity"])
    structure = result["structure"]
    report["locations"] = review_locations(sample, structure)
    scores = defaultdict(list)
    for row in structure["functions"]:
        if row["tag"] == sample.tags[-1]:
            scores[row["path"]].append(row["score"])
    raw = grouped_points(files, scores, [])
    comparison = result["comparison"]
    by_path = rank_test(raw)
    require(comparison["tag"] == sample.tags[-1] and comparison["n"] == len(raw)
            and comparison["rho"] == by_path["rho"], "文件秩相关")
    expected = [{"path": p, "commits": len(files.get(p, ())),
                 "functions": len(scores.get(p, ())), "maximum": max(scores.get(p, ()), default=None)}
                for p in sorted(files.keys() | scores.keys())]
    require(comparison["files"] == expected, "末版文件明细")

    # Hold the set of releases and measured functions fixed. Vary only the
    # grouping of three paths for which the analysis found migration candidates.
    moves = Counter((r["from_path"], r["to_path"]) for r in structure["moves"])
    allowed = {"src/flask/" + f for f in ("app.py", "blueprints.py", "scaffold.py")}
    require({a for a, b in moves} == allowed and
            all(b == a.replace("src/flask/", "src/flask/sansio/") for a, b in moves),
            "报告中的迁移路径与本研究的三对路径不一致")
    details = []
    for (a, b), n in sorted(moves.items()):
        details.append({"old": a, "new": b, "moves": n, "old_commits": len(files[a]),
                        "new_commits": len(files[b]), "both": len(files[a] & files[b]),
                        "unique": len(files[a] | files[b]),
                        "maximum": max([*scores.get(a, ()), *scores.get(b, ())])})
    report.update(by_path=by_path, migration_pairs=details,
                  grouped=rank_test(grouped_points(files, scores, sorted(moves))),
                  scenarios=scenarios(files, scores, moves))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="核对 Flask 报告并比较路径归组与分值统计方法")
    parser.add_argument("--sample", type=Path, default=Path("data/flask.zip"))
    parser.add_argument("--report", type=Path, default=Path("outputs/run1/report.json"))
    args = parser.parse_args(argv)
    try:
        print(json.dumps(review(args.sample, args.report), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, IndexError, AttributeError) as exc:
        print(f"复核未完成，{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
