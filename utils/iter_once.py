from collections.abc import Iterator


def iter_once[T](item: T, /) -> Iterator[T]:
    """
    Create an `Iterator` that yields exactly one element.
    This iterator is exhausted when use - it is NOT `Iterable`.
    """
    return iter((item,))
