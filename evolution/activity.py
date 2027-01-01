"""Partition non-merge commits, count file activity and inspect co-changes."""

from collections import Counter
from itertools import combinations


def select_events(sample):
    """Keep the final release's ancestors and assign each to its first release."""
    final = sample.tags[-1]
    unique = {}
    for event in sample.history:
        sha = event["sha"]
        if sha in unique and unique[sha] != event:
            raise ValueError(f"同一提交的两条记录不一致 {sha}")
        unique[sha] = event
    for sha in sorted(unique):
        event = unique[sha]
        reachable = set(event["seen_in"])
        end = next((t for t in sample.tags[1:] if t in reachable), None) if final in reachable else None
        yield end, event


def files_in(event):
    """Paths within a commit are sets. A file contributes at most once."""
    paths = {change["path"] for change in event["changes"] if change["path"].endswith(".py")}
    sources = sorted(p for p in paths if p.startswith("src/flask/"))
    tests = any(p.startswith("tests/") for p in paths)
    return sources, tests


def analyze(sample):
    periods = {end: {"start": start, "end": end, "commits": 0, "source": 0, "joint": 0}
               for start, end in zip(sample.tags, sample.tags[1:])}
    touches, tested, pairs = Counter(), Counter(), Counter()
    excluded, multi = [], []
    for end, event in select_events(sample):
        if end is None:
            excluded.append(event["sha"])
            continue
        p = periods[end]
        p["commits"] += 1
        sources, has_test = files_in(event)
        if not sources:
            continue
        p["source"] += 1
        touches.update(sources)
        if has_test:
            p["joint"] += 1
            tested.update(sources)
        if len(sources) > 1:
            multi.append((event["sha"], sources))
            pairs.update(combinations(sources, 2))

    hotspots = [{"path": path, "commits": touches[path], "with_tests": tested[path]}
                for path in sorted(touches, key=lambda k: (-touches[k], k))]
    pair_rows = [{"left": a, "right": b, "commits": pairs[a, b]}
                 for a, b in sorted(pairs, key=lambda k: (-pairs[k], k))]
    return {"periods": list(periods.values()), "hotspots": hotspots, "pairs": pair_rows,
            "excluded": excluded, "sensitivity": sensitivity(pairs, multi)}


def sensitivity(pairs, multi):
    """Recount after omitting one widest commit. Resolve ties by commit ID."""
    baseline = {"multi_commits": len(multi), "pairs_at_least_3": sum(n >= 3 for n in pairs.values())}
    if not multi:
        return {**baseline, "widest": None, "remaining_pairs": 0, "remaining_at_least_3": 0}
    sha, paths = min(multi, key=lambda item: (-len(item[1]), item[0]))
    reduced = pairs.copy()
    reduced.subtract(combinations(paths, 2))
    return {**baseline, "widest": sha, "width": len(paths),
            "remaining_pairs": sum(n > 0 for n in reduced.values()),
            "remaining_at_least_3": sum(n >= 3 for n in reduced.values())}
