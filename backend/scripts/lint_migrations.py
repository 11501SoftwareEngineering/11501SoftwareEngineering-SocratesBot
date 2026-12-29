"""Find new migrations that lose data or cannot be undone when switching back.

Only files that are not on the base branch yet are checked: merged migrations
must never change. A loss that is intended needs a reason on the same line:
``op.drop_table("old")  # allow-data-loss: replaced in 614a2d7a895e``.
"""

import argparse
import ast
import re
from collections.abc import Iterator

from scripts.check_migrations_align_with_main import (
    _default_head_reader,
    list_version_paths,
)

ALLOW = re.compile(r"#\s*allow-data-loss:\s*\S")
DROP_SQL = re.compile(
    r"\bDROP\s+(TABLE|COLUMN)\b(?!\s+(IF\s+EXISTS\s+)?archive\.)", re.I
)
Finding = tuple[int, str]


def _calls(node: ast.AST) -> Iterator[tuple[str, ast.Call]]:
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            function = child.func
            name = getattr(function, "attr", None) or getattr(function, "id", "")
            yield name, child


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _is_constant(node: ast.expr | None, value: object) -> bool:
    return isinstance(node, ast.Constant) and node.value == value


def _drops_sql(call: ast.Call) -> bool:
    return any(
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and DROP_SQL.search(node.value)
        for node in ast.walk(call)
    )


def _data_loss(node: ast.AST) -> Iterator[Finding]:
    for name, call in _calls(node):
        if name == "drop_column":
            yield (
                call.lineno,
                "drop_column loses the data; use drop_column_keeping_data "
                "from app.core.column_archive",
            )
        elif name == "drop_table" and not _is_constant(
            _keyword(call, "schema"), "archive"
        ):
            yield call.lineno, "drop_table loses the data; rename the table instead"
        elif name == "execute" and _drops_sql(call):
            yield call.lineno, "this SQL drops a table or a column and loses its data"


def _required_without_default(downgrade: ast.AST) -> Iterator[Finding]:
    for name, call in _calls(downgrade):
        if name not in {"add_column", "restore_dropped_column"}:
            continue
        for inner, column in _calls(call):
            if (
                inner == "Column"
                and _is_constant(_keyword(column, "nullable"), False)
                and _keyword(column, "server_default") is None
            ):
                yield (
                    column.lineno,
                    "a NOT NULL column needs a server_default, or the downgrade "
                    "fails when the table has rows",
                )


def _does_nothing(function: ast.FunctionDef) -> bool:
    return all(
        isinstance(statement, ast.Pass | ast.Raise)
        or (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
        )
        for statement in function.body
    )


def lint(content: str) -> list[Finding]:
    """Return ``(line, message)`` for every problem in a migration."""
    lines = content.splitlines()
    functions = {
        node.name: node
        for node in ast.parse(content).body
        if isinstance(node, ast.FunctionDef)
    }
    downgrade = functions.pop("downgrade", None)
    findings = [f for node in functions.values() for f in _data_loss(node)]
    if downgrade is None:
        findings.append((1, "downgrade() is missing"))
    else:
        findings += _required_without_default(downgrade)
        if _does_nothing(downgrade):
            findings.append((downgrade.lineno, "downgrade() does not undo anything"))
    return sorted(f for f in findings if not ALLOW.search(lines[f[0] - 1]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/main")
    base = parser.parse_args().base
    paths, read = _default_head_reader()
    added = sorted(set(paths) - set(list_version_paths(base)))
    failed = False
    for path in added:
        for line, message in lint(read(path)):
            print(f"::error file={path},line={line}::{path}:{line}: {message}")
            failed = True
    if not failed:
        print(f"Migration lint passed ({len(added)} new file(s)).")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
