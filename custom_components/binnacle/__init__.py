"""Binnacle household presence and trip history."""

from pathlib import Path

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, VERSION
from .coordinator import SIGNAL, Household
from .websocket import delete_trip, history, save_place, subscribe, summary

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SWITCH]
MODULE = f"/binnacle-static/binnacle.js?v={VERSION}"


async def async_setup(hass, config):
    """Register host-level routes once, across options reloads."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig("/binnacle-static", str(Path(__file__).parent / "www"), False)]
    )
    websocket_api.async_register_command(hass, subscribe)
    websocket_api.async_register_command(hass, history)
    websocket_api.async_register_command(hass, summary)
    websocket_api.async_register_command(hass, delete_trip)
    websocket_api.async_register_command(hass, save_place)
    return True


async def _reload(hass, entry):
    home = entry.runtime_data
    if home.base_options == {k: v for k, v in entry.options.items() if k != "places"}:
        await home.refresh_places()
        return
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if any(
            domain == DOMAIN and key not in entry.options["members"]
            for domain, key in device.identifiers
        ):
            registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass, entry):
    household = entry.runtime_data = Household(hass, entry)
    try:
        await household.start()
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=DOMAIN,
            webcomponent_name="binnacle-panel",
            sidebar_title="Binnacle",
            sidebar_icon="mdi:compass-outline",
            module_url=MODULE,
        )
        try:
            await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        except BaseException:
            frontend.async_remove_panel(hass, DOMAIN)
            raise
    except BaseException:
        await household.close()
        raise
    frontend.add_extra_js_url(hass, MODULE)
    hass.data[DOMAIN] = household
    entry.async_on_unload(entry.add_update_listener(_reload))
    household.notify()
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.data.pop(DOMAIN, None)
    async_dispatcher_send(hass, SIGNAL, None)
    frontend.async_remove_panel(hass, DOMAIN)
    frontend.remove_extra_js_url(hass, MODULE)
    await entry.runtime_data.close()
    return True


async def async_remove_entry(hass, entry):
    """Removing the integration deletes only its own database and sidecars."""

    def remove():
        for suffix in ("", "-wal", "-shm"):
            Path(hass.config.path(".storage", f"binnacle-{entry.entry_id}.sqlite3{suffix}")).unlink(
                missing_ok=True
            )

    await hass.async_add_executor_job(remove)
