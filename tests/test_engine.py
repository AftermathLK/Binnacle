"""A synthetic straight road near the equator, with positions in metres."""

import math
from dataclasses import asdict

import pytest

from custom_components.binnacle.const import DEFAULTS
from custom_components.binnacle.engine import Change, Fix, Place, Track, distance, movement, resolve

M = 111195
HOME = Place(0, 0, "zone.home", "Home", 100)
WORK = Place(0, 2000 / M, "custom.work", "Work", 120)
PLACES = [HOME, WORK]


def fix(t, metres, accuracy=5, speed=None):
    return Fix(0, metres / M, t + 1000, accuracy, speed)


def drive(track, *points, settings=DEFAULTS):
    return [track.ingest(fix(*point), PLACES, settings) for point in points]


def kinds(changes):
    return [kind for change in changes if change for kind, _ in change.events]


def test_jitter_spike_and_unconfirmed_departure():
    t = Track()
    changes = drive(
        t, (0, 0), (30, 105), (60, 116), (90, 122), (100, 93), (110, 203, 150), (140, 100)
    )
    assert t.place == HOME and not t.pending
    assert not kinds(changes)
    assert t.since == 1000 and t.speed == 0


def test_named_trip_traffic_light_pass_through_and_arrival():
    t = Track()
    events = drive(
        t,
        (0, 0),
        (20, 140),
        (55, 580),
        (90, 880),
        (175, 880),
        (210, 1310),
        (250, 1900),
        (275, 2150),
        (300, 2000),
        (370, 2004),
        (420, 2001),
    )
    assert kinds(events) == ["departure", "arrival", "trip_ended"]
    trip = events[-1].trip
    assert (trip.origin, trip.destination, trip.reason) == ("Home", "Work", "arrival")
    assert trip.summary()["duration"] == 300
    assert trip.distance == pytest.approx(2300, abs=1)
    assert trip.maximum == pytest.approx(590 / 40, abs=0.01)
    assert trip.summary()["average"] == pytest.approx(2300 / 300, abs=0.01)
    assert t.place == WORK and t.since == 1300 and not t.trip


def test_unnamed_stop_dwell_then_departure():
    t = Track()
    changes = drive(t, (0, 0), (30, 210), (60, 530), (90, 750), (200, 750), (390, 751))
    assert kinds(changes) == ["departure", "arrival", "trip_ended"]
    assert t.place is None and t.anchor and not t.trip
    assert kinds(drive(t, (420, 900), (460, 1100))) == ["departure"]


def test_wrong_time_impossible_jump_and_invalid_data():
    t = Track()
    drive(t, (0, 0), (20, 50))
    for bad in [
        fix(20, 80),
        fix(19, 200),
        fix(21, 5000),
        fix(22, 300, 101),
        Fix(math.nan, 0, 1030),
        Fix(0, 181, 1030),
        fix(30, 0, -1),
    ]:
        assert t.ingest(bad, PLACES) is None
    assert t.last == fix(20, 50)
    assert distance(Fix(0, 179.999, 1), Fix(0, -179.999, 2)) == pytest.approx(222, abs=1)


def test_short_steps_accumulate_across_restart():
    t = Track()
    drive(t, (0, 0), (30, 150), (60, 300))
    for sec in range(1, 61):
        drive(t, (60 + sec, 300 + sec * 1.4))
        if sec == 22:
            t = Track.restore(asdict(t))
    assert t.trip.distance == pytest.approx(384, abs=1)
    assert movement(t.speed) == "walking"


def test_overlap_order_is_deterministic():
    small = Place(0, 20 / M, "zone.a", "Office", 40)
    other = Place(0, 20 / M, "zone.b", "Garage", 40)
    for places in [[HOME, other, small], [other, small, HOME]]:
        assert resolve(fix(0, 0), places) == small
        t = Track()
        t.ingest(fix(0, 0), places)
        assert t.place == small


def test_restart_in_departure_and_arrival_candidates():
    t = Track()
    drive(t, (0, 0), (20, 200))
    t = Track.restore(asdict(t))
    assert kinds(drive(t, (60, 600), (180, 2000))) == ["departure"]
    saved = Track.restore(asdict(t))
    assert saved == t
    assert kinds(drive(saved, (300, 2000))) == ["arrival", "trip_ended"]


def test_gap_and_pause_cannot_bridge_missing_positions():
    t = Track()
    drive(t, (0, 0), (20, 200), (60, 600))
    gap = drive(t, (2500, 2000))[0]
    assert gap.trip.reason == "gap" and gap.trip.last == 1060 and t.place == WORK
    assert kinds([gap]) == ["trip_ended"]
    drive(t, (2520, 1800), (2550, 1500))
    delta = t.pause(True, 3600)
    assert delta.trip.reason == "paused" and not t.last
    assert t.ingest(fix(2650, 800), PLACES) is None
    t.pause(False, 3700)
    assert t.ingest(fix(2650, 800), PLACES) is None
    assert not kinds(drive(t, (2800, 0))) and t.place == HOME


def test_heading_home_fires_once_and_battery_has_hysteresis():
    t = Track()
    assert kinds(drive(t, (0, 2000), (20, 1700), (60, 1400), (80, 1100), (110, 690))) == [
        "departure",
        "heading_home",
    ]
    assert t.trip.heading_home
    change = Change()
    for percent in [21, 20, 19, 21, 18, 25, 20]:
        t.battery(percent, 20, change)
    assert kinds([change]) == ["low_battery", "low_battery"]


@pytest.mark.parametrize(
    ("speed", "activity", "expected"),
    [
        (0, None, "stationary"),
        (1.4, None, "walking"),
        (6, None, "driving"),
        (0, "in_vehicle", "driving"),
        (0, "On Foot", "walking"),
        (15, "Walking", "driving"),
    ],
)
def test_movement(speed, activity, expected):
    assert movement(speed, activity) == expected
