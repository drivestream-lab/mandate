"""A paged list is read by the page size the server returned, and never loops or skips silently."""

from collections.abc import Awaitable, Callable

import pytest

from src.engine.kernel.paging import PagingError, read_all_pages

pytestmark = pytest.mark.req("REQ-21")


def _server(
    rows: list[str], clamp: int | None = None, ignore_offset: bool = False
) -> tuple[Callable[[int, int], Awaitable[list[str]]], list[tuple[int, int]]]:
    calls: list[tuple[int, int]] = []

    async def fetch(offset: int, size: int) -> list[str]:
        calls.append((offset, size))
        size = min(size, clamp) if clamp else size
        return rows[(0 if ignore_offset else offset) :][:size]

    return fetch, calls


async def test_pages_are_read_until_an_empty_page() -> None:
    fetch, calls = _server([f"r{i}" for i in range(6)])

    assert await read_all_pages(fetch, 3, str) == [f"r{i}" for i in range(6)]
    assert [c[0] for c in calls] == [0, 3, 6]


async def test_a_short_last_page_ends_the_read() -> None:
    fetch, calls = _server([f"r{i}" for i in range(7)])

    assert len(await read_all_pages(fetch, 3, str)) == 7
    assert [c[0] for c in calls] == [0, 3, 6]


async def test_a_page_size_the_server_clamped_is_not_mistaken_for_the_end() -> None:
    fetch, _ = _server([f"r{i}" for i in range(9)], clamp=2)

    assert len(await read_all_pages(fetch, 1000, str)) == 9


async def test_an_empty_list_is_empty() -> None:
    fetch, _ = _server([])

    assert await read_all_pages(fetch, 3, str) == []


async def test_an_offset_the_server_ignores_stops_the_read_with_an_error() -> None:
    fetch, _ = _server([f"r{i}" for i in range(6)], ignore_offset=True)

    with pytest.raises(PagingError, match="did not advance"):
        await read_all_pages(fetch, 3, str)
