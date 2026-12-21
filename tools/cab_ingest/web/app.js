/* TechBIT Fleet Dispatcher Console — Strict-CSP, zero-dependency live client */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  const ML_LABELS = [
    { key: "brake_caliper", text: "Супорт / гальмо" },
    { key: "bearing", text: "Підшипник" },
    { key: "sensor_cable", text: "Датчик / кабель" },
    { key: "false_alarm", text: "Хибна тривога" },
  ];

  const VIB_WORDS = ["норма", "підвищена", "висока"];

  const WHEEL_LAYOUT = [
    { code: "T1-L", x: 56, y: 26, tx: 48, anchor: "end", trailer: false, axle: 1, right: false },
    { code: "T1-R", x: 142, y: 26, tx: 172, anchor: "start", trailer: false, axle: 1, right: true },
    { code: "T2-L", x: 56, y: 80, tx: 48, anchor: "end", trailer: false, axle: 2, right: false },
    { code: "T2-R", x: 142, y: 80, tx: 172, anchor: "start", trailer: false, axle: 2, right: true },
    { code: "P1-L", x: 56, y: 150, tx: 48, anchor: "end", trailer: true, axle: 1, right: false },
    { code: "P1-R", x: 142, y: 150, tx: 172, anchor: "start", trailer: true, axle: 1, right: true },
    { code: "P3-L", x: 56, y: 242, tx: 48, anchor: "end", trailer: true, axle: 3, right: false },
    { code: "P3-R", x: 142, y: 242, tx: 172, anchor: "start", trailer: true, axle: 3, right: true },
  ];

  const state = {
    fleet: null,
    vehicleDetail: null,
    allAlerts: [],
    selectedDev: null,
    selectedWheel: null,
    filter: "all",
    search: "",
    alertScope: "all",
    activeTab: "alerts",
    sse: null,
    toastTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        node.setAttribute(k, String(v));
      }
    }
    return node;
  }

  function showToast(message) {
    const toast = $("toast");
    toast.textContent = message;
    toast.hidden = false;
    if (state.toastTimer) window.clearTimeout(state.toastTimer);
    state.toastTimer = window.setTimeout(() => {
      toast.hidden = true;
    }, 2800);
  }

  function formatAgeUk(sec) {
    if (sec === undefined || sec === null || sec > 900000) return "—";
    if (sec < 60) return sec + " с тому";
    const min = Math.floor(sec / 60);
    if (min < 60) return min + " хв тому";
    const hrs = Math.floor(min / 60);
    return hrs + " год тому";
  }

  function formatShortTime(iso) {
    if (!iso || iso.length < 19) return iso || "—";
    return iso.slice(5, 10) + " " + iso.slice(11, 19);
  }

  function statusMeta(v) {
    if (v.moving_with_red) return { label: "РУХ ІЗ СТІЙ", cls: "st-red", itemCls: "sev-red" };
    if (v.status_code === "red") return { label: "СТІЙ", cls: "st-red", itemCls: "sev-red" };
    if (v.status_code === "yellow") return { label: "Увага", cls: "st-yellow", itemCls: "sev-yellow" };
    if (v.status_code === "offline") return { label: "Офлайн", cls: "st-offline", itemCls: "sev-offline" };
    return { label: "В нормі", cls: "st-ok", itemCls: "sev-ok" };
  }

  /* ---- Theme Switch (instant 1-frame snap per better-ui / Spec 8.3) ---- */
  function applyTheme(theme, persist) {
    const root = document.documentElement;
    root.classList.add("theme-switching");
    root.setAttribute("data-theme", theme);
    void root.offsetHeight; // force style flush
    window.requestAnimationFrame(() => root.classList.remove("theme-switching"));
    if (persist) {
      try {
        window.localStorage.setItem("techbit_theme", theme);
      } catch (_e) {
        /* ignore private mode */
      }
    }
  }

  function initTheme() {
    let saved = "day";
    try {
      const stored = window.localStorage.getItem("techbit_theme");
      if (stored === "night" || stored === "day") saved = stored;
    } catch (_e) {
      /* ignore */
    }
    applyTheme(saved, false);
    $("theme-toggle").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      applyTheme(cur === "night" ? "day" : "night", true);
    });
  }

  /* ---- API Helpers ---- */
  async function apiGet(path) {
    const resp = await fetch(path, { cache: "no-store" });
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    return resp.json();
  }

  async function apiPost(path, body) {
    const resp = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || "HTTP " + resp.status);
    return data;
  }

  /* ---- Data Refresh ---- */
  async function refreshAll() {
    try {
      const [fleet, alertsResp] = await Promise.all([
        apiGet("/api/fleet"),
        apiGet("/api/alerts?limit=80"),
      ]);
      state.fleet = fleet;
      state.allAlerts = alertsResp.alerts || [];

      if (fleet.vehicles.length > 0) {
        const stillExists = fleet.vehicles.some((v) => v.dev_id === state.selectedDev);
        if (!stillExists) {
          state.selectedDev = fleet.vehicles[0].dev_id;
          state.selectedWheel = null;
        }
      } else {
        state.selectedDev = null;
        state.vehicleDetail = null;
      }

      if (state.selectedDev) {
        state.vehicleDetail = await apiGet("/api/vehicles/" + encodeURIComponent(state.selectedDev));
      }

      renderAll();
    } catch (err) {
      showToast("Помилка оновлення: " + err.message);
    }
  }

  async function selectVehicle(devId) {
    if (state.selectedDev === devId && state.vehicleDetail) return;
    state.selectedDev = devId;
    state.selectedWheel = null;
    try {
      state.vehicleDetail = await apiGet("/api/vehicles/" + encodeURIComponent(devId));
      renderAll();
    } catch (err) {
      showToast("Не вдалося завантажити фуру: " + err.message);
    }
  }

  /* ---- Render Fleet Rail ---- */
  function renderControls() {
    const f = state.fleet;
    if (!f) return;

    $("cnt-all").textContent = String(f.counts.total);
    $("cnt-red").textContent = String(f.counts.red);
    $("cnt-yellow").textContent = String(f.counts.yellow);
    $("cnt-ok").textContent = String(f.counts.ok);
    $("cnt-offline").textContent = String(f.counts.offline);

    const unrev = Number(f.unreviewed_alerts || 0);
    $("unreviewed-badge").hidden = unrev <= 0;
    $("unreviewed-count").textContent = String(unrev);

    $("demo-controls").hidden = !f.demo_enabled;
    $("empty-seed-btn").hidden = !f.demo_enabled;

    if (f.vehicles.length > 0 && f.vehicles[0].fleet_name) {
      $("fleet-title").textContent = f.vehicles[0].fleet_name;
    }

    document.querySelectorAll(".filter-chip").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.filter === state.filter);
    });
  }

  function renderFleetList() {
    const listEl = $("fleet-list");
    listEl.replaceChildren();

    const vehicles = (state.fleet && state.fleet.vehicles) || [];
    const q = state.search.trim().toLowerCase();

    const filtered = vehicles.filter((v) => {
      if (state.filter === "red" && v.status_code !== "red" && v.status_code !== "moving_red") return false;
      if (state.filter === "yellow" && v.status_code !== "yellow") return false;
      if (state.filter === "ok" && v.status_code !== "ok") return false;
      if (state.filter === "offline" && v.status_code !== "offline") return false;
      if (q) {
        const hay = [v.tractor, v.trailer, v.dev_id, v.label, v.hottest_wheel].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    $("fleet-empty").hidden = vehicles.length > 0;
    if (vehicles.length > 0 && filtered.length === 0) {
      listEl.appendChild(el("p", "empty-desc", "За цим фільтром машин немає."));
      return;
    }

    for (const v of filtered) {
      const meta = statusMeta(v);
      const btn = el("button", "truck-item " + meta.itemCls + (v.dev_id === state.selectedDev ? " is-selected" : ""));
      btn.type = "button";
      btn.setAttribute("role", "listitem");
      btn.setAttribute("aria-pressed", v.dev_id === state.selectedDev ? "true" : "false");
      btn.addEventListener("click", () => selectVehicle(v.dev_id));

      const top = el("div", "ti-top");
      const pair = v.trailer ? v.tractor + " · " + v.trailer : v.tractor;
      top.appendChild(el("span", "ti-pair tabular-nums", pair));
      top.appendChild(el("span", "ti-badge " + meta.cls, meta.label));
      btn.appendChild(top);

      const mid = el("div", "ti-mid");
      mid.appendChild(el("span", "", v.label || v.dev_id));
      const hotTxt =
        v.max_temp_c !== null && v.max_temp_c !== undefined
          ? v.max_temp_c.toFixed(0) + "°C" + (v.hottest_wheel ? " · " + v.hottest_wheel : "")
          : "—";
      mid.appendChild(el("span", "ti-hot tabular-nums", hotTxt));
      btn.appendChild(mid);

      const bot = el("div", "ti-bottom");
      const leftInfo = el("span", "tabular-nums");
      if (v.low_vbus) {
        leftInfo.className = "ti-vbus-warn tabular-nums";
        leftInfo.textContent = "USB " + v.vbus.toFixed(2) + " В";
      } else {
        leftInfo.textContent = (v.kmh !== null && v.kmh !== undefined ? v.kmh + " км/год" : "без GNSS") +
          (v.max_delta_c > 0 ? " · Δ+" + v.max_delta_c.toFixed(1) + "°" : "");
      }
      bot.appendChild(leftInfo);
      bot.appendChild(el("span", "tabular-nums", formatAgeUk(v.age_sec)));
      btn.appendChild(bot);

      listEl.appendChild(btn);
    }
  }

  /* ---- Render Selected Vehicle Workspace ---- */
  function renderVehicleHeader(v) {
    const meta = statusMeta(v);
    $("vh-pair").textContent = v.trailer ? v.tractor + " · " + v.trailer : v.tractor + " (без причепа)";
    const badge = $("vh-status-badge");
    badge.textContent = meta.label;
    badge.className = "status-badge " + meta.cls;

    $("vh-sub").textContent =
      (v.label ? v.label + " · " : "") +
      "Кабіна " + v.dev_id + " · v" + (v.fw || "—") +
      " · Оновлено " + formatAgeUk(v.age_sec);

    $("vh-kmh").textContent = v.kmh !== null && v.kmh !== undefined ? v.kmh + " км/год" : "—";
    $("vh-temp-delta").textContent =
      v.max_temp_c !== null && v.max_temp_c !== undefined
        ? v.max_temp_c.toFixed(1) + "°C / Δ +" + (v.max_delta_c || 0).toFixed(1) + "°"
        : "—";

    const vbusEl = $("vh-vbus");
    if (v.vbus !== null && v.vbus !== undefined) {
      vbusEl.textContent = v.vbus.toFixed(2) + " В" + (v.low_vbus ? " (слабка)" : "");
      vbusEl.classList.toggle("is-warn", Boolean(v.low_vbus));
    } else {
      vbusEl.textContent = "—";
      vbusEl.classList.remove("is-warn");
    }

    const coordsEl = $("vh-coords");
    coordsEl.replaceChildren();
    if (v.lat !== null && v.lon !== null && v.lat !== undefined && v.lon !== undefined) {
      const a = el("a", "tabular-nums", v.lat.toFixed(4) + ", " + v.lon.toFixed(4));
      a.href = "https://maps.google.com/?q=" + v.lat.toFixed(5) + "," + v.lon.toFixed(5);
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      coordsEl.appendChild(a);
    } else {
      coordsEl.textContent = "Немає GNSS";
    }

    // Critical red banner
    const banner = $("critical-banner");
    if (v.status_code === "red" || v.moving_with_red) {
      banner.hidden = false;
      $("banner-title").textContent = v.moving_with_red
        ? "СТІЙ — ВОДІЙ ПРОДОВЖУЄ РУХ ІЗ ЧЕРВОНОЮ ТРИВОГОЮ"
        : "СТІЙ — КРИТИЧНА ТРИВОГА КОЛЕСА";
      $("banner-detail").textContent =
        (v.hottest_wheel_uk || v.hottest_wheel || "") +
        " · " + (v.reason_uk || v.reason) +
        (v.max_temp_c !== null ? " (" + v.max_temp_c.toFixed(1) + "°C, Δ+" + v.max_delta_c.toFixed(1) + "°)" : "");
      const mapLink = $("banner-map-link");
      if (v.lat !== null && v.lon !== null) {
        mapLink.hidden = false;
        mapLink.href = "https://maps.google.com/?q=" + v.lat.toFixed(5) + "," + v.lon.toFixed(5);
      } else {
        mapLink.hidden = true;
      }
    } else {
      banner.hidden = true;
    }
  }

  function renderSchematic(v) {
    const stage = $("schematic-stage");
    stage.replaceChildren();

    const wheelMap = {};
    for (const w of v.wheels || []) {
      wheelMap[w.w] = w;
    }

    // Default selected wheel: hottest or first available
    if (!state.selectedWheel || !wheelMap[state.selectedWheel]) {
      state.selectedWheel =
        (v.hottest_wheel && wheelMap[v.hottest_wheel] ? v.hottest_wheel : null) ||
        (v.wheels && v.wheels.length > 0 ? v.wheels[0].w : "T1-L");
    }

    const svg = svgEl("svg", {
      class: "truck-svg",
      viewBox: "0 0 220 300",
      role: "img",
      "aria-label": "Схема 8 коліс тягача і причепа",
    });

    // Tractor chassis + cab nose up
    svg.appendChild(svgEl("rect", { x: 84, y: 12, width: 52, height: 34, rx: 10, fill: "var(--chassis)" }));
    svg.appendChild(svgEl("rect", { x: 92, y: 42, width: 36, height: 70, rx: 4, fill: "var(--chassis)" }));
    // Hitch bar
    svg.appendChild(svgEl("rect", { x: 106, y: 114, width: 8, height: 22, rx: 3, fill: "var(--axle-bar)" }));
    // Trailer frame
    svg.appendChild(
      svgEl("rect", {
        x: 84,
        y: 138,
        width: 52,
        height: 148,
        rx: 6,
        fill: "var(--chassis-trailer)",
        stroke: "var(--border-strong)",
        "stroke-width": 1.2,
      })
    );

    // Axle bars (T1, T2, P1, P2 unsensed, P3)
    for (const ay of [45, 99, 169, 215, 261]) {
      svg.appendChild(svgEl("rect", { x: 76, y: ay - 2, width: 68, height: 4, rx: 2, fill: "var(--axle-bar)" }));
    }

    // Middle trailer axle P2 (unsensed outline — identical to cab_screen_v2!)
    for (const mx of [56, 142]) {
      svg.appendChild(
        svgEl("rect", {
          x: mx,
          y: 196,
          width: 22,
          height: 38,
          rx: 5,
          fill: "none",
          stroke: "var(--border-strong)",
          "stroke-width": 1.5,
          "stroke-dasharray": "3 2",
        })
      );
    }

    // 8 Sensed interactive wheels
    for (const spec of WHEEL_LAYOUT) {
      const w = wheelMap[spec.code];
      const isSelected = spec.code === state.selectedWheel;
      const sev = w ? Number(w.sev || 0) : -1;

      let fill = "var(--offline)";
      if (sev >= 3) fill = "var(--danger)";
      else if (sev === 2) fill = "var(--warn)";
      else if (sev >= 0) fill = "var(--ok)";

      const g = svgEl("g", {
        class: "wheel-btn-g",
        tabindex: "0",
        role: "button",
        "aria-label": spec.code + (w ? ": " + w.c.toFixed(1) + " градусів" : ": немає даних"),
        "aria-pressed": isSelected ? "true" : "false",
      });
      g.addEventListener("click", () => {
        state.selectedWheel = spec.code;
        renderSchematic(v);
      });
      g.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          state.selectedWheel = spec.code;
          renderSchematic(v);
        }
      });

      // Generous invisible hit area spanning both tire and temperature readout
      g.appendChild(
        svgEl("rect", {
          x: spec.right ? spec.x - 4 : spec.x - 44,
          y: spec.y - 4,
          width: 70,
          height: 46,
          rx: 8,
          fill: "transparent",
          "pointer-events": "all",
        })
      );

      // Selection ring (concentric: wheel rx=5 + 3px gap -> rx=8)
      g.appendChild(
        svgEl("rect", {
          class: "wheel-hit-ring",
          x: spec.x - 4,
          y: spec.y - 4,
          width: 30,
          height: 46,
          rx: 8,
          fill: "none",
          stroke: isSelected ? "var(--accent)" : "transparent",
          "stroke-width": 2.2,
        })
      );

      g.appendChild(
        svgEl("rect", {
          x: spec.x,
          y: spec.y,
          width: 22,
          height: 38,
          rx: 5,
          fill: w ? fill : "var(--surface)",
          stroke: w ? "none" : "var(--border-strong)",
          "stroke-width": w ? 0 : 1.5,
        })
      );

      // Non-color status glyph inside wheel for Yellow / Red
      if (sev >= 2) {
        const glyph = svgEl("text", {
          x: spec.x + 11,
          y: spec.y + 24,
          "text-anchor": "middle",
          fill: "#ffffff",
          "font-size": "14",
          "font-weight": "700",
          "font-family": "var(--font-sans)",
        });
        glyph.textContent = sev >= 3 ? "×" : "!";
        g.appendChild(glyph);
      }

      const lbl = svgEl("text", {
        x: spec.tx,
        y: spec.y + 24,
        "text-anchor": spec.anchor,
        fill: sev >= 3 ? "var(--danger)" : sev === 2 ? "var(--warn)" : "var(--text)",
        "font-size": "12",
        "font-weight": sev >= 2 ? "700" : "600",
        "font-family": "var(--font-mono)",
      });
      lbl.textContent = w ? Math.round(w.c) + "°" : "—";
      g.appendChild(lbl);

      svg.appendChild(g);
    }

    stage.appendChild(svg);
    renderWheelInspector(wheelMap);
  }

  function renderWheelInspector(wheelMap) {
    const code = state.selectedWheel || "T1-L";
    const spec = WHEEL_LAYOUT.find((s) => s.code === code) || WHEEL_LAYOUT[0];
    const w = wheelMap[code];
    const partnerCode = code.slice(0, 3) + (spec.right ? "L" : "R");
    const partner = wheelMap[partnerCode];

    $("wi-loc").textContent =
      (spec.trailer ? "Причіп" : "Тягач") +
      " · вісь " + spec.axle + " · " + (spec.right ? "праве" : "ліве");
    $("wi-code").textContent = code;

    if (!w) {
      $("wi-temp").textContent = "—";
      $("wi-delta").textContent = "Різниця на осі: немає даних";
      $("wi-vib-word").textContent = "—";
      $("wi-note").textContent = "";
      $("wi-vib-bars").querySelectorAll(".vib-seg").forEach((seg) => {
        seg.className = "vib-seg";
      });
      return;
    }

    $("wi-temp").textContent = w.c.toFixed(1) + "°C";
    const deltaEl = $("wi-delta");
    deltaEl.replaceChildren();
    if (partner) {
      const diff = w.c - partner.c;
      const sign = diff >= 0 ? "+" : "";
      deltaEl.appendChild(document.createTextNode("Різниця на осі: " + sign + diff.toFixed(1) + "°C "));
      deltaEl.appendChild(el("span", "wi-partner", "(проти " + partnerCode + ")"));
    } else {
      deltaEl.textContent = "Різниця на осі: —";
    }

    const vibIdx = Math.max(0, Math.min(2, Number(w.vib || 0)));
    $("wi-vib-word").textContent = VIB_WORDS[vibIdx];
    const segCls = vibIdx >= 2 ? "is-danger" : vibIdx === 1 ? "is-warn" : "is-ok";
    $("wi-vib-bars").querySelectorAll(".vib-seg").forEach((seg, idx) => {
      seg.className = "vib-seg" + (idx <= vibIdx ? " " + segCls : "");
    });

    const noteEl = $("wi-note");
    noteEl.classList.remove("is-danger");
    if (w.sev >= 3) {
      noteEl.textContent = "Критичний рівень — потрібна негайна перевірка вузла.";
      noteEl.classList.add("is-danger");
    } else if (w.sev === 2) {
      noteEl.textContent = "Попередження — контролюйте температуру й перевірте на найближчій стоянці.";
    } else {
      noteEl.textContent = "";
    }
  }

  /* ---- Render Crisp SVG Trend Chart ---- */
  function renderTrendChart(history) {
    const stage = $("chart-stage");
    stage.replaceChildren();

    const pts = (history || []).filter((h) => h.max_temp_c !== null && h.max_temp_c !== undefined);
    if (pts.length < 2) {
      stage.appendChild(el("p", "empty-desc", "Недостатньо точок для графіка (потрібно мінімум 2 пакети)."));
      $("chart-caption").textContent = "Очікування знімків стану";
      return;
    }

    const W = 520;
    const H = 228;
    const padL = 42;
    const padR = 14;
    const padT = 16;
    const padB = 28;
    const innerW = W - padL - padR;
    const innerH = H - padT - padB;

    const maxVal = Math.max(105, ...pts.map((p) => Number(p.max_temp_c || 0))) + 5;
    const minVal = 0;

    const xOf = (i) => padL + (i / (pts.length - 1)) * innerW;
    const yOf = (val) => padT + innerH - ((val - minVal) / (maxVal - minVal)) * innerH;

    const svg = svgEl("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${W} ${H}`,
      role: "img",
      "aria-label": "Графік максимальної температури коліс та різниці на осі",
    });

    // Grid lines + Y labels
    for (const tick of [0, 35, 70, 95]) {
      if (tick > maxVal) continue;
      const y = yOf(tick);
      const isWarn = tick === 70;
      const isCrit = tick === 95;
      svg.appendChild(
        svgEl("line", {
          x1: padL,
          x2: W - padR,
          y1: y,
          y2: y,
          stroke: isCrit ? "var(--danger)" : isWarn ? "var(--warn)" : "var(--border)",
          "stroke-opacity": isCrit || isWarn ? "0.45" : "0.85",
          "stroke-dasharray": isCrit || isWarn ? "4 3" : "none",
          "stroke-width": 1,
        })
      );
      const tLbl = svgEl("text", {
        x: padL - 6,
        y: y + 4,
        "text-anchor": "end",
        fill: isCrit ? "var(--danger)" : isWarn ? "var(--warn)" : "var(--text-muted)",
        "font-size": "11",
        "font-family": "var(--font-mono)",
      });
      tLbl.textContent = tick + "°";
      svg.appendChild(tLbl);
    }

    // Build polyline paths
    const hotPoints = pts.map((p, i) => `${xOf(i).toFixed(1)},${yOf(Number(p.max_temp_c)).toFixed(1)}`).join(" ");
    const deltaPoints = pts.map((p, i) => `${xOf(i).toFixed(1)},${yOf(Number(p.max_delta_c || 0)).toFixed(1)}`).join(" ");

    svg.appendChild(
      svgEl("polyline", {
        points: deltaPoints,
        fill: "none",
        stroke: "var(--ok)",
        "stroke-width": 2,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      })
    );

    svg.appendChild(
      svgEl("polyline", {
        points: hotPoints,
        fill: "none",
        stroke: "var(--accent)",
        "stroke-width": 2.5,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      })
    );

    // Highlight latest point + any alarm points
    pts.forEach((p, i) => {
      const sev = Number(p.severity || 0);
      if (sev >= 2 || i === pts.length - 1) {
        svg.appendChild(
          svgEl("circle", {
            cx: xOf(i),
            cy: yOf(Number(p.max_temp_c)),
            r: sev >= 2 ? 4.5 : 3.5,
            fill: sev >= 3 ? "var(--danger)" : sev === 2 ? "var(--warn)" : "var(--accent)",
            stroke: "var(--surface)",
            "stroke-width": 1.5,
          })
        );
      }
    });

    // X-axis start/mid/end UTC time labels
    const labelIdxs = [0, Math.floor((pts.length - 1) / 2), pts.length - 1];
    for (const idx of labelIdxs) {
      const lbl = svgEl("text", {
        x: xOf(idx),
        y: H - 8,
        "text-anchor": idx === 0 ? "start" : idx === pts.length - 1 ? "end" : "middle",
        fill: "var(--text-muted)",
        "font-size": "11",
        "font-family": "var(--font-mono)",
      });
      lbl.textContent = (pts[idx].ts_utc || "").slice(11, 16);
      svg.appendChild(lbl);
    }

    stage.appendChild(svg);

    const last = pts[pts.length - 1];
    $("chart-caption").textContent =
      `Показано ${pts.length} знімків · Останній: ${Number(last.max_temp_c).toFixed(1)}°C (${last.hottest_wheel || "—"}), Δ +${Number(last.max_delta_c || 0).toFixed(1)}°C · Пунктир: 70°C (жовта), 95°C (червона)`;
  }

  /* ---- Render Ledger Panels ---- */
  function renderAlerts() {
    const container = $("alerts-list");
    container.replaceChildren();

    const list =
      state.alertScope === "vehicle" && state.vehicleDetail
        ? state.vehicleDetail.alerts || []
        : state.allAlerts || [];

    if (list.length === 0) {
      container.appendChild(el("p", "empty-desc", "Подій і тривог поки немає."));
      return;
    }

    for (const a of list) {
      const row = el("article", "alert-row sev-" + a.severity);

      const head = el("div", "ar-head");
      const title = el("div", "ar-title");
      const pair = a.trailer ? a.tractor + " · " + a.trailer : a.tractor || a.dev_id;
      title.appendChild(el("span", "ar-pair tabular-nums", pair));
      const badgeCls = a.severity >= 3 ? "st-red" : a.severity === 2 ? "st-yellow" : "st-offline";
      title.appendChild(el("span", "ti-badge " + badgeCls, a.type_uk));
      if (a.unbound) {
        title.appendChild(el("span", "ti-badge st-yellow", "Чужий причіп"));
      }
      head.appendChild(title);
      head.appendChild(el("span", "ar-time tabular-nums", formatShortTime(a.ts_utc) + " UTC"));
      row.appendChild(head);

      const body = el("div", "ar-body");
      const descParts = [];
      if (a.wheel_uk && a.wheel_uk !== "—") descParts.push(a.wheel_uk);
      if (a.reason_uk && a.type !== "trailer_changed") descParts.push(a.reason_uk);
      if (a.max_temp_c !== null && a.max_temp_c !== undefined && a.type !== "trailer_changed") {
        descParts.push(a.max_temp_c.toFixed(1) + "°C (Δ+" + Number(a.max_delta_c || 0).toFixed(1) + "°)");
      }
      body.appendChild(el("span", "", descParts.join(" · ") || "Зміна конфігурації зчіпки"));

      if (a.lat !== null && a.lon !== null && a.lat !== undefined && a.lon !== undefined) {
        const mapA = el("a", "", "Google Maps");
        mapA.href = "https://maps.google.com/?q=" + a.lat.toFixed(5) + "," + a.lon.toFixed(5);
        mapA.target = "_blank";
        mapA.rel = "noopener noreferrer";
        body.appendChild(mapA);
      }
      row.appendChild(body);

      // Mechanic ML feedback labeling buttons for actionable alerts (severity >= 2)
      if (a.severity >= 2 && a.type !== "trailer_changed") {
        const actions = el("div", "ar-actions");
        for (const opt of ML_LABELS) {
          const b = el("button", "lbl-btn" + (a.mechanic_label === opt.key ? " is-chosen" : ""), opt.text);
          b.type = "button";
          b.setAttribute("aria-pressed", a.mechanic_label === opt.key ? "true" : "false");
          b.addEventListener("click", async () => {
            b.disabled = true;
            try {
              await apiPost("/api/alerts/" + a.id + "/label", { label: opt.key, actor: "web:dispatcher" });
              showToast("Мітку збережено: " + opt.text);
              await refreshAll();
            } catch (err) {
              showToast("Помилка збереження мітки: " + err.message);
            } finally {
              b.disabled = false;
            }
          });
          actions.appendChild(b);
        }
        const metaTxt =
          a.mechanic_label !== "unreviewed"
            ? a.mechanic_label_uk + (a.labeled_by ? " (" + a.labeled_by + ")" : "")
            : "Очікує розмітки";
        actions.appendChild(el("span", "ar-label-meta", metaTxt));
        row.appendChild(actions);
      }

      container.appendChild(row);
    }
  }

  function renderHitchHistory(hitches) {
    const tbody = $("hitch-tbody");
    tbody.replaceChildren();
    if (!hitches || hitches.length === 0) {
      const tr = el("tr");
      const td = el("td", "", "Записів історії зчіпок ще немає.");
      td.colSpan = 4;
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }
    for (const h of hitches) {
      const tr = el("tr");
      tr.appendChild(el("td", "font-mono", h.tractor));
      tr.appendChild(el("td", "font-mono", h.trailer));
      tr.appendChild(el("td", "font-mono tabular-nums", formatShortTime(h.from_utc)));
      tr.appendChild(el("td", "font-mono tabular-nums", h.to_utc ? formatShortTime(h.to_utc) : "Активна зараз"));
      tbody.appendChild(tr);
    }
  }

  function renderOpsPanel() {
    const f = state.fleet;
    if (!f) return;

    $("tg-mode-text").textContent = f.telegram_live
      ? "Статус: LIVE — сповіщення реально надсилаються в Telegram-чат парку, кнопки механіків активні."
      : "Статус: DRY-RUN — задайте TELEGRAM_BOT_TOKEN та TELEGRAM_CHAT_ID у .env для реальної доставки. Нижче — точний текст повідомлень:";

    const log = $("tg-log");
    log.replaceChildren();
    const msgs = f.telegram_recent || [];
    if (msgs.length === 0) {
      log.appendChild(el("p", "empty-desc", "Сповіщень ще не надсилалося. Запустіть сценарій тривоги у меню «Сценарії демо»."));
    } else {
      for (const m of msgs) {
        const box = el("div", "tg-msg");
        box.appendChild(el("div", "tg-msg-meta", `${formatShortTime(m.ts_utc)} UTC · alert #${m.alert_id} · ${m.status}`));
        box.appendChild(document.createTextNode(m.text));
        log.appendChild(box);
      }
    }

    document.querySelectorAll(".fault-btn").forEach((btn) => {
      const active = btn.dataset.fault === f.fault_mode;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function renderAll() {
    renderControls();
    renderFleetList();

    if (state.vehicleDetail && state.vehicleDetail.vehicle) {
      $("vehicle-empty").hidden = true;
      $("vehicle-content").hidden = false;
      renderVehicleHeader(state.vehicleDetail.vehicle);
      renderSchematic(state.vehicleDetail.vehicle);
      renderTrendChart(state.vehicleDetail.history);
      renderHitchHistory(state.vehicleDetail.hitch_history);
    } else {
      $("vehicle-empty").hidden = false;
      $("vehicle-content").hidden = true;
      $("critical-banner").hidden = true;
    }

    renderAlerts();
    renderOpsPanel();
  }

  /* ---- SSE Live Stream ---- */
  function connectSse() {
    if (state.sse) {
      state.sse.close();
      state.sse = null;
    }
    const pill = $("sse-pill");
    const txt = $("sse-text");
    const es = new EventSource("/api/stream");
    state.sse = es;

    es.addEventListener("connected", () => {
      pill.classList.add("is-live");
      txt.textContent = "На зв'язку (SSE)";
    });

    es.addEventListener("fleet_update", () => {
      refreshAll();
    });

    es.addEventListener("alert_labeled", () => {
      refreshAll();
    });

    es.addEventListener("fault_mode", () => {
      refreshAll();
    });

    es.onerror = () => {
      pill.classList.remove("is-live");
      txt.textContent = "Перепідключення...";
    };
  }

  /* ---- Event Wiring ---- */
  function bindEvents() {
    document.querySelectorAll(".filter-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.filter = btn.dataset.filter || "all";
        renderControls();
        renderFleetList();
      });
    });

    $("fleet-search").addEventListener("input", (ev) => {
      state.search = ev.target.value || "";
      renderFleetList();
    });

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.dataset.tab;
        state.activeTab = tab;
        document.querySelectorAll(".tab-btn").forEach((b) => {
          const sel = b.dataset.tab === tab;
          b.classList.toggle("is-active", sel);
          b.setAttribute("aria-selected", sel ? "true" : "false");
        });
        ["alerts", "hitch", "ops"].forEach((id) => {
          $("panel-" + id).hidden = id !== tab;
        });
      });
    });

    document.querySelectorAll(".scope-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.alertScope = btn.dataset.alertScope || "all";
        document.querySelectorAll(".scope-btn").forEach((b) => {
          b.classList.toggle("is-active", b.dataset.alertScope === state.alertScope);
        });
        renderAlerts();
      });
    });

    // Demo popover menu
    const demoBtn = $("demo-menu-btn");
    const demoPop = $("demo-popover");
    demoBtn.addEventListener("click", () => {
      const open = demoPop.hidden;
      demoPop.hidden = !open;
      demoBtn.setAttribute("aria-expanded", open ? "true" : "false");
    });

    document.addEventListener("click", (ev) => {
      if (!demoPop.hidden && !demoBtn.contains(ev.target) && !demoPop.contains(ev.target)) {
        demoPop.hidden = true;
        demoBtn.setAttribute("aria-expanded", "false");
      }
    });

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && !demoPop.hidden) {
        demoPop.hidden = true;
        demoBtn.setAttribute("aria-expanded", "false");
        demoBtn.focus();
      }
    });

    async function triggerScenario(scenario) {
      demoPop.hidden = true;
      demoBtn.setAttribute("aria-expanded", "false");
      try {
        const res = await apiPost("/api/demo/scenario", { scenario });
        if (res.focus_dev) {
          state.selectedDev = res.focus_dev;
          state.selectedWheel = null;
        }
        showToast("Сценарій виконано (" + res.acked + " записів)");
        await refreshAll();
      } catch (err) {
        showToast("Помилка сценарію: " + err.message);
      }
    }

    demoPop.querySelectorAll("[data-scenario]").forEach((btn) => {
      btn.addEventListener("click", () => triggerScenario(btn.dataset.scenario));
    });
    $("empty-seed-btn").addEventListener("click", () => triggerScenario("seed_fleet"));

    document.querySelectorAll(".fault-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await apiPost("/api/admin/fault-mode", { mode: btn.dataset.fault });
          showToast("Режим /api/ingest: " + res.fault_mode);
          await refreshAll();
        } catch (err) {
          showToast("Помилка режиму: " + err.message);
        }
      });
    });
  }

  // Support Telegram deep links: /#vehicle=CAB_A1B2C3
  const hashMatch = /^#vehicle=([A-Za-z0-9_-]{3,24})$/.exec(window.location.hash || "");
  if (hashMatch) {
    state.selectedDev = hashMatch[1];
  }

  initTheme();
  bindEvents();
  refreshAll();
  connectSse();
  window.setInterval(refreshAll, 30000);
})();
