"""Household-only suggestions, confirmation and trip deletion."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from time import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.core import callback

from custom_components.binnacle import _reload, websocket
from custom_components.binnacle.coordinator import Household
from custom_components.binnacle.engine import Change, Fix, Place, Position, Track, Trip, label
from custom_components.binnacle.geocode import Addresses, venue_name
from custom_components.binnacle.places import nearby_saved, phone_venue, visit_days

from .test_homeassistant import household

MEMBER = "person.jules"
DAY = 86400


async def add_trip(home, key, ending, *, member=MEMBER, lat=1, accuracy=8, reason="arrival"):
    point = Position(lat, 2)
    trip = Trip(key, "Home", ending - 600, ending, reason=reason, arrival_accuracy=accuracy)
    if reason == "arrival":
        trip.destination = label(point, None)
    delta = Change(trip, [(trip.start, 1.03, 2, 0), (ending, lat, 2, 0)])
    await home.store.save(member, home.tracks.get(member, Track()), delta)


def connection(admin=True):
    conn = MagicMock()
    conn.user.is_admin = admin
    conn.user.permissions.check_entity.return_value = True
    return conn


def test_delete_trip_scopes_cascade_permissions_and_live_history(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        hass.data["binnacle"] = home
        await home.start()
        try:
            now = time()
            await add_trip(home, "glitch", now - DAY)
            await add_trip(home, "other", now - DAY, member="person.other")
            await add_trip(home, "ongoing", now, reason=None)
            await add_trip(home, "gap", now - 2 * DAY, reason="gap")
            msg = {"id": 1, "member": MEMBER, "trip": "glitch"}
            for rule in (
                lambda key, policy: policy == POLICY_READ,
                lambda key, policy: key != "sensor.phone",
            ):
                denied = connection()
                denied.user.permissions.check_entity.side_effect = rule
                await websocket.delete_trip.__wrapped__(hass, denied, msg)
                assert denied.send_error.call_args.args[1] == "not_allowed"
            assert len(await home.store.route(MEMBER, "glitch")) == 2
            allowed = connection(admin=False)
            for key in ("other", "ongoing", "missing"):
                await websocket.delete_trip.__wrapped__(hass, allowed, {**msg, "trip": key})
                assert allowed.send_error.call_args.args[1] == "not_found"
            await websocket.delete_trip.__wrapped__(hass, allowed, msg)
            allowed.send_result.assert_called_once_with(1)
            assert home.history_versions[MEMBER] == 1
            assert not await home.store.delete_trip(MEMBER, "glitch")
            assert not await home.store.set_venue(MEMBER, now - DAY, "Old stop")
            assert not await home.store.db.execute_fetchall(
                "SELECT trip FROM points WHERE trip='glitch'"
            )
            assert await home.store.route("person.other", "other")
            assert await home.store.route(MEMBER, "ongoing")
            assert await home.store.delete_trip(MEMBER, "gap")
        finally:
            await home.close()

    asyncio.run(run())


def test_suggestions_are_distinct_local_days_and_forget_deletions(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        hass.states.async_set(
            MEMBER, "not_home", {"latitude": 1, "longitude": 2, "gps_accuracy": 8}
        )
        await home.start()
        try:
            now = time()
            await add_trip(home, "mon", now - 3 * DAY)
            await add_trip(home, "duplicate", now - 3 * DAY)
            await add_trip(home, "tue", now - 2 * DAY, lat=1.0002)
            await add_trip(home, "far", now - 4 * DAY, lat=1.002)
            await add_trip(home, "other", now - 5 * DAY, member="person.other")
            await add_trip(home, "old", now - 31 * DAY)
            await add_trip(home, "gap", now - 6 * DAY, reason="gap")
            await add_trip(home, "inaccurate", now - 7 * DAY, accuracy=95)
            await home.refresh_days(MEMBER)
            assert not home.view(MEMBER)["visit_days"]
            await add_trip(home, "wed", now - DAY, lat=0.99991)
            await home.refresh_days(MEMBER)
            assert home.view(MEMBER)["visit_days"] == 3
            trips = await home.history(MEMBER, now, lambda _: True)
            assert trips[0]["destination"] == "Unnamed stop" and trips[0]["visit_days"] == 3
            assert all("labelable" not in row for row in trips if row["reason"] != "arrival")
            home.maps["suggestions"] = False
            assert "visit_days" not in (await home.history(MEMBER, now, lambda _: True))[0]
            home.maps["suggestions"] = True
            assert await home.delete_trip(MEMBER, "mon")
            assert home.view(MEMBER)["visit_days"] == 3
            assert await home.delete_trip(MEMBER, "duplicate")
            assert not home.view(MEMBER)["visit_days"]
            await home.action(MEMBER, "pause", enabled=True)
            assert "labelable" not in home.view(MEMBER) and "nearby" not in home.view(MEMBER)
        finally:
            await home.close()

    asyncio.run(run())


def test_stop_label_requires_admin_and_real_stop_then_updates_history(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        hass.data["binnacle"] = home
        hass.states.async_set(
            MEMBER, "not_home", {"latitude": 1, "longitude": 2, "gps_accuracy": 5}
        )
        hass.config_entries = MagicMock()

        def update(entry, options):
            entry.options = options

        hass.config_entries.async_update_entry.side_effect = update
        await home.start()
        try:
            now = time()
            await add_trip(home, "arrived", now - 100)
            await add_trip(home, "paused", now - 200, reason="paused")
            msg = {"id": 1, "member": MEMBER, "trip": "arrived", "name": " Work ", "radius": 60}
            conn = connection(admin=False)
            await websocket.save_place.__wrapped__(hass, conn, msg)
            assert conn.send_error.call_args.args[1] == "not_allowed"
            conn = connection()
            for key in ("paused", "gone"):
                await websocket.save_place.__wrapped__(hass, conn, {**msg, "trip": key})
                assert conn.send_error.call_args.args[1] == "not_found"
            await websocket.save_place.__wrapped__(hass, conn, {**msg, "name": "   "})
            assert conn.send_error.call_args.args[1] == "invalid_format"
            hass.config_entries.async_update_entry.assert_not_called()
            await websocket.save_place.__wrapped__(hass, conn, msg)
            await _reload(hass, home.entry)
            [saved] = home.entry.options["places"].values()
            assert saved == {
                "name": "Work",
                "location": {"latitude": 1, "longitude": 2, "radius": 60},
            }
            assert home.view(MEMBER)["place"] == "Work"
            first = (await home.history(MEMBER, now, lambda _: True))[0]
            assert first["destination"] == "Work" and not first.get("labelable")
            await websocket.save_place.__wrapped__(hass, conn, msg)
            assert conn.send_error.call_args.args[1] == "not_found"
            hass.config_entries.async_update_entry.assert_called_once()
        finally:
            await home.close()

    asyncio.run(run())


def test_live_hint_confirmation_automation_and_restart(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        home.members[MEMBER]["address"] = "sensor.address"
        hass.data["binnacle"] = home
        hass.states.async_set(
            MEMBER, "not_home", {"latitude": 1, "longitude": 2, "gps_accuracy": 8}
        )
        hass.states.async_set(
            "sensor.address", "Main St", {"AreasOfInterest": ["Cafe"], "Location": [1, 2]}
        )
        hass.config_entries = MagicMock()

        def update(entry, options):
            entry.options = options

        hass.config_entries.async_update_entry.side_effect = update
        arrivals = []

        @callback
        def capture(event):
            arrivals.append(event.data)

        hass.bus.async_listen("binnacle_arrival", capture)
        await home.start()
        try:
            now = time()
            home.tracks[MEMBER] = Track()

            async def report(lat, t):
                track = deepcopy(home.tracks[MEMBER])
                delta = track.ingest(Fix(lat, 2, t, 8), home.places())
                assert delta is not None
                await home.commit(MEMBER, track, delta)

            for lat, age in [(1.01, 500), (1.005, 450), (1, 380), (1, 65)]:
                await report(lat, now - age)
            await hass.async_block_till_done()
            assert len(arrivals) == 1 and arrivals[0]["place"] == "Away"
            assert arrivals[0]["nearby"] == "Cafe" and arrivals[0]["place_id"] is None
            assert home.view(MEMBER)["nearby"] == "Cafe"
            msg = {"id": 1, "member": MEMBER, "name": "Work", "since": now - 380, "radius": 60}
            conn = connection()
            await websocket.save_place.__wrapped__(hass, conn, {**msg, "since": now - 381})
            assert conn.send_error.call_args.args[1] == "not_found"
            hass.config_entries.async_update_entry.assert_not_called()
            await websocket.save_place.__wrapped__(hass, conn, msg)
            conn.send_result.assert_called_once()
            await _reload(hass, home.entry)
            assert home.view(MEMBER)["place"] == "Work"
            assert len(arrivals) == 1
            for lat, offset in [(1.005, 0), (1.01, 40), (1, 100), (1, 230)]:
                await report(lat, now + offset)
            await hass.async_block_till_done()
            assert len(arrivals) == 2 and arrivals[1]["place"] == "Work"
            assert arrivals[1]["place_id"].startswith("custom.") and "nearby" not in arrivals[1]
            await home.close()
            home = Household(hass, home.entry)
            await home.start()
            assert home.view(MEMBER)["place"] == "Work"
            trips = await home.history(MEMBER, now + 500, lambda _: True)
            assert [trip["destination"] for trip in trips] == ["Work", "Work"]
            assert all("_points" not in trip for trip in trips)
        finally:
            await home.close()

    asyncio.run(run())


def test_zone_permissions_and_exact_small_place_boundary(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        hass.states.async_set(
            MEMBER, "not_home", {"latitude": 1, "longitude": 2, "gps_accuracy": 5}
        )
        hass.states.async_set(
            "zone.office",
            "0",
            {"friendly_name": "Office", "radius": 50, "latitude": 1.0006, "longitude": 2},
        )
        await home.start()
        try:
            assert home.view(MEMBER)["nearby"] == "Office"
            snap = home.snapshot(lambda k: k != "zone.office", lambda _: True)
            assert not snap["places"] and not snap["members"][0]["nearby"]
            now = time()
            await add_trip(home, "tiny", now - 60, lat=1.000049)
            hass.states.async_set(
                "zone.small",
                "0",
                {"friendly_name": "Kiosk", "radius": 10, "latitude": 1.00011, "longitude": 2},
            )
            [visible] = await home.history(MEMBER, now, lambda _: True)
            assert visible["destination"] == "Kiosk"
            [hidden] = await home.history(MEMBER, now, lambda k: not k.startswith("zone."))
            assert hidden["destination"] == "Unnamed stop"
        finally:
            await home.close()

    asyncio.run(run())


def test_local_calendar_midnight_and_ambiguous_nearby_places():
    point = Position(0, 0)
    east = Place(0, 0.0006, "custom.e", "East", 50)
    west = Place(0, -0.0006, "custom.w", "West", 50)
    assert nearby_saved(point, [east]) == "East"
    assert nearby_saved(point, [east, west]) is None
    assert nearby_saved(Position(0.01, 0), [east]) is None
    with patch("custom_components.binnacle.places.dt_util.as_local", side_effect=lambda d: d):
        assert visit_days(point, [(86399, 0, 0), (86400, 0, 0), (86500, 0, 0)]) == 2


def test_phone_and_local_server_hints_are_proximity_checked():
    now = time()
    fix = Fix(1, 2, now, 12)
    state = SimpleNamespace(
        last_updated=datetime.fromtimestamp(now, UTC),
        attributes={"AreasOfInterest": ["McDonald's"], "Location": [1, 2]},
    )
    assert phone_venue(state, fix) == "McDonald's"
    state.attributes["AreasOfInterest"].append("Other")
    assert not phone_venue(state, fix)
    state.attributes = {"premises": "Cafe", "location": [1, 2]}
    assert not phone_venue(state, Fix(1, 2, now + 700, 10))
    assert not phone_venue(state, Fix(1.001, 2, now, 10))
    poi = {"category": "amenity", "name": "McDonald's", "lat": "1.0001", "lon": "2"}
    assert venue_name(poi, fix) == "McDonald's"
    assert not venue_name({**poi, "category": "highway"}, fix)
    assert not venue_name({**poi, "lon": "2.05"}, fix)
    assert not venue_name(poi, Fix(1, 2, now, 70))


def test_moving_baseline_and_distant_poi_fallback(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        attrs = {"latitude": 1.00014, "longitude": 2, "gps_accuracy": 8}
        hass.states.async_set(MEMBER, "not_home", {**attrs, "speed": 12})
        home.addresses = Addresses(hass, "http://example.invalid", home.address_ready, True)
        home.addresses._reverse = AsyncMock(
            side_effect=[
                {"name": "Far cafe", "lat": 1.05, "lon": 2, "category": "amenity"},
                {"display_name": "Main Street"},
            ]
        )
        await home.start()
        try:
            home.addresses._reverse.assert_not_awaited()
            assert "labelable" not in home.view(MEMBER)
            hass.states.async_set(MEMBER, "not_home", {**attrs, "speed": 0})
            await hass.async_block_till_done()
            assert home.view(MEMBER)["address"] == "Main Street"
            assert not home.view(MEMBER)["nearby"]
            assert [call.args[1] for call in home.addresses._reverse.await_args_list] == [
                "poi",
                "address",
            ]
            hass.states.async_set(MEMBER, "unavailable")
            await hass.async_block_till_done()
            assert "labelable" not in home.view(MEMBER)
        finally:
            await home.close()

    asyncio.run(run())


def test_optional_geocoder_cache_and_history_hint(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        hass.states.async_set(
            MEMBER, "not_home", {"latitude": 1.00014, "longitude": 2, "gps_accuracy": 5}
        )
        await home.start()
        try:
            anchor = home.tracks[MEMBER].anchor
            await add_trip(home, "venue", anchor.t, lat=anchor.lat)
            assert home.addresses.key(anchor) == (1.0, 2)
            assert not home.addresses.tasks
            home.addresses = Addresses(hass, "http://example.invalid", home.address_ready, True)
            home.addresses._reverse = AsyncMock(
                return_value={
                    "name": "Cafe",
                    "category": "amenity",
                    "lat": "1.0001",
                    "lon": "2",
                    "display_name": "Cafe, Main St",
                }
            )
            await home.addresses.lookup(MEMBER, anchor)
            await home.addresses.lookup(MEMBER, anchor)
            home.addresses._reverse.assert_awaited_once_with((1.0001, 2), "poi")
            assert home.view(MEMBER)["nearby"] == "Cafe"
            [trip] = await home.history(MEMBER, time() + 1, lambda _: True)
            assert trip["destination"] == "Near Cafe"
            assert trip["labelable"]
            await home.action(MEMBER, "pause", enabled=True)
            await home.address_ready(MEMBER, anchor)
            assert not home.view(MEMBER).get("nearby")
        finally:
            await home.close()

    asyncio.run(run())
