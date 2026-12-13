"""Check-in and local help event actions."""

from homeassistant.components.button import ButtonEntity

from .entity import MemberEntity


async def async_setup_entry(hass, entry, async_add_entities):
    home = entry.runtime_data
    async_add_entities(
        MemberButton(home, key, *field)
        for key in home.members
        for field in [("check_in", "Check in", "check-circle-outline"), ("sos", "SOS", "lifebuoy")]
    )


class MemberButton(MemberEntity, ButtonEntity):
    async def async_press(self):
        await self.home.action(self.key, self.field, self._context)
