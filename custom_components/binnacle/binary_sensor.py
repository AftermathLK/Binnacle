"""Automation-friendly conditions."""

from homeassistant.components.binary_sensor import BinarySensorEntity

from .entity import MemberEntity

FIELDS = [
    ("trip", "On a trip", "routes"),
    ("heading_home", "Heading home", "home-import-outline"),
    ("charging", "Charging", "battery-charging"),
    ("low", "Low battery", "battery-alert-variant-outline"),
    ("stale", "Location stale", "map-clock-outline"),
]


async def async_setup_entry(hass, entry, async_add_entities):
    home = entry.runtime_data
    async_add_entities(
        MemberCondition(home, key, *field) for key in home.members for field in FIELDS
    )


class MemberCondition(MemberEntity, BinarySensorEntity):
    @property
    def is_on(self):
        view = self.home.view(self.key)
        if self.field == "trip":
            return bool(view.get("trip"))
        if self.field == "heading_home":
            return bool((view.get("trip") or {}).get("heading_home"))
        if self.field == "low" and view.get("battery") is None:
            return None
        return view.get(self.field)
