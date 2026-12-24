// Web-Mercator map with OpenStreetMap tiles and no libraries, so the strict content policy stays strict.
// Without internet the pins and the track still work on a plain ground.

import { h, icon, svg } from "./dom.js";
import { deg, kind, kindWords, temp, truckName, wheelAt } from "./words.js";

const TILE = 256;
const MIN_ZOOM = 3;
const MAX_ZOOM = 18;

const POLE = 8; // From a plate down to the place itself
const GAP = 4; // Between two plates on one post
const PLATES = 4; // On one post. More calm trucks wait behind a "ще 3" plate until the map is closer
const EDGE = 4; // A plate leans back from the edge of the map as far as its post allows
const ASIDE = 24; // Trucks closer than this stand at one place and share a post

const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
const located = (p) => p.lat !== null && p.lat !== undefined && p.lon !== null && p.lon !== undefined;

function project(lat, lon, zoom) {
  const sin = clamp(Math.sin((lat * Math.PI) / 180), -0.9999, 0.9999);
  const scale = TILE * 2 ** zoom;
  return { x: ((lon + 180) / 360) * scale, y: (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * scale };
}

function unproject(x, y, zoom) {
  const scale = TILE * 2 ** zoom;
  const n = Math.PI - (2 * Math.PI * y) / scale;
  const lat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
  return { lat: clamp(lat, -85, 85), lon: ((((x / scale) * 360) % 360) + 360) % 360 - 180 };
}

export class FleetMap {
  /** `view` is { lat, lon, zoom, moved }: the page keeps it, so the map opens where it was left. */
  constructor(host, { view, onPick }) {
    this.view = view;
    this.onPick = onPick;
    this.vehicles = [];
    this.track = [];
    this.selected = null;
    this.follow = false; // The chosen truck stays in view while it drives, until a person moves the map
    this.dragged = false;
    this.tiles = new Map();
    this.fingers = new Map();

    this.tileLayer = h("div.tiles");
    this.trackLayer = svg("svg", { class: "track", "aria-hidden": "true" });
    this.pinLayer = h("div.pins");
    const button = (name, label, act) => {
      const b = h("button", { type: "button", "aria-label": label, title: label }, name ? icon(name) : "Усі машини");
      b.addEventListener("click", act);
      return b;
    };
    this.root = h("div.mapView", { tabindex: "0", role: "region", "aria-label": "Карта. Стрілки пересувають її, плюс і мінус змінюють масштаб" },
      this.tileLayer, this.trackLayer, this.pinLayer,
      h("div.mapButtons", null,
        button("plus", "Наблизити", () => this.zoomBy(1)),
        button("minus", "Віддалити", () => this.zoomBy(-1)),
        button(null, "Показати всі машини", () => this.fit())),
      h("a.mapCredit", { href: "https://www.openstreetmap.org/copyright", target: "_blank", rel: "noopener noreferrer" }, "© OpenStreetMap contributors"));
    host.replaceChildren(this.root);
    this.bind();
    const measure = () => {
      for (const pin of this.pinLayer.children) pin.size = null;
      if (this.view.moved) this.render();
      else this.fit();
    };
    new ResizeObserver(measure).observe(this.root);
    document.fonts.ready.then(measure);
  }

  /** `covered` is the height of the card over the bottom of the map: a truck is centred in the part that is seen. */
  set(vehicles, selected, history, covered = 0) {
    const jump = selected && selected !== this.selected;
    const closed = this.selected && !selected;
    this.vehicles = vehicles.filter(located);
    this.selected = selected;
    this.track = history.filter(located);
    const target = this.vehicles.find((v) => v.dev_id === selected);
    if (target && (jump || this.follow)) {
      this.go(target.lat, target.lon, jump ? Math.max(this.view.zoom, 11) : this.view.zoom);
      this.pan(0, covered / 2 - 10); // 10 px lower, so its plate is clear of the line with the author of the map
      this.follow = true;
    } else if (this.view.moved && !closed) this.render();
    else this.fit();
  }

  go(lat, lon, zoom) {
    Object.assign(this.view, { lat, lon, zoom, moved: true });
    this.render();
  }

  fit() {
    this.follow = false;
    const { clientWidth: w, clientHeight: height } = this.root;
    if (!w || !this.vehicles.length) return this.render();
    const lats = this.vehicles.map((v) => v.lat);
    const lons = this.vehicles.map((v) => v.lon);
    const [south, north] = [Math.min(...lats), Math.max(...lats)];
    const [west, east] = [Math.min(...lons), Math.max(...lons)];
    // The northernmost trucks may stand at one base, with their plates one above another
    const above = Math.min(16 + 48 * Math.min(PLATES + 1, this.vehicles.length), height / 3);
    const below = 48;
    let zoom = 12;
    let a;
    let b;
    do {
      zoom -= 1;
      a = project(north, west, zoom);
      b = project(south, east, zoom);
    } while (zoom > MIN_ZOOM && (b.x - a.x > w - 64 || b.y - a.y > height - above - below));
    const centre = unproject((a.x + b.x) / 2, (a.y + b.y - above + below) / 2, zoom);
    Object.assign(this.view, { ...centre, zoom, moved: false });
    return this.render();
  }

  pan(dx, dy) {
    const at = project(this.view.lat, this.view.lon, this.view.zoom);
    const next = unproject(at.x + dx, at.y + dy, this.view.zoom);
    this.go(next.lat, next.lon, this.view.zoom);
  }

  /** Keeps the place under the cursor or between the fingers where it is. The buttons keep the chosen truck in its place. */
  zoomBy(step, clientX, clientY) {
    const zoom = clamp(this.view.zoom + step, MIN_ZOOM, MAX_ZOOM);
    if (zoom === this.view.zoom) return;
    const box = this.root.getBoundingClientRect();
    const at = project(this.view.lat, this.view.lon, this.view.zoom);
    const chosen = clientX === undefined && this.vehicles.find((v) => v.dev_id === this.selected);
    const pin = chosen && project(chosen.lat, chosen.lon, this.view.zoom);
    const near = pin && Math.abs(pin.x - at.x) < box.width / 2 && Math.abs(pin.y - at.y) < box.height / 2;
    const dx = near ? pin.x - at.x : clientX === undefined ? 0 : clientX - box.left - box.width / 2;
    const dy = near ? pin.y - at.y : clientY === undefined ? 0 : clientY - box.top - box.height / 2;
    const place = unproject(at.x + dx, at.y + dy, this.view.zoom);
    const moved = project(place.lat, place.lon, zoom);
    const centre = unproject(moved.x - dx, moved.y - dy, zoom);
    this.go(centre.lat, centre.lon, zoom);
  }

  /** Tab can reach a plate outside the window: the map moves to it. */
  reveal(pin) {
    this.root.scrollTo(0, 0);
    const a = pin.getBoundingClientRect();
    const b = this.root.getBoundingClientRect();
    if (a.left >= b.left && a.right <= b.right && a.top >= b.top && a.bottom <= b.bottom) return;
    this.follow = false;
    this.pan(a.left + a.width / 2 - b.left - b.width / 2, a.top + a.height / 2 - b.top - b.height / 2);
  }

  bind() {
    const { root, fingers } = this;
    let spread = 0;
    let wheel = 0;
    let turned = 0;
    const distance = () => {
      const [a, b] = [...fingers.values()];
      return Math.hypot(a.x - b.x, a.y - b.y);
    };

    const hold = (id) => {
      root.setPointerCapture(id);
      root.classList.add("held");
    };

    root.addEventListener("pointerdown", (e) => {
      if (!fingers.size) this.dragged = false;
      if (e.target.closest(".mapButtons, a") || (e.pointerType === "mouse" && e.button)) return;
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (fingers.size === 2) spread = distance();
      if (!e.target.closest(".pin")) hold(e.pointerId);
    });
    root.addEventListener("pointermove", (e) => {
      const last = fingers.get(e.pointerId);
      if (!last) return;
      // Plates cover much of a phone's map, so a drag may start on one. Up to a few pixels it is still a tap on the plate.
      if (!this.dragged && fingers.size === 1 && Math.hypot(last.x - e.clientX, last.y - e.clientY) < 6) return;
      this.dragged = true;
      if (!root.hasPointerCapture(e.pointerId)) hold(e.pointerId);
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (fingers.size === 1) {
        this.follow = false;
        this.pan(last.x - e.clientX, last.y - e.clientY);
      } else if (fingers.size === 2) {
        const [a, b] = [...fingers.values()];
        const ratio = distance() / spread;
        if (ratio > 1.5 || ratio < 0.67) {
          this.zoomBy(ratio > 1 ? 1 : -1, (a.x + b.x) / 2, (a.y + b.y) / 2);
          spread = distance();
        }
      }
    });
    for (const type of ["pointerup", "pointercancel"]) {
      root.addEventListener(type, (e) => {
        fingers.delete(e.pointerId);
        root.classList.toggle("held", fingers.size > 0);
      });
    }
    root.addEventListener("click", (e) => {
      if (this.dragged && e.detail) e.stopPropagation(); // The end of a drag is not a tap on the plate under the finger
    }, true);
    // A touchpad sends dozens of small steps where a mouse wheel sends one
    root.addEventListener("wheel", (e) => {
      e.preventDefault();
      wheel += e.deltaY * (e.deltaMode ? 40 : 1);
      if (Math.abs(wheel) < 60 || e.timeStamp - turned < 120) return; // One swipe must not run through all zoom levels
      this.zoomBy(wheel < 0 ? 1 : -1, e.clientX, e.clientY);
      wheel = 0;
      turned = e.timeStamp;
    }, { passive: false });
    root.addEventListener("keydown", (e) => {
      if (e.target !== root) return;
      const act = {
        ArrowUp: () => this.pan(0, -90),
        ArrowDown: () => this.pan(0, 90),
        ArrowLeft: () => this.pan(-90, 0),
        ArrowRight: () => this.pan(90, 0),
        "+": () => this.zoomBy(1),
        "=": () => this.zoomBy(1),
        "-": () => this.zoomBy(-1),
      }[e.key];
      if (!act) return;
      e.preventDefault();
      if (e.key.startsWith("Arrow")) this.follow = false;
      act();
    });
  }

  render() {
    const { clientWidth: w, clientHeight: height } = this.root;
    if (!w || !height) return;
    const { lat, lon, zoom } = this.view;
    const centre = project(lat, lon, zoom);
    const left = centre.x - w / 2;
    const top = centre.y - height / 2;
    const onScreen = (p) => {
      const at = project(p.lat, p.lon, zoom);
      return { x: at.x - left, y: at.y - top };
    };
    this.drawTiles(w, height, left, top, zoom);
    this.trackLayer.setAttribute("viewBox", `0 0 ${w} ${height}`);
    this.trackLayer.replaceChildren(svg("path", {
      d: this.track.map((p, i) => {
        const at = onScreen(p);
        return `${i ? "L" : "M"}${at.x.toFixed(1)} ${at.y.toFixed(1)}`;
      }).join(""),
    }));
    this.drawPins(onScreen);
  }

  drawTiles(w, height, left, top, zoom) {
    const count = 2 ** zoom;
    const needed = new Set();
    for (let ty = Math.max(0, Math.floor(top / TILE)); ty <= Math.min(count - 1, Math.floor((top + height) / TILE)); ty += 1) {
      for (let tx = Math.floor(left / TILE); tx <= Math.floor((left + w) / TILE); tx += 1) {
        const key = `${zoom}/${tx}/${ty}`;
        needed.add(key);
        let img = this.tiles.get(key);
        if (!img) {
          img = h("img", { alt: "", draggable: "false", decoding: "async", referrerpolicy: "strict-origin-when-cross-origin", src: `https://tile.openstreetmap.org/${zoom}/${((tx % count) + count) % count}/${ty}.png` });
          img.addEventListener("load", () => img.classList.add("ready"));
          img.addEventListener("error", () => { // Asked for again with the next move or the next data
            img.remove();
            if (this.tiles.get(key) === img) this.tiles.delete(key);
          });
          this.tiles.set(key, img);
          this.tileLayer.append(img);
        }
        img.style.transform = `translate(${Math.round(tx * TILE - left)}px, ${Math.round(ty * TILE - top)}px)`;
      }
    }
    for (const [key, img] of this.tiles) {
      if (needed.has(key)) continue;
      img.remove();
      this.tiles.delete(key);
    }
  }

  /**
   * Every truck has a plate with its name on a post. Trucks that stand side by side, for example at the base, share the
   * post: their plates go one above another, the most serious one at the bottom. A plate that would cover a truck next
   * to it hangs under its own place instead.
   */
  drawPins(onScreen) {
    const rank = (v) => (v.dev_id === this.selected ? 9 : { stop: 3, check: 2, ok: 1, lost: 0 }[kind(v)]);
    const old = new Map([...this.pinLayer.children].map((pin) => [pin.dataset.id, pin]));
    const plate = (id, look, name, hot, label) => {
      let pin = old.get(id);
      old.delete(id);
      if (!pin) {
        pin = h("button", { type: "button", "data-id": id });
        pin.addEventListener("click", () => pin.act());
        pin.addEventListener("focus", () => this.reveal(pin));
        this.pinLayer.append(pin);
      }
      const text = `${name}${hot}`;
      if (pin.textContent !== text) {
        // Safari measures a name a hair wider than its own box and would cut "DAF XF 105" to "DAF XF 1…"
        pin.replaceChildren(h(name.length > 22 ? "span.long" : "span", null, name), hot && h("b.m", null, hot));
        pin.size = null;
      }
      pin.hidden = false;
      pin.className = `pin ${look}`;
      pin.setAttribute("aria-label", label);
      return pin;
    };

    const plates = [...this.vehicles].sort((a, b) => rank(b) - rank(a)).map((v) => {
      const what = kind(v);
      const own = temp(wheelAt(v, v.hottest_wheel)); // A broken sensor or a silent trailer has no number to show
      const hot = (what === "stop" || what === "check") && own !== null ? deg(own) : "";
      const pin = plate(v.dev_id, what, truckName(v), hot, `${truckName(v)}${hot && `, ${hot}`}: ${kindWords(v)}`);
      pin.setAttribute("aria-pressed", String(v.dev_id === this.selected));
      pin.act = () => this.onPick(v.dev_id);
      return { pin, at: onScreen(v), place: v, calm: rank(v) < 2 };
    });

    const placed = [];
    const wide = this.root.clientWidth;
    const put = (one, whole) => {
      const { pin, at } = one;
      pin.size = pin.size || { w: pin.offsetWidth, h: pin.offsetHeight };
      const { w, h: height } = pin.size;
      const lean = clamp(clamp(at.x, w / 2 + EDGE, wide - w / 2 - EDGE) - at.x, 12 - w / 2, w / 2 - 12);
      const x = at.x + lean;
      const box = { left: x - w / 2, right: x + w / 2, bottom: at.y - POLE, post: null };
      const hit = () => placed.find((b) => box.left < b.right + GAP && box.right > b.left - GAP && box.bottom > b.top - GAP && box.bottom - height < b.bottom + GAP);
      let other = hit();
      if (other && Math.hypot(other.post.at.x - at.x, other.post.at.y - at.y) > ASIDE) {
        box.bottom = at.y + POLE + height;
        if (hit()) box.bottom = at.y - POLE;
        else other = null;
      }
      for (; other; other = hit()) {
        box.post = box.post || other.post;
        box.bottom = Math.min(other.top, box.post.top) - GAP;
      }
      box.post = box.post || { count: 0, rest: [], at, place: one.place, top: Infinity };
      if (!whole && one.calm && box.post.count >= PLATES && this.view.zoom < MAX_ZOOM) {
        box.post.rest.push(one);
        pin.hidden = true;
        return;
      }
      box.post.count += 1;
      box.top = box.bottom - height;
      box.post.top = Math.min(box.post.top, box.top);
      placed.push(box);
      pin.hidden = false;
      pin.classList.toggle("under", box.top > at.y);
      pin.style.zIndex = 1000 - placed.length;
      pin.style.setProperty("--pole", `${Math.round(Math.max(at.y - box.bottom, box.top - at.y))}px`);
      pin.style.setProperty("--lean", `${Math.round(lean)}px`);
      pin.style.transform = `translate(${Math.round(x)}px, ${Math.round(box.bottom)}px) translate(-50%, -100%)`;
    };
    plates.forEach((one) => put(one));

    for (const post of new Set(placed.map((box) => box.post))) {
      const { rest, at, place } = post;
      if (rest.length === 1) put(rest[0], true);
      if (rest.length < 2) continue;
      const pin = plate(`more-${place.dev_id}`, "more", `ще ${rest.length}`, "", `Ще ${rest.length} поруч, наблизити карту`);
      pin.act = () => this.go(place.lat, place.lon, Math.min(MAX_ZOOM, this.view.zoom + 3));
      put({ pin, at, place }, true);
    }
    for (const gone of old.values()) gone.remove();
  }
}
