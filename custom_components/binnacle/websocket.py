"""Authenticated, permission-filtered live views and paged route reads."""

from math import isfinite
from time import time

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

try:
    import probatio as vol
except ImportError:  # Older Core releases
    import voluptuous as vol

from .const import DOMAIN
from .coordinator import SIGNAL


@websocket_api.websocket_command({vol.Required("type"): "binnacle/subscribe"})
@callback
def subscribe(hass, connection, msg):
    @callback
    def push(_key=None):
        home = hass.data.get(DOMAIN)
        check = connection.user.permissions.check_entity
        data = (
            home.snapshot(lambda k: check(k, POLICY_READ), lambda k: check(k, POLICY_CONTROL))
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
        data = await home.store.history(key, msg.get("cursor", time() + 1))
    connection.send_result(msg["id"], data)
