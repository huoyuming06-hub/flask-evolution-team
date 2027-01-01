"""Trace a method extraction not covered by whole-function matching."""

import argparse
import ast
import hashlib
import sys
import json
from pathlib import Path

from evolution.sample import read_sample


def method(sample, tag, path, name):
    source = sample.sources[tag]["src/flask/" + path]
    tree = ast.parse(source)
    (blueprint,) = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Blueprint"]
    (fn,) = [n for n in blueprint.body if isinstance(n, ast.FunctionDef) and n.name == name]
    return fn


def decisions(fn):
    # Do not count the nested helper 'extend' toward its containing method.
    todo = list(fn.body)
    counts = {"if": 0, "for": 0, "conditional": 0, "boolean": 0, "comprehension": 0}
    rules = {ast.If: "if", ast.For: "for", ast.IfExp: "conditional"}
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if type(node) in rules:
            counts[rules[type(node)]] += 1
        elif isinstance(node, ast.BoolOp):
            counts["boolean"] += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            counts["comprehension"] += 1 + len(node.ifs)
        elif isinstance(node, (ast.While, ast.AsyncFor, ast.ExceptHandler, ast.match_case)):
            raise ValueError("该手算例不包含此类节点，请核对标签")
        todo.extend(ast.iter_child_nodes(node))
    return {**counts, "score": sum(counts.values()) + 1}


def compare(sample_path, report_path):
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["demo"] is not False or report["missing"]:
        raise ValueError("请提供完整的真实分析结果")
    if report["sample_sha256"] != hashlib.sha256(sample_path.read_bytes()).hexdigest():
        raise ValueError("报告与样本不对应")
    sample = read_sample(sample_path)
    old = method(sample, "2.3.0", "blueprints.py", "register")
    new = method(sample, "3.0.0", "sansio/blueprints.py", "register")
    helper = method(sample, "3.0.0", "sansio/blueprints.py", "_merge_blueprint_funcs")
    (block,) = [n for n in old.body if isinstance(n, ast.If) and n.lineno == 331]
    (changed,) = [n for n in new.body if isinstance(n, ast.If) and n.lineno == 331]
    if ast.dump(block.test) != ast.dump(changed.test):
        raise ValueError("外层判断发生了变化")
    call = "self._merge_blueprint_funcs(app, name)"
    if len(changed.body) != 1 or ast.unparse(changed.body[0]) != call:
        raise ValueError("新版本调用位置与预期不一致")
    pairs = list(zip(block.body, helper.body, strict=True))
    if len(pairs) != 9 or not all(ast.dump(a) == ast.dump(b) for a, b in pairs):
        raise ValueError("两个语句序列存在结构差异")
    matches = [m for m in report["structure"]["moves"] if m["from_name"] == "Blueprint.register"]
    if matches:
        raise ValueError("该例存在整函数匹配，需要复核")
    result = {"old_register": decisions(old), "new_register": decisions(new),
              "extracted_method": decisions(helper), "equal_statements": len(pairs),
              "line_pairs": [[a.lineno, b.lineno] for a, b in pairs],
              "whole_function_match": bool(matches)}
    cases = [
        ("2.3.0", old, "old_register", "src/flask/blueprints.py"),
        ("3.0.0", new, "new_register", "src/flask/sansio/blueprints.py"),
        ("3.0.0", helper, "extracted_method", "src/flask/sansio/blueprints.py"),
    ]
    for tag, fn, key, path in cases:
        (record,) = [f for f in report["structure"]["functions"]
                     if f["tag"] == tag and f["name"] == "Blueprint." + fn.name
                     and f["path"] == path and f["line"] == fn.lineno]
        if result[key]["score"] != record["score"]:
            raise ValueError("函数分值与报告不符")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="核对 Flask 蓝图注册方法拆分前后的决策与语句")
    parser.add_argument("--sample", type=Path, default=Path("data/flask.zip"))
    parser.add_argument("--report", type=Path, default=Path("outputs/run1/report.json"))
    args = parser.parse_args(argv)
    try:
        print(json.dumps(compare(args.sample, args.report), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, IndexError, SyntaxError, AttributeError) as exc:
        print(f"个案复核未完成，{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
