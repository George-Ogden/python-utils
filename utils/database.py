from collections.abc import Iterable, MutableMapping
import contextlib
import os
import sqlite3
from typing import Self

from extra_types.types import New, Unmodified
import polars as pl
from polars.exceptions import PolarsError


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
