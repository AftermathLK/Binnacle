// Web Mercator in world fractions. Coordinates never leave the browser in offline mode.
export const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, hi));
const wrap = (dx) => dx - Math.round(dx);
const world = ({ lat, lon }) => [
  lon / 360 + 0.5,
  0.5 - Math.asinh(Math.tan((clamp(lat, -85.0511, 85.0511) * Math.PI) / 180)) / (2 * Math.PI),
];
const latitude = (y) => (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;
const size = (z) => 256 * 2 ** z;
const point = (p) => ({ lat: p[1], lon: p[2] });

export class Chart {
  constructor(host, icon) {
    this.host = host;
    this.zoom = 14;
    this.xy = [0.5, 0.5];
    this.pointers = new Map();
    this.tiles = new Map();
    host.innerHTML = `
      <div class="tiles"></div><svg class="overlay"></svg><div class="pins"></div>
      <div class="map-tag"></div><div class="north">N<svg width="14" height="16" viewBox="0 0 14 16"><path d="M7 1L13 15L7 12L1 15Z" fill="currentColor"/></svg></div>
      <div class="map-tools">
        <button data-map="fit" aria-label="Fit map" title="Fit map">${icon("fit")}</button>
        <button data-map="in" aria-label="Zoom in">${icon("plus")}</button>
        <button data-map="out" aria-label="Zoom out">${icon("minus")}</button>
      </div>
      <span class="scale"></span><span class="credit"></span>`;
    this.el = (selector) => host.querySelector(selector);
    this.observer = new ResizeObserver(() => (this.manual ? this.draw() : this.fit()));
    host.addEventListener("click", (e) => {
      const op = e.target.closest("[data-map]")?.dataset.map;
      if (op === "fit") this.fit();
      else if (op) this.magnify(op === "in" ? 1 : -1);
    });
    host.addEventListener(
      "wheel",
      (e) => {
        if (!e.ctrlKey && !e.metaKey) return;
        e.preventDefault();
        this.magnify(e.deltaY < 0 ? 1 : -1, e.clientX, e.clientY);
      },
      { passive: false },
    );
    host.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button,a")) return;
      host.setPointerCapture(e.pointerId);
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      this.pinch = null;
    });
    host.addEventListener("pointermove", (e) => {
      const prev = this.pointers.get(e.pointerId);
      if (!prev) return;
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      if (this.pointers.size > 1) {
        const [a, b] = this.pointers.values(),
          gap = Math.hypot(a[0] - b[0], a[1] - b[1]);
        this.pinch ??= gap;
        if (gap > this.pinch * 1.45 || gap < this.pinch * 0.69) {
          this.magnify(gap > this.pinch ? 1 : -1, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
          this.pinch = gap;
        }
        return;
      }
      this.manual = true;
      this.xy[0] += (prev[0] - e.clientX) / size(this.zoom);
      this.xy[1] = clamp(this.xy[1] + (prev[1] - e.clientY) / size(this.zoom), 0, 1);
      this.draw();
    });
    host.addEventListener("lostpointercapture", (e) => this.pointers.delete(e.pointerId));
  }

  set(model, reset = false) {
    this.model = model;
    if (reset || !this.manual) this.fit();
    else this.draw();
  }

  fit() {
    if (!this.model) return;
    this.manual = false;
    const { members, places, route, focus, history } = this.model;
    const home = places.find((p) => p.id === "zone.home") || places[0];
    let targets = history
      ? route.map(point)
      : members.filter((m) => m.lat != null && (!focus || m.id === focus));
    if (!history && !focus && home) targets.push(home);
    if (!targets.length && home) targets = [home];
    if (!targets.length) {
      this.xy = [0.5, 0.5];
      this.zoom = 2;
    } else {
      const anchor = world(targets[0])[0];
      let x1 = Infinity,
        y1 = Infinity,
        x2 = -Infinity,
        y2 = -Infinity;
      for (const p of targets) {
        const [x, y] = world(p),
          dx = wrap(x - anchor);
        x1 = Math.min(x1, dx);
        x2 = Math.max(x2, dx);
        y1 = Math.min(y1, y);
        y2 = Math.max(y2, y);
      }
      this.xy = [anchor + (x1 + x2) / 2, (y1 + y2) / 2];
      const w = Math.max(60, this.host.clientWidth - 164),
        h = Math.max(56, this.host.clientHeight - 152);
      this.zoom = clamp(Math.floor(Math.log2(Math.min(w / (x2 - x1), h / (y2 - y1)) / 256)), 1, 16);
    }
    this.draw();
  }

  magnify(change, x, y) {
    const rect = this.host.getBoundingClientRect(),
      old = size(this.zoom);
    this.manual = true;
    this.zoom = clamp(this.zoom + change, 1, 19);
    if (x != null) {
      const d = 1 / old - 1 / size(this.zoom);
      this.xy[0] += (x - rect.left - rect.width / 2) * d;
      this.xy[1] = clamp(this.xy[1] + (y - rect.top - rect.height / 2) * d, 0, 1);
    }
    this.draw();
  }

  layer(w, h) {
    const { maps } = this.model,
      osm = maps.tiles === "osm";
    const url = osm
      ? "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      : maps.tiles === "custom" && maps.url;
    const tiles = this.el(".tiles"),
      keep = new Set();
    const z = this.zoom,
      n = 2 ** z,
      left = this.xy[0] * size(z) - w / 2,
      top = this.xy[1] * size(z) - h / 2;
    tiles.style.backgroundPosition = `${-left}px ${-top}px`;
    if (url) {
      for (let x = Math.floor(left / 256); x < (left + w) / 256; x++) {
        for (let y = Math.max(0, Math.floor(top / 256)); y < Math.min(n, (top + h) / 256); y++) {
          const key = `${url}|${z}/${x}/${y}`;
          keep.add(key);
          let img = this.tiles.get(key);
          if (!img) {
            img = new Image(256, 256);
            img.alt = "";
            img.onerror = () => {
              img.hidden = true;
            };
            img.src = url
              .replace("{z}", z)
              .replace("{x}", ((x % n) + n) % n)
              .replace("{y}", y);
            tiles.append(img);
            this.tiles.set(key, img);
          }
          img.style.transform = `translate(${Math.round(256 * x - left)}px,${Math.round(256 * y - top)}px)`;
        }
      }
    }
    for (const [key, img] of this.tiles)
      if (!keep.has(key)) {
        img.remove();
        this.tiles.delete(key);
      }
    this.el(".credit").innerHTML = osm
      ? '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>'
      : url
        ? esc(maps.credit || "Custom tiles")
        : "Offline map";
  }

  draw() {
    const w = this.host.clientWidth,
      h = this.host.clientHeight;
    if (!this.model || !w || !h) return;
    const { places, members, route, history, selected, focus, imperial } = this.model;
    const unit = (40075016.69 * Math.cos((latitude(this.xy[1]) * Math.PI) / 180)) / size(this.zoom);
    const project = (p) => {
      const [x, y] = world(p);
      return [
        Math.round(w / 2 + wrap(x - this.xy[0]) * size(this.zoom)),
        Math.round(h / 2 + (y - this.xy[1]) * size(this.zoom)),
      ];
    };
    this.layer(w, h);
    const max = (85 * unit) / (imperial ? 0.3048 : 1),
      step = 10 ** Math.floor(Math.log10(max));
    const length = [5, 2, 1].find((x) => x * step <= max) * step;
    const bar = this.el(".scale");
    bar.style.width = `${(length * (imperial ? 0.3048 : 1)) / unit}px`;
    bar.textContent = imperial
      ? length >= 5280
        ? `${+(length / 5280).toFixed(1)} mi`
        : `${length} ft`
      : length >= 1000
        ? `${length / 1000} km`
        : `${length} m`;
    let svg = "",
      pins = "";
    const positioned = members.filter((m) => m.lat != null);
    const tag = this.el(".map-tag");
    tag.textContent = history
      ? "Trip route"
      : focus
        ? "Show everyone"
        : `${positioned.length} on map`;
    tag.hidden = !!focus && !history;
    const occupied = [];
    for (const p of places) {
      const [x, y] = project(p),
        r = Math.min(5000, Math.max(7, p.radius / unit));
      if (x < -r || x > w + r || y < -r || y > h + r) continue;
      const home = p.id === "zone.home";
      if (home && !this.tiles.size) {
        for (const radius of [70, 140, 210, 280, 350, 420, 490, 560]) {
          svg += `<circle cx="${x}" cy="${y}" r="${radius}" class="ring"/>`;
        }
        svg += `<path d="M0 ${y}H${w} M${x} 0V${h}" class="ring"/>`;
      }
      svg += `<circle cx="${x}" cy="${y}" r="${r}" class="zone"/><circle cx="${x}" cy="${y}" r="4" class="center"/>`;
      if (!occupied.some(([a, b]) => Math.abs(x - a) < 88 && Math.abs(y - b) < 30)) {
        occupied.push([x, y]);
        pins += `<span class="zone-label" style="left:${x}px;top:${y + 12}px">${home ? "⌂  " : ""}${esc(p.name)}</span>`;
      }
    }
    if (route.length) {
      const path = route.map((p) => project(point(p)));
      const coords = path.map((x) => x.join(",")).join(" ");
      svg += `<polyline points="${coords}" class="under"/><polyline points="${coords}" class="trail"/>`;
      for (const [i, title] of [
        [0, "A"],
        [path.length - 1, "B"],
      ]) {
        if (title === "B" && !history) continue;
        const [x, y] = path[i];
        pins += `<span class="end" style="left:${x}px;top:${y}px">${title}</span>`;
      }
      this.path = path;
      if (history) pins += '<div class="cursor"></div>';
    }
    if (!history) {
      const used = [];
      for (const m of positioned.filter((m) => !focus || m.id === focus)) {
        const [x, y] = project(m);
        if (x < 0 || x > w || y < 0 || y > h) continue;
        let a = x,
          b = y,
          best = Infinity;
        // Keep co-located people selectable on narrow screens. Leader lines
        // retain their real anchor even when a marker has to move.
        for (let row = -3; row <= 3; row++)
          for (let col = -4; col <= 4; col++) {
            const u = clamp(x + col * 80, 42, w - 57),
              v = clamp(y + row * 82, 84, h - 32);
            if (used.some(([px, py]) => Math.abs(u - px) < 74 && Math.abs(v - py) < 77)) continue;
            const cost = Math.hypot(x - u, y - v) + (v < 124 && (u < 143 || u > w - 72) ? 100 : 0);
            if (cost < best) {
              a = u;
              b = v;
              best = cost;
            }
          }
        used.push([a, b]);
        if (a !== x || b !== y) svg += `<path d="M${x} ${y}L${a} ${b}" class="stem"/>`;
        pins += `<button data-member="${esc(m.id)}" class="pin ${selected === m.id ? "chosen" : ""} ${m.stale ? "old" : ""}" style="left:${a}px;top:${b}px;--tone:${m.color}" aria-label="Find ${esc(m.name)}"><span>${esc(m.initials)}</span><b>${esc(m.name.split(" ")[0])}</b></button>`;
      }
    }
    this.el(".overlay").innerHTML = svg;
    this.el(".pins").innerHTML = pins;
    this.seek(this.model.index || 0);
  }

  seek(index) {
    if (!this.model) return;
    this.model.index = index;
    const cursor = this.el(".cursor"),
      p = this.path?.[index];
    if (cursor && p) cursor.style.transform = `translate(${p[0]}px,${p[1]}px)`;
  }
}
