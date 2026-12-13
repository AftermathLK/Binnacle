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
  } else if (["/binnacle.js", "/style.js", "/map.js"].includes(req.url)) {
    res.setHeader("Content-Type", "application/javascript");
    res.end(
      await readFile(new URL("../custom_components/binnacle/www" + req.url, import.meta.url)),
    );
  } else res.writeHead(404).end();
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const url = "http://127.0.0.1:" + server.address().port;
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
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  console.log(
    "Panel, card, map, actions, playback, escaping, privacy and offline requests passed.",
  );
} finally {
  await browser?.close();
  server.close();
}
