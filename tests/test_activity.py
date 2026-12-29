import unittest

from evolution.activity import analyze
from evolution.sample import Sample

TAGS = ("v1", "v2", "v3")
A, B, C = ("src/flask/" + name + ".py" for name in "abc")


def event(sha, *paths, seen=("v2", "v3")):
    return {"sha": sha, "seen_in": list(seen), "changes": [{"path": p} for p in paths]}


def result(*events):
    return analyze(Sample(TAGS, list(events), {}))


class HistoryTests(unittest.TestCase):
    def test_first_reachable_tag_and_side_branch(self):
        data = result(event("a", A), event("b", B, seen=("v3",)), event("c", C, seen=("v2",)))
        self.assertEqual([p["commits"] for p in data["periods"]], [1, 1])
        self.assertEqual(data["excluded"], ["c"])
        self.assertEqual([r["path"] for r in data["hotspots"]], [A, B])

    def test_source_test_and_non_code_are_separate(self):
        rows = result(event("1", "tests/demo.py"), event("2", "src/flaskx/a.py", "tests/x.py"),
                      event("3", A, "tests/readme.txt"), event("4", B, "tests/sub/test_b.py"),
                      event("5", "src/flask/a.pyi"))
        self.assertEqual(rows["periods"][0],
                         {"start": "v1", "end": "v2", "commits": 5, "source": 2, "joint": 1})
        self.assertEqual([r["with_tests"] for r in rows["hotspots"]], [0, 1])

    def test_repeated_paths_and_events_count_once(self):
        e = event("a", B, A, B, A)
        data = result(e, e, event("b", A, B))
        self.assertEqual(data["pairs"], [{"left": A, "right": B, "commits": 2}])
        self.assertEqual(data["periods"][0]["source"], 2)
        self.assertEqual(data["hotspots"][0]["commits"], 2)

    def test_conflicting_event_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "不一致"):
            result(event("a", A), event("a", B))

    def test_widest_change_affects_all_pairs_but_counts_remain_original(self):
        data = result(event("w", A, B, C), event("p", B, A), event("q", A, B))
        self.assertEqual([row["commits"] for row in data["pairs"]], [3, 1, 1])
        self.assertEqual(data["sensitivity"], {
            "multi_commits": 3, "pairs_at_least_3": 1, "widest": "w",
            "width": 3, "remaining_pairs": 1, "remaining_at_least_3": 0,
        })

    def test_ties_do_not_depend_on_input_order(self):
        a = event("1", A, B)
        b = event("2", B, C)
        self.assertEqual(result(a, b), result(b, a))
        self.assertEqual(result(b, a)["sensitivity"]["widest"], "1")

    def test_empty_intervals_still_have_rows(self):
        data = result()
        self.assertEqual([p["source"] for p in data["periods"]], [0, 0])
        self.assertEqual(data["pairs"], [])
        self.assertIsNone(data["sensitivity"]["widest"])
