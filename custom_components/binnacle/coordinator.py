"""Home Assistant input adapter, transaction boundary and live projection."""

import asyncio
from copy import deepcopy
from dataclasses import asdict
from datetime import timedelta
from math import isfinite
from time import time

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_time_interval,
)

from .const import ACTIONS, AUXILIARY, DEFAULTS, DOMAIN
from .engine import Change, Fix, Place, Track, movement
from .geocode import Addresses
from .storage import Store

SIGNAL = "binnacle_update"


def number(value, default=None):
    try:
        value = float(value)
        return value if isfinite(value) else default
    except (TypeError, ValueError):
        return default


def usable(state):
    return (
        state is not None
        and state.state not in ("unknown", "unavailable")
        and not state.attributes.get("restored")
    )


def gps(state):
    if not usable(state):
        return None
    attrs = state.attributes
    lat, lon = number(attrs.get("latitude")), number(attrs.get("longitude"))
    if lat is None or lon is None:
        return None
    speed = number(attrs.get("speed"))
    return Fix(
        lat,
        lon,
        state.last_reported.timestamp(),
        number(attrs.get("gps_accuracy"), 0),
        speed if speed is not None and 0 <= speed <= 80 else None,
    )


def make_place(key, name, loc):
    lat, lon = number(loc.get("latitude"), 100), number(loc.get("longitude"), 200)
    radius = number(loc.get("radius"), 100)
    if -90 <= lat <= 90 and -180 <= lon <= 180 and radius > 0:
        return Place(lat, lon, key, name, radius)
    return None


class Household:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.members = entry.options["members"]
        self.settings = {**DEFAULTS, **entry.options.get("tracking", {})}
        self.maps = entry.options.get("maps", {})
        self.store = Store(hass.config.path(".storage", f"binnacle-{entry.entry_id}.sqlite3"))
        self.tracks = {}
        self.lock = asyncio.Lock()
        self.closed = False
        self.listeners = []
        self.addresses = Addresses(hass, self.maps.get("geocoder"), self.notify)
        self.actions = {}

    def places(self):
        result = []
        for zone in self.hass.states.async_all("zone"):
            if usable(zone) and (p := make_place(zone.entity_id, zone.name, zone.attributes)):
                result.append(p)
        for key, custom in self.entry.options.get("places", {}).items():
            if p := make_place(key, custom["name"], custom["location"]):
                result.append(p)
        return result

    @callback
    def notify(self, key=None):
        if not self.closed:
            async_dispatcher_send(self.hass, SIGNAL, key)

    async def start(self):
        await self.store.open()
        await self.prune()
        saved = await self.store.load()
        self.tracks = {key: saved.get(key, Track()) for key in self.members}
        watched = set(self.members)
        for profile in self.members.values():
            watched.update(profile[k] for k in AUXILIARY if profile.get(k))
        self.listeners.extend(
            [
                async_track_state_change_event(self.hass, list(watched), self._state),
                async_track_state_report_event(self.hass, list(self.members), self._state),
                async_track_time_interval(self.hass, self.tick, timedelta(seconds=30)),
                async_track_time_interval(self.hass, self.prune, timedelta(hours=12)),
                self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.close),
            ]
        )
        for key in self.members:
            await self.update(key, self.hass.states.get(key))
        await self.tick()

    async def close(self, *_):
        if self.closed:
            return
        self.closed = True
        for unsubscribe in self.listeners:
            unsubscribe()
        self.listeners.clear()
        await self.addresses.close()
        async with self.lock:
            await self.store.close()

    async def prune(self, *_):
        async with self.lock:
            if not self.closed:
                await self.store.prune(time() - self.settings["retention"] * 86400, self.members)

    async def _state(self, event):
        source = event.data["entity_id"]
        if source in self.members:
            await self.update(source, event.data.get("new_state"))
        for key, profile in self.members.items():
            if any(profile.get(k) == source for k in AUXILIARY):
                await self.update(key)

    def auxiliary(self, key):
        profile = self.members[key]
        result = {}
        source = self.hass.states.get(key)
        for field in AUXILIARY:
            state = self.hass.states.get(profile[field]) if profile.get(field) else None
            result[field] = state.state if usable(state) else None
        battery = number(result["battery"])
        if battery is None and usable(source):
            battery = number(source.attributes.get("battery_level"))
        result["battery"] = round(battery) if battery is not None and 0 <= battery <= 100 else None
        if result["charging"] is not None:
            result["charging"] = result["charging"].lower() in (
                "on",
                "charging",
                "full",
                "true",
                "plugged in",
            )
        return result

    async def commit(self, key, track, delta):
        await self.store.save(key, track, delta)
        self.tracks[key] = track
        for event, fields in delta.events:
            self.hass.bus.async_fire(f"{DOMAIN}_{event}", {"member": key, **fields})
        self.notify(key)

    async def update(self, key, state=None):
        async with self.lock:
            if self.closed or self.tracks[key].paused:
                return
            track = deepcopy(self.tracks[key])
            fix = gps(state)
            delta = track.ingest(fix, self.places(), self.settings) if fix else None
            aux = self.auxiliary(key)
            change = delta or Change()
            track.battery(aux["battery"], self.settings["battery_low"], change)
            if delta or track.low != self.tracks[key].low:
                await self.commit(key, track, change)
            else:
                self.notify(key)
            if (
                delta
                and track.last
                and time() - track.last.t < self.settings["gap"]
                and not track.trip
                and not track.place
                and not track.pending
                and not aux["address"]
            ):
                self.addresses.request(key, track.last)

    async def tick(self, *_):
        async with self.lock:
            if self.closed:
                return
            for key, current in self.tracks.items():
                if current.trip and time() - current.last.t > self.settings["gap"]:
                    track = deepcopy(current)
                    delta = track.interrupt("gap")
                    track.last = track.anchor = current.last
                    await self.commit(key, track, delta)
            self.notify()

    async def action(self, key, action, context=None, enabled=None):
        async with self.lock:
            if self.closed:
                return
            track = deepcopy(self.tracks[key])
            now = time()
            if action == "pause":
                if track.paused == enabled:
                    return
                self.addresses.cancel(key)
                await self.commit(key, track, track.pause(enabled, now))
            elif action in ACTIONS:
                if action == "check_in":
                    track.checked_in = now
                    await self.commit(key, track, Change())
                self.hass.bus.async_fire(
                    f"{DOMAIN}_{action}",
                    {
                        "member": key,
                        "timestamp": now,
                        "paused": track.paused,
                        "user_id": context.user_id if context else None,
                    },
                    context=context,
                )

    def view(self, key):
        track = self.tracks[key]
        source = self.hass.states.get(key)
        name = self.members[key].get("name") or (source.name if source else key)
        result = {"id": key, "name": name, "paused": track.paused, "checked_in": track.checked_in}
        if track.paused:
            return result
        aux = self.auxiliary(key)
        result.update(battery=aux["battery"], charging=aux["charging"], low=track.low)
        if not (fix := track.last):
            return result
        stale = not usable(source) or time() - fix.t > self.settings["gap"]
        address = aux["address"] or self.addresses.get(fix)
        result.update(
            lat=fix.lat,
            lon=fix.lon,
            accuracy=fix.accuracy,
            updated=fix.t,
            stale=stale,
            place=track.place.name if track.place else None,
            address=address,
            since=track.since,
            speed=None if stale else track.speed,
            movement=None if stale else movement(track.speed, aux["activity"]),
            trip=track.trip.summary() if track.trip else None,
        )
        return result

    def snapshot(self, can_read, can_control):
        members = []
        for key in self.members:
            if not self.visible(key, can_read):
                continue
            actions = {
                name: entity_id
                for (owner, name), entity_id in self.actions.items()
                if owner == key and can_control(entity_id)
            }
            members.append({**self.view(key), "actions": actions})
        places = [asdict(p) for p in self.places() if p.id.startswith("custom.") or can_read(p.id)]
        maps = {k: self.maps[k] for k in ("tiles", "url", "credit") if k in self.maps}
        return {"members": members, "places": places if members else [], "maps": maps}

    def visible(self, key, can_read):
        return (
            key in self.members
            and can_read(key)
            and all(
                can_read(self.members[key][field])
                for field in AUXILIARY
                if self.members[key].get(field)
            )
        )
