"""A persistent opt-out for each household member."""

from homeassistant.components.switch import SwitchEntity

from .entity import MemberEntity


async def async_setup_entry(hass, entry, async_add_entities):
    home = entry.runtime_data
    async_add_entities(
        Pause(home, k, "pause", "Pause tracking", "map-marker-off-outline") for k in home.members
    )


class Pause(MemberEntity, SwitchEntity):
    @property
    def is_on(self):
        return self.home.tracks[self.key].paused

    async def async_turn_on(self, **kwargs):
        await self.home.action(self.key, "pause", self._context, True)

    async def async_turn_off(self, **kwargs):
        await self.home.action(self.key, "pause", self._context, False)
