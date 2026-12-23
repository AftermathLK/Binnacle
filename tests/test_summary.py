"""Calendar boundaries, evidence for visits, privacy and native summary sensors."""

import asyncio
import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from custom_components.binnacle import sensor, websocket
from custom_components.binnacle.engine import Change, Fix, Track, Trip
from custom_components.binnacle.summary import calendar_period, summarize

from .test_homeassistant import household

MEMBER = "person.jules"
NOW = datetime(2026, 7, 8, 19, tzinfo=UTC)
DAY = calendar_period(NOW, "day")
HOUR = 3600


def trip(
    key, start, end, origin="Home", destination="Work", metres=1000, reason="arrival", **kwargs
):
    return Trip(
        key,
        origin,
        start,
        end,
        distance=metres,
        maximum=12,
        destination=destination,
        reason=reason,
        **kwargs,
    )


def row(t):
    return (json.dumps(t.summary()), 1, 2, 1.01, 2)


async def save(home, t, member=MEMBER):
    await home.store.save(
        member,
        home.tracks.get(member, Track()),
        Change(t, [(t.start, 1, 2, 0), (t.last, 1.01, 2, 0)]),
    )


def test_calendar_bounds_dst_week_and_range():
    zone = ZoneInfo("America/New_York")
    for target, hours in [("2026-03-08", 23), ("2026-11-01", 25)]:
        period = calendar_period(NOW.astimezone(zone), "day", target)
        assert period.end - period.start == hours * HOUR
        rows = [
            row(trip("in", period.start - 100, period.start - 50)),
            row(trip("out", period.end, period.end + 50, "Work", "Home")),
        ]
        data = summarize(rows, period, [], set(), Track(), False)
        assert data["places"] == [{"name": "Work", "duration": hours * HOUR, "visits": 1}]
        assert data["count"] == 0
    week = calendar_period(NOW, "week")
    assert week.first.isoformat() == "2026-07-06" and week.last.isoformat() == "2026-07-12"
    assert calendar_period(NOW, "month", "2024-02-29").last.day == 29
    assert calendar_period(NOW, "month", "2026-12-01").following.isoformat() == "2027-01-01"
    r = calendar_period(NOW, "custom", start="2026-06-01", end="2026-06-02")
    assert r.end - r.start == 48 * HOUR
    for a, b in [("2026-01-04", "2026-01-03"), ("2020-01-01", "2025-01-01"), ("bad", "bad")]:
        with pytest.raises(ValueError):
            calendar_period(NOW, "custom", start=a, end=b)


def test_overnight_stay_visit_counts_weighted_speed_and_ongoing():
    t = DAY.start
    rows = [
        row(trip("in", t - 2 * HOUR, t - HOUR)),
        row(trip("out", t + 2 * HOUR, t + 3 * HOUR, "Work", "Home", 4000)),
        row(trip("next", t + 4 * HOUR, t + 4.5 * HOUR, "Home", "Work", 3000)),
        row(trip("live", t + 6 * HOUR, t + 6.5 * HOUR, "Work", None, 1000, reason=None)),
    ]
    track = Track(
        last=Fix(1, 2, t + 6.5 * HOUR),
        trip=trip("live", t + 6 * HOUR, t + 6.5 * HOUR, "Work", None, 1000, reason=None),
    )
    d = summarize(rows, DAY, [], set(), track, True)
    assert d["count"] == 2 and d["distance"] == 7000 and d["duration"] == 5400
    assert d["average"] == pytest.approx(7000 / 5400) and d["maximum"] == 12
    assert d["longest"]["id"] == "out"
    assert d["places"] == [
        {"name": "Work", "duration": 3.5 * HOUR, "visits": 2},
        {"name": "Home", "duration": HOUR, "visits": 1},
    ]
    assert d["active"] == {"kind": "trip", "distance": 1000, "duration": 1800}
    assert summarize(rows, DAY, [], set(), track, False)["active"] is None
    track = Track(last=Fix(1, 2, t + HOUR), anchor=Fix(1, 2, t - 100), since=t - 100)
    empty = summarize([], DAY, [], set(), track, True)
    assert empty["active"]["duration"] == HOUR and not empty["places"]
    assert not empty["count"] and empty["average"] is None and empty["longest"] is None
    track.paused = True
    assert not summarize([], DAY, [], set(), track, True)["active"]


def test_no_invented_time_after_gaps_or_unmatched_arrivals():
    t = DAY.start
    for reason in ("paused", "gap"):
        rows = [
            row(trip("a", t, t + 60, reason=reason)),
            row(trip("b", t + 300, t + 400, "Work", "Home")),
        ]
        assert not summarize(rows, DAY, [], set(), Track(), False)["places"]
    rows = [
        row(trip("a", t, t + 60)),
        row(trip("b", t + 300, t + 400, "Work", "Home", origin_since=t + 200)),
    ]
    assert not summarize(rows, DAY, [], set(), Track(), False)["places"]
    rows[1] = row(
        trip("b", t + 300, t + 400, "Work", "Home", origin_since=t + 200, origin_baseline=True)
    )
    assert summarize(rows, DAY, [], set(), Track(), False)["places"][0]["duration"] == 100


def test_storage_boundary_relabel_delete_and_no_cross_member(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        await home.start()
        try:
            t = DAY.start
            stop = "1.0100, 2.0000"
            await save(home, trip("a", t - 200, t - 100, destination=stop))
            await save(home, trip("b", t + 300, t + 400, stop, stop))
            await save(home, trip("c", DAY.end + 100, DAY.end + 200, stop, "Home"))
            await save(home, trip("other", t + 55, t + 65), member="person.other")
            before = await home.period_summary(MEMBER, DAY, lambda _: True)
            assert before["count"] == 1 and before["places"][0]["visits"] == 2
            assert before["places"][0]["duration"] == 86400 - 100
            for name in ("Office", "Workshop"):
                hass.states.async_set(
                    "zone.office",
                    "0",
                    {"friendly_name": name, "latitude": 1.01, "longitude": 2, "radius": 60},
                )
                data = await home.period_summary(MEMBER, DAY, lambda _: True)
                assert data["places"][0]["name"] == name and data["longest"]["destination"] == name
            hidden = await home.period_summary(MEMBER, DAY, lambda k: k != "zone.office")
            assert "Workshop" not in json.dumps(hidden)
            assert await home.delete_trip(MEMBER, "b")
            data = await home.period_summary(MEMBER, DAY, lambda _: True)
            assert not data["count"] and not data["places"] and not data["trips"]
            await save(home, trip("named", t + 500, t + 600, "Home", "Old office"))
            [renamed, *_] = await home.history(MEMBER, DAY.end, lambda _: True)
            assert renamed["destination"] == "Workshop"
            assert await home.delete_trip(MEMBER, "named")

        finally:
            await home.close()

    asyncio.run(run())


def test_summary_websocket_permissions_bounds_and_payload(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        hass.data["binnacle"] = home
        await home.start()
        try:
            await save(home, trip("a", DAY.start, DAY.start + 300))
            conn = MagicMock()
            msg = {"id": 42, "member": MEMBER, "period": "day", "date": "2026-07-08"}
            for blocked in (MEMBER, "sensor.phone", "binary_sensor.charging"):
                conn.user.permissions.check_entity.side_effect = lambda k, p, blocked=blocked: (
                    k != blocked
                )
                await websocket.summary.__wrapped__(hass, conn, msg)
                assert conn.send_error.call_args.args[1] == "not_allowed"
            conn.user.permissions.check_entity.side_effect = None
            conn.user.permissions.check_entity.return_value = True
            await websocket.summary.__wrapped__(hass, conn, {**msg, "date": "not a date"})
            assert conn.send_error.call_args.args[1] == "invalid_format"
            conn.send_result.assert_not_called()
            with patch("custom_components.binnacle.websocket.dt_util.now", return_value=NOW):
                await websocket.summary.__wrapped__(hass, conn, msg)
            summary = conn.send_result.call_args.args[1]
            assert summary["count"] == 1 and summary["distance"] == 1000
            assert "_points" not in json.dumps(summary) and "origin_since" not in json.dumps(
                summary
            )
        finally:
            await home.close()

    asyncio.run(run())


def test_sensor_units_updates_midnight_and_deletion(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        await home.start()
        try:
            with patch("custom_components.binnacle.coordinator.dt_util.now", return_value=NOW):
                journey = trip("a", DAY.start + 10, DAY.start + 110, metres=1609.344)
                arrival = Fix(1.01, 2, journey.last, 5)
                track = Track(last=arrival, anchor=arrival, since=arrival.t)
                await home.commit(
                    MEMBER,
                    track,
                    Change(journey, [(journey.start, 1, 2, 0), (arrival.t, 1.01, 2, 0)]),
                )
                for units, value in [(METRIC_SYSTEM, 1.61), (US_CUSTOMARY_SYSTEM, 1)]:
                    hass.config.units = units
                    entities = []
                    await sensor.async_setup_entry(hass, home.entry, entities.extend)
                    by_id = {s.field: s for s in entities}
                    assert not by_id["distance_today"].entity_registry_enabled_default
                    assert by_id["distance_today"].native_value == value
                    assert by_id["distance_week"].native_unit_of_measurement == units.length_unit
                    assert by_id["trips_today"].native_value == 1
            with patch(
                "custom_components.binnacle.coordinator.dt_util.now",
                return_value=NOW + timedelta(days=1),
            ):
                await home.tick()
                assert (
                    by_id["trips_today"].native_value == 0 and by_id["trips_week"].native_value == 1
                )
                assert await home.delete_trip(MEMBER, "a")
                assert by_id["distance_week"].native_value == 0
        finally:
            await home.close()

    asyncio.run(run())


def test_departure_retains_stop_evidence_across_restart_and_gap():
    t = DAY.start
    track = Track()
    track.ingest(Fix(1, 2, t, 5), [])
    track.ingest(Fix(1, 2, t + 100, 5), [])
    track.ingest(Fix(1.005, 2, t + 150, 5), [])
    departure = track.ingest(Fix(1.010, 2, t + 190, 5), [])
    assert departure.trip.origin_baseline and departure.trip.origin_since == t
    assert departure.trip.start == t + 100
    arrival = track.ingest(Fix(1.010, 2, t + 500, 5), [])
    assert arrival.trip.reason == "arrival"
    track = Track.restore(asdict(track))
    track.ingest(Fix(1.005, 2, t + 550, 5), [])
    departure = track.ingest(Fix(1, 2, t + 600, 5), [])
    assert not departure.trip.origin_baseline and departure.trip.origin_since == t + 190
    track.ingest(Fix(1, 2, t + 3000, 5), [])
    assert track.baseline and track.since == t + 3000


def test_trip_paging_does_not_truncate_totals():
    rows = [row(trip(str(i), DAY.start + i * 60, DAY.start + i * 60 + 30)) for i in range(35)]
    first = summarize(rows, DAY, [], set(), Track(), False)
    second = summarize(rows, DAY, [], set(), Track(), False, 30)
    assert first["count"] == second["count"] == 35
    assert first["distance"] == second["distance"] == 35000
    assert len(first["trips"]) == 30 and len(second["trips"]) == 5
    assert second["trips"][-1]["id"] == "0"
