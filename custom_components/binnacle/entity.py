"""One virtual device per member, driven by committed snapshots."""

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import ACTIONS, DOMAIN
from .coordinator import SIGNAL


class MemberEntity(Entity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, home, key, field, name, icon):
        self.home, self.key, self.field = home, key, field
        self._attr_name = name
        self._attr_icon = "mdi:" + icon
        self._attr_unique_id = f"{home.entry.entry_id}_{key}_{field}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=f"Binnacle {home.view(key)['name']}",
            manufacturer="Binnacle",
            model="Household member",
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.field in (*ACTIONS, "pause"):
            self.home.actions[self.key, self.field] = self.entity_id
            self.async_on_remove(lambda: self.home.actions.pop((self.key, self.field), None))
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL, self.refresh))

    @callback
    def refresh(self, key):
        if key in (None, self.key):
            self.async_write_ha_state()

    @property
    def available(self):
        return (
            self.field in (*ACTIONS, "pause", "checked_in") or not self.home.tracks[self.key].paused
        )
