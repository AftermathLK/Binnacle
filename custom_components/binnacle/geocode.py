"""Optional reverse lookup on an administrator's own Nominatim server."""

import asyncio
from collections import OrderedDict
from time import monotonic

from aiohttp import ClientError, ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession


class Addresses:
    def __init__(self, hass, endpoint, notify):
        self.hass, self.endpoint, self.notify = hass, endpoint, notify
        self.cache = OrderedDict()
        self.tasks = {}
        self.lock = asyncio.Lock()
        self.next_request = 0

    @staticmethod
    def key(fix):
        return (round(fix.lat, 3), round(fix.lon, 3))

    def get(self, fix):
        value, expiry = self.cache.get(self.key(fix), (None, 0))
        return value if monotonic() < expiry else None

    def request(self, member, fix):
        cell = self.key(fix)
        if (
            not self.endpoint
            or member in self.tasks
            or self.cache.get(cell, (None, 0))[1] > monotonic()
        ):
            return
        task = self.hass.async_create_task(self.lookup(member, cell))
        self.tasks[member] = task
        task.add_done_callback(
            lambda done: self.tasks.pop(member, None) if self.tasks.get(member) is done else None
        )

    async def lookup(self, member, cell):
        async with self.lock:
            if self.cache.get(cell, (None, 0))[1] > monotonic():
                return
            await asyncio.sleep(max(0, self.next_request - monotonic()))
            self.next_request = monotonic() + 2
            address = None
            try:
                async with async_get_clientsession(self.hass).get(
                    self.endpoint.rstrip("/") + "/reverse",
                    params={"format": "jsonv2", "lat": cell[0], "lon": cell[1]},
                    headers={"User-Agent": "Binnacle/1.0 (Home Assistant)"},
                    timeout=ClientTimeout(total=6),
                    allow_redirects=False,
                ) as response:
                    if response.status == 200 and isinstance(data := await response.json(), dict):
                        address = str(data.get("display_name") or "")[:220] or None
            except (ClientError, TimeoutError, ValueError):
                pass
            self.cache[cell] = (address, monotonic() + (86400 if address else 600))
            if len(self.cache) > 512:
                self.cache.popitem(last=False)
            self.notify(member)

    def cancel(self, member):
        if task := self.tasks.pop(member, None):
            task.cancel()

    async def close(self):
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
