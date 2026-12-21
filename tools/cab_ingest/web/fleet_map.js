/* TechBIT Fleet Map — Zero-dependency Web-Mercator slippy-tile map with
 * OpenStreetMap tiles, graceful offline grid fallback, GPS route trail,
 * and keyboard-accessible vehicle status pins. Strict-CSP compliant. */
(function (global) {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const TILE_SIZE = 256;
  const MIN_ZOOM = 5;
  const MAX_ZOOM = 15;

  function clamp(val, lo, hi) {
    return Math.max(lo, Math.min(hi, val));
  }

  function project(lat, lon, zoom) {
    const sinLat = clamp(Math.sin((lat * Math.PI) / 180), -0.9999, 0.9999);
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const x = ((lon + 180) / 360) * scale;
    const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
    return { x, y };
  }

  function unproject(x, y, zoom) {
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const lon = (x / scale) * 360 - 180;
    const n = Math.PI - (2 * Math.PI * y) / scale;
    const lat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
    return { lat: clamp(lat, -85, 85), lon: ((lon + 540) % 360) - 180 };
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      node.setAttribute(k, String(v));
    }
    return node;
  }

  class TechBitFleetMap {
    constructor(container, options) {
      this.container = container;
      this.onSelectVehicle = (options && options.onSelectVehicle) || function () {};

      // Default center: Ukraine highway corridor (Lviv - Kyiv - Odesa)
      this.centerLat = 49.45;
      this.centerLon = 26.8;
      this.zoom = 7;
      this.hasAutoFit = false;

      this.vehicles = [];
      this.selectedDev = null;
      this.trail = [];

      this._tileCache = new Map();
      this._dragging = false;
      this._dragStartX = 0;
      this._dragStartY = 0;
      this._dragOriginWorld = null;

      this._buildDom();
      this._bindInteractions();
    }

    _buildDom() {
      this.container.replaceChildren();
      this.container.classList.add("fleet-map-root");

      this.viewport = document.createElement("div");
      this.viewport.className = "map-viewport";
      this.viewport.tabIndex = 0;
      this.viewport.setAttribute("role", "region");
      this.viewport.setAttribute(
        "aria-label",
        "Інтерактивна карта автопарку. Використовуйте стрілки для зсуву, плюс і мінус для масштабу"
      );

      this.tileLayer = document.createElement("div");
      this.tileLayer.className = "map-tiles";
      this.viewport.appendChild(this.tileLayer);

      this.trailSvg = svgEl("svg", { class: "map-trail-svg", "aria-hidden": "true" });
      this.viewport.appendChild(this.trailSvg);

      this.pinLayer = document.createElement("div");
      this.pinLayer.className = "map-pins";
      this.viewport.appendChild(this.pinLayer);

      // Controls overlay
      const ctrls = document.createElement("div");
      ctrls.className = "map-controls";

      const btnIn = this._ctrlBtn("+", "Наблизити карту", () => this.setZoom(this.zoom + 1));
      const btnOut = this._ctrlBtn("−", "Віддалити карту", () => this.setZoom(this.zoom - 1));
      const btnUp = this._ctrlBtn("↑", "Зсунути карту вгору", () => this.panBy(0, -100));
      const btnDown = this._ctrlBtn("↓", "Зсунути карту вниз", () => this.panBy(0, 100));
      const btnLeft = this._ctrlBtn("←", "Зсунути карту ліворуч", () => this.panBy(-100, 0));
      const btnRight = this._ctrlBtn("→", "Зсунути карту праворуч", () => this.panBy(100, 0));
      const btnFit = this._ctrlBtn("Весь парк", "Показати всі фури парку на карті", () => this.fitFleet());
      btnFit.classList.add("map-ctrl-wide");
      const btnFocus = this._ctrlBtn("На фуру", "Центрувати карту на обраній фурі", () => this.focusSelected());
      btnFocus.classList.add("map-ctrl-wide");

      ctrls.append(btnIn, btnOut, btnLeft, btnUp, btnDown, btnRight, btnFit, btnFocus);
      this.viewport.appendChild(ctrls);

      // Legend & Attribution bar
      const footer = document.createElement("div");
      footer.className = "map-footer";

      this.statusText = document.createElement("span");
      this.statusText.className = "map-status tabular-nums";
      this.statusText.textContent = "Україна · OpenStreetMap";
      footer.appendChild(this.statusText);

      const attr = document.createElement("a");
      attr.className = "map-attrib";
      attr.href = "https://www.openstreetmap.org/copyright";
      attr.target = "_blank";
      attr.rel = "noopener noreferrer";
      attr.textContent = "© OpenStreetMap contributors";
      footer.appendChild(attr);

      this.viewport.appendChild(footer);
      this.container.appendChild(this.viewport);
    }

    _ctrlBtn(text, label, onClick) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "map-ctrl-btn";
      b.textContent = text;
      b.setAttribute("aria-label", label);
      b.title = label;
      b.addEventListener("click", (ev) => {
        ev.stopPropagation();
        onClick();
      });
      return b;
    }

    _bindInteractions() {
      this.viewport.addEventListener("pointerdown", (ev) => {
        if (ev.target.closest("button, a")) return;
        this._dragging = true;
        this._dragStartX = ev.clientX;
        this._dragStartY = ev.clientY;
        this._dragOriginWorld = project(this.centerLat, this.centerLon, this.zoom);
        this.viewport.classList.add("is-dragging");
        try {
          this.viewport.setPointerCapture(ev.pointerId);
        } catch (_e) {
          /* ignore */
        }
      });

      this.viewport.addEventListener("pointermove", (ev) => {
        if (!this._dragging || !this._dragOriginWorld) return;
        const dx = ev.clientX - this._dragStartX;
        const dy = ev.clientY - this._dragStartY;
        const next = unproject(
          this._dragOriginWorld.x - dx,
          this._dragOriginWorld.y - dy,
          this.zoom
        );
        this.centerLat = next.lat;
        this.centerLon = next.lon;
        this.render();
      });

      const endDrag = () => {
        if (!this._dragging) return;
        this._dragging = false;
        this._dragOriginWorld = null;
        this.viewport.classList.remove("is-dragging");
      };
      this.viewport.addEventListener("pointerup", endDrag);
      this.viewport.addEventListener("pointercancel", endDrag);

      this.viewport.addEventListener(
        "wheel",
        (ev) => {
          ev.preventDefault();
          const delta = ev.deltaY < 0 ? 1 : -1;
          this.setZoom(this.zoom + delta);
        },
        { passive: false }
      );

      this.viewport.addEventListener("keydown", (ev) => {
        if (ev.target !== this.viewport) return;
        if (ev.key === "ArrowUp") {
          ev.preventDefault();
          this.panBy(0, -90);
        } else if (ev.key === "ArrowDown") {
          ev.preventDefault();
          this.panBy(0, 90);
        } else if (ev.key === "ArrowLeft") {
          ev.preventDefault();
          this.panBy(-90, 0);
        } else if (ev.key === "ArrowRight") {
          ev.preventDefault();
          this.panBy(90, 0);
        } else if (ev.key === "+" || ev.key === "=") {
          ev.preventDefault();
          this.setZoom(this.zoom + 1);
        } else if (ev.key === "-" || ev.key === "_") {
          ev.preventDefault();
          this.setZoom(this.zoom - 1);
        }
      });

      if (typeof global.ResizeObserver === "function") {
        this._ro = new global.ResizeObserver(() => this.render());
        this._ro.observe(this.viewport);
      }
    }

    panBy(dx, dy) {
      const world = project(this.centerLat, this.centerLon, this.zoom);
      const next = unproject(world.x + dx, world.y + dy, this.zoom);
      this.centerLat = next.lat;
      this.centerLon = next.lon;
      this.hasAutoFit = true;
      this.render();
    }

    setData(vehicles, selectedDev, history) {
      this.vehicles = (vehicles || []).filter(
        (v) => v.lat !== null && v.lat !== undefined && v.lon !== null && v.lon !== undefined
      );
      this.selectedDev = selectedDev || null;
      this.trail = (history || []).filter(
        (h) => h.lat !== null && h.lat !== undefined && h.lon !== null && h.lon !== undefined
      );
      if (!this.hasAutoFit && this.vehicles.length > 0 && this.viewport.clientWidth > 0) {
        this.fitFleet();
        return;
      }
      this.render();
    }

    setZoom(nextZoom) {
      const z = clamp(Math.round(nextZoom), MIN_ZOOM, MAX_ZOOM);
      if (z === this.zoom) return;
      this.zoom = z;
      this.render();
    }

    focusSelected() {
      const target = this.vehicles.find((v) => v.dev_id === this.selectedDev);
      if (!target) {
        this.fitFleet();
        return;
      }
      this.centerLat = Number(target.lat);
      this.centerLon = Number(target.lon);
      if (this.zoom < 10) this.zoom = 10;
      this.hasAutoFit = true;
      this.render();
    }

    fitFleet() {
      const pts = this.vehicles;
      if (pts.length === 0) {
        this.render();
        return;
      }
      if (pts.length === 1) {
        this.centerLat = Number(pts[0].lat);
        this.centerLon = Number(pts[0].lon);
        this.zoom = 10;
        this.hasAutoFit = true;
        this.render();
        return;
      }

      let minLat = 90;
      let maxLat = -90;
      let minLon = 180;
      let maxLon = -180;
      for (const v of pts) {
        const lat = Number(v.lat);
        const lon = Number(v.lon);
        if (lat < minLat) minLat = lat;
        if (lat > maxLat) maxLat = lat;
        if (lon < minLon) minLon = lon;
        if (lon > maxLon) maxLon = lon;
      }

      this.centerLat = (minLat + maxLat) / 2;
      this.centerLon = (minLon + maxLon) / 2;

      const w = Math.max(320, this.viewport.clientWidth || 720) - 110;
      const h = Math.max(240, this.viewport.clientHeight || 380) - 100;
      let bestZ = MIN_ZOOM;
      for (let z = MAX_ZOOM; z >= MIN_ZOOM; z--) {
        const p1 = project(maxLat, minLon, z);
        const p2 = project(minLat, maxLon, z);
        if (Math.abs(p2.x - p1.x) <= w && Math.abs(p2.y - p1.y) <= h) {
          bestZ = z;
          break;
        }
      }
      this.zoom = clamp(bestZ, MIN_ZOOM, 12);
      this.hasAutoFit = true;
      this.render();
    }

    invalidateSize() {
      if (!this.hasAutoFit && this.vehicles.length > 0 && this.viewport.clientWidth > 0) {
        this.fitFleet();
      } else {
        this.render();
      }
    }

    render() {
      const w = this.viewport.clientWidth;
      const h = this.viewport.clientHeight;
      if (w <= 0 || h <= 0) return;

      const centerWorld = project(this.centerLat, this.centerLon, this.zoom);
      const originX = centerWorld.x - w / 2;
      const originY = centerWorld.y - h / 2;

      this._renderTiles(w, h, originX, originY);
      this._renderTrail(w, h, originX, originY);
      this._renderPins(w, h, originX, originY);

      this.statusText.textContent =
        `На карті: ${this.vehicles.length} фур · Масштаб z${this.zoom} · ${this.centerLat.toFixed(2)}, ${this.centerLon.toFixed(2)}`;
    }

    _renderTiles(w, h, originX, originY) {
      const maxIndex = Math.pow(2, this.zoom);
      const tx0 = Math.floor(originX / TILE_SIZE);
      const tx1 = Math.floor((originX + w) / TILE_SIZE);
      const ty0 = Math.max(0, Math.floor(originY / TILE_SIZE));
      const ty1 = Math.min(maxIndex - 1, Math.floor((originY + h) / TILE_SIZE));

      const needed = new Set();
      for (let ty = ty0; ty <= ty1; ty++) {
        for (let tx = tx0; tx <= tx1; tx++) {
          const wrappedTx = ((tx % maxIndex) + maxIndex) % maxIndex;
          const key = `${this.zoom}/${tx}/${ty}`;
          needed.add(key);

          let img = this._tileCache.get(key);
          if (!img) {
            img = document.createElement("img");
            img.className = "map-tile";
            img.alt = "";
            img.draggable = false;
            img.decoding = "async";
            img.referrerPolicy = "strict-origin-when-cross-origin";
            img.src = `https://tile.openstreetmap.org/${this.zoom}/${wrappedTx}/${ty}.png`;
            img.addEventListener("load", () => img.classList.add("is-loaded"));
            img.addEventListener("error", () => img.classList.add("is-error"));
            this._tileCache.set(key, img);
            this.tileLayer.appendChild(img);
          }
          const left = Math.round(tx * TILE_SIZE - originX);
          const top = Math.round(ty * TILE_SIZE - originY);
          img.style.transform = `translate3d(${left}px, ${top}px, 0)`;
        }
      }

      // Remove tiles not in current zoom/viewport (keeps DOM lean)
      for (const [key, img] of this._tileCache.entries()) {
        if (!needed.has(key)) {
          img.remove();
          this._tileCache.delete(key);
        }
      }
    }

    _renderTrail(w, h, originX, originY) {
      this.trailSvg.setAttribute("viewBox", `0 0 ${w} ${h}`);
      this.trailSvg.replaceChildren();
      if (this.trail.length < 2) return;

      const screenPts = this.trail.map((p) => {
        const wp = project(Number(p.lat), Number(p.lon), this.zoom);
        return { x: wp.x - originX, y: wp.y - originY, sev: Number(p.severity || 0) };
      });

      for (let i = 1; i < screenPts.length; i++) {
        const prev = screenPts[i - 1];
        const curr = screenPts[i];
        const stroke =
          curr.sev >= 3
            ? "var(--danger)"
            : curr.sev === 2
              ? "var(--warn)"
              : "var(--accent)";
        this.trailSvg.appendChild(
          svgEl("line", {
            x1: prev.x.toFixed(1),
            y1: prev.y.toFixed(1),
            x2: curr.x.toFixed(1),
            y2: curr.y.toFixed(1),
            stroke,
            "stroke-width": 3,
            "stroke-linecap": "round",
            "stroke-opacity": "0.85",
          })
        );
      }

      // Start point dot
      const first = screenPts[0];
      this.trailSvg.appendChild(
        svgEl("circle", {
          cx: first.x.toFixed(1),
          cy: first.y.toFixed(1),
          r: 4,
          fill: "var(--surface)",
          stroke: "var(--accent)",
          "stroke-width": 2,
        })
      );
    }

    _renderPins(w, h, originX, originY) {
      const activeEl = document.activeElement;
      const focusedPinDev =
        activeEl && this.pinLayer.contains(activeEl) ? activeEl.dataset.devId || null : null;

      this.pinLayer.replaceChildren();

      // Render normal trucks first and red/selected trucks on top
      const ordered = [...this.vehicles].sort((a, b) => {
        const sa = a.dev_id === this.selectedDev ? 1 : 0;
        const sb = b.dev_id === this.selectedDev ? 1 : 0;
        if (sa !== sb) return sa - sb;
        return (b.priority || 0) - (a.priority || 0);
      });

      let refocusNode = null;
      for (const v of ordered) {
        const wp = project(Number(v.lat), Number(v.lon), this.zoom);
        const px = wp.x - originX;
        const py = wp.y - originY;
        if (px < -120 || px > w + 120 || py < -60 || py > h + 60) continue;

        const sevCls =
          v.status_code === "red" || v.status_code === "moving_red"
            ? "pin-red"
            : v.status_code === "yellow"
              ? "pin-yellow"
              : v.status_code === "offline"
                ? "pin-offline"
                : "pin-ok";

        const btn = document.createElement("button");
        btn.type = "button";
        btn.dataset.devId = v.dev_id;
        btn.className = "map-pin " + sevCls + (v.dev_id === this.selectedDev ? " is-selected" : "");
        btn.style.transform = `translate3d(${Math.round(px)}px, ${Math.round(py)}px, 0)`;
        btn.setAttribute(
          "aria-label",
          `${v.tractor}${v.trailer ? " · " + v.trailer : ""}: ${v.max_temp_c !== null ? Math.round(v.max_temp_c) + "°C" : "без даних"}`
        );
        btn.setAttribute("aria-pressed", v.dev_id === this.selectedDev ? "true" : "false");

        const dot = document.createElement("span");
        dot.className = "map-pin-dot";
        dot.setAttribute("aria-hidden", "true");
        btn.appendChild(dot);

        const code = document.createElement("span");
        code.className = "map-pin-code tabular-nums";
        code.textContent = v.tractor;
        btn.appendChild(code);

        if (v.max_temp_c !== null && v.max_temp_c !== undefined) {
          const temp = document.createElement("span");
          temp.className = "map-pin-temp tabular-nums";
          temp.textContent = Math.round(v.max_temp_c) + "°";
          btn.appendChild(temp);
        }

        btn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          this.onSelectVehicle(v.dev_id);
        });
        this.pinLayer.appendChild(btn);
        if (focusedPinDev && v.dev_id === focusedPinDev) {
          refocusNode = btn;
        }
      }
      if (refocusNode) {
        refocusNode.focus({ preventScroll: true });
      }
    }
  }

  global.TechBitFleetMap = TechBitFleetMap;
})(window);
