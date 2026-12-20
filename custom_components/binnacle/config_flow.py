"""UI-only household setup and maintenance."""

from urllib.parse import urlsplit
from uuid import uuid4

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

try:
    import probatio as vol
except ImportError:  # Older Core releases
    import voluptuous as vol

from .const import AUXILIARY, DEFAULTS, DOMAIN


def sources(selected):
    return vol.Schema(
        {
            vol.Required("members", default=selected): sel.EntitySelector(
                {"domain": ["person", "device_tracker"], "multiple": True}
            )
        }
    )


def choices(items):
    return sel.SelectSelector(
        {"options": [{"value": k, "label": v} for k, v in items], "mode": "dropdown"}
    )


def endpoint(value, *, tiles=False):
    """Allow relative tile paths or an explicit, credential-free HTTP(S) host."""
    try:
        url = urlsplit(value)
        valid = bool(
            url.hostname
            and url.scheme in ("http", "https")
            and not url.username
            and not url.password
            and not url.fragment
        )
        if tiles:
            return (
                valid
                or (value.startswith("/") and not value.startswith("//") and "\\" not in value)
            ) and all(item in value for item in ("{x}", "{y}", "{z}"))
        return valid and url.hostname.rstrip(".") != "nominatim.openstreetmap.org" and not url.query
    except ValueError:
        return False


class BinnacleFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input and user_input["members"]:
            members = dict.fromkeys(user_input["members"])
            return self.async_create_entry(
                title="Binnacle", data={}, options={"members": {m: {} for m in members}}
            )
        return self.async_show_form(
            step_id="user", data_schema=sources([]), errors={"base": "empty"} if user_input else {}
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return BinnacleOptions()


class BinnacleOptions(config_entries.OptionsFlow):
    member = None
    place = None

    def save(self, **changes):
        return self.async_create_entry(title="", data={**self.config_entry.options, **changes})

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(
            step_id="init", menu_options=["members", "choose_member", "places", "tracking", "maps"]
        )

    async def async_step_members(self, user_input=None):
        members = self.config_entry.options["members"]
        if user_input and user_input["members"]:
            selected = {k: members.get(k, {}) for k in user_input["members"]}
            if set(members) - selected.keys():
                self.selected = selected
                return await self.async_step_confirm()
            return self.save(members=selected)
        return self.async_show_form(
            step_id="members",
            data_schema=sources(list(members)),
            errors={"base": "empty"} if user_input else {},
        )

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            return self.save(members=self.selected)
        removed = self.config_entry.options["members"].keys() - self.selected.keys()
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"names": ", ".join(sorted(removed))},
        )

    async def async_step_choose_member(self, user_input=None):
        if user_input:
            self.member = user_input["member"]
            return await self.async_step_profile()
        members = self.config_entry.options["members"]
        return self.async_show_form(
            step_id="choose_member",
            data_schema=vol.Schema(
                {
                    vol.Required("member"): choices(
                        (k, v.get("name") or k) for k, v in members.items()
                    )
                }
            ),
        )

    async def async_step_profile(self, user_input=None):
        members = self.config_entry.options["members"]
        if user_input is not None:
            profile = {k: v for k, v in user_input.items() if v}
            return self.save(members={**members, self.member: profile})
        schema = vol.Schema(
            {
                vol.Optional("name"): sel.TextSelector(),
                **{
                    vol.Optional(key): sel.EntitySelector(
                        {"domain": ["binary_sensor", "sensor"] if key == "charging" else "sensor"}
                    )
                    for key in AUXILIARY
                },
            }
        )
        return self.async_show_form(
            step_id="profile",
            description_placeholders={"member": self.member},
            data_schema=self.add_suggested_values_to_schema(schema, members[self.member]),
        )

    async def async_step_places(self, user_input=None):
        if user_input:
            self.place = user_input["place"]
            return await self.async_step_place()
        places = self.config_entry.options.get("places", {})
        return self.async_show_form(
            step_id="places",
            data_schema=vol.Schema(
                {
                    vol.Required("place", default="new"): choices(
                        [("new", "+ New place"), *((k, v["name"]) for k, v in places.items())]
                    )
                }
            ),
        )

    async def async_step_place(self, user_input=None):
        places = dict(self.config_entry.options.get("places", {}))
        old = places.get(self.place, {})
        if user_input:
            if user_input.get("remove"):
                places.pop(self.place)
                return self.save(places=places)
            loc = user_input["location"]
            name = user_input["name"].strip()
            if (
                name
                and len(name) <= 80
                and -90 <= loc["latitude"] <= 90
                and -180 <= loc["longitude"] <= 180
                and 10 <= loc.get("radius", 100) <= 50000
            ):
                key = "custom." + uuid4().hex if self.place == "new" else self.place
                places[key] = {"name": name, "location": loc}
                return self.save(places=places)
        fields = {
            vol.Required("name"): sel.TextSelector(),
            vol.Required("location"): sel.LocationSelector({"radius": True}),
        }
        if old:
            fields[vol.Optional("remove", default=False)] = sel.BooleanSelector()
        return self.async_show_form(
            step_id="place",
            errors={"base": "invalid_place"} if user_input else {},
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), user_input or old),
        )

    async def async_step_tracking(self, user_input=None):
        settings = {**DEFAULTS, **self.config_entry.options.get("tracking", {})}
        if user_input:
            if user_input["departure"] < min(user_input["arrival"], user_input["stop"]) and (
                max(user_input["arrival"], user_input["stop"]) < user_input["gap"]
            ):
                return self.save(tracking={k: int(v) for k, v in user_input.items()})
            settings.update(user_input)
        bounds = {
            "departure": (5, 600, "s"),
            "arrival": (15, 1800, "s"),
            "stop": (60, 3600, "s"),
            "jitter": (5, 200, "m"),
            "accuracy": (5, 1000, "m"),
            "gap": (300, 14400, "s"),
            "battery_low": (1, 90, "%"),
            "retention": (1, 3650, "days"),
        }
        return self.async_show_form(
            step_id="tracking",
            errors={"base": "timing"} if user_input else {},
            data_schema=vol.Schema(
                {
                    vol.Required(key, default=settings[key]): sel.NumberSelector(
                        {
                            "mode": "box",
                            "min": lo,
                            "max": hi,
                            "step": 1,
                            "unit_of_measurement": unit,
                        }
                    )
                    for key, (lo, hi, unit) in bounds.items()
                }
            ),
        )

    async def async_step_maps(self, user_input=None):
        maps = self.config_entry.options.get("maps", {})
        errors = {}
        if user_input:
            if user_input["tiles"] == "custom" and not endpoint(
                user_input.get("url", ""), tiles=True
            ):
                errors["url"] = "tiles"
            if user_input.get("venues") and not user_input.get("geocoder"):
                errors["geocoder"] = "geocoder"
            if user_input.get("geocoder") and not endpoint(user_input["geocoder"]):
                errors["geocoder"] = "geocoder"
            if not errors:
                return self.save(maps=user_input)
        schema = vol.Schema(
            {
                vol.Required("tiles", default="offline"): choices(
                    [
                        ("offline", "Offline · places and routes"),
                        ("custom", "Custom XYZ server"),
                        ("osm", "OpenStreetMap · public tiles"),
                    ]
                ),
                vol.Optional("url"): sel.TextSelector(),
                vol.Optional("credit"): sel.TextSelector(),
                vol.Optional("geocoder"): sel.TextSelector(),
                vol.Optional("venues", default=False): sel.BooleanSelector(),
                vol.Optional("suggestions", default=True): sel.BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="maps",
            errors=errors,
            data_schema=self.add_suggested_values_to_schema(schema, user_input or maps),
        )
