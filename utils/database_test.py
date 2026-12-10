from pathlib import Path

import pytest

from .database import Database


@pytest.mark.typed
def test_read_empty_database(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Database.read(tmp_path / "thisfiledoesnotexist")
