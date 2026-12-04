"""AST miner: finds well-documented functions that can be "removed" to form a feature task."""
from __future__ import annotations

import ast
from dataclasses import asdict, dataclass
from pathlib import Path

STUB_MARK = "TaskForge: feature removed"


@dataclass
class Candidate:
    file: str          # repo-relative path
    qualname: str      # e.g. "echo" or "Context.invoke"
    def_line: int      # 1-based line of `def`
    start: int         # 1-based first body statement after docstring (to be replaced)
    end: int           # 1-based last line of the function
    indent: str
    signature: str
    doc: str

    def to_dict(self) -> dict:
        return asdict(self)


def _is_skipped(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for dec in node.decorator_list:
        text = ast.unparse(dec)
        if any(k in text for k in ("abstractmethod", "overload", "setter", "deleter", "cached_property", "property")):
            return True
    return False


def _signature(lines: list[str], node) -> str:
    return "\n".join(lines[node.lineno - 1: node.body[0].lineno - 1]).rstrip()


def mine(repo: Path, globs=("src/**/*.py",), min_body: int = 3, max_body: int = 70,
         min_doc: int = 100) -> list[Candidate]:
    """Return public, documented, non-trivial functions/methods in the repo."""
    out: list[Candidate] = []
    files = sorted({p for g in globs for p in repo.glob(g)})
    for path in files:
        rel = path.relative_to(repo).as_posix()
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        lines = text.splitlines()

        def visit(body, prefix: str):
            for node in body:
                if isinstance(node, ast.ClassDef):
                    if not node.name.startswith("_"):
                        visit(node.body, f"{prefix}{node.name}.")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name.startswith("_") or _is_skipped(node):
                        continue
                    doc = ast.get_docstring(node) or ""
                    if len(doc) < min_doc or len(node.body) < 2:
                        continue
                    first = node.body[1]
                    start, end = first.lineno, node.end_lineno
                    if not (min_body <= end - start + 1 <= max_body):
                        continue
                    indent = " " * first.col_offset
                    out.append(Candidate(rel, f"{prefix}{node.name}", node.lineno, start, end, indent,
                                         _signature(lines, node), doc))

        visit(tree.body, "")
    return out


def break_source(text: str, cand: Candidate) -> str:
    """Replace the function body (after the docstring) with a NotImplementedError stub."""
    lines = text.splitlines(keepends=True)
    stub = f'{cand.indent}raise NotImplementedError("{STUB_MARK}: {cand.qualname}")\n'
    return "".join(lines[: cand.start - 1] + [stub] + lines[cand.end:])


def find_function(text: str, qualname: str):
    """Locate a function node by dotted qualname. Returns the ast node or None."""
    tree = ast.parse(text)
    parts = qualname.split(".")
    body = tree.body
    for i, part in enumerate(parts):
        for node in body:
            if getattr(node, "name", None) == part:
                if i == len(parts) - 1:
                    return node
                body = node.body
                break
        else:
            return None
    return None
