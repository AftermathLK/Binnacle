"""Use on-disk SQLite to exercise rollback, isolation and recovery."""

import asyncio
import sqlite3

import pytest

from custom_components.binnacle.engine import Change, Track, Trip
from custom_components.binnacle.storage import Store

from .test_engine import PLACES, fix


def test_atomic_restart_history_paging_and_expiry(tmp_path):
    async def run():
        path = tmp_path / "tracks.db"
        store = Store(path)
        await store.open()
        try:
            t = Track()
            for p in [(0, 0), (30, 220), (60, 600), (130, 1200)]:
                await store.save("a", t, t.ingest(fix(*p), PLACES))
            trip = t.trip.id
            assert not await store.history("a", 2000)
            duplicate = Change(t.trip, [(1130, 0, 0, 0)])
            with pytest.raises(sqlite3.IntegrityError):
                await store.save("a", Track(), duplicate)
            await store.close()
            await store.open()
            t = (await store.load())["a"]
            assert t.trip.id == trip
            for p in [(210, 2000), (280, 2010), (340, 2020)]:
                await store.save("a", t, t.ingest(fix(*p), PLACES))
            history = await store.history("a", 2000)
            assert len(history) == 1 and history[0]["duration"] == 210
            assert not await store.history("a", history[0]["start"])
            assert not await store.route("b", trip)
            route = await store.route("a", trip)
            assert [row[0] for row in route] == [1000, 1030, 1060, 1130, 1210]
            assert await store.route("a", trip, 1030, 2) == route[2:4]
            await store.prune(1300, {"a"})
            assert not await store.route("a", trip)
            assert (await store.load())["a"].place.name == "Work"
            await store.prune(1300, set())
            assert not await store.load()
        finally:
            await store.close()

    asyncio.run(run())


def test_playback_pages_preserve_complete_export_data(tmp_path):
    """The export consumes all playback pages without an unbounded database query."""

    async def run():
        store = Store(tmp_path / "export.db")
        await store.open()
        try:
            start = 1704067200.123456
            rows = [(start + i, i / 100000, 10 + i / 100000, i % 9 * 0.5) for i in range(2001)]
            trip = Trip("archive", "Park", start, rows[-1][0], reason="gap")
            await store.save("a", Track(), Change(trip, rows))
            [summary] = await store.history("a", start + 3000)
            first = await store.route("a", summary["id"])
            assert len(first) == 2000
            second = await store.route("a", summary["id"], after=first[-1][0])
            assert first + second == rows
            assert (first[0][0], second[-1][0]) == (summary["start"], summary["last"])
            assert not await store.route("b", trip.id, after=first[-1][0])
        finally:
            await store.close()

    asyncio.run(run())
