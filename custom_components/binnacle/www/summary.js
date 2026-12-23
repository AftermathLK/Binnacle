import { esc } from "./map.js";

const periods = { day: "Day", week: "Week", month: "Month", custom: "Range" };
const hues = ["var(--accent)", "#8084cd", "#de9053", "#6a9dcc", "#b76890"];
const localDate = (iso) =>
  new Date(iso + "T12:00:00").toLocaleDateString([], {
    month: "short",
    day: "numeric",
    year: "numeric",
  });

export class Summary {
  constructor(host, helpers) {
    this.host = host;
    this.view = host.el(".report");
    this.format = helpers;
    this.period = "week";
    this.seq = 0;
  }

  get visible() {
    return !this.view.hidden;
  }

  hide() {
    this.seq++;
    this.view.hidden = true;
    this.view.replaceChildren();
    this.data = null;
    this.busy = false;
  }

  async load(more = false, refresh = false) {
    const h = this.host,
      key = h.selected;
    const seq = ++this.seq;
    if (!this.visible) {
      h.clearRoute();
      h.focus = null;
      h.historyMode = false;
      h.trips = [];
      h.listHTML = null;
      h.el("aside").replaceChildren();
      h.el("article").replaceChildren();
      h.el("main").hidden = true;
      h.el(".message").hidden = true;
      h.setTab("summary");
      this.view.hidden = false;
    }
    if (!more && !refresh) {
      this.data = null;
      h.el(".shell").scrollTop = 0;
    }
    this.busy = true;
    this.error = false;
    if (!refresh) this.render();
    const request = { type: "binnacle/summary", member: key, period: this.period };
    if (this.period === "custom") Object.assign(request, this.range);
    else if (this.anchor) request.date = this.anchor;
    if (more) request.offset = this.data.trips.length;
    try {
      const next = await h._hass.callWS(request);
      if (seq !== this.seq || key !== h.selected) return;
      if (more) next.trips = [...this.data.trips, ...next.trips];
      this.data = next;
    } catch {
      if (seq !== this.seq) return;
      this.data = null;
      this.error = true;
    }
    this.busy = false;
    this.render();
  }

  click(button) {
    const { period, shift, open, do: op } = button.dataset;
    if (period) {
      if (period === "custom") {
        if (!this.data) return;
        this.range = { start: this.data.start, end: this.data.end };
      }
      this.period = period;
      this.anchor = null;
      this.load();
    } else if (shift) {
      this.anchor = shift === "now" ? null : this.data[shift];
      this.load();
    } else if (op === "apply-range") {
      const start = this.view.querySelector('[name="start"]').value;
      const end = this.view.querySelector('[name="end"]').value;
      if (!start || !end || end < start || Date.parse(end) - Date.parse(start) >= 366 * 86400000) {
        this.host.toast("Choose a date range of 1 to 366 days.");
        return;
      }
      this.range = { start, end };
      this.load();
    } else if (op === "summary-retry") this.load();
    else if (op === "summary-more") this.load(true);
    else if (open != null) {
      const trip = open === "longest" ? this.data.longest : this.data.trips[Number(open)];
      this.hide();
      this.host.historyMode = true;
      this.host.loadTrips(false, trip.id, trip.start + 0.001);
      this.host.el(".shell").scrollTop = 0;
    }
  }

  render() {
    const { icon, avatar, empty } = this.format;
    const h = this.host,
      d = this.data,
      custom = this.period === "custom";
    const options = h.members
      .map(
        (m) =>
          `<option value="${esc(m.id)}" ${h.selected === m.id ? "selected" : ""}>${esc(m.name)}</option>`,
      )
      .join("");
    const controls = Object.entries(periods)
      .map(
        ([value, label]) => `<button data-period="${value}"
      aria-pressed="${this.period === value}" ${value === "custom" && !d ? "disabled" : ""}>${label}</button>`,
      )
      .join("");
    let calendar = "";
    if (custom) {
      calendar = `<div class="report-range">
        <label>From<input type="date" name="start" value="${esc(this.range.start)}" required></label>
        <label>Through<input type="date" name="end" value="${esc(this.range.end)}" required></label>
        <button class="primary" data-do="apply-range">Apply</button></div>`;
    } else if (d) {
      calendar = `<div class="calendar">
        <button data-shift="previous" aria-label="Previous ${this.period}">${icon("back")}</button>
        <h2>${esc(localDate(d.start))}${d.start !== d.end ? " – " + esc(localDate(d.end)) : ""}</h2>
        <button data-shift="next" aria-label="Next ${this.period}" ${d.next > d.today ? "disabled" : ""}>${icon("next")}</button>
        ${d.end < d.today ? `<button data-shift="now">${this.period === "day" ? "Today" : "This " + this.period}</button>` : ""}</div>`;
    }
    this.view.innerHTML = `<div class="report-tools">
      <div class="report-member">${avatar(h.member)}<select aria-label="Summary member">${options}</select></div>
      <div class="periods">${controls}</div></div>${calendar}
      ${
        this.error
          ? '<div class="empty" role="alert">Could not load this summary.<button data-do="summary-retry">Try again</button></div>'
          : d
            ? this.results(d)
            : empty("Loading summary…", "Reading saved trips")
      }`;
  }

  results(d) {
    const { icon, distance, duration, speed, empty } = this.format;
    const length = (m) => distance(m, this.host.mi);
    const pace = (m) => speed(m, this.host.mi);
    const route = (t) =>
      esc(t.origin) +
      " → " +
      esc(t.destination || (t.reason === "paused" ? "Paused" : "Signal lost"));
    const stats = [
      ["Distance", length(d.distance)],
      ["Travel time", duration(d.duration)],
      ["Trips", d.count],
      ["Average speed", pace(d.average)],
      ["Top speed", pace(d.maximum)],
    ];
    const highlight = d.longest;
    const total = d.places.reduce((sum, p) => sum + p.duration, 0);
    const active = d.active;
    const timeLabel = (t) =>
      new Date(t * 1000).toLocaleString([], {
        timeZone: d.timezone,
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
    return `<div class="report-stats">${stats.map(([key, val]) => `<div><small>${key}</small><strong>${esc(val)}</strong></div>`).join("")}</div>
      ${active ? `<div class="ongoing"><i></i><b>In progress</b><span>${active.kind === "trip" ? "Travel · " + length(active.distance) : esc(active.name)} · ${duration(active.duration)}</span><small>Excluded from totals</small></div>` : ""}
      ${
        !d.count && !total
          ? empty(
              "No completed activity",
              "Choose a different period or member to see saved trips and stays.",
            )
          : `<div class="report-grid">
        <div class="report-block">
          <div class="report-title"><h2>Time at places</h2><b>${duration(total)}</b></div>
          ${
            d.places.length
              ? d.places
                  .map(
                    (p, i) => `<div class="stay">
            <div><strong>${esc(p.name)}</strong><small>${p.visits} ${p.visits === 1 ? "visit" : "visits"}</small><b>${duration(p.duration)}</b></div>
            <div class="bar"><i style="width:${(100 * p.duration) / total}%;background:${hues[i % hues.length]}"></i></div></div>`,
                  )
                  .join("")
              : "<p>Completed stays appear after departure.</p>"
          }
        </div>
        <div class="report-block">
          <div class="report-title"><h2>Trips</h2><small>${d.count} saved</small></div>
          ${highlight ? `<button data-open="longest"><span><small>${icon("trips")}Longest trip by distance</small><strong>${route(highlight)}</strong></span><b>${length(highlight.distance)}</b>${icon("next")}</button>` : "<p>No trips started in this period.</p>"}
          ${d.trips.map((t, i) => `<button data-open="${i}"><span><small>${esc(timeLabel(t.start))} · ${duration(t.duration)}</small><strong>${route(t)}</strong></span><b>${length(t.distance)}</b>${icon("next")}</button>`).join("")}
          ${d.count > d.trips.length ? `<button data-do="summary-more" ${this.busy ? "disabled" : ""}>${this.busy ? "Loading…" : "More trips"}</button>` : ""}
        </div>
      </div>`
      }
      <p class="report-note">${esc(d.timezone)} · Trips count on departure. Stays split at midnight. Only retained history is included.</p>`;
  }
}
