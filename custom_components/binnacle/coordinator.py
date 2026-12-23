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
from homeassistant.util import dt as dt_util

from .const import ACTIONS, AUXILIARY, DEFAULTS, DOMAIN
from .engine import Change, Fix, Place, Position, Track, movement, resolve
from .geocode import Addresses
from .places import (
    MIN_DAYS,
    VISIT_RADIUS,
    WINDOW,
    describe_trip,
    nearby_saved,
    phone_venue,
    unnamed,
    visit_days,
)
from .storage import Store
from .summary import calendar_period, summarize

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


def stationary_stop(track):
    """Suppress stop actions on a moving baseline, pending departure or interrupted trip."""
    if track.since and not track.pending and track.last and (track.last.speed or 0) <= 2.5:
        return track.anchor
    return None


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
        self.base_options = {k: v for k, v in entry.options.items() if k != "places"}
        self.members = entry.options["members"]
        self.settings = {**DEFAULTS, **entry.options.get("tracking", {})}
        self.maps = entry.options.get("maps", {})
        self.store = Store(hass.config.path(".storage", f"binnacle-{entry.entry_id}.sqlite3"))
        self.tracks = {}
        self.lock = asyncio.Lock()
        self.closed = False
        self.listeners = []
        self.addresses = Addresses(
            hass, self.maps.get("geocoder"), self.address_ready, self.maps.get("venues", False)
        )
        self.days = {}
        self.totals = {}
        self.calendar_day = None
        self.history_versions = dict.fromkeys(self.members, 0)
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

    def visible_places(self, can_read):
        places, hidden = [], set()
        for place in self.places():
            if place.id.startswith("custom.") or can_read(place.id):
                places.append(place)
            else:
                hidden.add(place.name)
        return places, hidden - {p.name for p in places}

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
            await self.refresh_days(key)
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
                expired = await self.store.prune(
                    time() - self.settings["retention"] * 86400, self.members
                )
                for key in self.tracks:
                    await self.refresh_days(key)
                    if expired:
                        self.history_versions[key] += 1
                        await self.refresh_totals(key)
                    self.notify(key)

    async def _state(self, event):
        source = event.data["entity_id"]
        if source in self.members:
            await self.update(source, event.data.get("new_state"))
        for key, profile in self.members.items():
            if any(profile.get(k) == source for k in AUXILIARY):
                await self.update(key, address_changed=profile.get("address") == source)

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

    async def refresh_places(self):
        """Apply place-only edits without disconnecting playback or generating trips."""
        async with self.lock:
            if self.closed:
                return
            places = self.places()
            for key, current in self.tracks.items():
                if current.anchor and not current.pending:
                    updated = resolve(current.anchor, places)
                    if updated != current.place:
                        track = deepcopy(current)
                        track.place = updated
                        await self.store.save(key, track, Change())
                        self.tracks[key] = track
                await self.refresh_days(key)
                self.history_versions[key] += 1
            self.notify()

    async def recent_visits(self, key, places):
        if not self.maps.get("suggestions", True):
            return []
        rows = await self.store.visits(
            key, time() - min(WINDOW, self.settings["retention"] * 86400)
        )
        return [
            (t, lat, lon)
            for t, lat, lon, label in rows
            if unnamed(label) and not resolve(Position(lat, lon), places)
        ]

    async def refresh_days(self, key):
        self.days.pop(key, None)
        track = self.tracks[key]
        if (
            track.anchor
            and track.anchor.accuracy <= VISIT_RADIUS
            and not track.paused
            and not track.place
        ):
            visits = await self.recent_visits(key, self.places())
            days = visit_days(track.anchor, visits)
            if days >= MIN_DAYS:
                self.days[key] = days

    async def history(self, key, before, can_read):
        async with self.lock:
            if self.closed:
                return []
            places, hidden_names = self.visible_places(can_read)
            trips = await self.store.history(key, before)
            visits = await self.recent_visits(key, places) if trips else []
            return [describe_trip(trip, places, visits, hidden_names) for trip in trips]

    async def period_summary(self, key, period, can_read, offset=0):
        """Take a consistent read, then compute larger ranges off the HA event loop."""
        async with self.lock:
            if self.closed:
                return None
            places, hidden = self.visible_places(can_read)
            rows = await self.store.summary_rows(key, period.start, period.end)
            track = deepcopy(self.tracks[key])
            fresh = (
                usable(self.hass.states.get(key))
                and track.last is not None
                and time() - track.last.t <= self.settings["gap"]
            )
        return await self.hass.async_add_executor_job(
            summarize, rows, period, places, hidden, track, fresh, offset
        )

    async def refresh_totals(self, key, now=None):
        now = now or dt_util.now()
        day = calendar_period(now, "day")
        week = calendar_period(now, "week")
        self.totals[key] = await self.store.travel_totals(key, week.start, day.start, day.end)

    async def delete_trip(self, key, trip_id):
        async with self.lock:
            if self.closed or not await self.store.delete_trip(key, trip_id):
                return False
            self.history_versions[key] += 1
            await self.refresh_totals(key)
            await self.refresh_days(key)
            self.notify(key)
            return True

    def venue(self, key, fix):
        source = self.members[key].get("address")
        state = self.hass.states.get(source) if source else None
        return (phone_venue(state, fix) if usable(state) else None) or self.addresses.venue(fix)

    async def address_ready(self, key, fix):
        async with self.lock:
            track = self.tracks[key]
            if self.closed or track.paused or stationary_stop(track) != fix or track.place:
                return
            await self.record_venue(key, fix)
            self.notify(key)

    async def record_venue(self, key, anchor):
        name = self.venue(key, anchor)
        if name and await self.store.set_venue(key, anchor.t, name):
            self.history_versions[key] += 1

    async def commit(self, key, track, delta):
        previous = self.tracks[key]
        if delta.trip:
            if not previous.trip and previous.anchor and not previous.place and previous.since:
                delta.trip.origin_hint = self.venue(key, previous.anchor)
            if delta.trip.reason == "arrival" and not track.place:
                delta.trip.destination_hint = self.venue(key, track.anchor)
                if delta.trip.destination_hint:
                    for kind, fields in delta.events:
                        if kind == "arrival":
                            fields["nearby"] = delta.trip.destination_hint
        await self.store.save(key, track, delta)
        self.tracks[key] = track
        if previous.anchor != track.anchor:
            await self.refresh_days(key)
        if delta.trip and delta.trip.reason:
            self.history_versions[key] += 1
            await self.refresh_totals(key)
        for event, fields in delta.events:
            self.hass.bus.async_fire(f"{DOMAIN}_{event}", {"member": key, **fields})
        self.notify(key)

    async def update(self, key, state=None, *, address_changed=False):
        async with self.lock:
            if self.closed or self.tracks[key].paused:
                return
            track = deepcopy(self.tracks[key])
            fix = gps(state)
            delta = track.ingest(fix, self.places(), self.settings) if fix else None
            aux = self.auxiliary(key)
            change = delta or Change()
            track.battery(aux["battery"], self.settings["battery_low"], change)
            changed = delta is not None or track.low != self.tracks[key].low
            if changed:
                await self.commit(key, track, change)
            if (
                (fix or address_changed)
                and usable(self.hass.states.get(key))
                and stationary_stop(track)
                and time() - track.last.t < self.settings["gap"]
                and not track.place
            ):
                if address_changed and aux["address"]:
                    await self.record_venue(key, track.anchor)
                if not aux["address"] or (
                    self.addresses.venues and not self.venue(key, track.anchor)
                ):
                    self.addresses.request(key, track.anchor)
            if not changed or address_changed:
                self.notify(key)

    async def tick(self, *_):
        async with self.lock:
            if self.closed:
                return
            now = dt_util.now()
            day = (now.date(), str(now.tzinfo))
            if self.calendar_day != day:
                for key in self.tracks:
                    await self.refresh_totals(key, now)
                self.calendar_day = day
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

    def view(self, key, places=None):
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
        stop = stationary_stop(track)
        saved = track.place
        if saved and places is not None:
            saved = next((p for p in places if p.id == saved.id), None)
        if stop and not track.place:
            if places is None:
                places = self.places()
            saved = resolve(stop, places)
        address = aux["address"] or (self.addresses.get(stop) if stop else None)
        if stop and not saved and not track.place and not stale:
            result.update(
                labelable=True,
                visit_days=self.days.get(key),
                nearby=self.venue(key, stop) or nearby_saved(stop, places),
            )
        result.update(
            lat=fix.lat,
            lon=fix.lon,
            accuracy=fix.accuracy,
            updated=fix.t,
            stale=stale,
            place=saved.name if saved else None,
            address=address,
            since=track.since,
            speed=None if stale else track.speed,
            movement=None if stale else movement(track.speed, aux["activity"]),
            trip=track.trip.summary() if track.trip else None,
        )
        if result["trip"]:
            result["trip"].pop("origin_since", None)
            result["trip"].pop("origin_baseline", None)
        return result

    def snapshot(self, can_read, can_control, is_admin=False):
        members = []
        places, hidden_names = self.visible_places(can_read)
        for key in self.members:
            if not self.visible(key, can_read):
                continue
            actions = {
                name: entity_id
                for (owner, name), entity_id in self.actions.items()
                if owner == key and can_control(entity_id)
            }
            view = self.view(key, places)
            if view.get("trip") and view["trip"]["origin"] in hidden_names:
                view["trip"]["origin"] = "Private place"
            members.append(
                {
                    **view,
                    "actions": actions,
                    "can_delete_trip": can_control(key),
                    "can_save_place": is_admin and can_control(key),
                    "history_version": self.history_versions[key],
                }
            )
        maps = {k: self.maps[k] for k in ("tiles", "url", "credit") if k in self.maps}
        return {
            "today": self.calendar_day[0].isoformat() if self.calendar_day else None,
            "members": members,
            "places": [asdict(p) for p in places] if members else [],
            "maps": maps,
        }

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
