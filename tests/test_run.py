"""Exercise the shared interfaces without requiring any teammate's checkout."""

import io
import json
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from evolution import run
from evolution.join import ranks, relate
from evolution.sample import Sample


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "中文 路径"
        self.out = self.root / "result"
        self.demo = json.loads(run.DEMO.read_text(encoding="utf-8"))
        self.sample = Sample(tuple(self.demo["tags"]), [], {})
        self.available = {}
        self.enterContext(patch.object(run, "module", side_effect=self.available.get))
        self.enterContext(patch.object(run, "read_sample", return_value=self.sample))

    def enable(self, *names):
        for name in names:
            self.available[name] = SimpleNamespace(analyze=lambda sample, n=name: self.demo[n])

    def test_partial_run_accepts_one_analysis(self):
        self.enable("activity")
        result = run.run(run.DEMO, self.out)
        self.assertEqual(result["missing"], ["structure", "viewer"])
        self.assertEqual(result["activity"], self.demo["activity"])
        self.assertIsNone(result["structure"])
        self.assertEqual(json.loads((self.out / "report.json").read_text(encoding="utf-8")), result)
        self.assertFalse((self.out / "index.html").exists())

    def test_require_all_does_not_publish_partial_results(self):
        errors = io.StringIO()
        with redirect_stderr(errors):
            code = run.main(["--sample", str(run.DEMO), "--out", str(self.out), "--require-all"])
        self.assertEqual(code, 2)
        self.assertIn("activity, structure, viewer", errors.getvalue())
        self.assertFalse(self.out.exists())

    def test_demo_cannot_be_used_for_acceptance(self):
        with self.assertRaisesRegex(ValueError, "演示数据"):
            run.run(None, self.out, True)

    def test_viewer_can_work_on_its_own(self):
        self.available["viewer"] = SimpleNamespace(render=lambda data: "<html>演示</html>")
        result = run.run(None, self.out)
        self.assertTrue(result["demo"])
        self.assertEqual(result["missing"], [])
        self.assertTrue((self.out / "index.html").exists())
        with self.assertRaisesRegex(ValueError, "已存在"):
            run.run(None, self.out)

    def test_join_and_render(self):
        self.enable("activity", "structure")
        self.available["viewer"] = SimpleNamespace(render=lambda data: f"<html>{data['comparison']['n']}</html>")
        result = run.run(run.DEMO, self.out, True)
        self.assertEqual(result["comparison"]["rho"], -1)
        self.assertEqual((self.out / "index.html").read_text(encoding="utf-8"), "<html>2</html>")

    def test_bad_period_or_pair_is_reported(self):
        data = self.demo["activity"]
        for field, value in [("joint", 9), ("commits", True), ("source", -1)]:
            with self.subTest(field=field), patch.dict(data["periods"][0], {field: value}):
                with self.assertRaisesRegex(ValueError, "区间"):
                    run.check_activity(data, self.demo["tags"])
        data["pairs"].append(data["pairs"][0])
        with self.assertRaisesRegex(ValueError, "pairs"):
            run.check_activity(data, self.demo["tags"])

    def test_bad_totals_and_missing_function_are_reported(self):
        data = self.demo["structure"]
        with patch.dict(data["versions"][0], {"high": 3}):
            with self.assertRaisesRegex(ValueError, "明细"):
                run.check_structure(data, self.demo["tags"])
        data["moves"][0]["to_line"] = 999
        with self.assertRaisesRegex(ValueError, "定位"):
            run.check_structure(data, self.demo["tags"])

    def test_bad_html_leaves_no_result(self):
        self.available["viewer"] = SimpleNamespace(render=lambda data: "")
        with self.assertRaisesRegex(ValueError, "HTML"):
            run.run(None, self.out)
        self.assertFalse(self.out.exists())

    def test_tied_ranks_and_constant_column(self):
        self.assertEqual(ranks([5, 7, 5, 3]), [2.5, 4, 2.5, 1])
        result = relate({"hotspots": []}, self.demo["structure"], "v3")
        self.assertIsNone(result["rho"])
        self.assertEqual(result["n"], 2)
        self.assertTrue(all(item["commits"] == 0 for item in result["files"]))
