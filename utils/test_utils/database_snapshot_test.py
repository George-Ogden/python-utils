from pathlib import Path

from inline_snapshot import external_file
import polars as pl
import pytest

from utils.database import Database


@pytest.mark.typed
def test_snapshot_empty_database(snapshot_dir: Path) -> None:
    database = Database()
    snapshot = external_file(snapshot_dir / "empty_database.sqlite")
    assert database == snapshot


@pytest.mark.typed
def test_snapshot_small_database(snapshot_dir: Path) -> None:
    database = Database(
        dict(
            films=pl.DataFrame(dict(name=["batman", "superman"], year=[2000, 1988])),
            books=pl.DataFrame(dict(name=["twighlight", "pooh"])),
        )
    )
    assert database == external_file(snapshot_dir / "small_database.sqlite")


@pytest.mark.typed
def test_snapshot_floating_database(snapshot_dir: Path) -> None:
    snapshot_path = snapshot_dir / "floating_database.sqlite"
    database = Database(dict(numbers=pl.DataFrame(dict(value=[1.0, 10.0, 100.0]))))
    modified_database = Database(
        dict(numbers=pl.DataFrame(dict(value=database.numbers["value"] + 1e-9)))
    )
    if snapshot_path.exists():
        snapshot_database = Database.read(snapshot_path)
        modified_database.assert_eq(snapshot_database)
        with pytest.raises(AssertionError):
            database.assert_eq(snapshot_database)
    else:
        modified_database.write(snapshot_path)
    assert database == external_file(snapshot_path)
