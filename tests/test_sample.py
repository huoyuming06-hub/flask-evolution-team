"""Real Git objects in a temporary directory exercise collection without a network."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from evolution.prepare import prepare
from evolution.sample import pack, read_sample


class SampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name) / "临时 仓库"
        cls.root.mkdir()
        cls.git("init", "-q", "-b", "main")
        src = cls.root / "src/flask/with space.py"
        src.parent.mkdir(parents=True)
        src.write_bytes(b"raise RuntimeError('source must never run')\n")
        (cls.root / "LICENSE.txt").write_bytes(b"fixture\n")
        cls.pins = {}
        cls.save("v1")
        cls.git("switch", "-q", "-c", "side")
        src.write_bytes(b"def example(): return 1\n")
        cls.save("v2")
        cls.git("switch", "-q", "main")
        (cls.root / "binary.dat").write_bytes(b"\0test")
        cls.save("v3")
        cls.archive = Path(tmp.name) / "fixture.zip"
        cls.sample = prepare(cls.root, cls.archive, cls.pins)

    @classmethod
    def git(cls, *args):
        return subprocess.check_output([
            "git", "-C", str(cls.root), "-c", "user.name=Fixture", "-c",
            "user.email=fixture@example.invalid", "-c", "commit.gpgSign=false",
            "-c", "tag.gpgSign=false", "-c", "core.autocrlf=false", *args,
        ]).decode().strip()

    @classmethod
    def save(cls, tag):
        cls.git("add", "--", ".")
        cls.git("commit", "-qm", tag)
        cls.git("tag", tag)
        cls.pins[tag] = cls.git("rev-parse", "HEAD")

    def test_side_history_and_binary_changes_are_preserved(self):
        rows = {item["sha"]: item for item in self.sample.history}
        self.assertEqual(set(rows), {self.pins["v2"], self.pins["v3"]})
        self.assertEqual(rows[self.pins["v2"]]["seen_in"], ["v2"])
        self.assertEqual(rows[self.pins["v3"]]["changes"],
                         [{"path": "binary.dat", "added": None, "deleted": None}])

    def test_read_without_executing_snapshot(self):
        sample = read_sample(self.archive, self.pins)
        self.assertEqual(sample.tags, ("v1", "v2", "v3"))
        self.assertTrue(sample.sources["v1"]["src/flask/with space.py"].startswith(b"raise"))
        self.assertEqual(sample.sources["v2"]["src/flask/with space.py"], b"def example(): return 1\n")
        with ZipFile(self.archive) as z:
            self.assertIn("snapshots/v3/LICENSE.txt", z.namelist())

    def test_reproducible_and_no_overwrite(self):
        fresh = self.archive.with_name("again.zip")
        prepare(self.root, fresh, self.pins)
        self.assertEqual(self.archive.read_bytes(), fresh.read_bytes())
        with self.assertRaisesRegex(ValueError, "已存在"):
            prepare(self.root, fresh, self.pins)
        self.assertEqual(self.archive.read_bytes(), fresh.read_bytes())

    def test_wrong_pin_aborts_before_output(self):
        out = self.archive.with_name("wrong.zip")
        with self.assertRaisesRegex(ValueError, "v2"):
            prepare(self.root, out, {**self.pins, "v2": "0" * 40})
        self.assertFalse(out.exists())

    def test_changed_history_is_detected(self):
        damaged = self.archive.with_name("changed.zip")
        with ZipFile(self.archive) as src, ZipFile(damaged, "x") as dst:
            for key in src.namelist():
                dst.writestr(key, b"[]" if key == "history.json" else src.read(key))
        with self.assertRaisesRegex(ValueError, "校验失败"):
            read_sample(damaged, self.pins)

    def test_invalid_data_with_new_manifest_is_rejected(self):
        with ZipFile(self.archive) as src:
            files = {k: src.read(k) for k in src.namelist() if k != "manifest.json"}
        rows = json.loads(files["history.json"])
        rows[0]["changes"][0].update(added=-1, deleted=0)
        files["history.json"] = json.dumps(rows).encode()
        damaged = self.archive.with_name("negative.zip")
        pack(damaged, files, self.pins)
        with self.assertRaisesRegex(ValueError, "增删行数"):
            read_sample(damaged, self.pins)
