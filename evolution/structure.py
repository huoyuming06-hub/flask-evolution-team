"""Inspect definitions in memory, with independent scores for nested functions."""

import ast
from collections import defaultdict

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
BOUNDARIES = (*FUNCTIONS, ast.Lambda, ast.ClassDef)


def score(fn):
    """Count syntactic decisions inside this function's body, starting at one."""
    total = 1
    stack = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, BOUNDARIES):
            continue
        if isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)):
            total += 1
        elif isinstance(node, ast.BoolOp):
            total += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            total += 1 + len(node.ifs)
        elif isinstance(node, ast.match_case):
            wild = isinstance(node.pattern, ast.MatchAs) and node.pattern.pattern is None
            total += int(not wild) + int(node.guard is not None)
        stack.extend(ast.iter_child_nodes(node))
    return total


def overload(fn):
    for deco in fn.decorator_list:
        if isinstance(deco, ast.Name) and deco.id == "overload":
            return True
        if isinstance(deco, ast.Attribute) and deco.attr == "overload":
            return True
    return False


def definitions(tree, scope=()):
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.ClassDef, *FUNCTIONS)):
            inner = scope + (node.name,)
            if isinstance(node, FUNCTIONS) and not overload(node):
                yield ".".join(inner), node
            yield from definitions(node, inner)
        else:
            yield from definitions(node, scope)


def body_key(fn):
    """Compare ASTs in this run only. Drop docstrings, stubs and trivial bodies."""
    body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
    if not body or (len(body) == 1 and isinstance(body[0], (ast.Expr, ast.Pass, ast.Raise))):
        return None
    block = ast.Module(body=body, type_ignores=[])
    if sum(1 for _ in ast.walk(block)) < 8:
        return None
    return fn.name, ast.dump(block, include_attributes=False)


def compare(previous, current):
    """A short name and body must identify exactly one function on either side."""
    for key, old in previous.items():
        new = current.get(key, ())
        if len(old) != 1 or len(new) != 1:
            continue
        a, b = old[0], new[0]
        if a["path"] != b["path"]:
            yield {"start": a["tag"], "end": b["tag"], "score": a["score"],
                   "from_path": a["path"], "from_name": a["name"], "from_line": a["line"],
                   "to_path": b["path"], "to_name": b["name"], "to_line": b["line"]}


def analyze(sample):
    versions, functions, moves = [], [], []
    previous = {}
    for tag in sample.tags:
        current = defaultdict(list)
        rows = []
        for path, source in sorted(sample.sources[tag].items()):
            tree = ast.parse(source, filename=f"{tag}/{path}")
            for name, fn in definitions(tree):
                row = {"tag": tag, "path": path, "name": name, "line": fn.lineno, "score": score(fn)}
                rows.append(row)
                key = body_key(fn)
                if key is not None:
                    current[key].append(row)
        versions.append({"tag": tag, "functions": len(rows),
                         "high": sum(row["score"] >= 10 for row in rows)})
        functions.extend(rows)
        moves.extend(compare(previous, current))
        previous = current
    return {"versions": versions, "functions": functions, "moves": moves}
