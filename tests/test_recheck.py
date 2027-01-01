import json
import statistics
import tempfile
import unittest
from pathlib import Path

from evolution.sample import Sample
from recheck import (grouped_points, midranks, rank_test, review, review_history,
                     review_locations, scenarios, spearman)


class RecheckTests(unittest.TestCase):
    def test_history_recounts_pairs_and_detects_a_duplicate(self):
        a, b = "src/flask/a.py", "src/flask/b.py"
        event = {"sha": "x", "seen_in": ["v2"],
                 "changes": [{"path": p} for p in (a, b, "tests/test_a.py")]}
        sample = Sample(("v1", "v2"), [event], {})
        activity = {
            "excluded": [],
            "periods": [{"start": "v1", "end": "v2", "commits": 1, "source": 1, "joint": 1}],
            "hotspots": [{"path": p, "commits": 1, "with_tests": 1} for p in (a, b)],
            "pairs": [{"left": a, "right": b, "commits": 1}],
            "sensitivity": {"widest": "x", "width": 2, "multi_commits": 1,
                            "pairs_at_least_3": 0, "remaining_pairs": 0, "remaining_at_least_3": 0},
        }
        files, stats = review_history(sample, activity)
        self.assertEqual(files[a] & files[b], {"x"})
        self.assertEqual(stats["joint"], 1)
        activity["pairs"] *= 2
        with self.assertRaisesRegex(ValueError, "共同修改"):
            review_history(sample, activity)

    def test_function_location_requires_correct_line_and_short_name(self):
        code = b"@t.overload\ndef f(x): ...\nasync def f(x): return x\n"
        sample = Sample(("v",), [], {"v": {"a.py": code}})
        row = {"tag": "v", "path": "a.py", "line": 3, "name": "f"}
        self.assertEqual(review_locations(sample, {"functions": [row]}), 1)
        for change in ({"line": 2}, {"name": "g"}):
            with self.assertRaisesRegex(ValueError, "函数名"):
                review_locations(sample, {"functions": [{**row, **change}]})

    def test_ties_and_opposite_order(self):
        values = (4, 1, 4, 4, 8)
        self.assertEqual(midranks(values), [3, 1, 3, 3, 5])
        self.assertEqual(spearman([(1, 9), (1, 9), (2, 6), (3, 4)]), -1.0)

    def test_undefined_rank_is_not_zero(self):
        self.assertIsNone(spearman([]))
        self.assertIsNone(spearman([(1, 2), (1, 3)]))
        self.assertIsNone(spearman([(1, 2), (4, 2)]))
        stats = rank_test({"a": (1, 1), "b": (2, 2)})
        self.assertEqual(stats["rho"], 1.0)
        self.assertIsNone(stats["omit_min"])

    def test_leave_one_out_recomputes_ranks(self):
        points = {"a": (1, 1), "b": (2, 3), "c": (3, 2)}
        stats = rank_test(points)
        self.assertEqual(stats["rho"], 0.5)
        self.assertEqual((stats["omit_min_path"], stats["omit_min"]), ("a", -1.0))
        self.assertEqual(stats["omit_max"], 1.0)

    def test_union_of_commits_and_pooled_function_median(self):
        files = {"old": {1, 2, 3}, "new": {3, 4}}
        scores = {"old": [1, 1, 2], "new": [9]}
        pairs = [("old", "new")]
        self.assertEqual(grouped_points(files, scores, pairs), {"old": (4, 9)})
        self.assertEqual(grouped_points(files, scores, pairs, statistics.median),
                         {"old": (4, 1.5)})
        self.assertEqual(files["old"], {1, 2, 3})
        self.assertEqual(scores["old"], [1, 1, 2])

    def test_old_file_without_functions_contributes_history_only(self):
        files = {"old": {1, 2}, "new": {3}, "other": {1}}
        scores = {"new": [4], "other": [5]}
        self.assertEqual(grouped_points(files, scores, [("old", "new")]),
                         {"old": (3, 4), "other": (1, 5)})

    def test_overlapping_groups_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "重叠"):
            grouped_points({}, {"a": [1]}, [("a", "b"), ("b", "c")])

    def test_each_subset_is_evaluated_once(self):
        pairs = [("a", "A"), ("b", "B"), ("c", "C")]
        scores = {k: [i + 1] for i, k in enumerate("abABC")}
        files = {k: {i} for i, k in enumerate("abcABC")}
        rows = scenarios(files, scores, pairs)
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({tuple(row["grouped"]) for row in rows}), 8)
        self.assertEqual([row["n"] for row in rows], [5, 4, 4, 5, 3, 4, 4, 3])

    def test_demo_missing_modules_and_wrong_sample_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            sample, report = folder / "input.zip", folder / "report.json"
            sample.write_bytes(b"wrong")
            for demo, missing, message in [(True, [], "完整"), (False, ["viewer"], "完整"),
                                           (False, [], "不对应")]:
                with self.subTest(demo=demo, missing=missing):
                    data = {"demo": demo, "missing": missing, "sample_sha256": "0" * 64}
                    report.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, message):
                        review(sample, report)
