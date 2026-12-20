"""Exercise real Home Assistant events, entities and flow schemas without a phone."""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry

from custom_components.binnacle import binary_sensor, button, sensor, switch
from custom_components.binnacle.config_flow import BinnacleFlow, BinnacleOptions
from custom_components.binnacle.coordinator import Household


def household(tmp_path):
    (tmp_path / ".storage").mkdir(exist_ok=True)
    hass = HomeAssistant(str(tmp_path))
    entry = SimpleNamespace(
        entry_id="house",
        options={
            "members": {
                "person.jules": {"battery": "sensor.phone", "charging": "binary_sensor.charging"}
            }
        },
    )
    home = entry.runtime_data = Household(hass, entry)
    return hass, home


def test_real_state_updates_pause_persistence_and_controls(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        await entity_registry.async_load(hass)
        events = []

        @callback
        def capture(event):
            events.append(event)

        for kind in ("sos", "low_battery", "check_in"):
            hass.bus.async_listen("binnacle_" + kind, capture)
        hass.states.async_set(
            "zone.home", "1", {"latitude": 1, "longitude": 2, "friendly_name": "Home", "radius": 80}
        )
        attrs = {"latitude": 1, "longitude": 2, "friendly_name": "Jules", "gps_accuracy": 8}
        hass.states.async_set("person.jules", "home", attrs)
        hass.states.async_set("sensor.phone", "70")
        await home.start()
        try:
            entities = []
            for platform in (sensor, binary_sensor, button, switch):
                await platform.async_setup_entry(hass, home.entry, entities.extend)
            fields = {e.field: e for e in entities}
            for entity in entities:
                entity.add_to_platform_start(
                    hass,
                    MagicMock(platform_name="binnacle", platform_data={}, config_entry=home.entry),
                    None,
                )
                entity.entity_id = "sensor.test_" + entity.field
                await entity.add_to_platform_finish()
            assert hass.states.get("sensor.test_place").state == "Home"
            assert fields["battery"].native_value == 70
            assert fields["movement"].native_value == "stationary"
            assert not fields["stale"].is_on
            assert "latitude" not in hass.states.get("sensor.test_place").attributes
            before = home.tracks["person.jules"].last.t
            hass.states.async_set("sensor.phone", "18")
            hass.states.async_set("binary_sensor.charging", "on")
            await hass.async_block_till_done()
            assert home.tracks["person.jules"].last.t == before
            assert fields["low"].is_on and fields["charging"].is_on
            assert hass.states.get("sensor.test_battery").state == "18"
            hass.states.async_set("person.jules", "home", attrs)
            await hass.async_block_till_done()
            assert home.tracks["person.jules"].last.t > before
            hass.states.async_set("person.jules", "unavailable")
            await hass.async_block_till_done()
            assert fields["stale"].is_on and fields["movement"].native_value is None
            await fields["pause"].async_turn_on()
            await fields["sos"].async_press()
            await fields["check_in"].async_press()
            await hass.async_block_till_done()
            assert fields["pause"].is_on and not fields["place"].available
            assert fields["checked_in"].native_value is not None
            snap = home.snapshot(lambda _: True, lambda _: False)["members"][0]
            assert "lat" not in snap and "battery" not in snap and not snap["actions"]
            assert home.snapshot(lambda k: k != "sensor.phone", lambda _: True)["members"] == []
            assert [ev.event_type for ev in events] == [
                "binnacle_low_battery",
                "binnacle_sos",
                "binnacle_check_in",
            ]
            assert "latitude" not in events[1].data and events[1].data["paused"]
            assert (await home.store.load())["person.jules"].paused
            await fields["pause"].async_turn_off()
            assert "lat" not in home.view("person.jules")
            hass.states.async_set("person.jules", "home", attrs)
            await hass.async_block_till_done()
            assert fields["place"].available and fields["place"].native_value == "Home"
        finally:
            await home.close()

    asyncio.run(run())


def test_config_flow_and_options(tmp_path):
    async def run():
        hass, home = household(tmp_path)
        hass.config_entries = MagicMock()
        hass.config_entries.async_entries.return_value = []
        hass.config_entries.async_get_entry.return_value = home.entry
        flow = BinnacleFlow()
        flow.hass = hass
        flow.handler = "binnacle"
        form = await flow.async_step_user()
        data = form["data_schema"]({"members": ["person.jules", "device_tracker.car"]})
        result = await flow.async_step_user(data)
        assert len(result["options"]["members"]) == 2
        opts = BinnacleOptions()
        opts.hass = hass
        opts.handler = "house"
        for step in ("init", "members", "choose_member", "places", "tracking", "maps"):
            assert (await getattr(opts, "async_step_" + step)())["step_id"] == step
        profile = await opts.async_step_choose_member({"member": "person.jules"})
        assert profile["data_schema"]({"battery": "sensor.phone"}) == {"battery": "sensor.phone"}
        form = await opts.async_step_places({"place": "new"})
        loc = {"latitude": 1, "longitude": 2, "radius": 90}
        data = form["data_schema"]({"location": loc, "name": "School"})
        result = await opts.async_step_place(data)
        assert next(iter(result["data"]["places"].values()))["name"] == "School"
        assert (await opts.async_step_maps({"tiles": "custom", "url": "broken"}))["errors"]
        assert (
            await opts.async_step_maps(
                {"tiles": "offline", "geocoder": "https://nominatim.openstreetmap.org"}
            )
        )["errors"]
        maps = (await opts.async_step_maps())["data_schema"]({})
        assert maps["suggestions"] and not maps["venues"]
        assert (await opts.async_step_maps({**maps, "venues": True}))["errors"]["geocoder"]
        maps.update(geocoder="http://nominatim.local", venues=True, suggestions=False)
        assert (await opts.async_step_maps(maps))["data"]["maps"] == maps
        tracking = (await opts.async_step_tracking())["data_schema"]({})
        tracking["arrival"] = tracking["departure"]
        assert (await opts.async_step_tracking(tracking))["errors"]

    asyncio.run(run())
