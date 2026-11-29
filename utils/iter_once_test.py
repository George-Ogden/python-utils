from typing import TYPE_CHECKING

import pytest

from utils import iter_once


@pytest.mark.typed
def test_iter_once() -> None:
    assert list(iter_once(10)) == [10]
    assert tuple(iter_once(None)) == (None,)

    count = 0
    for x in iter_once(True):
        assert x is True
        count += 1
    assert count == 1

    y = iter_once(-1.0)
    assert list(y) == [-1.0]
    assert list(y) == []

    if TYPE_CHECKING:
        _ = iter_once(())[0]  # type: ignore[index]  # ty: ignore[not-subscriptable]
