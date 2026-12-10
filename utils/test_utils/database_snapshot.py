import difflib
from pathlib import Path

from inline_snapshot import BinaryDiff, Format, register_format
import polars as pl
from rich.syntax import Syntax
from rich.text import Text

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

    @classmethod
    def _rendering_cfg(cls) -> pl.Config:
        return pl.Config(tbl_hide_column_data_types=True, tbl_rows=-1, tbl_cols=-1)

    def _text(self, path: Path) -> str:
        with self._rendering_cfg():
            return repr(self.decode(path))

    def rich_show(self, path: Path) -> Text:
        return Text(self._text(path))

    def rich_diff(self, original: Path, new: Path) -> Text | Syntax:
        diff = str.join(
            "\n",
            difflib.unified_diff(
                self._text(original).splitlines(),
                self._text(new).splitlines(),
                fromfile="original",
                tofile="new",
                lineterm="",
            ),
        )
        if not diff:
            return Text("no visible difference (the .sqlite bytes changed)")
        return Syntax(diff, "diff", theme="ansi_dark")
