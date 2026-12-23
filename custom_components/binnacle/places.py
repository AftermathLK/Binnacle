"""Place suggestions from retained trips. No location profiles or external searches."""

import re

from homeassistant.util import dt as dt_util

from .engine import Position, distance, resolve

# Older releases stored four-decimal coordinates as the label of an unnamed stop.
_UNNAMED = re.compile(r"(-?\d{1,2}\.\d{4}), (-?\d{1,3}\.\d{4})")
VISIT_RADIUS = 60
MIN_DAYS = 3
WINDOW = 30 * 86400


def unnamed(label):
    if match := _UNNAMED.fullmatch(label or ""):
        return Position(float(match[1]), float(match[2]))
    return None


def nearby_saved(point, places):
    """A point just outside a saved place may be nearby, never a confirmed arrival."""
    if getattr(point, "accuracy", 0) > 40:
        return None
    candidates = sorted(
        (d, p.id, p.name)
        for p in places
        if p.radius < (d := distance(point, p)) <= min(p.radius + 35, 120)
    )
    if not candidates or (len(candidates) > 1 and candidates[1][0] - candidates[0][0] < 15):
        return None
    return candidates[0][2]


def phone_venue(state, fix):
    """Accept a single nearby point of interest from a fresh Companion address sensor."""
    if not state or fix.accuracy > 40 or abs(state.last_updated.timestamp() - fix.t) > 600:
        return None
    attrs = state.attributes
    names = attrs.get("AreasOfInterest") or attrs.get("areas_of_interest")
    if isinstance(names, (list, tuple)):
        names = names[0] if len(names) == 1 else None
    name = names or attrs.get("premises")
    if not isinstance(name, str) or not name.strip() or name.lower() in {"none", "unknown", "n/a"}:
        return None
    coords = attrs.get("Location") or attrs.get("location")
    if isinstance(coords, str):
        coords = coords.strip("()[]").split(",")
    if isinstance(coords, dict):
        coords = [coords.get("latitude"), coords.get("longitude")]
    if not isinstance(coords, (list, tuple)) or len(coords) != 2:
        coords = [attrs.get("latitude"), attrs.get("longitude")]
    try:
        point = Position(float(coords[0]), float(coords[1]))
    except (ValueError, TypeError, OverflowError):
        return None
    if -90 <= point.lat <= 90 and -180 <= point.lon <= 180 and distance(fix, point) <= 50:
        return name.strip()[:80]
    return None


def visit_days(point, visits):
    """Use HA calendar days and a fixed centre. Repeated pings cannot grow the cluster."""
    return len(
        {
            dt_util.as_local(dt_util.utc_from_timestamp(t)).date()
            for t, lat, lon in visits
            if distance(point, Position(lat, lon)) <= VISIT_RADIUS
        }
    )


def describe_trip(trip, places, visits, hidden_names):
    """Re-evaluate previously unnamed stops against today's saved places at read time."""
    samples = trip.pop("_points", {})
    trip.pop("origin_since", None)
    trip.pop("origin_baseline", None)
    for field in ("origin", "destination"):
        hint = trip.pop(field + "_hint", None)
        point = unnamed(trip.get(field))
        if point is None:
            if trip.get(field) in hidden_names:
                trip[field] = "Private place"
            elif trip.get(field) and field in samples and None not in samples[field]:
                if current := resolve(Position(*samples[field]), places):
                    trip[field] = current.name
            continue
        if field in samples and None not in samples[field]:
            point = Position(*samples[field])
        if place := resolve(point, places):
            trip[field] = place.name
            continue
        accuracy = trip.get("arrival_accuracy", 0) if field == "destination" else 0
        if accuracy <= 40:
            hint = hint or nearby_saved(point, places)
        else:
            hint = None
        trip[field] = f"Near {hint}" if hint else "Unnamed stop"
        if field == "destination" and trip["reason"] == "arrival":
            trip["labelable"] = True
            trip["nearby"] = hint
            days = visit_days(point, visits) if accuracy <= VISIT_RADIUS else 0
            if days >= MIN_DAYS:
                trip["visit_days"] = days
    return trip
