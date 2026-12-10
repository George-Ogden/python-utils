from collections.abc import Iterator
from pathlib import Path
import sqlite3

import polars as pl
from polars.testing import assert_frame_equal
import pytest

from .database import Database


@pytest.fixture
def in_memory_database() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:")
    yield connection
    connection.close()


@pytest.fixture
def database(tmp_path: Path) -> Path:
    database_path = tmp_path / "database.sqlite"
    sqlite3.connect(database_path).close()
    return database_path


@pytest.mark.typed
def test_from_connection_reads_database(in_memory_database: sqlite3.Connection) -> None:
    in_memory_database.execute("CREATE TABLE planets (name TEXT, moons INTEGER)")
    in_memory_database.executemany("INSERT INTO planets VALUES (?, ?)", [("Mars", 2), ("Venus", 0)])

    db = Database.from_connection(in_memory_database)

    assert list(db.table_names()) == ["planets"]
    assert_frame_equal(db["planets"], pl.DataFrame(dict(name=["Mars", "Venus"], moons=[2, 0])))


@pytest.mark.typed
def test_missing_attribute_on_empty_database(in_memory_database: sqlite3.Connection) -> None:
    db = Database.from_connection(in_memory_database)

    with pytest.raises(AttributeError):
        db.names  # ruff: ignore[useless-expression]
    with pytest.raises(KeyError):
        db["names"]


@pytest.mark.typed
def test_missing_attribute_with_similarly_named_table(
    in_memory_database: sqlite3.Connection,
) -> None:
    in_memory_database.execute("CREATE TABLE plants (name TEXT)")
    db = Database.from_connection(in_memory_database)

    with pytest.raises(AttributeError):
        db.plant  # ruff: ignore[useless-expression]
    with pytest.raises(KeyError):
        db["plant"]


@pytest.mark.typed
def test_setitem_adds_table_accessible_as_attribute(in_memory_database: sqlite3.Connection) -> None:
    db = Database.from_connection(in_memory_database)
    table = pl.DataFrame(dict(name=["Elton", "Elvis"], songs=[25, 300]))

    db["singers"] = table

    assert_frame_equal(db.singers, table)
    assert_frame_equal(db["singers"], table)


@pytest.mark.typed
def test_filter_applies_to_compatible_tables_and_preserves_others() -> None:
    customers = pl.DataFrame(dict(name=["Ari", "Bo", "Cal"], subscribed=[True, False, True]))
    invoices = pl.DataFrame(dict(invoice_id=[101, 102], total=[25, 40]))
    db = Database(dict(customers=customers, invoices=invoices))

    filtered = db.filter(pl.col("subscribed"))

    assert filtered is not db
    assert_frame_equal(
        filtered["customers"], pl.DataFrame(dict(name=["Ari", "Cal"], subscribed=[True, True]))
    )
    assert_frame_equal(filtered["invoices"], invoices)
    assert_frame_equal(db["customers"], customers)


@pytest.mark.typed
def test_read_reads_database(database: Path) -> None:
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE books (title TEXT, pages INTEGER)")
        connection.executemany(
            "INSERT INTO books VALUES (?, ?)", [("Dune", 412), ("Piranesi", 272)]
        )

    db = Database.read(database)

    assert list(db.table_names()) == ["books"]
    assert_frame_equal(
        db["books"], pl.DataFrame(dict(title=["Dune", "Piranesi"], pages=[412, 272]))
    )


@pytest.mark.typed
def test_read_empty_database(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Database.read(tmp_path / "thisfiledoesnotexist")
