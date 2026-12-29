import ast
import unittest
from textwrap import dedent

from evolution.sample import Sample
from evolution.structure import analyze, definitions, score


def scores(text):
    return {name: score(fn) for name, fn in definitions(ast.parse(dedent(text)))}


def study(*versions):
    tags = tuple(f"v{i}" for i in range(len(versions)))
    sources = {tag: {k: v.encode() for k, v in files.items()} for tag, files in zip(tags, versions)}
    return analyze(Sample(tags, [], sources))


class StructureTests(unittest.TestCase):
    def test_async_loops_booleans_and_exceptions(self):
        self.assertEqual(scores("""
            async def find(items):
                try:
                    async for x in items:
                        if x and x.a and x.b:
                            return x.a if x.b else None
                except KeyError:
                    return None
        """), {"find": 7})

    def test_scopes_exclude_nested_functions_and_lambda(self):
        self.assertEqual(scores("""
            class App:
                def run(self, x=1 if flag else 2):
                    def child(y):
                        while y:
                            y -= 1
                    return lambda: x if x else 0
        """), {"App.run": 1, "App.run.child": 2})

    def test_comprehension_and_match(self):
        self.assertEqual(scores("""
            def select(v):
                match v:
                    case [a, b] if a:
                        return [x for x in b if x]
                    case _:
                        return []
        """), {"select": 5})

    def test_match_guard_on_wildcard_only_counts_guard(self):
        self.assertEqual(scores("""
            def classify(v, flag):
                match v:
                    case _ if flag:
                        return 1
                    case x:
                        return 2
        """), {"classify": 2})

    def test_ignore_overloads_but_keep_implementation(self):
        data = study({"a.py": "@overload\ndef f(x: int): ...\n@t.overload\ndef f(x: str): ...\ndef f(x): return x"})
        self.assertEqual([r["line"] for r in data["functions"]], [5])

    def test_unique_move_allows_docstring_and_class_change(self):
        old = "class A:\n    def save(self, x):\n        'doc'\n        return x + self.value\n"
        new = old.replace("class A", "class B").replace("'doc'", "'changed'")
        data = study({"old.py": old}, {"new.py": new})
        self.assertEqual(len(data["moves"]), 1)
        moved = data["moves"][0]
        self.assertEqual((moved["from_name"], moved["to_name"]), ("A.save", "B.save"))

    def test_skip_short_ambiguous_and_changed_bodies(self):
        body = "def parse(x):\n    return x + x * 2\n"
        a = {"a.py": body}
        duplicates = {"b.py": body, "c.py": body}
        self.assertEqual(study(a, duplicates)["moves"], [])
        self.assertEqual(study(duplicates, a)["moves"], [])
        self.assertEqual(study(a, {"b.py": body.replace("2", "3")})["moves"], [])
        self.assertEqual(study({"a.py": "def f(): pass"}, {"b.py": "def f(): pass"})["moves"], [])
        self.assertEqual(study(a, a)["moves"], [])

    def test_empty_file_and_threshold(self):
        value = "def g(x):\n" + "    if x: return 1\n" * 9
        rows = study({"a.py": ""}, {"a.py": value})["versions"]
        self.assertEqual([(r["functions"], r["high"]) for r in rows], [(0, 0), (1, 1)])

    def test_parse_never_executes_module(self):
        data = study({"a.py": "raise RuntimeError('no')\ndef ok(): pass"})
        self.assertEqual(data["functions"][0]["name"], "ok")
