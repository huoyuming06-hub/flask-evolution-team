import json
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from evolution.viewer import render


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.external, self.payload = [], [], ""
        self.reading = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if "src" in attrs or (tag == "link" and "href" in attrs):
            self.external.append(tag)
        if attrs.get("id") == "report":
            self.reading = True

    def handle_data(self, data):
        if self.reading:
            self.payload += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.reading = False


class ViewerTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "demo.json"
        self.data = json.loads(path.read_text(encoding="utf-8"))

    def parse(self):
        audit = Audit()
        audit.feed(render(self.data))
        audit.close()
        return audit

    def test_offline_and_distinct_controls(self):
        doc = self.parse()
        self.assertEqual(doc.external, [])
        self.assertEqual(len(doc.ids), len(set(doc.ids)))
        self.assertTrue({"search", "filter", "export", "pages", "table"}.issubset(doc.ids))

    def test_untrusted_text_cannot_end_script(self):
        sample = "</script><script>throw 123</script>中文"
        self.data["project"] = sample
        self.assertNotIn(sample, render(self.data))
        self.assertEqual(json.loads(self.parse().payload), self.data)

    def test_bad_number_rejected(self):
        self.data["value"] = float("nan")
        with self.assertRaises(ValueError):
            render(self.data)

    def test_empty_move_list_is_preserved(self):
        self.data["structure"]["moves"] = []
        self.assertEqual(json.loads(self.parse().payload)["structure"]["moves"], [])

    def test_report_text_with_placeholder_literal_is_not_substituted(self):
        self.data["project"] = "%%REPORT%%"
        self.assertEqual(json.loads(self.parse().payload), self.data)

    def test_template_marker_must_appear_once(self):
        for template in ("<html></html>", "<script>%%REPORT%%%%REPORT%%</script>"):
            with self.subTest(template=template):
                with patch("pathlib.Path.read_text", return_value=template):
                    with self.assertRaises(ValueError):
                        render(self.data)
