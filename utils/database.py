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
    def __init__(self, data: MutableMapping[str, pl.DataFrame]) -> None:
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

    def assert_eq(self, other: Self) -> None:
        """Assert that this database exactly matches another, including float values."""
        self._assert_table_names_equal(other)
        self._assert_tables_equal(other, check_exact=True)

    def assert_close(self, other: Self, *, rel_tol: float = 1e-5, abs_tol: float = 1e-8) -> None:
        """Assert that this database matches another, allowing float values within tolerance."""
        self._assert_table_names_equal(other)
        self._assert_tables_equal(other, check_exact=False, rel_tol=rel_tol, abs_tol=abs_tol)

    def _assert_table_names_equal(self, other: Self) -> None:
        self_tables = sorted(self.table_names())
        other_tables = sorted(other.table_names())
        if self_tables != other_tables:
            raise AssertionError(
                f"Database table names differ: {self_tables!r} != {other_tables!r}"
            )

    def _assert_tables_equal(
        self, other: Self, *, check_exact: bool, rel_tol: float = 1e-5, abs_tol: float = 1e-8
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

    @classmethod
    def _filter_table(cls, table: Unmodified[pl.DataFrame], expression: pl.Expr) -> pl.DataFrame:
        with contextlib.suppress(PolarsError):
            return table.filter(expression)
        return table

    @classmethod
    def read(cls, db_name: os.PathLike) -> Self:
        with open(db_name):
            return cls.from_connection(sqlite3.connect(db_name))

    @classmethod
    def from_connection(cls, connection: sqlite3.Connection) -> Self:
        table_names = cls.list_table_names(connection.cursor())
        return cls(
            {
                table_name: pl.read_database(f"SELECT * FROM {table_name!r}", connection)
                for table_name in table_names
            }
        )

    @classmethod
    def list_table_names(cls, cursor: sqlite3.Cursor) -> list[str]:
        """List all the tables that don't start with `sqlite_` in sorted order."""
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        return sorted(row[0] for row in cursor.fetchall() if not row[0].startswith("sqlite_"))
