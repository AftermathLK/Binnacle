// Run with Node, playwright-core and a local Chromium-compatible browser.
import { chromium } from "playwright-core";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { createServer } from "node:http";

const server = createServer(async (req, res) => {
  if (req.url === "/") {
    res.setHeader("Content-Type", "text/html");
    res.end(
      '<meta name="viewport" content="width=device-width"><style>body{margin:0;height:100dvh}</style><binnacle-panel></binnacle-panel><script type="module" src="/binnacle.js"></script>',
    );
  } else if (["/binnacle.js", "/style.js", "/map.js", "/export.js"].includes(req.url)) {
    res.setHeader("Content-Type", "application/javascript");
    res.end(
      await readFile(new URL("../custom_components/binnacle/www" + req.url, import.meta.url)),
    );
  } else res.writeHead(404).end();
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const url = "http://127.0.0.1:" + server.address().port;
async function download(page, format) {
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    page.locator(`[data-format="${format}"]`).click(),
  ]);
  assert.match(file.suggestedFilename(), /^binnacle-[\dTZ.-]+\.(gpx|geojson)$/);
  assert.ok(file.suggestedFilename().endsWith("." + format));
  return readFile(await file.path(), "utf8");
}

async function testExports(page) {
  // A missing last page must never leave a truncated trip ready for download.
  const start = 1704067200.123456;
  const origin = 'Café & <Park> "North"';
  await page.evaluate(
    ({ start, origin }) => {
      const points = Array.from({ length: 2001 }, (_, i) => [
        start + i,
        i === 0 ? -1e-7 : i / 100000,
        10 + i / 100000,
        (i % 9) * 0.5,
      ]);
      const summary = {
        id: "archive",
        start,
        last: start + 2000,
        origin,
        destination: null,
        duration: 2000,
        distance: 4000,
        average: 2,
        maximum: 4,
        reason: "gap",
        heading_home: false,
      };
      window.requests = [];
      window.hassMock.callWS = async ({ type, member, trip, cursor }) => {
        window.requests.push({ type, member, cursor });
        if (!trip) return [summary];
        if (cursor === 0) return points.slice(0, 2000);
        if (window.requests.length === 3) return [];
        return new Promise((resolve) => {
          window.finishRoute = () => resolve(points.slice(2000));
        });
      };
    },
    { start, origin },
  );
  await page.locator('[data-do="trips"]').click();
  await page.locator('[data-do="route"]').waitFor();
  const actions = page.locator('[data-do="export"]');
  assert.equal(await actions.count(), 0);
  await page.locator('[data-do="route"]').click();
  await page.waitForFunction(() => !!window.finishRoute);
  assert.equal(await actions.count(), 0);
  await page.evaluate(() => window.finishRoute());
  await actions.first().waitFor();
  assert.equal(await actions.count(), 2);

  const json = JSON.parse(await download(page, "geojson"));
  assert.equal(json.type, "FeatureCollection");
  const [{ geometry, properties }] = json.features;
  assert.equal(geometry.type, "LineString");
  assert.equal(geometry.coordinates.length, 2001);
  assert.deepEqual(geometry.coordinates[0], [10, -1e-7]);
  assert.deepEqual(geometry.coordinates.at(-1), [10.02, 0.02]);
  assert.equal(properties.coordTimes.length, 2001);
  assert.equal(properties.coordTimes[0], "2024-01-01T00:00:00.123456Z");
  assert.equal(properties.coordTimes.at(-1), "2024-01-01T00:33:20.123456Z");
  assert.equal(properties.speeds_mps.length, 2001);
  assert.equal(properties.speeds_mps.at(-1), 1);
  assert.equal(properties.origin, origin);
  assert.equal(properties.end_reason, "gap");
  assert.equal(properties.distance_m, 4000);
  assert.equal(properties.duration_s, 2000);
  assert.equal(properties.average_speed_mps, 2);
  assert.equal(properties.max_speed_mps, 4);

  const gpx = await download(page, "gpx");
  const parsed = await page.evaluate((text) => {
    const doc = new DOMParser().parseFromString(text, "application/xml");
    const track = doc.querySelectorAll("trkpt");
    const speeds = doc.getElementsByTagNameNS(
      "http://www.garmin.com/xmlschemas/TrackPointExtension/v2",
      "speed",
    );
    const summary = doc.getElementsByTagNameNS(
      "https://github.com/AftermathLK/Binnacle/gpx/1",
      "summary",
    )[0];
    return {
      error: doc.querySelector("parsererror")?.textContent,
      version: doc.documentElement.getAttribute("version"),
      summary:
        summary &&
        Object.fromEntries(Array.from(summary.children, (e) => [e.localName, e.textContent])),
      lat: track[0]?.getAttribute("lat"),
      samples: Array.from(track, (p, i) => [
        [Number(p.getAttribute("lon")), Number(p.getAttribute("lat"))],
        p.querySelector("time").textContent,
        Number(speeds[i]?.textContent),
      ]),
    };
  }, gpx);
  assert.equal(parsed.error, undefined);
  assert.equal(parsed.version, "1.1");
  assert.equal(parsed.summary.origin, origin);
  assert.equal(parsed.summary.distance_m, "4000");
  assert.equal(parsed.summary.heading_home, "false");
  assert.equal(parsed.lat, "-0.0000001");
  assert.deepEqual(
    parsed.samples,
    geometry.coordinates.map((p, i) => [p, properties.coordTimes[i], properties.speeds_mps[i]]),
  );
  // Export is local and must not add another API request.
  const requests = await page.evaluate(() => window.requests);
  assert.deepEqual(
    requests.map((r) => r.cursor),
    [undefined, 0, start + 1999, 0, start + 1999],
  );
  assert.ok(requests.every((r) => r.type === "binnacle/history" && r.member === "person.maya"));
}

async function testPlaces(page) {
  const get = (s) => page.locator(s);
  await page.setViewportSize({ width: 1240, height: 850 });
  await page.evaluate(() => {
    const t = Math.floor(Date.now() / 1000);
    const panel = document.createElement("binnacle-panel");
    document.body.replaceChildren(panel);
    const data = structuredClone(window.fixture);
    const member = data.members[0];
    Object.assign(member, {
      place: null,
      lat: 40.751,
      lon: -73.979,
      nearby: "McDonald's",
      since: t - 640,
      history_version: 1,
      labelable: true,
      visit_days: 5,
      can_save_place: true,
      can_delete_trip: true,
    });
    const trip = {
      id: "visit",
      origin: "Home",
      destination: "Near McDonald's",
      start: t - 1240,
      last: t - 640,
      duration: 600,
      distance: 2900,
      maximum: 10,
      average: 4.83,
      reason: "arrival",
      labelable: true,
      visit_days: 5,
      nearby: "McDonald's",
    };
    const records = [trip];
    window.edits = [];
    window.hassMock.themes.darkMode = false;
    window.hassMock.connection = {
      subscribeMessage: async (cb) => {
        window.redraw = (updates) => {
          Object.assign(member, updates);
          cb(data);
        };
        cb(data);
        return () => {};
      },
    };
    window.hassMock.callWS = async (msg) => {
      if (msg.type === "binnacle/history")
        return msg.trip
          ? [
              [trip.start, 40.745, -73.997, 0],
              [trip.start + 200, 40.748, -73.991, 4],
              [trip.start + 400, 40.749, -73.984, 7],
              [trip.last, 40.751, -73.979, 0],
            ]
          : structuredClone(records);
      window.edits.push(msg);
      if (msg.type === "binnacle/delete_trip") records.length = 0;
      else {
        trip.destination = msg.name;
        trip.labelable = false;
        trip.visit_days = null;
        member.labelable = false;
        member.place = msg.name;
        member.visit_days = null;
      }
      window.redraw({ history_version: member.history_version + 1 });
    };
    panel.hass = window.hassMock;
  });
  await get('[data-do="label"]').waitFor();
  assert.equal(await get(".info h2").textContent(), "Near McDonald's");
  assert.match(await get(".frequent").innerText(), /5 of the past 30 days/);
  await page.screenshot({ path: "nearby.png" });
  await get('[data-do="label"]').click();
  assert.equal(await get('input[name="label"]').inputValue(), "McDonald's");
  await page.evaluate(() => window.redraw({ since: 100 }));
  await get('.stop-dialog [value="confirm"]').click();
  assert.equal(await page.evaluate(() => window.edits.length), 0);
  await get('[data-do="trips"]').click();
  await get('[data-do="export"]').first().waitFor();
  await page.evaluate(
    () =>
      (document.querySelector("binnacle-panel").shadowRoot.querySelector(".toast").hidden = true),
  );
  await page.screenshot({ path: "review-trips.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "review-mobile.png" });
  await get('[data-do="delete"]').click();
  await page.screenshot({ path: "review-delete.png" });
  await get('.stop-dialog [value="cancel"]').click();
  assert.equal(await page.evaluate(() => window.edits.length), 0);
  await get('[data-do="label"]').click();
  await get('input[name="label"]').fill("Work");
  await page.screenshot({ path: "review-label.png" });
  await get('.stop-dialog [value="confirm"]').click();
  await get(".trip-heading h2").filter({ hasText: "Home → Work" }).waitFor();
  assert.deepEqual(await page.evaluate(() => window.edits[0]), {
    type: "binnacle/save_place",
    member: "person.maya",
    trip: "visit",
    name: "Work",
    radius: 60,
  });
  assert.equal(await get('[data-do="label"]').count(), 0);
  await get('[data-do="delete"]').click();
  await page.evaluate(() => window.redraw({ can_delete_trip: false }));
  await get(".stop-dialog").waitFor({ state: "detached" });
  assert.equal(await page.evaluate(() => window.edits.length), 1);
  assert.equal(await get('[data-do="delete"]').count(), 0);
  await page.evaluate(() => window.redraw({ can_delete_trip: true }));
  await get('[data-do="delete"]').click();
  await get('.stop-dialog [value="confirm"]').click();
  await get(".empty").waitFor();
  assert.equal(await get('[data-do="export"]').count(), 0);
  assert.equal(await get(".trail").count(), 0);
  assert.deepEqual(await page.evaluate(() => window.edits[1]), {
    type: "binnacle/delete_trip",
    member: "person.maya",
    trip: "visit",
  });
}

let browser;
try {
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true });
  const page = await browser.newPage({ viewport: { width: 1240, height: 780 } });
  page.setDefaultTimeout(4500);
  const errors = [],
    external = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (req) => {
    if (!req.url().startsWith(url)) external.push(req.url());
  });
  await page.goto(url);
  await page.evaluate(async () => {
    await customElements.whenDefined("binnacle-panel");
    const t = Math.floor(Date.now() / 1000),
      start = t - 3950;
    const points = Array.from({ length: 60 }, (_, i) => [
      start + i * 12,
      40.765 - i * 0.00033 + Math.sin(i / 6) * 0.001,
      -73.975 - i * 0.0004 + Math.sin(i / 4) * 0.002,
      5 + Math.sin(i) * 3,
    ]);
    const journey = {
      start,
      last: start + 708,
      origin: "Maple Park",
      destination: "Home",
      duration: 708,
      average: 5,
      maximum: 8,
      distance: 3540,
      id: "trip1",
      reason: "arrival",
    };
    const action = { check_in: "button.check_in", pause: "switch.pause", sos: "button.sos" };
    const data = {
      maps: {},
      places: [
        { id: "zone.home", name: "Home", lat: 40.745, lon: -73.997, radius: 125 },
        { id: "custom.a", name: "Maple Park", lat: 40.765, lon: -73.975, radius: 270 },
        { id: "zone.work", name: "Studio", lat: 40.748, lon: -73.964, radius: 170 },
      ],
      members: [
        {
          id: "person.maya",
          name: "Maya Lewis",
          place: "Home",
          since: t - 2500,
          speed: 0,
          updated: t - 40,
          battery: 87,
          actions: action,
          lat: 40.745,
          lon: -73.997,
          accuracy: 7,
        },
        {
          id: "person.theo",
          name: "Theo Lewis",
          movement: "driving",
          trip: { ...journey, id: "trip2", start: t - 400, reason: null },
          speed: 12,
          updated: t - 30,
          battery: 56,
          actions: action,
          lat: 40.756,
          lon: -73.987,
          accuracy: 18,
        },
        {
          id: "person.sam",
          name: "Sam Chen",
          place: "Maple Park",
          since: t - 730,
          speed: 0,
          updated: t - 90,
          battery: 18,
          low: true,
          actions: action,
          lat: 40.765,
          lon: -73.975,
          accuracy: 15,
        },
        {
          id: "person.alex",
          name: "Alex Evans",
          place: "Studio",
          since: t - 8300,
          speed: 0,
          updated: t - 105,
          battery: 98,
          charging: true,
          actions: action,
          lat: 40.748,
          lon: -73.964,
          accuracy: 10,
        },
      ],
    };
    window.calls = [];
    window.fixture = data;
    window.hassMock = {
      config: { unit_system: { length: "mi" } },
      themes: { darkMode: false },
      connection: {
        subscribeMessage: async (cb) => {
          window.emit = cb;
          cb(data);
          return () => {};
        },
      },
      callService: async (...args) => window.calls.push(args),
      callWS: async ({ trip }) =>
        trip
          ? points
          : [
              journey,
              {
                ...journey,
                id: "older",
                origin: "Home",
                destination: "Maple Park",
                start: start - 5400,
              },
            ],
    };
    document.querySelector("binnacle-panel").hass = window.hassMock;
  });
  const get = (s) => page.locator(s);
  await get(".pin").first().waitFor();
  assert.equal(await get('[data-do="export"]').count(), 0);
  assert.equal(await get(".pin").count(), 4);
  await page.screenshot({ path: "live.png" });
  await get('[data-do="check_in"]').click();
  await get('[data-do="sos"]').click();
  assert.equal(await page.evaluate(() => window.calls.length), 1);
  await get('dialog button[value="send"]').click();
  await get('[data-do="pause"]').click();
  assert.deepEqual(await page.evaluate(() => window.calls.map((c) => c[1])), [
    "press",
    "press",
    "turn_on",
  ]);
  await get(".member").nth(2).click();
  await get(".everyone").click();
  await get('[data-do="trips"]').click();
  await get("input").waitFor();
  await get("input").fill("21");
  assert.equal(await get("input").inputValue(), "21");
  await get('[data-do="play"]').click();
  await page.waitForTimeout(600);
  assert.ok(+(await get("input").inputValue()) > 21);
  await get('[data-do="play"]').click();
  await page.evaluate(
    () =>
      (document.querySelector("binnacle-panel").shadowRoot.querySelector(".toast").hidden = true),
  );
  await get("input").fill("31");
  await page.screenshot({ path: "trips.png" });
  const saved = JSON.parse(await download(page, "geojson")).features[0].properties;
  assert.equal(saved.destination, "Home");
  assert.equal(saved.end_reason, "arrival");
  assert.equal(saved.coordTimes.length, 60);
  assert.equal(await get("input").inputValue(), "31");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "mobile-trips.png", fullPage: true });
  await get('[data-do="live"]').click();
  await get(".member").first().click();
  await get(".everyone").click();
  await page.screenshot({ path: "mobile.png", fullPage: true });
  await page.evaluate(() => {
    const group = window.fixture.members.map((m) => ({ ...m, lat: 40.745, lon: -73.997 }));
    window.emit({ ...window.fixture, members: group });
  });
  const markers = await get(".pin").evaluateAll((pins) =>
    pins.map((el) => {
      const r = el.getBoundingClientRect();
      return [r.x, r.y];
    }),
  );
  assert.equal(new Set(markers.map(String)).size, 4);
  await page.evaluate(() => {
    const card = document.createElement("binnacle-card");
    document.body.replaceChildren(card);
    card.setConfig({});
    window.hassMock.themes.darkMode = true;
    card.hass = window.hassMock;
    window.emit({
      ...window.fixture,
      members: [{ name: "<img src=x>", id: "person.maya", actions: {}, paused: true }],
    });
  });
  assert.equal(await get(".pin").count(), 0);
  assert.equal(await get(".member img").count(), 0);
  assert.ok(
    await get("article")
      .innerText()
      .then((s) => s.includes("Tracking paused")),
  );
  await page.screenshot({ path: "card.png" });
  await page.evaluate(() => window.emit(window.fixture));
  await testExports(page);
  await testPlaces(page);
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  console.log(
    "Panel, card, map, actions, playback, stop labels, deletion, GPX and GeoJSON downloads, escaping, privacy and offline requests passed.",
  );
} finally {
  await browser?.close();
  server.close();
}
