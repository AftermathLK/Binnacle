# Binnacle

**A family location map and trip journal for Home Assistant.** See who's home, who’s moving, how long someone has been at a place, and when their phone last reported. Open **Trips** to replay a journey and inspect its distance, duration, average speed, and top speed.

Binnacle runs inside Home Assistant. The default map and trip engine work without an account, API key, remote map server, or separate app. The sidebar panel and Lovelace card are included.

![Binnacle live household map with four fictional people](docs/live.png)

## Install

Use Home Assistant Core 2025.9 or newer with the standard frontend. Each consenting member needs a `person` or `device_tracker` entity with GPS coordinates. A Wi-Fi presence sensor alone cannot provide a route.

### HACS custom repository

1. In HACS, open **⋮ → Custom repositories**.
2. Add `https://github.com/AftermathLK/Binnacle` as an **Integration**.
3. Find **Binnacle**, download it and restart Home Assistant.

### Manual installation

Copy [custom_components/binnacle](custom_components/binnacle) into your configuration directory as `custom_components/binnacle`. Check that `manifest.json` sits directly inside that folder. Restart Home Assistant. Core installs the pinned `aiosqlite` package if needed. On an air-gapped host, provision that dependency before startup.

## Set up the household

1. Open **Settings → Devices & services → Add integration → Binnacle**. Select one source per member. Avoid selecting both a person and that person's phone.
2. In **Configure → Member names and sensors**, optionally link battery percentage, charging state, physical activity, and an existing geocoded address sensor. Use the phone's own sensors as inputs.
3. Home Assistant zones are included automatically. Use **Configure → Custom places** to add a location, drag its centre and set a radius. Reopen a place to edit or delete it.
4. Open **Binnacle** in the sidebar. For a dashboard, use **Edit dashboard → Add card → Binnacle**. Reload the browser or Companion App frontend once if the card picker was already open.

Select a person or map pin to focus, then **Everyone** to zoom back out. Drag to pan, pinch to zoom, or use the map controls. Tap **Trips**, choose a member and select a trip. Press play or drag the timeline to inspect individual samples. Units follow Home Assistant's distance system. Trip playback uses your viewing device’s local time. The Summary view follows Home Assistant’s time zone.

![Trip playback, speed summary and export buttons using simulated locations](docs/trips.png)

*Screenshots use fictional members and simulated GPS samples.*

## Review travel and time at places

Open **Summary** in the sidebar or card, select a member and choose **Day**, **Week**, **Month** or **Range**. Use the arrows to browse earlier periods. A custom range includes both selected dates and can span up to 366 days. Select any trip, including the longest one, to open its route and playback.

![Binnacle weekly travel totals and time at places for a fictional member](docs/summary.png)

- **Travel.** Each saved trip counts once, on its local departure date. Interrupted trips contribute their recorded portion. The distance includes all tracked modes of travel. Average speed is total distance divided by total travel time. The longest trip is the one covering the most distance.
- **Time at places.** A stay runs from a confirmed arrival or initial location fix to the last stationary fix before departure. Binnacle splits the elapsed time at local midnight, including daylight-saving changes. A stay spanning two days counts once in each daily view and once in a weekly view covering both. Nearby business hints remain unconfirmed.
- **Coverage.** In-progress activity appears separately through the last fresh report. Pauses and GPS gaps can leave periods without a completed stay. For trips saved before v1.2, Binnacle can only estimate a stay when consecutive arrival and departure labels agree. Deleted and expired trips are excluded. Shorter retention can leave earlier periods incomplete.
- **Sensors.** For each member, **Distance today**, **Distance this week**, **Trips today** and **Trips this week** are disabled by default. Enable the ones you want on the member’s Binnacle device under **Settings → Devices & services**. They use Home Assistant’s units, refresh when saved trips change and roll over at local midnight. Weeks start on Monday.

## Label a place

Select a member in **Live** or open a completed arrival in **Trips**. For an unnamed stop, choose **Label place**, enter a name like **Work**, adjust the radius and select **Save place**. The default radius is 60 metres. Home Assistant administrators who can control the member source can save places. Edit or remove them under **Configure → Custom places**.

- **Shared names.** A place is visible to the household. Matching unnamed stops in trip history pick up the name, and future confirmed arrivals use it in automations. Saving a label does not fire an arrival event or create a Home Assistant zone.
- **Nearby names.** A suggestion like **Near McDonald’s** is an estimate. GPS alone cannot tell which business someone entered. Binnacle looks for a nearby saved place, a point of interest from a linked [Companion geocoded location sensor](https://companion.home-assistant.io/docs/core/sensors/#geocoded-location-sensor), or an optional lookup on your own server. Without a name source, you can still label the stop yourself.
- **Frequent stops.** After one member arrives within 60 metres of an unnamed stop on at least three different days in the past 30 days, Binnacle suggests labeling it. Days use Home Assistant’s time zone. Only retained, completed arrivals count. Repeated pings, interrupted trips and reported GPS errors over 60 metres do not count. Binnacle never guesses that a place is work or school. Turn this feature off under **Configure → Map and address lookup**.

## Delete a trip

Open **Trips**, select a saved journey, then choose **Delete trip** and confirm the member, time and route. This permanently removes that journey and its GPS samples from Binnacle and updates frequent-stop counts. Active trips cannot be deleted. The action requires read access to the member and linked sensors plus permission to control the member source.

Saved places, downloaded copies, backups and Home Assistant’s own records are unaffected.

## Export a trip

Open **Trips** in the sidebar or dashboard card, select a member and choose a saved journey. Once the full route has loaded, select **Export GPX** or **Export GeoJSON**. The browser downloads the entire recorded route, regardless of the playback position. If an in-app browser blocks downloads, open Home Assistant in a regular browser.

- **GPX 1.1** stores a track with UTC timestamps, per-point speed in the Garmin TrackPointExtension v2 format, and a Binnacle trip summary. Some viewers ignore extension fields.
- **GeoJSON** stores a FeatureCollection with a route in longitude, latitude order. The `coordTimes` and `speeds_mps` arrays match the coordinates by index. The feature properties include the start and end times, places, distance, duration, average and maximum speeds, and the reason tracking ended.

Both formats use metres, seconds and metres per second. Interrupted trips contain only the recorded portion. Export uses the playback data already on your device and makes no additional network requests. **Downloads contain precise locations and times.** Save them securely before history expires. Removing a trip from Home Assistant does not delete downloaded copies.

## Map and address options

| Layer | Behavior |
| --- | --- |
| Offline, the default | Geographic grid, home reference rings, zone boundaries, member pins, scale, and routes. No street tiles are requested. |
| Custom XYZ | Use a self-hosted tile server or same-origin path such as `/local/tiles/{z}/{x}/{y}.png`. Include the appropriate attribution. The URL must be reachable from each viewing device. Use HTTPS when Home Assistant uses HTTPS. |
| OpenStreetMap | Optional public street tiles with attribution. The browser sends the tile provider its IP and the area being viewed. Follow the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/). |

Choose the layer under **Configure → Map and address lookup**. Street tiles and address lookup are independent. Binnacle never falls back to a public provider when a local server fails.

Link a phone address sensor under **Configure → Member names and sensors** to use information Home Assistant already has. For nearby business hints, the sensor must provide coordinates close to the stop and a recent, single area of interest or premises name. The phone may use its own geocoding provider.

For optional server lookups, enter the base URL of **your own Nominatim server**. Binnacle appends `/reverse` and sends unnamed stop coordinates rounded to three decimal places. Turn on **Look up nearby businesses on this server** to use four decimal places and request the [point-of-interest layer](https://nominatim.org/release-docs/latest/api/Reverse/#result-restriction). Binnacle checks the feature type, name and distance before showing a hint. It rejects businesses more than 50 metres away and fixes with reported errors above 40 metres. If there is no suitable match it requests an address.

Requests run at least two seconds apart. Binnacle caches up to 512 results in memory for 24 hours and backs off for ten minutes on errors. Leave the URL blank for no server lookups. The public Nominatim endpoint is excluded. Keep credentials out of configuration URLs.

## Detection and tuning

The first accepted fix establishes a baseline. Location updates come from Home Assistant state changes and repeated reports for the selected source. Battery and activity updates alone cannot advance a trip. Trip timing uses the times Home Assistant received reports.

| Configure → Tracking and history | Default |
| --- | --- |
| Continuous time outside a place to confirm departure | 30 seconds |
| Arrival dwell inside a named place | 2 minutes |
| Dwell around an unnamed stop | 5 minutes |
| Exit buffer beyond a place radius | 20 m or reported error, whichever is larger |
| Maximum accepted GPS error | 100 m |
| Maximum gap between fixes | 30 minutes |
| Low battery threshold | 20% |
| Completed trip retention | 90 days |

- Confirmation needs another qualifying report. A timer alone cannot prove a person arrived. A short stop at a light normally remains part of the trip. The route includes the last fix before departure and ends at the first sample of the confirmed stop.
- Smaller places win overlaps, with distance and a stable identifier breaking ties. Bad coordinates, out-of-order reports, poor accuracy and physically implausible jumps are discarded.
- A restart restores pending decisions and open trips from SQLite. After a long gap, the previous trip ends at its last valid fix with an interruption marker. Binnacle never draws a line across that gap.
- Distances follow sampled GPS segments. Speed uses a valid source `speed` attribute in m/s or is estimated from movement. Sparse updates can miss turns or short stops. Activity and heading home are estimates.
- If a person stays on **Waiting for GPS**, check **Developer tools → States** for `latitude`, `longitude` and `gps_accuracy` on the selected source. Prefer the phone GPS tracker if the person entity switches to a router tracker. If arrivals are late, check the phone's background location permissions and reporting cadence before reducing dwell.

## Automations and help

Each member has a device with location, movement, speed, battery, arrival time, last check-in, on-trip, heading-home, charging, low-battery and stale-location entities. The device also has **Check in** and **SOS** buttons and a **Pause tracking** switch. The **Here since** timestamp supplies dwell without recording a timer state every minute.

Use **Settings → Automations & scenes → Create automation**. Pick an entity state trigger or an event trigger. Every event includes `member`, the configured source entity ID. Filter on that field for a specific person.

| Event | Additional fields |
| --- | --- |
| `binnacle_departure`, `binnacle_arrival` | `place`, `place_id`, `timestamp`, `trip_id`. Unnamed stops use `Away` and a null place ID. An arrival may include a `nearby` hint if available at confirmation. A later lookup updates the display without repeating the event. |
| `binnacle_trip_ended` | `trip_id`, `reason` of `arrival`, `gap` or `paused` |
| `binnacle_heading_home` | `trip_id`, `distance` in metres. Fires once per trip when approaching within 5 km after gaining at least 250 m toward home. |
| `binnacle_low_battery` | `battery` as a percentage. Rearms five percentage points above threshold. |
| `binnacle_check_in`, `binnacle_sos` | `timestamp`, `paused`, `user_id` when available. Timestamps are Unix seconds. |

For example, trigger on `binnacle_sos` and choose **Persistent notification → Create** to display a help request inside Home Assistant. Test it with the household. **SOS only fires a local event. It cannot contact emergency services or guarantee delivery.** The Binnacle UI asks for confirmation. Direct button presses and automations fire immediately. A check-in records a time without forcing a GPS refresh.

## Privacy and storage

- Track people only with their consent. Treat this as a shared household dashboard. The WebSocket feed checks Home Assistant read permissions on the member source and linked sensors. Actions use normal entity control permissions. A user who can control a member’s buttons can act on their behalf. Review access to both original and derived entities.
- **Pause** stops new Binnacle collection, removes the live pin, clears the current position, and ends any active trip at its last sample. Pause survives restarts. Resume waits for a new report. Existing history and manual help remain available. The source phone, other integrations and Home Assistant Recorder keep their own settings.
- Binnacle stores unencrypted checkpoints and routes in `.storage/binnacle-<entry_id>.sqlite3` under the Home Assistant configuration directory. Protect that directory and its backups. Route arrays and GPS samples stay out of Binnacle’s entity attributes. Recorder can still store ordinary entity changes, events and the original source data.
- Expiration runs at startup and every 12 hours. Reducing retention removes older completed trips. Removing a member in **Configure → Household members** permanently clears their Binnacle history after confirmation. Removing the integration deletes its database. Backups may still contain older data.

## Development

The frontend consists of bundled JavaScript modules, with no build step or CDN. Run the Python tests in a clean Python 3.13 environment on Linux.

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
```

The authenticated `binnacle/summary` WebSocket command takes `member` and `period` (`day`, `week`, `month` or `custom`). Supply an optional `date` for a calendar period or inclusive `start` and `end` for a custom range. Use `YYYY-MM-DD`. A zero-based `offset` pages through 30 trips at a time. Totals always cover the full range. Distances are in metres, durations in seconds and speeds in metres per second. The command checks the same member and linked-sensor permissions as trip history and returns no route samples.

The tests exercise Core state updates and events, configuration schemas, registration and unload, SQLite rollback and restart, filtering, trip boundaries, place matching, visit counts, deletion, permissions, calendar boundaries and sensor units. The browser smoke test uses synthetic data and a temporary loopback server. It checks summary navigation, place and deletion dialogs on mobile and desktop, downloads both export formats, compares all 2,001 samples across pages and checks recovery from an incomplete route. With Node.js, `playwright-core` and a local Chromium executable available, set `CHROMIUM_PATH` and run `node tests/ui.mjs`. It saves preview screenshots in the current directory.

Report problems in [GitHub Issues](https://github.com/AftermathLK/Binnacle/issues). Remove coordinates, addresses, names and identifiers from any examples before posting.

---

[Support Binnacle on Ko-fi](https://ko-fi.com/aftermathlk)
