from collections.abc import Iterator


def iter_once[T](x: T, /) -> Iterator[T]:
    return iter((x,))
