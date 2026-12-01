"""Reads a paged list to its end without guessing.

A server may return fewer rows per page than were asked for (it clamps the page size), so a short
page is judged against the size the server actually returned for the first page, never against the
size asked for. The read ends on an empty page or on a page smaller than that size. A page that
repeats a row already read means the offset did not advance, and the read stops with an error:
nothing loops and nothing is skipped silently.
"""

from collections.abc import Awaitable, Callable


class PagingError(Exception):
    """A paged list cannot be read in full."""


async def read_all_pages[T](
    fetch: Callable[[int, int], Awaitable[list[T]]],
    asked: int,
    key: Callable[[T], str],
) -> list[T]:
    """Read pages with `fetch(offset, asked)` until an empty page or one smaller than the first."""
    rows: list[T] = []
    seen: set[str] = set()
    size = 0
    while True:
        page = await fetch(len(rows), asked)
        if not page:
            return rows
        if size == 0:
            size = len(page)
        for row in page:
            if key(row) in seen:
                raise PagingError(f"a page repeated {key(row)}: the offset did not advance")
            seen.add(key(row))
        rows.extend(page)
        if len(page) < size:
            return rows
