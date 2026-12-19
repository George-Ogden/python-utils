from __future__ import annotations

from collections.abc import Iterable, MutableMapping
import contextlib
import os
import sqlite3
from typing import Self

from extra_types.types import New, Unmodified
import polars as pl
from polars.exceptions import PolarsError
from polars.testing import assert_frame_equal


class Database:
    def __init__(self, data: MutableMapping[str, pl.DataFrame] | None = None) -> None:
        if data is None:
            data = {}
        self._data = data

    def table_names(self) -> Iterable[str]:
        return self._data.keys()

    def __getattr__(self, attr: str, /) -> pl.DataFrame:
        if attr.startswith("_"):
            return super().__getattribute__(attr)
        try:
            return self[attr]
        except Exception as e:
            raise AttributeError from e

    def __getitem__(self, attr: str, /) -> pl.DataFrame:
        return self._data[attr]

    def __setitem__(self, attr: str, df: pl.DataFrame, /) -> None:
        self._data[attr] = df

    def __repr__(self) -> str:
        return str.join("\n\n", (f"{table}\n{self[table]}" for table in self.table_names()))

    def assert_eq(self, other: Database) -> None:
        """Assert that this database exactly matches another, including float values."""
        self._assert_table_names_equal(other)
        self._assert_tables_equal(other, check_exact=True)

    def assert_close(
        self, other: Database, *, rel_tol: float = 1e-3, abs_tol: float = 1e-4
    ) -> None:
        """Assert that this database matches another, allowing float values within tolerance."""
        self._assert_table_names_equal(other)
        self._assert_tables_equal(other, check_exact=False, rel_tol=rel_tol, abs_tol=abs_tol)

    def _assert_table_names_equal(self, other: Database) -> None:
        self_tables = sorted(self.table_names())
        other_tables = sorted(other.table_names())
        if self_tables != other_tables:
            raise AssertionError(
                f"Database table names differ: {self_tables!r} != {other_tables!r}"
            )

    def _assert_tables_equal(
        self, other: Database, *, check_exact: bool, rel_tol: float = 1e-5, abs_tol: float = 1e-8
    ) -> None:
        for table_name in sorted(self.table_names()):
            try:
                assert_frame_equal(
                    self[table_name],
                    other[table_name],
                    check_exact=check_exact,
                    rel_tol=rel_tol,
                    abs_tol=abs_tol,
                    check_column_order=False,
                )
            except AssertionError as error:
                raise AssertionError(f"Database table {table_name!r} differs:\n{error}") from error

    def filter(self, expression: pl.Expr) -> New[Self]:
        """Apply a filter to all tables in the database. If it fails on a table, the original table is returned."""
        return type(self)(
            {table: self._filter_table(self[table], expression) for table in self.table_names()}
        )

    def write(self, db_name: os.PathLike | str) -> None:
        """Write all tables to a new SQLite database at `db_name` (will overwrite the file if it already exists)."""
        with contextlib.suppress(FileNotFoundError):
            os.remove(db_name)
        with sqlite3.connect(db_name) as connection:
            cursor = connection.cursor()
            for table_name in self.table_names():
                self._write_table(cursor, table_name, self[table_name])

    @classmethod
    def _write_table(cls, cursor: sqlite3.Cursor, name: str, table: pl.DataFrame) -> None:
        cls._create_table(cursor, name, table)
        cls._insert_rows(cursor, name, table)

    @classmethod
    def _create_table(cls, cursor: sqlite3.Cursor, name: str, table: pl.DataFrame) -> None:
        if not table.columns:
            raise ValueError(f"Cannot write table {name!r} with no columns to SQLite")
        columns = [
            f"{cls._quote_identifier(column)} {cls._sqlite_type(dtype)}"
            for column, dtype in table.schema.items()
        ]
        cursor.execute(f"CREATE TABLE {cls._quote_identifier(name)} ({str.join(', ', columns)})")

    @classmethod
    def _insert_rows(cls, cursor: sqlite3.Cursor, name: str, table: pl.DataFrame) -> None:
        if table.height > 0:
            placeholders = str.join(", ", ("?" for _ in table.columns))
            cursor.executemany(
                f"INSERT INTO {cls._quote_identifier(name)} VALUES ({placeholders})",
                table.iter_rows(),
            )

    @classmethod
    def _quote_identifier(cls, identifier: str) -> str:
        quote = '"'
        return f"{quote}{identifier.replace(quote, quote * 2)}{quote}"

    @classmethod
    def _sqlite_type(cls, dtype: pl.DataType) -> str:
        if dtype == pl.Boolean or dtype.is_integer():
            return "INTEGER"
        if dtype.is_float():
            return "FLOAT"
        if dtype == pl.Binary:
            return "BLOB"
        return "TEXT"

    @classmethod
    def _filter_table(cls, table: Unmodified[pl.DataFrame], expression: pl.Expr) -> pl.DataFrame:
        with contextlib.suppress(PolarsError):
            return table.filter(expression)
        return table

    @classmethod
    def read(cls, db_name: os.PathLike | str) -> Self:
        with open(db_name):
            return cls.from_connection(sqlite3.connect(db_name))

    @classmethod
    def from_connection(cls, connection: sqlite3.Connection) -> Self:
        already_in_transaction = not connection.in_transaction
        if already_in_transaction:
            connection.execute("BEGIN")
        try:
            table_names = cls.list_table_names(connection.cursor())
            return cls(
                {
                    table_name: pl.read_database(
                        f"SELECT * FROM {cls._quote_identifier(table_name)}", connection
                    )
                    for table_name in table_names
                }
            )
        finally:
            if already_in_transaction:
                # Read only transaction.
                connection.rollback()

    @classmethod
    def list_table_names(cls, cursor: sqlite3.Cursor) -> list[str]:
        """List all the tables that don't start with `sqlite_` in sorted order."""
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        return sorted(row[0] for row in cursor.fetchall() if not row[0].startswith("sqlite_"))
