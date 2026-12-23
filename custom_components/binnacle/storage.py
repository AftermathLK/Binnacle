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
                """SELECT t.summary, a.lat, a.lon, b.lat, b.lon FROM trips t
                   LEFT JOIN points a ON a.trip=t.id AND a.t=t.start
                   LEFT JOIN points b ON b.trip=t.id AND b.t=t.ended
                   WHERE t.member=? AND t.ended IS NOT NULL AND t.start<?
                   ORDER BY t.start DESC LIMIT ?""",
                (member, before, limit),
            )
        # Old summaries used rounded coordinate strings. Keep the actual samples
        # available for matching small places without loading the whole route.
        return [
            {**json.loads(row[0]), "_points": {"origin": row[1:3], "destination": row[3:5]}}
            for row in rows
        ]

    async def summary_rows(self, member, start, end):
        """Include both neighbouring journeys for stays that cross the range."""
        async with self.lock:
            return await self.db.execute_fetchall(
                """SELECT t.summary, a.lat, a.lon, b.lat, b.lon FROM trips t
                   LEFT JOIN points a ON a.trip=t.id AND a.t=t.start
                   LEFT JOIN points b ON b.trip=t.id AND b.t=t.ended
                   WHERE t.member=:member AND t.start BETWEEN
                     coalesce((SELECT max(start) FROM trips
                               WHERE member=:member AND start<:start), :start)
                     AND coalesce((SELECT min(start) FROM trips
                                   WHERE member=:member AND start>=:end), :end)
                   ORDER BY t.start""",
                {"member": member, "start": start, "end": end},
            )

    async def travel_totals(self, member, week, day, tomorrow):
        """One indexed query for the four optional native sensors."""
        async with self.lock:
            [row] = await self.db.execute_fetchall(
                """SELECT count(*), coalesce(sum(json_extract(summary, '$.distance')), 0),
                          count(*) FILTER (WHERE start>=:day),
                          coalesce(sum(json_extract(summary, '$.distance'))
                                   FILTER (WHERE start>=:day), 0)
                   FROM trips WHERE member=:member AND ended IS NOT NULL
                   AND start>=:week AND start<:tomorrow""",
                {"member": member, "week": week, "day": day, "tomorrow": tomorrow},
            )
        return dict(
            zip(("trips_week", "distance_week", "trips_today", "distance_today"), row, strict=True)
        )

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

    async def delete_trip(self, member, trip_id):
        """Remove a saved journey and its points atomically. Never remove an active trip."""
        async with self.lock:
            try:
                # Old trips lack an explicit stay start. Break the inferred link
                # on the next journey so removal cannot invent a longer visit.
                await self.db.execute(
                    """UPDATE trips SET summary=json_set(summary,'$.origin_since',0)
                       WHERE id=(SELECT n.id FROM trips n JOIN trips d ON n.member=d.member
                         WHERE d.id=? AND d.member=? AND d.ended IS NOT NULL AND n.start>d.start
                         ORDER BY n.start LIMIT 1)
                       AND json_extract(summary,'$.origin_since') IS NULL""",
                    (trip_id, member),
                )
                async with self.db.execute(
                    "DELETE FROM trips WHERE member=? AND id=? AND ended IS NOT NULL",
                    (member, trip_id),
                ) as cursor:
                    deleted = cursor.rowcount == 1
                await self.db.commit()
                return deleted
            except BaseException:
                await self.db.rollback()
                raise

    async def arrival(self, member, trip_id):
        """Derive place coordinates from the selected member's actual arrival sample."""
        async with self.lock:
            rows = await self.db.execute_fetchall(
                """SELECT p.lat, p.lon, json_extract(t.summary, '$.destination')
                   FROM trips t JOIN points p ON p.trip=t.id AND p.t=t.ended
                   WHERE t.member=? AND t.id=? AND json_extract(t.summary, '$.reason')='arrival'""",
                (member, trip_id),
            )
        return rows[0] if rows else None

    async def visits(self, member, since):
        """Only confirmed arrivals with acceptable precision count toward suggestions."""
        async with self.lock:
            return await self.db.execute_fetchall(
                """SELECT t.ended,p.lat,p.lon,json_extract(t.summary,'$.destination') FROM trips t
                   JOIN points p ON p.trip=t.id AND p.t=t.ended
                   WHERE t.member=? AND t.ended>=?
                   AND json_extract(t.summary,'$.reason')='arrival'
                   AND coalesce(json_extract(t.summary,'$.arrival_accuracy'),0)<=60""",
                (member, since),
            )

    async def set_venue(self, member, ended, name):
        """Attach a late local lookup without re-creating a pruned or deleted journey."""
        async with self.lock:
            try:
                async with self.db.execute(
                    """UPDATE trips SET summary=json_set(summary,'$.destination_hint',?)
                       WHERE member=? AND ended=? AND json_extract(summary,'$.reason')='arrival'
                       AND json_extract(summary,'$.destination_hint') IS NULL""",
                    (name, member, ended),
                ) as cursor:
                    updated = cursor.rowcount > 0
                await self.db.commit()
                return updated
            except BaseException:
                await self.db.rollback()
                raise

    async def prune(self, cutoff, members):
        """Enforce retention and forget members deliberately removed from options."""
        async with self.lock:
            try:
                async with self.db.execute(
                    "DELETE FROM trips WHERE ended < ?", (cutoff,)
                ) as cursor:
                    expired = cursor.rowcount > 0
                for (key,) in await self.db.execute_fetchall("SELECT member FROM tracks"):
                    if key not in members:
                        await self.db.execute("DELETE FROM trips WHERE member=?", (key,))
                        await self.db.execute("DELETE FROM tracks WHERE member=?", (key,))
                await self.db.commit()
                return expired
            except BaseException:
                await self.db.rollback()
                raise
