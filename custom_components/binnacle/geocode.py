"""Optional reverse lookup on an administrator's own Nominatim server."""

import asyncio
from collections import OrderedDict
from time import monotonic

from aiohttp import ClientError, ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .engine import Position, distance


def venue_name(data, fix):
    """Reject roads, distant businesses and fixes too imprecise to infer a venue."""
    if (
        fix.accuracy > 40
        or not isinstance(data.get("category"), str)
        or data["category"]
        not in {
            "amenity",
            "shop",
            "tourism",
            "leisure",
            "office",
            "craft",
            "healthcare",
        }
    ):
        return None
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    try:
        point = Position(float(data["lat"]), float(data["lon"]))
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
    if -90 <= point.lat <= 90 and -180 <= point.lon <= 180 and distance(fix, point) <= 50:
        return name.strip()[:80]
    return None


class Addresses:
    def __init__(self, hass, endpoint, notify, venues=False):
        self.venues = venues
        self.hass, self.endpoint, self.notify = hass, endpoint, notify
        self.cache = OrderedDict()
        self.tasks = {}
        self.lock = asyncio.Lock()
        self.next_request = 0

    def key(self, fix):
        precision = 4 if self.venues else 3
        return (round(fix.lat, precision), round(fix.lon, precision))

    def get(self, fix):
        value, expiry = self.cache.get(self.key(fix), (None, 0))
        return value[0] if value and monotonic() < expiry else None

    def venue(self, fix):
        value, expiry = self.cache.get(self.key(fix), (None, 0))
        if self.venues and value and monotonic() < expiry:
            return venue_name(value[1], fix)
        return None

    def request(self, member, fix):
        cell = self.key(fix)
        if (
            not self.endpoint
            or member in self.tasks
            or self.cache.get(cell, (None, 0))[1] > monotonic()
        ):
            return
        task = self.hass.async_create_task(self.lookup(member, fix))
        self.tasks[member] = task
        task.add_done_callback(
            lambda done: self.tasks.pop(member, None) if self.tasks.get(member) is done else None
        )

    async def _reverse(self, cell, layer=None):
        await asyncio.sleep(max(0, self.next_request - monotonic()))
        self.next_request = monotonic() + 2
        params = {"format": "jsonv2", "lat": cell[0], "lon": cell[1]}
        if layer:
            params.update(layer=layer, zoom=18)
        async with async_get_clientsession(self.hass).get(
            self.endpoint.rstrip("/") + "/reverse",
            params=params,
            headers={"User-Agent": "Binnacle/1.0 (Home Assistant)"},
            timeout=ClientTimeout(total=6),
            allow_redirects=False,
        ) as response:
            if response.status == 200 and isinstance(data := await response.json(), dict):
                return data
            return {}

    async def lookup(self, member, fix):
        cell = self.key(fix)
        async with self.lock:
            if self.cache.get(cell, (None, 0))[1] <= monotonic():
                address = None
                venue = {}
                try:
                    if self.venues and fix.accuracy <= 40:
                        data = await self._reverse(cell, "poi")
                        if venue_name(data, fix):
                            venue = {k: data[k] for k in ("name", "category", "lat", "lon")}
                    if not venue:
                        data = await self._reverse(cell, "address" if self.venues else None)
                    address = str(data.get("display_name") or "")[:220] or None
                except (ClientError, TimeoutError, ValueError):
                    pass
                expiry = monotonic() + (86400 if address or venue else 600)
                self.cache[cell] = ((address, venue), expiry)
                if len(self.cache) > 512:
                    self.cache.popitem(last=False)
        await self.notify(member, fix)

    def cancel(self, member):
        if task := self.tasks.pop(member, None):
            task.cancel()

    async def close(self):
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
