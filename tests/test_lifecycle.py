"""Integration lifecycle against Core registries with a stand-in HTTP server."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from homeassistant.components import frontend

from custom_components import binnacle
from custom_components.binnacle import websocket

from .test_homeassistant import household


def test_panel_subscription_reload_and_remove(tmp_path):
    async def run():
        hass, initial = household(tmp_path)
        entry = initial.entry
        entry.async_on_unload = MagicMock()
        entry.add_update_listener = MagicMock()
        hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())
        hass.config_entries = SimpleNamespace(
            async_forward_entry_setups=AsyncMock(),
            async_unload_platforms=AsyncMock(return_value=True),
        )
        modules = hass.data[frontend.DATA_EXTRA_MODULE_URL] = frontend.UrlManager(MagicMock(), [])
        assert await binnacle.async_setup(hass, {})
        hass.http.async_register_static_paths.assert_awaited_once()
        assert "binnacle/subscribe" in hass.data["websocket_api"]
        assert "binnacle/history" in hass.data["websocket_api"]
        assert "binnacle/summary" in hass.data["websocket_api"]
        assert "binnacle/save_place" in hass.data["websocket_api"]
        assert "binnacle/delete_trip" in hass.data["websocket_api"]
        assert await binnacle.async_setup_entry(hass, entry)
        try:
            assert "binnacle" in hass.data[frontend.DATA_PANELS]
            assert binnacle.MODULE in modules.urls
            conn = MagicMock(subscriptions={})
            conn.user.permissions.check_entity.return_value = True
            websocket.subscribe(hass, conn, {"id": 1})
            assert conn.send_event.call_args.args[1]["members"][0]["id"] == "person.jules"
            conn.user.permissions.check_entity.return_value = False
            await websocket.history.__wrapped__(hass, conn, {"id": 2, "member": "person.jules"})
            conn.send_error.assert_called_once()
            conn.send_result.assert_called_once_with(1)
            conn.subscriptions[1]()
        finally:
            assert await binnacle.async_unload_entry(hass, entry)
        assert not modules.urls and not hass.data[frontend.DATA_PANELS]
        assert entry.runtime_data.store.db is None
        assert await binnacle.async_setup_entry(hass, entry)
        assert await binnacle.async_unload_entry(hass, entry)
        await binnacle.async_remove_entry(hass, entry)
        assert not list((tmp_path / ".storage").glob("binnacle*"))

    asyncio.run(run())
