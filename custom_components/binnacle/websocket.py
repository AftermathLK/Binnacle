"""Authenticated, permission-filtered live views and paged route reads."""

from math import isfinite
from time import time
from uuid import uuid4

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

try:
    import probatio as vol
except ImportError:  # Older Core releases
    import voluptuous as vol

from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import SIGNAL
from .engine import Position, resolve
from .places import unnamed
from .summary import calendar_period


@websocket_api.websocket_command({vol.Required("type"): "binnacle/subscribe"})
@callback
def subscribe(hass, connection, msg):
    @callback
    def push(_key=None):
        home = hass.data.get(DOMAIN)
        check = connection.user.permissions.check_entity
        data = (
            home.snapshot(
                lambda k: check(k, POLICY_READ),
                lambda k: check(k, POLICY_CONTROL),
                connection.user.is_admin,
            )
            if home
            else None
        )
        connection.send_event(msg["id"], data)

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL, push)
    connection.send_result(msg["id"])
    push()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "binnacle/history",
        vol.Required("member"): str,
        vol.Optional("trip"): str,
        vol.Optional("cursor"): vol.Coerce(float),
    }
)
@websocket_api.async_response
async def history(hass, connection, msg):
    home = hass.data.get(DOMAIN)
    key = msg["member"]
    check = connection.user.permissions.check_entity
    if (
        not home
        or home.closed
        or not home.visible(key, lambda k: check(k, POLICY_READ))
        or not isfinite(msg.get("cursor", 0))
    ):
        connection.send_error(msg["id"], "not_allowed", "Member or history unavailable")
        return
    if "trip" in msg:
        data = await home.store.route(key, msg["trip"], msg.get("cursor", 0))
    else:
        data = await home.history(
            key, msg.get("cursor", time() + 1), lambda k: check(k, POLICY_READ)
        )
    connection.send_result(msg["id"], data)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "binnacle/summary",
        vol.Required("member"): str,
        vol.Optional("period", default="week"): vol.In(["day", "week", "month", "custom"]),
        vol.Optional("date"): str,
        vol.Optional("start"): str,
        vol.Optional("end"): str,
        vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0)),
    }
)
@websocket_api.async_response
async def summary(hass, connection, msg):
    """One member's local calendar summary. Apply the same ACL as trip history."""
    home = hass.data.get(DOMAIN)
    key = msg["member"]

    def readable(entity_id):
        return connection.user.permissions.check_entity(entity_id, POLICY_READ)

    if not home or home.closed or not home.visible(key, readable):
        connection.send_error(msg["id"], "not_allowed", "Member or history unavailable")
        return
    try:
        period = calendar_period(
            dt_util.now(),
            msg.get("period", "week"),
            msg.get("date"),
            msg.get("start"),
            msg.get("end"),
        )
    except (ValueError, OverflowError):
        connection.send_error(
            msg["id"], "invalid_format", "Use valid calendar dates and a range of 1 to 366 days"
        )
        return
    data = await home.period_summary(key, period, readable, msg.get("offset", 0))
    if data is None or home.closed or not home.visible(key, readable):
        connection.send_error(msg["id"], "not_allowed", "Member or history unavailable")
        return
    connection.send_result(msg["id"], data)


def _writable_home(hass, connection, msg, *, admin=False):
    home = hass.data.get(DOMAIN)
    key = msg["member"]
    check = connection.user.permissions.check_entity
    if (
        not home
        or home.closed
        or not home.visible(key, lambda k: check(k, POLICY_READ))
        or not check(key, POLICY_CONTROL)
        or (admin and not connection.user.is_admin)
    ):
        connection.send_error(msg["id"], "not_allowed", "This action is not available")
        return None
    return home


@websocket_api.websocket_command(
    {
        vol.Required("type"): "binnacle/delete_trip",
        vol.Required("member"): str,
        vol.Required("trip"): str,
    }
)
@websocket_api.async_response
async def delete_trip(hass, connection, msg):
    if not (home := _writable_home(hass, connection, msg)):
        return
    if not await home.delete_trip(msg["member"], msg["trip"]):
        connection.send_error(msg["id"], "not_found", "Saved trip no longer available")
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "binnacle/save_place",
        vol.Required("member"): str,
        vol.Optional("trip"): str,
        vol.Optional("since"): vol.Coerce(float),
        vol.Required("name"): str,
        vol.Required("radius"): vol.All(int, vol.Range(min=10, max=50000)),
    }
)
@websocket_api.async_response
async def save_place(hass, connection, msg):
    """Save a shared place from an actual stop, never from client-provided coordinates."""
    if not (home := _writable_home(hass, connection, msg, admin=True)):
        return
    name = msg["name"].strip()
    if not name or len(name) > 80 or not name.isprintable() or ("trip" in msg) == ("since" in msg):
        connection.send_error(msg["id"], "invalid_format", "Enter a valid name and select one stop")
        return
    member = msg["member"]
    async with home.lock:
        point = None
        if not home.closed and "trip" in msg:
            row = await home.store.arrival(member, msg["trip"])
            if row and unnamed(row[2]):
                point = Position(row[0], row[1])
        elif not home.closed:
            track = home.tracks[member]
            if track.since == msg["since"] and home.view(member).get("labelable"):
                point = track.anchor
        if not point or resolve(point, home.places()):
            connection.send_error(msg["id"], "not_found", "Stop unavailable or already labeled")
            return
        entry = home.entry
        places = dict(entry.options.get("places", {}))
        key = "custom." + uuid4().hex
        places[key] = {
            "name": name,
            "location": {
                "latitude": point.lat,
                "longitude": point.lon,
                "radius": msg["radius"],
            },
        }
        hass.config_entries.async_update_entry(entry, options={**entry.options, "places": places})
    connection.send_result(msg["id"], {"id": key})
