"""Compare Python structure and notebook fields without executing source."""
import ast
import copy
import json
import sys
import tokenize
from pathlib import Path


def structure(source):
    tree = ast.parse(source, type_comments=True)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node, clean=False) is not None:
                node.body[0].value.value = "<docstring>"
    return ast.dump(tree, include_attributes=False)


def notebook(data):
    doc = copy.deepcopy(data)
    for cell in doc["cells"]:
        if cell["cell_type"] == "markdown":
            del cell["source"]
    return doc


def compare(before, after):
    ext = before.suffix.lower()
    if ext != after.suffix.lower():
        raise ValueError("Mismatched file types")
    if ext == ".py":
        with tokenize.open(before) as a, tokenize.open(after) as b:
            return structure(a.read()) == structure(b.read())
    if ext != ".ipynb":
        raise ValueError("Expected .py or .ipynb")
    a, b = [notebook(json.loads(p.read_text(encoding="utf-8"))) for p in (before, after)]
    meta = a.get("metadata", {})
    lang = meta.get("language_info", {}).get("name") or meta.get("kernelspec", {}).get("language", "")
    for x, y in zip(a["cells"], b["cells"]):
        if x["cell_type"] == y["cell_type"] == "code" and x["source"] != y["source"]:
            if lang.lower() not in ("python", "python3"):
                raise ValueError("Use a kernel-specific check")
            for cell in (x, y):
                cell["source"] = structure("".join(cell["source"]))
    return a == b


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: check.py BEFORE AFTER")
    try:
        if not compare(*map(Path, sys.argv[1:])):
            sys.exit("Structural change detected")
    except (ValueError, SyntaxError, KeyError, TypeError, tokenize.TokenError, OSError) as exc:
        sys.exit(f"Unable to verify ({type(exc).__name__})")
    print("Structural comparison passed. Review prose and directives separately.")
