"""Private SQLite history and crash-safe tracking checkpoints."""

import asyncio
import json
from dataclasses import asdict

import aiosqlite

from .engine import Track

_SCHEMA = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;
CREATE TABLE IF NOT EXISTS tracks (
    member TEXT PRIMARY KEY, state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trips (
    id TEXT PRIMARY KEY, member TEXT NOT NULL, start REAL NOT NULL,
    ended REAL, summary TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS history ON trips(member, start DESC);
CREATE TABLE IF NOT EXISTS points (
    trip TEXT NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    t REAL NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, speed REAL NOT NULL,
    PRIMARY KEY (trip, t)
) WITHOUT ROWID;
"""


class Store:
    def __init__(self, path):
        self.path = path
        self.lock = asyncio.Lock()
        self.db = None

    async def open(self):
        self.db = await aiosqlite.connect(self.path)
        try:
            await self.db.executescript(_SCHEMA)
        except BaseException:
            await self.close()
            raise

    async def close(self):
        async with self.lock:
            if self.db:
                await self.db.close()
                self.db = None

    async def load(self):
        async with self.lock:
            rows = await self.db.execute_fetchall("SELECT member, state FROM tracks")
        return {key: Track.restore(json.loads(data)) for key, data in rows}

    async def save(self, member, track, delta):
        """History, GPS points and restart state must commit or roll back together."""
        async with self.lock:
            try:
                if trip := delta.trip:
                    await self.db.execute(
                        """INSERT INTO trips VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(id) DO UPDATE SET
                           ended=excluded.ended, summary=excluded.summary""",
                        (
                            trip.id,
                            member,
                            trip.start,
                            trip.last if trip.reason else None,
                            json.dumps(trip.summary(), allow_nan=False),
                        ),
                    )
                    if delta.points:
                        await self.db.executemany(
                            "INSERT INTO points VALUES (?, ?, ?, ?, ?)",
                            [(trip.id, *point) for point in delta.points],
                        )
                    if trip.reason == "arrival":
                        await self.db.execute(
                            "DELETE FROM points WHERE trip=? AND t>?", (trip.id, trip.last)
                        )
                await self.db.execute(
                    "INSERT OR REPLACE INTO tracks VALUES (?, ?)",
                    (member, json.dumps(asdict(track), allow_nan=False)),
                )
                await self.db.commit()
            except BaseException:
                await self.db.rollback()
                raise

    async def history(self, member, before, limit=30):
        async with self.lock:
            rows = await self.db.execute_fetchall(
                """SELECT summary FROM trips WHERE member=? AND ended IS NOT NULL
                   AND start<? ORDER BY start DESC LIMIT ?""",
                (member, before, limit),
            )
        return [json.loads(row[0]) for row in rows]

    async def route(self, member, trip_id, after=0, limit=2000):
        """Page by timestamp so even long trips have bounded message sizes."""
        async with self.lock:
            return await self.db.execute_fetchall(
                """SELECT t,lat,lon,speed FROM points
                   WHERE trip=? AND t>? AND EXISTS
                   (SELECT 1 FROM trips WHERE id=? AND member=?)
                   ORDER BY t LIMIT ?""",
                (trip_id, after, trip_id, member, limit),
            )

    async def prune(self, cutoff, members):
        """Enforce retention and forget members deliberately removed from options."""
        async with self.lock:
            try:
                await self.db.execute("DELETE FROM trips WHERE ended < ?", (cutoff,))
                for (key,) in await self.db.execute_fetchall("SELECT member FROM tracks"):
                    if key not in members:
                        await self.db.execute("DELETE FROM trips WHERE member=?", (key,))
                        await self.db.execute("DELETE FROM tracks WHERE member=?", (key,))
                await self.db.commit()
            except BaseException:
                await self.db.rollback()
                raise
