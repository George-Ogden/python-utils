from collections.abc import Callable, Generator
import functools
from pathlib import Path
import sqlite3
from typing import Any

import polars as pl
import pytest

from .database import Database


@pytest.fixture
def in_memory_database() -> Generator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:")
    yield connection
    connection.close()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    db_path = tmp_path / "database.sqlite"
    sqlite3.connect(db_path).close()
    return db_path


@pytest.fixture
def database(db_path: Path) -> Generator[sqlite3.Connection]:
    connection = sqlite3.connect(db_path)
    yield connection
    connection.close()


@pytest.mark.typed
def test_read_reads_database(db_path: Path, database: sqlite3.Connection) -> None:
    database.execute("CREATE TABLE books (title TEXT, pages INTEGER)")
    database.executemany("INSERT INTO books VALUES (?, ?)", [("Dune", 412), ("Piranesi", 272)])
    database.commit()

    expected = Database(
        dict(books=pl.DataFrame(dict(title=["Dune", "Piranesi"], pages=[412, 272])))
    )
    restored = Database.read(db_path)
    restored.assert_eq(expected)


@pytest.mark.typed
def test_read_empty_database(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Database.read(tmp_path / "thisfiledoesnotexist")


@pytest.mark.parametrize("assertion", [Database.assert_eq, Database.assert_close])
def test_database_assertions_accept_matching_tables(
    assertion: Callable[[Database, Database], None],
) -> None:
    # Table insertion order should not matter when names and contents match.
    expected = Database(
        dict(
            customers=pl.DataFrame(dict(name=["Ari", "Bo"], visits=[2, 4])),
            sales=pl.DataFrame(dict(total=[10.5, 20.0])),
        )
    )
    actual = Database(
        dict(
            sales=pl.DataFrame(dict(total=[10.5, 20.0])),
            customers=pl.DataFrame(dict(name=["Ari", "Bo"], visits=[2, 4])),
        )
    )

    assertion(actual, expected)


@pytest.mark.parametrize("assertion", [Database.assert_eq, Database.assert_close])
def test_database_assertions_accept_empty_databases(
    assertion: Callable[[Database, Database], None],
) -> None:
    # Empty inputs should compare equal in both exact and tolerant modes.
    assertion(Database({}), Database({}))


@pytest.mark.parametrize("assertion", [Database.assert_eq, Database.assert_close])
@pytest.mark.parametrize(
    "original",
    [pl.DataFrame(dict(name=["Ivy", "Leo", "Mia"], age=[12, 13, 14], score=[91.0, 88.5, 75.25]))],
)
@pytest.mark.parametrize(
    "actual, matches",
    [
        pytest.param(
            pl.DataFrame(
                dict(name=["Ivy", "Leo", "Mia"], age=[12, 13, 14], score=[91.0, 88.5, 75.25])
            ),
            True,
            id="matching-multiple-columns-and-rows",
        ),
        pytest.param(
            pl.DataFrame(
                dict(score=[91.0, 88.5, 75.25], age=[12, 13, 14], name=["Ivy", "Leo", "Mia"])
            ),
            True,
            id="different-column-order",
        ),
        pytest.param(
            pl.DataFrame(
                dict(name=["Mia", "Leo", "Ivy"], age=[14, 13, 12], score=[75.25, 88.5, 91.0])
            ),
            False,
            id="different-row-order",
        ),
    ],
)
@pytest.mark.typed
def test_database_assertions_compare_multiple_rows_and_columns(
    assertion: Callable[[Database, Database], None],
    original: pl.DataFrame,
    actual: pl.DataFrame,
    matches: bool,
) -> None:
    expected = Database(dict(students=original))
    other = Database(dict(students=actual))

    if matches:
        assertion(other, expected)
    else:
        with pytest.raises(AssertionError, match="students"):
            assertion(other, expected)


@pytest.mark.typed
def test_assert_eq_requires_exact_float_values() -> None:
    expected = Database(dict(readings=pl.DataFrame(dict(temperature=[21.0]))))
    actual = Database(dict(readings=pl.DataFrame(dict(temperature=[21.000001]))))

    with pytest.raises(AssertionError, match="readings"):
        actual.assert_eq(expected)


@pytest.mark.typed
def test_assert_close_allows_nearby_float_values() -> None:
    expected = Database(dict(readings=pl.DataFrame(dict(temperature=[21.0]))))
    actual = Database(dict(readings=pl.DataFrame(dict(temperature=[21.000000001]))))

    actual.assert_close(expected)


@pytest.mark.typed
def test_assert_close_still_requires_exact_integer_values() -> None:
    expected = Database(dict(inventory=pl.DataFrame(dict(quantity=[10]))))
    actual = Database(dict(inventory=pl.DataFrame(dict(quantity=[11]))))

    with pytest.raises(AssertionError, match="inventory"):
        actual.assert_close(expected)


@pytest.mark.typed
def test_assert_close_integer_values_ignore_float_tolerance() -> None:
    expected = Database(dict(inventory=pl.DataFrame(dict(quantity=[10]))))
    actual = Database(dict(inventory=pl.DataFrame(dict(quantity=[11]))))

    with pytest.raises(AssertionError, match="inventory"):
        actual.assert_close(expected, abs_tol=1)


@pytest.mark.typed
def test_database_assertions_require_matching_table_names() -> None:
    expected = Database(dict(customers=pl.DataFrame(dict(name=["Ari"]))))
    actual = Database(dict(clients=pl.DataFrame(dict(name=["Ari"]))))

    with pytest.raises(AssertionError, match="table names"):
        actual.assert_eq(expected)
    with pytest.raises(AssertionError, match="table names"):
        actual.assert_close(expected)


@pytest.mark.typed
def test_from_connection_reads_database(in_memory_database: sqlite3.Connection) -> None:
    in_memory_database.execute("CREATE TABLE planets (name TEXT, moons INTEGER)")
    in_memory_database.executemany("INSERT INTO planets VALUES (?, ?)", [("Mars", 2), ("Venus", 0)])

    db = Database.from_connection(in_memory_database)

    expected = Database(dict(planets=pl.DataFrame(dict(name=["Mars", "Venus"], moons=[2, 0]))))
    db.assert_eq(expected)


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

    expected = Database(dict(singers=db.singers))
    db.assert_eq(expected)
    assert db["singers"] is table


@pytest.mark.typed
def test_filter_applies_to_compatible_tables_and_preserves_others() -> None:
    customers = pl.DataFrame(dict(name=["Ari", "Bo", "Cal"], subscribed=[True, False, True]))
    invoices = pl.DataFrame(dict(invoice_id=[101, 102], total=[25, 40]))
    db = Database(dict(customers=customers, invoices=invoices))

    filtered = db.filter(pl.col("subscribed"))

    assert filtered is not db
    expected = Database(
        dict(
            customers=pl.DataFrame(dict(name=["Ari", "Cal"], subscribed=[True, True])),
            invoices=invoices,
        )
    )
    filtered.assert_eq(expected)
    original = Database(dict(customers=customers, invoices=invoices))
    db.assert_eq(original)


@pytest.mark.typed
def test_write_empty_table(db_path: Path) -> None:
    original = Database(
        dict(empty_inventory=pl.DataFrame(schema=dict(item=pl.String, quantity=pl.Int64)))
    )

    original.write(db_path)
    restored = Database.read(db_path)
    # SQLite queries cannot infer the declared types of a table with no rows.
    expected = Database(
        dict(empty_inventory=pl.DataFrame(schema=dict(item=pl.Null, quantity=pl.Null)))
    )
    restored.assert_eq(expected)

    with sqlite3.connect(db_path) as connection:
        assert [row[1] for row in connection.execute("PRAGMA table_info(empty_inventory)")] == [
            "item",
            "quantity",
        ]


@pytest.mark.typed
def test_write_supported_sqlite_dtypes(db_path: Path) -> None:
    table = pl.DataFrame(
        dict(
            integer=[1, None],
            real=[1.5, None],
            boolean=[True, None],
            text=["hello", None],
            blob=[b"data", None],
        )
    )

    original = Database(dict(values=table))
    original.write(db_path)

    with sqlite3.connect(db_path) as connection:
        assert [row[2] for row in connection.execute('PRAGMA table_info("values")')] == [
            "INTEGER",
            "FLOAT",
            "INTEGER",
            "TEXT",
            "BLOB",
        ]

    restored = Database.read(db_path)
    # SQLite represents booleans as integers, so compare against that read-back dtype.
    expected = Database(dict(values=table.with_columns(pl.col("boolean").cast(pl.Int64))))
    restored.assert_eq(expected)


@pytest.mark.typed
def test_write_table_with_no_columns_raises(db_path: Path) -> None:
    original = Database(dict(empty=pl.DataFrame()))

    with pytest.raises(ValueError, match="no columns"):
        original.write(db_path)


@pytest.mark.typed
def test_write_ignores_primary_and_foreign_keys(db_path: Path, tmp_path: Path) -> None:
    source = tmp_path / "source.sqlite"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute(
            "CREATE TABLE employees (department_id INTEGER REFERENCES departments(id))"
        )
        connection.execute("INSERT INTO departments VALUES (1, 'Research')")
        connection.execute("INSERT INTO employees VALUES (1)")
        original = Database.from_connection(connection)

    original.write(db_path)
    restored = Database.read(db_path)
    restored.assert_eq(original)

    with sqlite3.connect(db_path) as connection:
        assert connection.execute("PRAGMA table_info(departments)").fetchone()[5] == 0
        assert connection.execute("PRAGMA foreign_key_list(employees)").fetchall() == []


@pytest.mark.typed
def test_write_replaces_existing_file(db_path: Path, database: sqlite3.Connection) -> None:
    database.execute("CREATE TABLE obsolete (value INTEGER)")
    database.commit()
    database.close()

    original = Database(dict(fresh_table=pl.DataFrame(dict(value=[7]))))
    original.write(db_path)
    restored = Database.read(db_path)

    restored.assert_eq(original)


@pytest.mark.typed
def test_write_unusual_table_and_column_names(db_path: Path) -> None:
    table_name = 'odd " table'
    column_name = 'select "value"'
    original = Database({table_name: pl.DataFrame({column_name: [42]})})

    original.write(db_path)
    restored = Database.read(db_path)

    restored.assert_eq(original)


@pytest.mark.typed
def test_from_connection_reads_consistent_snapshot(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = sqlite3.connect(db_path, isolation_level=None)

    writer.execute("PRAGMA journal_mode=WAL")  # Allow committing during read.
    writer.execute("CREATE TABLE table_1 (id INTEGER PRIMARY KEY AUTOINCREMENT)")
    writer.execute("CREATE TABLE table_2 (id INTEGER PRIMARY KEY AUTOINCREMENT)")

    def write_pair() -> None:
        writer.execute("BEGIN")
        writer.execute("INSERT INTO table_1 DEFAULT VALUES")
        writer.execute("INSERT INTO table_2 DEFAULT VALUES")
        writer.execute("COMMIT")

    write_pair()

    # After the first table is read, commit another row to both tables.
    real_read_database = pl.read_database
    calls = 0

    @functools.wraps(real_read_database)
    def read_then_write(*args: Any, **kwargs: Any) -> None:
        nonlocal calls
        result = real_read_database(*args, **kwargs)
        calls += 1
        if calls == 1:
            write_pair()
        return result

    monkeypatch.setattr(pl, "read_database", read_then_write)

    reader = sqlite3.connect(db_path)
    db = Database.from_connection(reader)

    # Wrote twice but returns one snapshot.
    assert calls == 2
    assert len(db.table_1) == len(db.table_2) == 1
    assert writer.execute("SELECT COUNT(*) FROM table_1").fetchone() == (2,)
    assert writer.execute("SELECT COUNT(*) FROM table_2").fetchone() == (2,)
