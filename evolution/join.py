"""Compare whole-period file activity with the last release's maximum score."""

from collections import defaultdict
from statistics import correlation


def ranks(values):
    positions = defaultdict(list)
    for index, value in enumerate(sorted(values), 1):
        positions[value].append(index)
    midrank = {value: (ids[0] + ids[-1]) / 2 for value, ids in positions.items()}
    return [midrank[value] for value in values]


def relate(activity, structure, tag):
    touched = {row["path"]: row["commits"] for row in activity["hotspots"]}
    scores = defaultdict(list)
    for fn in structure["functions"]:
        if fn["tag"] == tag:
            scores[fn["path"]].append(fn["score"])
    files = [{"path": path, "commits": touched.get(path, 0), "functions": len(scores[path]),
              "maximum": max(scores[path], default=None)}
             for path in sorted(touched.keys() | scores.keys())]
    eligible = [row for row in files if row["maximum"] is not None]
    x = [row["commits"] for row in eligible]
    y = [row["maximum"] for row in eligible]
    rho = None
    if len(set(x)) > 1 and len(set(y)) > 1:
        rho = round(correlation(ranks(x), ranks(y)), 6)
    return {"tag": tag, "n": len(x), "rho": rho, "files": files}
