from __future__ import annotations

import pytest

from scripts import lint_migrations
from scripts.lint_migrations import lint

UNDO = 'op.alter_column("t", "b", new_column_name="a")'


def messages(upgrade: str, downgrade: str = UNDO) -> list[str]:
    content = f"def upgrade():\n    {upgrade}\n\n\ndef downgrade():\n    {downgrade}\n"
    return [message for _, message in lint(content)]


@pytest.mark.parametrize(
    "statement",
    [
        'op.drop_column("t", "a")',
        'batch_op.drop_column("a")',
        'op.drop_table("t")',
        'op.execute("ALTER TABLE t DROP COLUMN a")',
        'op.execute(sa.text(f"drop table {name}"))',
        'op.drop_table("t")  # allow-data-loss:',
    ],
)
def test_reports_lost_data(statement: str) -> None:
    assert len(messages(statement)) == 1


@pytest.mark.parametrize(
    "statement",
    [
        'op.alter_column("t", "a", new_column_name="b")',
        'drop_column_keeping_data("t", "a")',
        'op.drop_index("ix_t_a")',
        'op.drop_table("t__a", schema="archive")',
        'op.execute("DROP TABLE IF EXISTS archive.t__a")',
        'op.drop_table("t")  # allow-data-loss: never used',
    ],
)
def test_accepts_safe_or_explained_statements(statement: str) -> None:
    assert messages(statement) == []


def test_finds_a_drop_inside_a_helper() -> None:
    content = (
        "def _clean():\n    op.drop_table('t')\n"
        "def upgrade():\n    _clean()\n"
        f"def downgrade():\n    {UNDO}\n"
    )
    assert [line for line, _ in lint(content)] == [2]


def test_downgrade_may_drop_what_the_upgrade_added() -> None:
    assert messages('op.add_column("t", c)', 'op.drop_column("t", "a")') == []


@pytest.mark.parametrize("body", ["pass", '"""Nothing."""', "raise ValueError"])
def test_reports_a_downgrade_that_does_nothing(body: str) -> None:
    assert messages("add()", body) == ["downgrade() does not undo anything"]


def test_reports_a_missing_downgrade() -> None:
    assert lint("def upgrade():\n    add()\n") == [(1, "downgrade() is missing")]


@pytest.mark.parametrize("call", ["op.add_column", "restore_dropped_column"])
def test_required_column_needs_a_default_in_downgrade(call: str) -> None:
    column = 'sa.Column("a", sa.Text(), nullable=False'
    assert len(messages("add()", f'{call}("t", {column}))')) == 1
    assert messages("add()", f'{call}("t", {column}, server_default=""))') == []


def test_checks_only_new_files(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = "def upgrade():\n    op.drop_table('t')\n"
    monkeypatch.setattr("sys.argv", ["lint_migrations"])
    monkeypatch.setattr(lint_migrations, "list_version_paths", lambda base: ["old.py"])
    files = ["old.py"]
    monkeypatch.setattr(
        lint_migrations, "_default_head_reader", lambda: (files, lambda path: bad)
    )
    assert lint_migrations.main() == 0
    files.append("new.py")
    assert lint_migrations.main() == 1
    assert "new.py:2:" in capsys.readouterr().out
