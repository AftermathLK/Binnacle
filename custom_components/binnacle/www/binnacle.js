import { downloadTrip } from "./export.js";
import { Chart, esc } from "./map.js";
import { Summary } from "./summary.js";
import { style } from "./style.js";

const colors = ["#087e78", "#7151ba", "#be592c", "#3173ba", "#b54977", "#598133"];
const paths = {
  fit: "M4 9V4H9 M15 4H20V9 M20 15V20H15 M9 20H4V15 M9 12A3 3 0 1 0 15 12A3 3 0 1 0 9 12",
  summary: "M4 20H21 M5 16V11 M12 16V4 M19 16V8",
  trash: "M4 6H20 M9 6V3H15V6 M6 6L7 21H17L18 6 M10 10V17 M14 10V17",
  download: "M12 3V15 M7 10L12 15L17 10 M4 15V20H20V15",
  plus: "M5 12H19 M12 5V19",
  minus: "M5 12H19",
  live: "M4 11L20 4L13 20L11 13Z",
  trips:
    "M5 7A2 2 0 1 1 5 3A2 2 0 1 1 5 7M7 5H16A3.5 3.5 0 0 1 16 12H8A3.5 3.5 0 0 0 8 19H17M19 21A2 2 0 1 1 19 17A2 2 0 1 1 19 21",
  check: "M21 12A9 9 0 1 1 12 3A9 9 0 0 1 21 12 M8 12L11 15L16 9",
  help: "M21 12A9 9 0 1 1 12 3A9 9 0 0 1 21 12 M12 8V13 M12 16V16.2",
  pause: "M8 5V19 M16 5V19",
  play: "M7 4L19 12L7 20Z",
  next: "M9 6L15 12L9 18",
  back: "M15 6L9 12L15 18",
  pin: "M19 10C19 15 12 21 12 21S5 15 5 10A7 7 0 1 1 19 10 M10 10A2 2 0 1 0 14 10A2 2 0 1 0 10 10",
  lock: "M5 10H19V20H5Z M8 10V7A4 4 0 1 1 16 7V10 M12 14V16",
};
const icon = (name) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true" class="ic"><path d="${paths[name]}"/></svg>`;
const logo =
  '<svg class="logo" viewBox="0 0 40 40"><rect width="40" height="40" rx="13" fill="#087e78"/><circle cx="20" cy="20" r="13" stroke="#8adbd0" fill="none" stroke-width="1.5"/><path d="M27 9L24 23L13 31L16 17Z" fill="#a1ebe0"/><path d="M27 9L24 23L16 17Z" fill="white"/><circle cx="20" cy="20" r="2.2" fill="#08645d"/></svg>';
const now = () => Date.now() / 1000;
const duration = (s) =>
  s >= 3600
    ? `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`
    : s >= 60
      ? `${Math.floor(s / 60)} min`
      : `${Math.max(0, Math.floor(s))}s`;
const age = (t) => (now() - t < 60 ? "Just now" : duration(now() - t) + " ago");
const distance = (m, mi) => (m / (mi ? 1609.344 : 1000)).toFixed(1) + (mi ? " mi" : " km");
const speed = (s, mi) =>
  s == null ? "—" : Math.round(s * (mi ? 2.236936 : 3.6)) + (mi ? " mph" : " km/h");
const clock = (t) =>
  new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const date = (t) =>
  new Date(t * 1000).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
const status = (m) =>
  m.paused
    ? "Paused"
    : !m.updated
      ? "Waiting for GPS"
      : m.stale
        ? "Last known"
        : m.trip?.heading_home
          ? "Heading home"
          : m.movement === "driving"
            ? "Driving"
            : m.movement === "walking"
              ? "Walking"
              : "Stationary";
const locationName = (m) =>
  m.paused
    ? "Tracking paused"
    : !m.updated
      ? "Waiting for GPS"
      : m.place ||
        (m.nearby && `Near ${m.nearby}`) ||
        (m.trip ? "In transit" : m.address || "Away");
const battery = (m) =>
  m.battery == null
    ? ""
    : `<span class="battery ${m.low ? "low" : ""}">${m.charging ? "⚡" : ""}<i><b style="width:${m.battery}%"></b></i>${m.battery}%</span>`;
const avatar = (m) => `<span class="avatar" style="--tone:${m.color}">${esc(m.initials)}</span>`;
const metrics = (items) =>
  `<div class="metrics">${items.map(([label, v]) => `<div><small>${label}</small><strong>${esc(v)}</strong></div>`).join("")}</div>`;
const empty = (title, copy) =>
  `<div class="empty">${icon("pin")}<b>${esc(title)}</b><span>${esc(copy)}</span></div>`;

class Binnacle extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.historyMode = false;
    this.trips = [];
    this.route = [];
    this.generation = 0;
    this.index = 0;
    this.panel = this.localName === "binnacle-panel";
    this.shadowRoot.innerHTML = `<style>${style}</style><div class="shell ${this.panel ? "panel" : "card"}">
      <header><div class="brand">${this.panel ? "<ha-menu-button></ha-menu-button>" : ""}${logo}<b>Binnacle</b></div>
      <nav><button data-do="live">${icon("live")}Live</button><button data-do="trips">${icon("trips")}Trips</button><button data-do="summary">${icon("summary")}Summary</button></nav>
      <div class="connection">${icon("lock")} Local</div></header>
      <div class="message" role="status">Connecting to Home Assistant…</div>
      <div class="report" aria-label="Travel summary" role="region" hidden></div>
      <main hidden><aside></aside><section>
        <div class="mapwrap"><div class="chart" aria-label="Interactive location map"></div><button class="everyone" data-do="everyone" hidden>${icon("back")}Everyone</button></div>
        <article></article>
      </section></main>
      <dialog><form method="dialog"><h2></h2><p></p><div class="actions"><button value="cancel">Cancel</button><button class="danger" value="send">Send SOS</button></div></form></dialog>
      <div class="toast" role="status" hidden></div>
    </div>`;
    this.el = (selector) => this.shadowRoot.querySelector(selector);
    this.summary = new Summary(this, { icon, avatar, empty, distance, duration, speed });
    this.chart = new Chart(this.el(".chart"), icon);
    this.shadowRoot.addEventListener("click", (e) => this.click(e.target.closest("button")));
    this.shadowRoot.addEventListener("change", (e) => {
      if (e.target.matches("select")) {
        this.selected = e.target.value;
        if (this.summary.visible) this.summary.load();
        else this.loadTrips();
      }
    });
    this.shadowRoot.addEventListener("input", (e) => {
      if (e.target.matches('input[type="range"]')) {
        this.stop();
        this.seek(+e.target.value);
      }
    });
  }

  connectedCallback() {
    this.chart.observer.observe(this.el(".chart"));
    this.subscribe();
  }
  disconnectedCallback() {
    this.detach();
    this.chart.observer.disconnect();
    clearTimeout(this.toastTimer);
  }
  detach() {
    this.el(".stop-dialog")?.close();
    this.clearRoute();
    this.members = [];
    this.trips = [];
    this.data = null;
    this.message("Connecting to Home Assistant…");
    this.subscription?.then((unsub) => unsub()).catch(() => {});
    this.subscription = null;
    this.conn = null;
  }
  set hass(hass) {
    if (this.conn && this.conn !== hass.connection) this.detach();
    this._hass = hass;
    this.mi = hass.config?.unit_system?.length === "mi";
    this.el(".shell").classList.toggle("dark", !!hass.themes?.darkMode);
    if (this.panel) this.el("ha-menu-button").hass = hass;
    this.subscribe();
  }
  set narrow(v) {
    if (this.panel) this.el("ha-menu-button").narrow = v;
  }
  subscribe() {
    if (!this.isConnected || !this._hass || this.subscription) return;
    const conn = (this.conn = this._hass.connection);
    this.subscription = conn.subscribeMessage(
      (data) => {
        if (this.conn !== conn) return;
        const previous = this.member;
        const previousDay = this.data?.today;
        const previousPlaces = this.data?.places;
        this.data = data;
        this.members = (data?.members || []).map((m, i) => ({
          ...m,
          color: colors[i % colors.length],
          initials: m.name
            .trim()
            .split(/\s+/)
            .slice(0, 2)
            .map((s) => s[0])
            .join("")
            .toUpperCase(),
        }));
        const dialog = this.el(".stop-dialog");
        if (
          dialog &&
          (!this.member ||
            !this.member[dialog.dataset.permission] ||
            (!this.historyMode && this.member.paused))
        )
          dialog.close();
        if (!this.members.length) {
          this.clearRoute();
          this.trips = [];
          this.selected = null;
          this.message(
            data
              ? "No accessible members. Check your Home Assistant permissions."
              : "Binnacle is reloading…",
          );
          return;
        }
        const first = !this.member;
        if (first) {
          this.selected = this.members[0].id;
          this.focus = null;
        }
        if (this.member.paused) this.focus = null;
        if (this.summary.visible) {
          const m = this.member;
          if (
            first ||
            JSON.stringify(previousPlaces) !== JSON.stringify(data.places) ||
            previous?.history_version !== m.history_version ||
            previousDay !== data.today ||
            previous?.paused !== m.paused ||
            previous?.stale !== m.stale ||
            previous?.trip?.id !== m.trip?.id ||
            previous?.since !== m.since ||
            Math.floor((previous?.updated || 0) / 60) !== Math.floor((m.updated || 0) / 60)
          ) {
            this.summary.load(false, !first);
          }
          return;
        }
        if (
          this.historyMode &&
          (first || previous?.history_version !== this.member.history_version)
        ) {
          this.loadTrips(false, first ? null : this.trip?.id);
          return;
        }
        if (!this.historyMode) this.syncLive();
        this.render(first);
      },
      { type: "binnacle/subscribe" },
    );
    this.subscription.catch(() => {
      if (this.conn !== conn) return;
      this.subscription = null;
      this.message("Could not connect to Binnacle. Reload the integration and try again.");
    });
  }
  get member() {
    return this.members?.find((m) => m.id === this.selected);
  }
  message(text) {
    this.summary.hide();
    this.el("main").hidden = true;
    this.el(".message").hidden = false;
    this.el(".message").textContent = text;
  }
  toast(text) {
    const el = this.el(".toast");
    el.textContent = text;
    el.hidden = false;
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => (el.hidden = true), 4000);
  }
  clearRoute() {
    this.generation++;
    this.stop();
    this.route = [];
    this.index = 0;
    this.trip = null;
    this.loading = false;
    this.routeError = false;
    this.reading = false;
  }
  syncLive() {
    const trip = this.member.trip;
    if (this.trip?.id !== trip?.id || this.trip?.reason) this.clearRoute();
    this.trip = trip;
    if (trip && !this.reading && (this.route.at(-1)?.[0] || 0) < trip.last) this.loadRoute();
  }
  async loadRoute() {
    if (this.reading) return;
    if (this.routeError) {
      this.route = [];
      this.index = 0;
    }
    const token = this.generation,
      id = this.trip.id;
    this.reading = true;
    try {
      while (token === this.generation) {
        const page = await this._hass.callWS({
          type: "binnacle/history",
          member: this.selected,
          trip: id,
          cursor: this.route.at(-1)?.[0] || 0,
        });
        if (token !== this.generation) return;
        this.route.push(...page);
        if (page.length < 2000) break;
      }
      // A trip can expire while we are loading its pages. Never offer a partial archive.
      this.routeError =
        this.historyMode &&
        this.route.length > 0 &&
        (this.route[0][0] !== this.trip.start || this.route.at(-1)[0] !== this.trip.last);
    } catch {
      if (token === this.generation) this.routeError = true;
    } finally {
      if (token === this.generation) {
        this.reading = false;
        this.render(this.historyMode);
      }
    }
  }
  async loadTrips(more = false, preferred = null, before = null) {
    if (!more) {
      this.clearRoute();
      this.trips = [];
      this.hasMore = false;
    }
    const token = this.generation;
    this.loading = true;
    this.listError = false;
    this.render(!more);
    try {
      const page = await this._hass.callWS({
        type: "binnacle/history",
        member: this.selected,
        ...(more ? { cursor: this.trips.at(-1).start } : before ? { cursor: before } : {}),
      });
      if (token !== this.generation) return;
      this.trips.push(...page);
      this.hasMore = page.length === 30;
      this.loading = false;
      if (before && !page.some((t) => t.id === preferred)) {
        this.toast("This trip is no longer available.");
        this.summary.load();
        return;
      }
      if (!more && page.length) this.selectTrip(page.find((t) => t.id === preferred) || page[0]);
      else this.render();
    } catch {
      if (token === this.generation) {
        this.loading = false;
        this.listError = true;
        this.render();
      }
    }
  }
  selectTrip(trip) {
    this.clearRoute();
    this.trip = trip;
    this.loadRoute();
    this.render(true);
  }

  setTab(current) {
    for (const tab of ["live", "trips", "summary"])
      this.el(`[data-do="${tab}"]`).setAttribute("aria-pressed", String(tab === current));
  }

  render(reset = false) {
    if (!this.member || this.summary.visible) return;
    this.el(".message").hidden = true;
    this.el("main").hidden = false;
    this.setTab(this.historyMode ? "trips" : "live");
    const aside = this.el("aside"),
      scroll = aside.scrollTop;
    const list = this.historyMode ? this.tripList() : this.household();
    if (list !== this.listHTML) {
      aside.innerHTML = list;
      aside.scrollTop = scroll;
      this.listHTML = list;
    }
    const article = this.el("article");
    if (!this.playing) article.innerHTML = this.historyMode ? this.playback() : this.detail();
    this.el(".everyone").hidden = this.historyMode || !this.focus;
    const active = this.shadowRoot.activeElement;
    this.chart.set(
      {
        ...this.data,
        members: this.members,
        history: this.historyMode,
        selected: this.selected,
        focus: this.focus,
        route: this.route,
        index: this.index,
        imperial: this.mi,
      },
      reset,
    );
    if (active?.matches(".pin") && !active.isConnected) {
      this.shadowRoot.querySelectorAll(".pin").forEach((pin) => {
        if (pin.dataset.member === active.dataset.member) pin.focus({ preventScroll: true });
      });
    }
    if (this.historyMode) this.seek(this.index);
  }

  household() {
    return `<div class="subhead"><h2>Household</h2><span>${this.members.length}</span></div>
      <div class="roster">${this.members
        .map(
          (
            m,
          ) => `<button class="member" data-member="${esc(m.id)}" aria-pressed="${this.selected === m.id}">
        ${avatar(m)}<span class="names"><strong>${esc(m.name)}</strong>
        <span>${esc(locationName(m))}</span><small>${m.updated ? esc(status(m)) + " · " + (m.stale ? age(m.updated) : m.since ? duration(now() - m.since) : speed(m.speed, this.mi)) : ""}</small></span>
        <span class="meta">${battery(m)}${icon("next")}</span></button>`,
        )
        .join("")}</div>`;
  }

  labelAction(stop) {
    if (!stop.labelable || !this.member.can_save_place) return "";
    const days = stop.visit_days;
    return `<div class="label-stop ${days ? "frequent" : ""}">
      ${days ? `<div><strong>Frequent stop</strong><small>Visited on ${Number(days)} of the past 30 days. Name this place?</small></div>` : ""}
      <button data-do="label">${icon("pin")}Label place</button>
    </div>`;
  }

  detail() {
    const m = this.member;
    const latest = m.checked_in ? `Checked in ${age(m.checked_in).toLowerCase()}` : "";
    const subtitle = m.paused
      ? "New locations are not being saved."
      : m.updated
        ? [
            m.address && (m.place || m.nearby) ? m.address : "",
            !m.place && !m.address && !m.nearby ? `${m.lat.toFixed(5)}, ${m.lon.toFixed(5)}` : "",
            m.accuracy ? `±${Math.round(m.accuracy)} m` : "",
            age(m.updated),
          ]
            .filter(Boolean)
            .join(" · ")
        : "Waiting for coordinates from " + m.id;
    return `<div class="detail"><div class="info">${avatar(m)}<div><small>${esc(m.name)} ${m.updated ? " · " + status(m) : ""}</small>
      <h2>${esc(locationName(m))}</h2><span>${esc(subtitle)}</span></div></div>
      <div class="detail-side">${m.updated ? metrics([[m.trip ? "On trip" : "Here for", m.stale ? "—" : duration(now() - (m.trip?.start || m.since || now()))], ["Speed", speed(m.speed, this.mi)], m.trip ? ["Distance", distance(m.trip.distance, this.mi)] : ["Battery", m.battery == null ? "—" : (m.charging ? "⚡ " : "") + m.battery + "%"]]) : ""}</div></div>
      <div class="actions">${m.actions.check_in ? `<button class="primary" data-do="check_in">${icon("check")}Check in</button>` : ""}
      ${m.actions.pause ? `<button data-do="pause">${icon(m.paused ? "play" : "pause")}${m.paused ? "Resume" : "Pause"}</button>` : ""}
      ${m.actions.sos ? `<button class="danger" data-do="sos">${icon("help")}SOS</button>` : ""}
      <small>${esc(latest)}</small></div>${this.labelAction(m)}`;
  }

  tripList() {
    return `<div class="subhead"><h2>Trip history</h2></div>
      <select aria-label="Member">${this.members.map((m) => `<option value="${esc(m.id)}" ${this.selected === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select>
      <div class="triplist">${this.trips
        .map(
          (t, i) => `<button class="trip" data-trip="${i}" aria-pressed="${t.id === this.trip?.id}">
        <small>${date(t.start)} · ${clock(t.start)}</small>
        <strong>${esc(t.origin)}</strong><strong>${esc(t.destination || (t.reason === "paused" ? "Tracking paused" : "Signal lost"))}</strong>
        <span>${distance(t.distance, this.mi)} · ${duration(t.duration)}</span>
        ${t.visit_days && this.member.can_save_place ? '<span class="visit-tag">Frequent stop</span>' : ""}</button>`,
        )
        .join("")}</div>
        ${this.listError ? '<button data-do="retry">Retry history</button>' : this.loading ? "<p>Loading trips…</p>" : this.hasMore ? '<button data-do="more">Older trips</button>' : ""}`;
  }

  get canExport() {
    return (
      this.historyMode && this.trip && !this.reading && !this.routeError && this.route.length > 0
    );
  }

  playback() {
    const t = this.trip;
    if (!t)
      return this.loading
        ? "Loading trips…"
        : this.listError
          ? empty("History unavailable", "Retry from the list.")
          : empty("No trips yet", "Completed journeys for this member will appear here.");
    return `<div class="trip-heading">
      <h2>${esc(t.origin)} → ${esc(t.destination || "Interrupted")}</h2>
      ${
        this.canExport
          ? `<div class="exports" role="group" aria-label="Download trip">
        <button data-do="export" data-format="gpx">${icon("download")}Export GPX</button>
        <button data-do="export" data-format="geojson">${icon("download")}Export GeoJSON</button>
      </div>`
          : ""
      }
      </div>
      ${metrics([
        ["Distance", distance(t.distance, this.mi)],
        ["Duration", duration(t.duration)],
        ["Average", speed(t.average, this.mi)],
        ["Top speed", speed(t.maximum, this.mi)],
      ])}
      ${
        this.routeError
          ? '<button data-do="route">Retry route</button>'
          : this.reading
            ? "Loading route…"
            : this.route.length
              ? `<div class="player">
        <button class="primary" data-do="play" aria-label="Play or pause route">${icon("play")}</button><output></output>
        <input aria-label="Route timeline" type="range" min="0" max="${this.route.length - 1}" value="${this.index}"><small>${clock(t.last)}</small></div>`
              : "No route samples available."
      }
      <div class="trip-actions">
        ${this.labelAction(t)}
        ${this.member.can_delete_trip ? `<button class="remove-trip" data-do="delete">${icon("trash")}Delete trip</button>` : ""}
      </div>`;
  }

  seek(index) {
    const p = this.route[index];
    if (!p) return;
    this.index = index;
    this.chart.seek(index);
    if (this.el("output")) {
      this.el("output").textContent = clock(p[0]) + " · " + speed(p[3], this.mi);
      this.el('input[type="range"]').value = index;
    }
  }
  stop() {
    cancelAnimationFrame(this.frame);
    this.playing = false;
    const play = this.el('[data-do="play"]');
    if (play) play.innerHTML = icon("play");
  }
  play() {
    if (this.playing) {
      this.stop();
      return;
    }
    if (this.index >= this.route.length - 1) this.seek(0);
    this.playing = true;
    this.el('[data-do="play"]').innerHTML = icon("pause");
    const origin = this.route[this.index][0],
      start = performance.now();
    const tick = (t) => {
      const at = origin + ((t - start) / 15000) * Math.max(this.trip.duration, 1);
      let i = this.index;
      while (i + 1 < this.route.length && this.route[i + 1][0] <= at) i++;
      this.seek(i);
      if (i + 1 === this.route.length) this.stop();
      else this.frame = requestAnimationFrame(tick);
    };
    this.frame = requestAnimationFrame(tick);
  }

  revealMap() {
    if (this.clientWidth <= 780 && this.el("section").getBoundingClientRect().top < 0)
      this.el("section").scrollIntoView({ block: "start", behavior: "smooth" });
  }
  async editStop(remove) {
    const member = this.member;
    const trip = this.historyMode ? this.trip : null;
    const stop = trip || member;
    const token = this.generation;
    if (remove ? !trip || !member.can_delete_trip : !member.can_save_place || !stop.labelable)
      return;
    this.stop();
    const dialog = document.createElement("dialog");
    dialog.className = "stop-dialog";
    dialog.dataset.permission = remove ? "can_delete_trip" : "can_save_place";
    dialog.setAttribute("aria-labelledby", "stop-title");
    const title = remove ? "Delete this trip?" : "Label this place";
    const description = trip
      ? `${member.name} · ${date(trip.start)} · ${clock(trip.start)}\n${trip.origin} → ${trip.destination || "Interrupted"}`
      : `${member.name} · ${locationName(member)}`;
    dialog.innerHTML = `<form method="dialog">
      <h2 id="stop-title">${title}</h2>
      <p class="stop-details">${esc(description)}</p>
      ${
        remove
          ? "<p>This permanently deletes the trip and its route from Binnacle. Downloaded copies stay on your devices.</p>"
          : `<label>Place name<input name="label" type="text" maxlength="80" placeholder="Work, school, café…" required autofocus></label>
        <label>Radius in metres<input name="radius" type="number" value="60" min="10" max="50000" required></label>
        <p>This place will be visible to the household and used for future arrivals. Edit it in Binnacle’s Custom places settings.</p>`
      }
      <div class="actions">
        <button type="button" value="cancel" ${remove ? "autofocus" : ""}>Cancel</button>
        <button value="confirm" class="${remove ? "danger" : "primary"}">${remove ? "Delete trip" : "Save place"}</button>
      </div>
    </form>`;
    this.el(".shell").append(dialog);
    dialog.querySelector('[value="cancel"]').addEventListener("click", () => dialog.close());
    const name = dialog.querySelector('[name="label"]');
    if (name) {
      const existing = this.data.places?.some((place) => place.name === stop.nearby);
      name.value = existing ? "" : stop.nearby || "";
      name.addEventListener("input", () =>
        name.setCustomValidity(name.value.trim() ? "" : "Enter a place name."),
      );
    }
    dialog.showModal();
    await new Promise((resolve) => dialog.addEventListener("close", resolve, { once: true }));
    dialog.remove();
    if (dialog.returnValue !== "confirm") return;
    if (
      token !== this.generation ||
      member.id !== this.selected ||
      (!trip && member.since !== this.member?.since)
    ) {
      this.toast("The selected stop changed. Open it again.");
      return;
    }
    const target = trip ? { trip: trip.id } : { since: member.since };
    const request = remove
      ? { type: "binnacle/delete_trip" }
      : {
          type: "binnacle/save_place",
          name: name.value.trim(),
          radius: dialog.querySelector('[name="radius"]').valueAsNumber,
        };
    try {
      await this._hass.callWS({ ...request, member: member.id, ...target });
      if (remove && token === this.generation) this.loadTrips();
      this.toast(remove ? "Trip deleted" : "Shared place saved");
    } catch (error) {
      if (error?.code === "not_found" && this.historyMode && this.generation === token)
        this.loadTrips();
      this.toast(error?.message || "Unable to make that change. Please try again.");
    }
  }

  async click(button) {
    if (!button || !this.member) return;
    const { member, trip, do: op } = button.dataset;
    if (op === "summary") {
      this.summary.load();
      return;
    }
    if (this.summary.visible) {
      if (op !== "live" && op !== "trips") {
        this.summary.click(button);
        return;
      }
      this.summary.hide();
    }
    if (member) {
      this.selected = member;
      this.focus = this.member.updated ? member : null;
      this.syncLive();
      this.render(true);
      this.revealMap();
    } else if (trip != null) {
      this.selectTrip(this.trips[+trip]);
      this.revealMap();
    } else if (op === "live" || op === "everyone") {
      this.historyMode = false;
      this.focus = null;
      this.clearRoute();
      this.syncLive();
      this.render(true);
    } else if (op === "trips" || op === "retry") {
      this.historyMode = true;
      this.loadTrips();
    } else if (op === "more") this.loadTrips(true);
    else if (op === "route") this.loadRoute();
    else if (op === "play") this.play();
    else if (op === "label" || op === "delete") await this.editStop(op === "delete");
    else if (op === "export" && this.canExport) {
      try {
        downloadTrip(this.trip, this.route, button.dataset.format);
      } catch {
        this.toast("Could not download the trip. Try opening Binnacle in a browser.");
      }
    } else if (["pause", "check_in", "sos"].includes(op)) {
      const m = this.member,
        id = m.actions[op];
      if (!id) return;
      if (op === "sos") {
        const d = this.el("dialog");
        d.querySelector("h2").textContent = "Send SOS for " + m.name + "?";
        d.querySelector("p").textContent =
          "This fires a local Home Assistant event. Only your configured automations will respond. It cannot call emergency services.";
        d.returnValue = "cancel";
        d.showModal();
        await new Promise((resolve) => d.addEventListener("close", resolve, { once: true }));
        if (d.returnValue !== "send" || this.member?.id !== m.id) return;
      }
      try {
        const pause = op === "pause";
        await this._hass.callService(
          pause ? "switch" : "button",
          pause ? (m.paused ? "turn_off" : "turn_on") : "press",
          { entity_id: id },
        );
        this.toast(
          pause
            ? m.paused
              ? "Waiting for a fresh location"
              : "Tracking paused"
            : op === "sos"
              ? "SOS event sent to Home Assistant"
              : "Check-in recorded for " + m.name,
        );
      } catch {
        this.toast("Action failed. Check permissions and try again.");
      }
    }
  }
}

class Card extends Binnacle {
  setConfig() {}
  getCardSize() {
    return 10;
  }
  getGridOptions() {
    return { columns: 12, rows: "auto", min_columns: 6 };
  }
  static getStubConfig() {
    return {};
  }
}
if (!customElements.get("binnacle-panel")) customElements.define("binnacle-panel", Binnacle);
if (!customElements.get("binnacle-card")) {
  customElements.define("binnacle-card", Card);
  (window.customCards ??= []).push({
    type: "binnacle-card",
    name: "Binnacle",
    description: "Live household map and trip history",
    preview: true,
  });
}
