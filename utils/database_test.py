from collections.abc import Callable, Iterator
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

    assertion(expected, actual)


@pytest.mark.parametrize("assertion", [Database.assert_eq, Database.assert_close])
def test_database_assertions_accept_empty_databases(
    assertion: Callable[[Database, Database], None],
) -> None:
    assertion(Database({}), Database({}))


@pytest.mark.parametrize("assertion", [Database.assert_eq, Database.assert_close])
@pytest.mark.parametrize(
    "original",
    [pl.DataFrame(dict(name=["Ivy", "Leo", "Mia"], age=[12, 13, 14], score=[91.0, 88.5, 75.25]))],
)
@pytest.mark.parametrize(
    "actual, matches",
    [
        # Identical
        pytest.param(
            pl.DataFrame(
                dict(name=["Ivy", "Leo", "Mia"], age=[12, 13, 14], score=[91.0, 88.5, 75.25])
            ),
            True,
            id="matching-multiple-columns-and-rows",
        ),
        # Reversed columns
        pytest.param(
            pl.DataFrame(
                dict(score=[91.0, 88.5, 75.25], age=[12, 13, 14], name=["Ivy", "Leo", "Mia"])
            ),
            True,
            id="different-column-order",
        ),
        # Reversed records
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
        assertion(expected, other)
    else:
        with pytest.raises(AssertionError, match="students"):
            assertion(expected, other)


@pytest.mark.typed
def test_assert_eq_requires_exact_float_values() -> None:
    expected = Database(dict(readings=pl.DataFrame(dict(temperature=[21.0]))))
    actual = Database(dict(readings=pl.DataFrame(dict(temperature=[21.000001]))))

    with pytest.raises(AssertionError, match="readings"):
        expected.assert_eq(actual)


@pytest.mark.typed
def test_assert_close_allows_nearby_float_values() -> None:
    expected = Database(dict(readings=pl.DataFrame(dict(temperature=[21.0]))))
    actual = Database(dict(readings=pl.DataFrame(dict(temperature=[21.000000001]))))

    expected.assert_close(actual)


@pytest.mark.typed
def test_assert_close_still_requires_exact_integer_values() -> None:
    expected = Database(dict(inventory=pl.DataFrame(dict(quantity=[10]))))
    actual = Database(dict(inventory=pl.DataFrame(dict(quantity=[11]))))

    with pytest.raises(AssertionError, match="inventory"):
        expected.assert_close(actual)


@pytest.mark.typed
def test_assert_close_integer_values_ignore_float_tolerance() -> None:
    expected = Database(dict(inventory=pl.DataFrame(dict(quantity=[10]))))
    actual = Database(dict(inventory=pl.DataFrame(dict(quantity=[11]))))

    with pytest.raises(AssertionError, match="inventory"):
        expected.assert_close(actual, abs_tol=1)


@pytest.mark.typed
def test_database_assertions_require_matching_table_names() -> None:
    expected = Database(dict(customers=pl.DataFrame(dict(name=["Ari"]))))
    actual = Database(dict(clients=pl.DataFrame(dict(name=["Ari"]))))

    with pytest.raises(AssertionError, match="table names"):
        expected.assert_eq(actual)
    with pytest.raises(AssertionError, match="table names"):
        expected.assert_close(actual)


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
