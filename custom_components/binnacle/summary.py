"""Read-only calendar reports over retained journeys, with no route scans."""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .engine import Position, resolve
from .places import describe_trip, unnamed

DAY = timedelta(days=1)
PAGE_SIZE = 30


@dataclass(frozen=True)
class Period:
    start: float
    end: float
    first: date
    last: date
    today: date
    previous: date
    following: date
    timezone: str


def midnight(day, zone):
    """Construct each midnight separately so DST days can have 23 or 25 hours."""
    return datetime.combine(day, time.min, tzinfo=zone).timestamp()


def calendar_period(now, period, anchor=None, start=None, end=None):
    """Day, Monday-based week, month or up to 366 inclusive local dates."""
    today, zone = now.date(), now.tzinfo
    day = date.fromisoformat(anchor) if anchor is not None else today
    if period == "custom":
        if anchor is not None or not start or not end:
            raise ValueError("Select both dates")
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        if not 0 <= (last - first).days < 366:
            raise ValueError("Select 1 to 366 days")
    elif start is not None or end is not None:
        raise ValueError("Only custom ranges accept start and end")
    elif period == "day":
        first = last = day
    elif period == "week":
        first = day - timedelta(days=day.weekday())
        last = first + 6 * DAY
    elif period == "month":
        first = day.replace(day=1)
        last = (first + 32 * DAY).replace(day=1) - DAY
    else:
        raise ValueError("Unknown period")
    return Period(
        midnight(first, zone),
        midnight(last + DAY, zone),
        first,
        last,
        today,
        first - DAY,
        last + DAY,
        str(zone),
    )


def _name(point, label, places, hidden):
    if label in hidden:
        return "Private place"
    if point and (place := resolve(point, places)):
        return place.name
    return "Unnamed stop" if not label or unnamed(label) else label


def _stay(previous, current, origin):
    """Only pair an arrival with its own departure. Never bridge an interruption."""
    since = current.get("origin_since")
    if current.get("origin_baseline") and since:
        return since, current["origin"], origin
    if previous is None:
        return None
    arrival, point = previous
    if since is None:
        # Pre-1.2 history has only the original place labels to link visits.
        if arrival["destination"] != current["origin"]:
            return None
    elif since != arrival["last"]:
        return None
    return arrival["last"], arrival["destination"], point


def summarize(rows, period, places, hidden, track, fresh, offset=0):
    """Trips belong to their departure day. Clip each observed stay to the window."""
    start, end = period.start, period.end
    trips, stays = [], {}
    previous = None
    for row in rows:
        raw = json.loads(row[0])
        origin, destination = row[1:3], row[3:5]
        if stay := _stay(previous, raw, origin):
            since, label, coords = stay
            seconds = min(end, raw["start"]) - max(start, since)
            if seconds > 0:
                # A suggested business is not proof of a visit.
                point = Position(*coords) if None not in coords else None
                name = _name(point, label, places, hidden)
                entry = stays.setdefault(name, {"name": name, "duration": 0, "visits": 0})
                entry["duration"] += seconds
                entry["visits"] += 1
        if raw["reason"] and start <= raw["start"] < end:
            samples = {"origin": origin, "destination": destination}
            labeled = describe_trip({**raw, "_points": samples}, places, (), hidden)
            trips.append(
                {
                    k: labeled[k]
                    for k in (
                        "id",
                        "start",
                        "last",
                        "origin",
                        "destination",
                        "duration",
                        "distance",
                        "maximum",
                        "reason",
                    )
                }
            )
        previous = (raw, destination) if raw["reason"] == "arrival" else None

    distance = sum(t["distance"] for t in trips)
    duration = sum(t["duration"] for t in trips)
    active = None
    if fresh and not track.paused and track.last:
        if track.trip and start <= track.trip.start < end:
            active = {
                "kind": "trip",
                "distance": track.trip.distance,
                "duration": track.trip.last - track.trip.start,
            }
        elif track.anchor and track.since and not track.pending:
            seconds = min(end, track.last.t) - max(start, track.since)
            if seconds > 0:
                name = _name(
                    track.anchor, track.place.name if track.place else None, places, hidden
                )
                active = {"kind": "stay", "name": name, "duration": seconds}
    trips.reverse()
    return {
        "start": period.first.isoformat(),
        "end": period.last.isoformat(),
        "today": period.today.isoformat(),
        "timezone": period.timezone,
        "previous": period.previous.isoformat(),
        "next": period.following.isoformat(),
        "count": len(trips),
        "distance": distance,
        "duration": duration,
        "average": distance / duration if duration else None,
        "maximum": max((t["maximum"] for t in trips), default=None),
        "longest": max(trips, key=lambda t: t["distance"], default=None),
        "places": sorted(stays.values(), key=lambda v: (-v["duration"], v["name"])),
        "trips": trips[offset : offset + PAGE_SIZE],
        "active": active,
    }
