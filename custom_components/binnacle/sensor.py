"""Compact states only. GPS fixes and routes never appear in attributes."""

from datetime import UTC, datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import PERCENTAGE, UnitOfSpeed

from .entity import MemberEntity

FIELDS = [
    ("place", "Location", "map-marker-outline", None, None),
    ("movement", "Movement", "walk", None, None),
    ("speed", "Speed", "speedometer", SensorDeviceClass.SPEED, UnitOfSpeed.METERS_PER_SECOND),
    ("battery", "Battery", "battery", SensorDeviceClass.BATTERY, PERCENTAGE),
    ("since", "Here since", "clock-outline", SensorDeviceClass.TIMESTAMP, None),
    ("checked_in", "Last check-in", "check-circle-outline", SensorDeviceClass.TIMESTAMP, None),
]


async def async_setup_entry(hass, entry, async_add_entities):
    home = entry.runtime_data
    async_add_entities(MemberSensor(home, key, *field) for key in home.members for field in FIELDS)


class MemberSensor(MemberEntity, SensorEntity):
    def __init__(self, home, key, field, name, icon, device_class, unit):
        super().__init__(home, key, field, name, icon)
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self):
        view = self.home.view(self.key)
        value = view.get(self.field)
        if self.field == "place" and view.get("updated"):
            if not value and view.get("nearby"):
                return f"Near {view['nearby']}"
            return value or ("In transit" if view.get("trip") else "Away")
        if value is not None and self.field in ("since", "checked_in"):
            return datetime.fromtimestamp(value, UTC)
        if value is not None and self.field == "speed":
            return round(value, 1)
        return value
