"""Deterministic GPS state machine. No I/O, timers or Home Assistant imports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from itertools import pairwise
from math import asin, cos, isfinite, radians, sin, sqrt
from uuid import uuid4

from .const import DEFAULTS


@dataclass(frozen=True)
class Position:
    lat: float
    lon: float


@dataclass(frozen=True)
class Place(Position):
    id: str
    name: str
    radius: float


@dataclass(frozen=True)
class Fix(Position):
    t: float
    accuracy: float = 0
    speed: float | None = None

    def valid(self, limit):
        return (
            -90 <= self.lat <= 90
            and -180 <= self.lon <= 180
            and 0 <= self.accuracy <= limit
            and isfinite(self.t)
            and self.t > 0
        )


def distance(a: Position, b: Position) -> float:
    """Great-circle distance in metres, including across the date line."""
    x = sin(radians(b.lat - a.lat) / 2) ** 2
    y = cos(radians(a.lat)) * cos(radians(b.lat)) * sin(radians(b.lon - a.lon) / 2) ** 2
    return 12742000 * asin(sqrt(min(1, x + y)))


def resolve(fix, places):
    """Prefer the smallest containing circle, then nearest, then stable ID."""
    matches = [(p.radius, d, p.id, p) for p in places if (d := distance(p, fix)) <= p.radius]
    return min(matches)[-1] if matches else None


def label(fix, place):
    return place.name if place else f"{fix.lat:.4f}, {fix.lon:.4f}"


@dataclass
class Trip:
    id: str
    origin: str
    start: float
    last: float
    distance: float = 0
    maximum: float = 0
    destination: str | None = None
    reason: str | None = None
    heading_home: bool = False
    home_distance: float = 0
    origin_hint: str | None = None
    destination_hint: str | None = None
    arrival_accuracy: float = 0
    # The departure belongs to this specific stationary interval. A missing
    # timestamp identifies pre-1.2 journeys with no explicit evidence.
    origin_since: float | None = None
    origin_baseline: bool = False

    def summary(self):
        data = asdict(self)
        data.pop("home_distance")
        duration = self.last - self.start
        return {
            **data,
            "duration": duration,
            "average": self.distance / duration if duration else 0,
        }


@dataclass
class Change:
    """One transaction. A final summary can accompany new points or stand alone."""

    trip: Trip | None = None
    points: list = field(default_factory=list)
    events: list = field(default_factory=list)

    def emit(self, kind, **fields):
        self.events.append((kind, fields))


@dataclass
class Track:
    last: Fix | None = None
    anchor: Fix | None = None
    place: Place | None = None
    since: float | None = None
    pending: list[Fix] = field(default_factory=list)
    trip: Trip | None = None
    odometer: Fix | None = None
    stop: Fix | None = None
    target: Place | None = None
    stop_distance: float = 0
    stop_maximum: float = 0
    speed: float = 0
    paused: bool = False
    resume_after: float = 0
    low: bool = False
    checked_in: float | None = None
    baseline: bool = False

    @classmethod
    def restore(cls, data):
        data = dict(data)
        for key, model in (
            ("last", Fix),
            ("anchor", Fix),
            ("odometer", Fix),
            ("place", Place),
            ("stop", Fix),
            ("target", Place),
            ("trip", Trip),
        ):
            if data.get(key) is not None:
                data[key] = model(**data[key])
        data["pending"] = [Fix(**f) for f in data.get("pending", [])]
        return cls(**data)

    def _settle(self, fix, place, since):
        self.anchor = fix
        self.place = place
        self.since = since
        self.speed = 0
        self.pending.clear()
        self.odometer = self.stop = self.target = self.trip = None

    def interrupt(self, reason):
        delta = Change()
        if self.trip:
            self.trip.reason = reason
            delta.trip = self.trip
            delta.emit("trip_ended", trip_id=self.trip.id, reason=reason)
        self._settle(None, None, None)
        self.last = None
        return delta

    def pause(self, enabled, now):
        delta = self.interrupt("paused")
        self.paused = enabled
        self.resume_after = now
        self.low = False
        return delta

    def battery(self, value, threshold, delta):
        if value is None or self.paused:
            return
        if not self.low and value <= threshold:
            self.low = True
            delta.emit("low_battery", battery=value)
        elif value >= threshold + 5:
            self.low = False

    def ingest(self, fix: Fix, places, settings=DEFAULTS) -> Change | None:
        """Return None for rejected fixes. Never use elapsed wall time as an arrival."""
        prev = self.last
        if (
            self.paused
            or not fix.valid(settings["accuracy"])
            or fix.t <= self.resume_after
            or (prev and fix.t <= prev.t)
        ):
            return None
        delta = Change()
        if prev and fix.t - prev.t > settings["gap"]:
            delta = self.interrupt("gap")
            prev = None
        here = resolve(fix, places)
        if not prev:
            self.last = fix
            self._settle(fix, here, fix.t)
            self.baseline = True
            return delta

        elapsed = fix.t - prev.t
        travelled = distance(prev, fix)
        if travelled > 80 * elapsed + prev.accuracy + fix.accuracy:
            return None
        self.last = fix
        margin = max(settings["jitter"], fix.accuracy)
        if self.trip:
            self._advance(prev, fix, here, places, settings, delta)
            return delta

        # A more specific place inside the current place must win consistently.
        # Do not interpret a zone rename/resize as a departure.
        if self.place:
            self.place = next((p for p in places if p.id == self.place.id), None)
        if self.place:
            inside = distance(fix, self.place) <= self.place.radius + margin
            more_specific = here and here.radius < self.place.radius
            if inside and not more_specific:
                self.pending.clear()
                self.speed = 0
                return delta
        elif distance(fix, self.anchor) <= max(40, margin * 2) and not here:
            self.pending.clear()
            self.speed = 0
            return delta
        elif here and distance(self.anchor, here) <= here.radius:
            self._settle(fix, here, self.since)
            return delta

        if not self.pending:
            self.pending.append(prev)
        self.pending.append(fix)
        self.speed = speed_for(prev, fix)
        if fix.t - self.pending[1].t < settings["departure"]:
            # Bound memory even for high-frequency GPS sources.
            if len(self.pending) > 512:
                del self.pending[2::2]
            return delta

        origin = label(self.anchor, self.place)
        route, self.pending = self.pending, []
        start = route[0]
        self.trip = Trip(
            uuid4().hex,
            origin,
            start.t,
            start.t,
            origin_since=self.since,
            origin_baseline=self.baseline,
        )
        self.baseline = False
        delta.emit(
            "departure",
            place=self.place.name if self.place else "Away",
            place_id=self.place.id if self.place else None,
            trip_id=self.trip.id,
            timestamp=route[1].t,
        )
        self.anchor = self.place = self.since = None
        delta.points.append((start.t, start.lat, start.lon, 0))
        for before, point in pairwise(route):
            self._advance(before, point, resolve(point, places), places, settings, delta)
            if not self.trip:
                break
        return delta

    def _advance(self, prev, fix, here, places, settings, delta):
        trip = self.trip
        delta.trip = trip
        # Several short steps can add up to real travel. Keep measuring from
        # the last counted point instead of discarding every short segment.
        reference = self.odometer or prev
        movement = distance(reference, fix)
        if movement > max(3, min(fix.accuracy, reference.accuracy) * 0.5):
            trip.distance += movement
            self.speed = speed_for(reference, fix)
            self.odometer = fix
        else:
            self.odometer = reference
            if fix.speed is not None or fix.t - reference.t >= 5:
                self.speed = speed_for(prev, fix)
        trip.maximum = max(trip.maximum, self.speed)
        trip.last = fix.t
        delta.points.append((fix.t, fix.lat, fix.lon, self.speed))

        home = next((p for p in places if p.id == "zone.home"), None)
        if home and not trip.heading_home:
            now = distance(fix, home)
            trip.home_distance = max(trip.home_distance, distance(prev, home), now)
            if (
                home.radius < now <= 5000
                and trip.home_distance - now >= 250
                and now < distance(prev, home)
            ):
                trip.heading_home = True
                delta.emit("heading_home", trip_id=trip.id, distance=round(now))

        # Require a cluster around a fixed point for unnamed stops. A traffic
        # light cannot close a trip unless it lasts the full stop interval.
        if (
            not self.stop
            or (here.id if here else None) != (self.target.id if self.target else None)
            or (
                not here
                and (distance(self.stop, fix) > max(35, settings["jitter"]) or self.speed > 2.5)
            )
        ):
            self.stop = fix
            self.target = here
            self.stop_distance = trip.distance
            self.stop_maximum = trip.maximum
            return
        dwell = settings["arrival"] if here else settings["stop"]
        if fix.t - self.stop.t < dwell:
            return
        trip.destination = label(self.stop, here)
        trip.arrival_accuracy = self.stop.accuracy
        trip.reason = "arrival"
        # Dwell confirms arrival, but isn't part of the journey.
        trip.last = self.stop.t
        trip.distance = self.stop_distance
        trip.maximum = self.stop_maximum
        delta.emit(
            "arrival",
            place=here.name if here else "Away",
            place_id=here.id if here else None,
            trip_id=trip.id,
            timestamp=trip.last,
        )
        delta.emit("trip_ended", trip_id=trip.id, reason="arrival")
        self._settle(self.stop, here, trip.last)


def speed_for(prev, fix):
    if fix.speed is not None and 0 <= fix.speed <= 80:
        return fix.speed
    metres = distance(prev, fix)
    if metres <= max(3, min(prev.accuracy, fix.accuracy) * 0.5):
        return 0
    return min(80, metres / (fix.t - prev.t))


def movement(speed, activity=None):
    activity = (activity or "").lower().replace("_", " ")
    if speed >= 5 or activity in ("driving", "automotive", "in vehicle", "in car"):
        return "driving"
    if speed >= 0.6 or activity in ("walking", "running", "on foot", "on bicycle", "cycling"):
        return "walking"
    return "stationary"
