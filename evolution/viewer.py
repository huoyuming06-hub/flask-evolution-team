"""Build one offline HTML file from the combined report."""

import json
from pathlib import Path


def render(report):
    template = Path(__file__).with_name("viewer.html").read_text(encoding="utf-8")
    if template.count("%%REPORT%%") != 1:
        raise ValueError("页面模板中的数据位置缺失或重复")
    # Keep repository strings inside the JSON element, including a literal </script>.
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return template.replace("%%REPORT%%", payload.replace("<", "\\u003c"))
