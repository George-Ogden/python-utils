from pathlib import Path

from inline_snapshot import BinaryDiff, Format, register_format
from rich.markup import escape

from utils import unimplemented

from ..database import Database


class SnapshotDatabase(Database):
    """Database whose equality is assert_close()."""

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Database):
            return NotImplemented
        try:
            self.assert_close(other)
        except AssertionError:
            return False
        return True

    def __hash__(self) -> int:
        return unimplemented("Cannot hash a database snapshot.")


@register_format
class DatabaseFormat(BinaryDiff, Format[Database]):
    suffix = ".sqlite"

    def is_format_for(self, value: object) -> bool:
        return isinstance(value, Database)

    def encode(self, value: Database, path: Path) -> None:
        value.write(path)

    def decode(self, path: Path) -> Database:
        return SnapshotDatabase.read(path)

    def rich_show(self, path: Path) -> str:
        return escape(repr(self.decode(path)))
