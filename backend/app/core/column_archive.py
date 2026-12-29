"""Drop a column in a migration without losing its data on the way back.

Switching back to the previous version downgrades the database, so a dropped
column has to return with its values. They wait in the ``archive`` schema, which
Alembic autogenerate does not look at.
"""

import sqlalchemy as sa

from alembic import op

SCHEMA = "archive"


def _names(table: str, column: str) -> tuple[str, str, str, list[str]]:
    connection = op.get_bind()
    quote = connection.dialect.identifier_preparer.quote
    keys = sa.inspect(connection).get_pk_constraint(table)["constrained_columns"]
    if not keys:
        raise ValueError(f"{table} has no primary key")
    archive = f"{SCHEMA}.{quote(f'{table}__{column}')}"
    return quote(table), quote(column), archive, [quote(key) for key in keys]


def drop_column_keeping_data(table: str, column: str) -> None:
    """Use in ``upgrade()`` instead of ``op.drop_column``."""
    source, name, archive, keys = _names(table, column)
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    columns = ", ".join([*keys, name])
    op.execute(f"CREATE TABLE {archive} AS SELECT {columns} FROM {source}")  # noqa: S608
    op.drop_column(table, column)


def restore_dropped_column(table: str, column: sa.Column) -> None:
    """Use in ``downgrade()``. Rows added since the drop get ``server_default``.

    A NOT NULL column needs a ``server_default``, or the downgrade fails as soon as
    there is such a row.
    """
    source, name, archive, keys = _names(table, column.name)
    nullable = column.nullable
    column.nullable = True
    op.add_column(table, column)
    match = " AND ".join(f"{source}.{key} = kept.{key}" for key in keys)
    restore = f"UPDATE {source} SET {name} = kept.{name} FROM {archive} kept"  # noqa: S608
    op.execute(f"{restore} WHERE {match}")
    if not nullable:
        op.alter_column(table, column.name, nullable=False)
    op.execute(f"DROP TABLE {archive}")
