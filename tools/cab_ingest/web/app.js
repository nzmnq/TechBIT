/* TechBIT Fleet Dispatcher Console — Strict-CSP, zero-dependency, WCAG 2.2 AA client */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const MAX_OTA_BYTES = 4 * 1024 * 1024;
  const UNSIGNED_TEXT = "Без підпису: кабіни відмовлять";
  const MUTED_TEXT = "Тривоги вимкнено";

  const ML_LABELS = [
    { key: "brake_caliper", text: "Супорт / гальмо" },
    { key: "bearing", text: "Підшипник" },
    { key: "sensor_cable", text: "Датчик / кабель" },
    { key: "false_alarm", text: "Хибна тривога" },
  ];

  const VIB_WORDS = ["норма", "підвищена", "висока"];

  const state = {
    authEnabled: false,
    authenticated: false,
    user: null,
    fleet: null,
    vehicleDetail: null,
    allAlerts: [],
    devices: [],
    otaReleases: [],
    activeOta: null,
    selectedDev: null,
    selectedWheel: null,
    historyHours: 0,
    filter: "all",
    search: "",
    alertScope: "all",
    activeTab: "alerts",
    sse: null,
    map: null,
    toastTimer: null,
    pollTimer: null,
    refreshTimer: null,
    refreshInFlight: false,
    refreshQueued: false,
    selectSeq: 0,
    pendingConfirmKey: null,
    confirmTimer: null,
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
    }, 3000);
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

  function formatBytes(n) {
    if (!n || n < 1024) return (n || 0) + " Б";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " КБ";
    return (n / (1024 * 1024)).toFixed(2) + " МБ";
  }

  function statusMeta(v) {
    if (v.moving_with_red) return { label: "РУХ ІЗ СТІЙ", cls: "st-red", itemCls: "sev-red" };
    if (v.status_code === "red") return { label: "СТІЙ", cls: "st-red", itemCls: "sev-red" };
    if (v.status_code === "yellow") return { label: "Увага", cls: "st-yellow", itemCls: "sev-yellow" };
    if (v.status_code === "offline") return { label: "Офлайн", cls: "st-offline", itemCls: "sev-offline" };
    return { label: "В нормі", cls: "st-ok", itemCls: "sev-ok" };
  }

  function parseWheelCode(code) {
    const m = /^([TP])([1-4])-([LR])$/.exec(code || "");
    if (!m) return null;
    return {
      code,
      trailer: m[1] === "P",
      axle: Number(m[2]),
      right: m[3] === "R",
      partner: m[1] + m[2] + "-" + (m[3] === "R" ? "L" : "R"),
    };
  }

  /* ---- Theme Switch (instant 1-frame snap per better-ui / Spec 8.3) ---- */
  function applyTheme(theme, persist) {
    const root = document.documentElement;
    root.classList.add("theme-switching");
    root.setAttribute("data-theme", theme);
    const toggleBtn = $("theme-toggle");
    if (toggleBtn) {
      const isNight = theme === "night";
      toggleBtn.setAttribute("aria-pressed", isNight ? "true" : "false");
      toggleBtn.setAttribute("aria-label", isNight ? "Увімкнути денну тему" : "Увімкнути нічну тему");
    }
    void root.offsetHeight;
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
  class AuthError extends Error {}

  async function apiRequest(method, path, body) {
    const opts = {
      method,
      cache: "no-store",
      credentials: "same-origin",
      headers: { "X-Requested-With": "fetch" },
    };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(path, opts);
    if (resp.status === 401 && path !== "/api/auth/login") {
      enterLoginGate();
      throw new AuthError("Потрібна авторизація");
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || "HTTP " + resp.status);
    return data;
  }

  const apiGet = (path) => apiRequest("GET", path);
  const apiPost = (path, body) => apiRequest("POST", path, body);
  const apiPatch = (path, body) => apiRequest("PATCH", path, body);
  const apiDelete = (path) => apiRequest("DELETE", path);

  /* ---- Auth Gate Lifecycle ---- */
  function enterLoginGate() {
    state.authenticated = false;
    if (state.sse) {
      state.sse.close();
      state.sse = null;
    }
    if (state.pollTimer) {
      window.clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    $("app-root").hidden = true;
    $("login-gate").hidden = false;
    const passInput = $("login-pass");
    passInput.value = "";
    passInput.removeAttribute("aria-invalid");
    passInput.removeAttribute("aria-describedby");
    $("login-error").hidden = true;
    passInput.focus();
  }

  function enterConsole(focusMain) {
    state.authenticated = true;
    $("login-gate").hidden = true;
    $("app-root").hidden = false;
    $("logout-btn").hidden = !state.authEnabled;
    refreshAll();
    connectSse();
    if (!state.pollTimer) {
      state.pollTimer = window.setInterval(refreshAll, 30000);
    }
    if (focusMain) {
      $("main-workspace").focus();
    }
  }

  async function bootAuth() {
    try {
      const me = await apiGet("/api/auth/me");
      state.authEnabled = Boolean(me.auth_enabled);
      state.user = me.user || null;
      if (state.authEnabled && !me.authenticated) {
        enterLoginGate();
        return;
      }
      enterConsole(false);
    } catch (err) {
      showToast("Помилка запуску: " + err.message);
    }
  }

  /* ---- Data Refresh (Debounced & Race-Safe) ---- */
  function scheduleRefresh() {
    if (state.refreshTimer) return;
    state.refreshTimer = window.setTimeout(() => {
      state.refreshTimer = null;
      refreshAll();
    }, 220);
  }

  async function loadVehicleDetail(devId) {
    if (!devId) {
      state.vehicleDetail = null;
      return;
    }
    const qs = `?hours=${state.historyHours}&limit=160`;
    return apiGet("/api/vehicles/" + encodeURIComponent(devId) + qs);
  }

  async function refreshAll() {
    if (state.authEnabled && !state.authenticated) return;
    if (state.refreshInFlight) {
      state.refreshQueued = true;
      return;
    }
    state.refreshInFlight = true;
    const reqSeq = ++state.selectSeq;
    try {
      const [fleet, alertsResp, devResp, otaResp] = await Promise.all([
        apiGet("/api/fleet"),
        apiGet("/api/alerts?limit=80"),
        apiGet("/api/devices"),
        apiGet("/api/ota/releases"),
      ]);
      state.fleet = fleet;
      state.allAlerts = alertsResp.alerts || [];
      state.devices = devResp.devices || [];
      state.otaReleases = otaResp.releases || [];
      state.activeOta = otaResp.active || null;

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
        const detail = await loadVehicleDetail(state.selectedDev);
        if (reqSeq === state.selectSeq) {
          state.vehicleDetail = detail;
        }
      }

      renderAll();
    } catch (err) {
      if (!(err instanceof AuthError)) {
        showToast("Помилка оновлення: " + err.message);
      }
    } finally {
      state.refreshInFlight = false;
      if (state.refreshQueued) {
        state.refreshQueued = false;
        scheduleRefresh();
      }
    }
  }

  async function selectVehicle(devId) {
    if (state.selectedDev === devId && state.vehicleDetail) return;
    state.selectedDev = devId;
    state.selectedWheel = null;
    const reqSeq = ++state.selectSeq;
    try {
      const detail = await loadVehicleDetail(devId);
      if (reqSeq !== state.selectSeq) return;
      state.vehicleDetail = detail;
      renderAll();
    } catch (err) {
      if (!(err instanceof AuthError)) {
        showToast("Не вдалося завантажити фуру: " + err.message);
      }
    }
  }

  function switchTab(tab, moveFocus) {
    state.activeTab = tab;
    let activeTabBtn = null;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const sel = b.dataset.tab === tab;
      b.classList.toggle("is-active", sel);
      b.setAttribute("aria-selected", sel ? "true" : "false");
      b.tabIndex = sel ? 0 : -1;
      if (sel) activeTabBtn = b;
    });
    if (moveFocus && activeTabBtn) activeTabBtn.focus();
    ["alerts", "map", "hitch", "fleet", "ops"].forEach((id) => {
      const panel = $("panel-" + id);
      if (panel) panel.hidden = id !== tab;
    });
    if (tab === "map") {
      ensureMap();
      if (state.map) {
        state.map.setData(
          (state.fleet && state.fleet.vehicles) || [],
          state.selectedDev,
          (state.vehicleDetail && state.vehicleDetail.history) || []
        );
        window.requestAnimationFrame(() => state.map && state.map.invalidateSize());
      }
    }
  }

  function ensureMap() {
    if (state.map || typeof window.TechBitFleetMap !== "function") return;
    const stage = $("fleet-map-stage");
    if (!stage) return;
    state.map = new window.TechBitFleetMap(stage, {
      onSelectVehicle: (devId) => selectVehicle(devId),
    });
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

    const labeled = Number(f.labeled_alerts || 0);
    $("ml-labeled-note").textContent = `${labeled} розмічених для ML`;

    $("demo-controls").hidden = !f.demo_enabled;
    $("empty-seed-btn").hidden = !f.demo_enabled;

    if (f.vehicles.length > 0 && f.vehicles[0].fleet_name) {
      $("fleet-title").textContent = f.vehicles[0].fleet_name;
    }

    document.querySelectorAll(".filter-chip").forEach((btn) => {
      const active = btn.dataset.filter === state.filter;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function renderFleetList() {
    const listEl = $("fleet-list");
    const activeEl = document.activeElement;
    const focusedDev =
      activeEl && listEl.contains(activeEl) ? activeEl.dataset.devId || null : null;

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
    $("fleet-filter-empty").hidden = !(vehicles.length > 0 && filtered.length === 0);

    let refocusBtn = null;
    for (const v of filtered) {
      const meta = statusMeta(v);
      const itemWrap = el("div");
      itemWrap.setAttribute("role", "listitem");

      const btn = el("button", "truck-item " + meta.itemCls + (v.dev_id === state.selectedDev ? " is-selected" : ""));
      btn.type = "button";
      btn.dataset.devId = v.dev_id;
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
        leftInfo.textContent =
          (v.kmh !== null && v.kmh !== undefined ? v.kmh + " км/год" : "без GNSS") +
          (v.max_delta_c > 0 ? " · Δ+" + v.max_delta_c.toFixed(1) + "°" : "");
      }
      bot.appendChild(leftInfo);
      bot.appendChild(el("span", "tabular-nums", formatAgeUk(v.age_sec)));
      btn.appendChild(bot);
      if (v.muted) btn.appendChild(el("span", "ti-badge ti-muted st-yellow", MUTED_TEXT));

      itemWrap.appendChild(btn);
      listEl.appendChild(itemWrap);
      if (focusedDev && v.dev_id === focusedDev) refocusBtn = btn;
    }

    if (refocusBtn) {
      refocusBtn.focus({ preventScroll: true });
    }
  }

  /* ---- Render Selected Vehicle Workspace ---- */
  function renderVehicleHeader(v) {
    const meta = statusMeta(v);
    $("vh-pair").textContent = v.trailer ? v.tractor + " · " + v.trailer : v.tractor + " (без причепа)";
    const badge = $("vh-status-badge");
    badge.textContent = meta.label;
    badge.className = "status-badge " + meta.cls;
    $("vh-muted-badge").hidden = !v.muted;
    $("vh-muted-note").hidden = !v.muted;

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
      const wrap = el("span", "coords-inline");
      const a = el("a", "tabular-nums", v.lat.toFixed(4) + ", " + v.lon.toFixed(4));
      a.href = "https://maps.google.com/?q=" + v.lat.toFixed(5) + "," + v.lon.toFixed(5);
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      wrap.appendChild(a);

      const mapBtn = el("button", "link-btn", "На карті");
      mapBtn.type = "button";
      mapBtn.addEventListener("click", () => {
        switchTab("map", false);
        if (state.map) state.map.focusSelected();
      });
      wrap.appendChild(mapBtn);
      coordsEl.appendChild(wrap);
    } else {
      coordsEl.textContent = "Немає GNSS";
    }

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

  /* ---- Dynamic Multi-Axle Schematic (Supports T1..T4 and P1..P4) ---- */
  function buildAxlePlan(wheelMap) {
    const tractorAxles = new Set([1, 2]);
    const trailerAxles = new Set([1, 2, 3]);
    for (const code of Object.keys(wheelMap)) {
      const p = parseWheelCode(code);
      if (!p) continue;
      if (p.trailer) trailerAxles.add(p.axle);
      else tractorAxles.add(p.axle);
    }
    return {
      tractor: [...tractorAxles].sort((a, b) => a - b),
      trailer: [...trailerAxles].sort((a, b) => a - b),
    };
  }

  function renderSchematic(v, preserveFocusCode) {
    const stage = $("schematic-stage");
    const activeEl = document.activeElement;
    const focusedCode =
      preserveFocusCode ||
      (activeEl && stage.contains(activeEl) ? activeEl.dataset.wheelCode || null : null);

    stage.replaceChildren();

    const wheelMap = {};
    for (const w of v.wheels || []) {
      wheelMap[w.w] = w;
    }

    if (!state.selectedWheel || !wheelMap[state.selectedWheel]) {
      state.selectedWheel =
        (v.hottest_wheel && wheelMap[v.hottest_wheel] ? v.hottest_wheel : null) ||
        (v.wheels && v.wheels.length > 0 ? v.wheels[0].w : "T1-L");
    }

    const plan = buildAxlePlan(wheelMap);
    const trailerHeard = Object.keys(wheelMap).some((code) => code.startsWith("P"));
    const stepY = 50;
    const tStartY = 26;
    const tEndY = tStartY + (plan.tractor.length - 1) * stepY;
    const hitchY = tEndY + 42;
    const pStartY = hitchY + 26;
    const pEndY = pStartY + (plan.trailer.length - 1) * stepY;
    const totalH = Math.max(300, pEndY + 54);

    const svg = svgEl("svg", {
      class: "truck-svg",
      viewBox: `0 0 220 ${totalH}`,
      role: "group",
      "aria-label": "Інтерактивна схема коліс тягача і причепа",
    });

    // Tractor chassis + cab nose up
    svg.appendChild(svgEl("rect", { x: 84, y: 12, width: 52, height: 34, rx: 10, fill: "var(--chassis)" }));
    svg.appendChild(
      svgEl("rect", {
        x: 92,
        y: 42,
        width: 36,
        height: Math.max(66, tEndY + 34 - 42),
        rx: 4,
        fill: "var(--chassis)",
      })
    );
    // Hitch bar
    svg.appendChild(svgEl("rect", { x: 106, y: hitchY - 4, width: 8, height: 22, rx: 3, fill: "var(--axle-bar)" }));
    // Trailer frame
    svg.appendChild(
      svgEl("rect", {
        x: 84,
        y: pStartY - 12,
        width: 52,
        height: Math.max(120, pEndY + 48 - (pStartY - 12)),
        rx: 6,
        fill: "var(--chassis-trailer)",
        stroke: "var(--border-strong)",
        "stroke-width": 1.2,
      })
    );

    const rows = [
      ...plan.tractor.map((axle, idx) => ({ trailer: false, axle, y: tStartY + idx * stepY })),
      ...plan.trailer.map((axle, idx) => ({ trailer: true, axle, y: pStartY + idx * stepY })),
    ];

    let refocusNode = null;
    for (const row of rows) {
      const ay = row.y + 19;
      svg.appendChild(svgEl("rect", { x: 76, y: ay - 2, width: 68, height: 4, rx: 2, fill: "var(--axle-bar)" }));

      const prefix = (row.trailer ? "P" : "T") + row.axle;
      const hasLeft = Boolean(wheelMap[prefix + "-L"]);
      const hasRight = Boolean(wheelMap[prefix + "-R"]);

      // An axle without sensors renders as a dashed outline: any the trailer does not report, or the lift axle P1 when it is silent
      if (row.trailer && !hasLeft && !hasRight && (trailerHeard || row.axle === 1)) {
        for (const mx of [56, 142]) {
          svg.appendChild(
            svgEl("rect", {
              x: mx,
              y: row.y,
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
        continue;
      }

      for (const side of [
        { right: false, x: 56, tx: 48, anchor: "end", code: prefix + "-L" },
        { right: true, x: 142, tx: 172, anchor: "start", code: prefix + "-R" },
      ]) {
        const w = wheelMap[side.code];
        const isSelected = side.code === state.selectedWheel;
        const sev = w ? Number(w.sev ?? 0) : -1;
        const hasTemp = Boolean(w && !w.open && w.c !== null && w.c !== undefined);

        let fill = "var(--offline)";
        if (sev >= 3) fill = "var(--danger)";
        else if (sev === 2) fill = "var(--warn)";
        else if (sev >= 0) fill = "var(--ok)";

        const g = svgEl("g", {
          class: "wheel-btn-g",
          tabindex: "0",
          role: "button",
          "data-wheel-code": side.code,
          "aria-label":
            side.code +
            (hasTemp
              ? ": " + Number(w.c).toFixed(1) + " градусів"
              : w && w.open
                ? ": обрив датчика"
                : ": немає даних"),
          "aria-pressed": isSelected ? "true" : "false",
        });

        const onChooseWheel = () => {
          state.selectedWheel = side.code;
          renderSchematic(v, side.code);
          if (state.vehicleDetail) {
            renderTrendChart(state.vehicleDetail.history);
          }
        };
        g.addEventListener("click", onChooseWheel);
        g.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            onChooseWheel();
          }
        });

        g.appendChild(
          svgEl("rect", {
            x: side.right ? side.x - 4 : side.x - 44,
            y: row.y - 4,
            width: 70,
            height: 46,
            rx: 8,
            fill: "transparent",
            "pointer-events": "all",
          })
        );

        g.appendChild(
          svgEl("rect", {
            class: "wheel-hit-ring",
            x: side.x - 4,
            y: row.y - 4,
            width: 30,
            height: 46,
            rx: 8,
            fill: "none",
            stroke: isSelected ? "var(--accent-text)" : "transparent",
            "stroke-width": 2.2,
          })
        );

        g.appendChild(
          svgEl("rect", {
            x: side.x,
            y: row.y,
            width: 22,
            height: 38,
            rx: 5,
            fill: w && sev >= 0 ? fill : "var(--surface)",
            stroke: w && sev >= 0 ? "none" : "var(--border-strong)",
            "stroke-width": w && sev >= 0 ? 0 : 1.5,
          })
        );

        if (sev >= 2) {
          const glyph = svgEl("text", {
            x: side.x + 11,
            y: row.y + 24,
            "text-anchor": "middle",
            fill: sev >= 3 ? "#ffffff" : "var(--wheel-warn-glyph)",
            "font-size": "14",
            "font-weight": "700",
            "font-family": "var(--font-sans)",
          });
          glyph.textContent = sev >= 3 ? "×" : "!";
          g.appendChild(glyph);
        }

        const lbl = svgEl("text", {
          x: side.tx,
          y: row.y + 24,
          "text-anchor": side.anchor,
          fill: sev >= 3 ? "var(--danger)" : sev === 2 ? "var(--warn)" : "var(--text)",
          "font-size": "12",
          "font-weight": sev >= 2 ? "700" : "600",
          "font-family": "var(--font-mono)",
        });
        lbl.textContent = hasTemp ? Math.round(Number(w.c)) + "°" : w && w.open ? "ERR" : "—";
        g.appendChild(lbl);

        svg.appendChild(g);
        if (focusedCode && side.code === focusedCode) refocusNode = g;
      }
    }

    stage.appendChild(svg);
    renderWheelInspector(wheelMap);
    if (refocusNode) {
      refocusNode.focus({ preventScroll: true });
    }
  }

  function renderWheelInspector(wheelMap) {
    const code = state.selectedWheel || "T1-L";
    const parsed = parseWheelCode(code);
    const w = wheelMap[code];
    const partnerCode = parsed ? parsed.partner : "";
    const partner = partnerCode ? wheelMap[partnerCode] : null;

    $("wi-loc").textContent = parsed
      ? (parsed.trailer ? "Причіп" : "Тягач") +
        " · вісь " + parsed.axle + " · " + (parsed.right ? "праве" : "ліве")
      : code;
    $("wi-code").textContent = code;

    const noteEl = $("wi-note");
    noteEl.classList.remove("is-danger");

    if (!w || w.open || w.c === null || w.c === undefined) {
      $("wi-temp").textContent = w && w.open ? "Обрив" : "—";
      $("wi-delta").textContent = "Різниця на осі: немає даних";
      $("wi-vib-word").textContent = w ? VIB_WORDS[Math.max(0, Math.min(2, Number(w.vib || 0)))] : "—";
      noteEl.textContent = w && w.open ? "Перевірте кабель або термопару цього колеса." : "";
      $("wi-vib-bars").querySelectorAll(".vib-seg").forEach((seg) => {
        seg.className = "vib-seg";
      });
      return;
    }

    $("wi-temp").textContent = Number(w.c).toFixed(1) + "°C";
    const deltaEl = $("wi-delta");
    deltaEl.replaceChildren();
    if (partner && !partner.open && partner.c !== null && partner.c !== undefined) {
      const diff = Number(w.c) - Number(partner.c);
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

    if (w.sev >= 3) {
      noteEl.textContent = "Критичний рівень — потрібна негайна перевірка вузла.";
      noteEl.classList.add("is-danger");
    } else if (w.sev === 2) {
      noteEl.textContent = "Попередження — контролюйте температуру й перевірте на найближчій стоянці.";
    } else {
      noteEl.textContent = "";
    }
  }

  /* ---- Render Per-Wheel & Fleet SVG Trend Chart (Pointer + Keyboard Scrubbing) ---- */
  function wheelTempInPoint(pt, wheelCode) {
    if (wheelCode && Array.isArray(pt.wheels)) {
      const found = pt.wheels.find((w) => w.w === wheelCode);
      if (found && !found.open && found.c !== undefined && found.c !== null) return Number(found.c);
    }
    return pt.max_temp_c !== null && pt.max_temp_c !== undefined ? Number(pt.max_temp_c) : null;
  }

  function renderTrendChart(history) {
    const stage = $("chart-stage");
    stage.replaceChildren();

    const wheelCode = state.selectedWheel || "";
    $("leg-wheel-label").textContent = wheelCode ? `Колесо ${wheelCode} (°C)` : "Макс. колесо (°C)";

    const pts = (history || []).filter((h) => h.max_temp_c !== null && h.max_temp_c !== undefined);
    if (pts.length < 2) {
      stage.appendChild(el("p", "empty-desc", "Недостатньо точок за обраний період (потрібно мінімум 2 пакети)."));
      $("chart-caption").textContent = "Спробуйте ширший період («Усі» або «24г»)";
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

    const wheelSeries = pts.map((p) => {
      const v = wheelTempInPoint(p, wheelCode);
      return v !== null ? v : Number(p.max_temp_c);
    });
    const maxSeries = pts.map((p) => Number(p.max_temp_c));

    const maxVal = Math.max(105, ...maxSeries, ...wheelSeries) + 5;
    const minVal = 0;

    const xOf = (i) => padL + (i / (pts.length - 1)) * innerW;
    const yOf = (val) => padT + innerH - ((val - minVal) / (maxVal - minVal)) * innerH;

    const svg = svgEl("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${W} ${H}`,
      tabindex: "0",
      role: "img",
      "aria-label": `Графік температури колеса ${wheelCode || "макс"}. Натисніть стрілки вліво або вправо для перегляду точок`,
    });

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

    const deltaPoints = pts.map((p, i) => `${xOf(i).toFixed(1)},${yOf(Number(p.max_delta_c || 0)).toFixed(1)}`).join(" ");
    const maxPoints = maxSeries.map((v, i) => `${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`).join(" ");
    const wheelPoints = wheelSeries.map((v, i) => `${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`).join(" ");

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
        points: maxPoints,
        fill: "none",
        stroke: "var(--text-muted)",
        "stroke-opacity": "0.65",
        "stroke-width": 1.6,
        "stroke-dasharray": "4 3",
        "stroke-linejoin": "round",
      })
    );
    svg.appendChild(
      svgEl("polyline", {
        points: wheelPoints,
        fill: "none",
        stroke: "var(--accent-text)",
        "stroke-width": 2.5,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      })
    );

    pts.forEach((p, i) => {
      const sev = Number(p.severity || 0);
      if (sev >= 2 || i === pts.length - 1) {
        svg.appendChild(
          svgEl("circle", {
            cx: xOf(i),
            cy: yOf(wheelSeries[i]),
            r: sev >= 2 ? 4.5 : 3.5,
            fill: sev >= 3 ? "var(--danger)" : sev === 2 ? "var(--warn)" : "var(--accent-text)",
            stroke: "var(--surface)",
            "stroke-width": 1.5,
          })
        );
      }
    });

    const hoverLine = svgEl("line", {
      x1: padL,
      x2: padL,
      y1: padT,
      y2: padT + innerH,
      stroke: "var(--accent-text)",
      "stroke-width": 1,
      "stroke-dasharray": "2 2",
      opacity: "0",
    });
    const hoverDot = svgEl("circle", {
      cx: padL,
      cy: padT,
      r: 4.5,
      fill: "var(--accent-text)",
      stroke: "var(--surface)",
      "stroke-width": 1.5,
      opacity: "0",
    });
    svg.appendChild(hoverLine);
    svg.appendChild(hoverDot);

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

    const lastIdx = pts.length - 1;
    let activeIdx = lastIdx;
    const defaultCaption =
      `Показано ${pts.length} знімків · ${wheelCode || "Макс."}: ${wheelSeries[lastIdx].toFixed(1)}°C, макс. парку ${maxSeries[lastIdx].toFixed(1)}°C, Δ +${Number(pts[lastIdx].max_delta_c || 0).toFixed(1)}°C`;
    $("chart-caption").textContent = defaultCaption;

    function highlightPoint(idx) {
      activeIdx = Math.max(0, Math.min(pts.length - 1, idx));
      const px = xOf(activeIdx);
      const py = yOf(wheelSeries[activeIdx]);
      hoverLine.setAttribute("x1", px.toFixed(1));
      hoverLine.setAttribute("x2", px.toFixed(1));
      hoverLine.setAttribute("opacity", "0.75");
      hoverDot.setAttribute("cx", px.toFixed(1));
      hoverDot.setAttribute("cy", py.toFixed(1));
      hoverDot.setAttribute("opacity", "1");

      const p = pts[activeIdx];
      const kmhTxt = p.kmh !== null && p.kmh !== undefined ? ` · ${p.kmh} км/год` : "";
      $("chart-caption").textContent =
        `${formatShortTime(p.ts_utc)} UTC · ${wheelCode || "Колесо"}: ${wheelSeries[activeIdx].toFixed(1)}°C · Макс: ${maxSeries[activeIdx].toFixed(1)}°C · Δ +${Number(p.max_delta_c || 0).toFixed(1)}°C${kmhTxt}`;
    }

    function clearHighlight() {
      hoverLine.setAttribute("opacity", "0");
      hoverDot.setAttribute("opacity", "0");
      $("chart-caption").textContent = defaultCaption;
    }

    svg.addEventListener("pointermove", (ev) => {
      const rect = svg.getBoundingClientRect();
      if (rect.width <= 0) return;
      const svgX = ((ev.clientX - rect.left) / rect.width) * W;
      const ratio = Math.max(0, Math.min(1, (svgX - padL) / innerW));
      highlightPoint(Math.round(ratio * (pts.length - 1)));
    });
    svg.addEventListener("pointerleave", clearHighlight);
    svg.addEventListener("blur", clearHighlight);
    svg.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        highlightPoint(activeIdx - 1);
      } else if (ev.key === "ArrowRight") {
        ev.preventDefault();
        highlightPoint(activeIdx + 1);
      } else if (ev.key === "Home") {
        ev.preventDefault();
        highlightPoint(0);
      } else if (ev.key === "End") {
        ev.preventDefault();
        highlightPoint(pts.length - 1);
      }
    });

    stage.appendChild(svg);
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
      } else if (a.muted) {
        title.appendChild(el("span", "ti-badge st-yellow", MUTED_TEXT));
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

      if (a.severity >= 2 && a.type !== "trailer_changed") {
        const actions = el("div", "ar-actions");
        for (const opt of ML_LABELS) {
          const b = el("button", "lbl-btn" + (a.mechanic_label === opt.key ? " is-chosen" : ""), opt.text);
          b.type = "button";
          b.setAttribute("aria-pressed", a.mechanic_label === opt.key ? "true" : "false");
          b.addEventListener("click", async () => {
            b.disabled = true;
            try {
              await apiPost("/api/alerts/" + a.id + "/label", { label: opt.key });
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

  function showRevealedKey(devId, rawKey) {
    $("reveal-dev-id").textContent = devId;
    $("reveal-key-value").textContent = rawKey;
    $("new-key-callout").hidden = false;
  }

  /* Two-click inline confirmation prevents accidental key rotation / deletion */
  function armConfirm(key, onConfirmed) {
    if (state.pendingConfirmKey === key) {
      state.pendingConfirmKey = null;
      if (state.confirmTimer) window.clearTimeout(state.confirmTimer);
      onConfirmed();
      return;
    }
    state.pendingConfirmKey = key;
    renderFleetAdminPanel();
    if (state.confirmTimer) window.clearTimeout(state.confirmTimer);
    state.confirmTimer = window.setTimeout(() => {
      state.pendingConfirmKey = null;
      renderFleetAdminPanel();
    }, 4500);
  }

  function renderFleetAdminPanel() {
    const tbody = $("devices-tbody");
    tbody.replaceChildren();
    const devices = state.devices || [];

    if (devices.length === 0) {
      const tr = el("tr");
      const td = el("td", "", "Зареєстрованих плат ще немає.");
      td.colSpan = 4;
      tr.appendChild(td);
      tbody.appendChild(tr);
    } else {
      for (const d of devices) {
        const tr = el("tr");

        const tdName = el("td");
        tdName.appendChild(el("div", "font-mono", d.dev_id));
        const sub = (d.label ? d.label + " · " : "") + d.fleet_name + (d.enabled ? "" : " (вимкнено)");
        tdName.appendChild(el("div", "ota-meta", sub));
        tr.appendChild(tdName);

        const tdFw = el("td", "font-mono tabular-nums");
        tdFw.textContent = d.fw ? "v" + d.fw : "немає пакетів";
        tr.appendChild(tdFw);

        const tdKey = el("td", "font-mono key-cell");
        tdKey.textContent = "••••" + (d.key_hint || "****");
        tr.appendChild(tdKey);

        const tdAct = el("td");
        const actWrap = el("div", "row-actions");

        const rotKey = "rot:" + d.dev_id;
        const rotArmed = state.pendingConfirmKey === rotKey;
        const rotBtn = el("button", "btn btn-sm " + (rotArmed ? "btn-primary" : "btn-secondary"), rotArmed ? "Підтвердити ключ?" : "Новий ключ");
        rotBtn.type = "button";
        rotBtn.addEventListener("click", () => {
          armConfirm(rotKey, async () => {
            try {
              const res = await apiPost("/api/devices/" + encodeURIComponent(d.dev_id) + "/rotate-key", {});
              showRevealedKey(d.dev_id, res.device_key);
              showToast("Ключ оновлено для " + d.dev_id);
              await refreshAll();
            } catch (err) {
              showToast("Помилка ротації: " + err.message);
            }
          });
        });
        actWrap.appendChild(rotBtn);

        const togBtn = el("button", "btn btn-sm btn-secondary", d.enabled ? "Вимкнути" : "Увімкнути");
        togBtn.type = "button";
        togBtn.addEventListener("click", async () => {
          try {
            await apiPatch("/api/devices/" + encodeURIComponent(d.dev_id), { enabled: !d.enabled });
            showToast((d.enabled ? "Вимкнено " : "Увімкнено ") + d.dev_id);
            await refreshAll();
          } catch (err) {
            showToast("Помилка оновлення: " + err.message);
          }
        });
        actWrap.appendChild(togBtn);

        const delKey = "del:" + d.dev_id;
        const delArmed = state.pendingConfirmKey === delKey;
        const delBtn = el("button", "btn btn-sm " + (delArmed ? "btn-primary" : "btn-danger-ghost"), delArmed ? "Підтвердити?" : "Видалити");
        delBtn.type = "button";
        delBtn.addEventListener("click", () => {
          armConfirm(delKey, async () => {
            try {
              await apiDelete("/api/devices/" + encodeURIComponent(d.dev_id));
              showToast("Борт видалено: " + d.dev_id);
              await refreshAll();
            } catch (err) {
              showToast("Помилка видалення: " + err.message);
            }
          });
        });
        actWrap.appendChild(delBtn);

        tdAct.appendChild(actWrap);
        tr.appendChild(tdAct);
        tbody.appendChild(tr);
      }
    }

    const statusEl = $("ota-active-status");
    statusEl.replaceChildren();
    if (state.activeOta) {
      statusEl.appendChild(
        document.createTextNode(
          `Активна роздача: v${state.activeOta.version} (${formatBytes(state.activeOta.size_bytes)}, завантажень: ${state.activeOta.download_count}) `
        )
      );
      if (!state.activeOta.sig) statusEl.appendChild(el("span", "ti-badge st-yellow", UNSIGNED_TEXT));
      const pauseBtn = el("button", "btn btn-sm btn-secondary", "Призупинити OTA");
      pauseBtn.type = "button";
      pauseBtn.addEventListener("click", async () => {
        try {
          await apiPost("/api/ota/deactivate", {});
          showToast("Роздачу OTA призупинено");
          await refreshAll();
        } catch (err) {
          showToast("Помилка OTA: " + err.message);
        }
      });
      statusEl.appendChild(pauseBtn);
    } else {
      statusEl.textContent = "Роздача OTA не активна — плати отримують fw: null.";
    }

    const otaList = $("ota-list");
    otaList.replaceChildren();
    const releases = state.otaReleases || [];
    if (releases.length === 0) {
      otaList.appendChild(el("p", "empty-desc", "Завантажених .bin прошивок поки немає."));
      return;
    }

    for (const rel of releases) {
      const box = el("div", "ota-item" + (rel.is_active ? " is-active" : ""));
      const info = el("div");
      const top = el("div");
      top.appendChild(el("span", "ota-ver", "v" + rel.version));
      if (rel.is_active) {
        top.appendChild(el("span", "ti-badge st-ok", "Активна"));
      }
      if (!rel.sig) {
        top.appendChild(el("span", "ti-badge st-yellow", UNSIGNED_TEXT));
      }
      info.appendChild(top);
      const meta =
        `${formatBytes(rel.size_bytes)} · SHA256 ${rel.sha256.slice(0, 12)}…` +
        (rel.sig ? ` · Підпис ${rel.sig.slice(0, 12)}…` : "") +
        ` · Завантажень: ${rel.download_count}` +
        (rel.notes ? " · " + rel.notes : "");
      info.appendChild(el("div", "ota-meta tabular-nums", meta));
      box.appendChild(info);

      if (!rel.is_active) {
        const actBtn = el("button", "btn btn-sm btn-secondary", "Активувати");
        actBtn.type = "button";
        actBtn.addEventListener("click", async () => {
          try {
            await apiPost("/api/ota/releases/" + encodeURIComponent(rel.version) + "/activate", {});
            showToast("Активовано OTA v" + rel.version + (rel.sig ? "" : ". " + UNSIGNED_TEXT));
            await refreshAll();
          } catch (err) {
            showToast("Помилка активації: " + err.message);
          }
        });
        box.appendChild(actBtn);
      }

      otaList.appendChild(box);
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
      log.appendChild(el("p", "empty-desc", "Сповіщень ще не надсилалося."));
    } else {
      for (const m of msgs) {
        const box = el("div", "tg-msg");
        box.appendChild(el("div", "tg-msg-meta", `${formatShortTime(m.ts_utc)} UTC · alert #${m.alert_id} · ${m.status}`));
        box.appendChild(document.createTextNode(m.text));
        log.appendChild(box);
      }
    }

    const tokenLocked = Boolean(f.admin_token_required);
    document.querySelectorAll(".fault-btn").forEach((btn) => {
      const active = btn.dataset.fault === f.fault_mode;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
      btn.disabled = tokenLocked;
    });
    if (tokenLocked) {
      $("fault-mode-desc").textContent =
        "Керування режимом збоїв захищено TECHBIT_ADMIN_TOKEN — перемикайте через API-заголовок X-Admin-Token.";
    }
  }

  function renderAll() {
    renderControls();
    renderFleetList();

    if (state.vehicleDetail && state.vehicleDetail.vehicle) {
      $("vehicle-empty").hidden = true;
      $("vehicle-content").hidden = false;
      renderVehicleHeader(state.vehicleDetail.vehicle);
      renderSchematic(state.vehicleDetail.vehicle, null);
      renderTrendChart(state.vehicleDetail.history);
      renderHitchHistory(state.vehicleDetail.hitch_history);
    } else {
      $("vehicle-empty").hidden = false;
      $("vehicle-content").hidden = true;
      $("critical-banner").hidden = true;
      renderHitchHistory([]);
    }

    renderAlerts();
    renderFleetAdminPanel();
    renderOpsPanel();

    if (state.activeTab === "map" && state.map) {
      state.map.setData(
        (state.fleet && state.fleet.vehicles) || [],
        state.selectedDev,
        (state.vehicleDetail && state.vehicleDetail.history) || []
      );
    }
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

    for (const evName of ["fleet_update", "alert_labeled", "fault_mode", "devices_updated", "ota_updated"]) {
      es.addEventListener(evName, () => scheduleRefresh());
    }

    es.onerror = async () => {
      pill.classList.remove("is-live");
      txt.textContent = "Перепідключення...";
      if (state.authEnabled) {
        try {
          const me = await apiGet("/api/auth/me");
          if (me.auth_enabled && !me.authenticated) {
            enterLoginGate();
          }
        } catch (_e) {
          /* ignore network blip */
        }
      }
    };
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const res = String(reader.result || "");
        const idx = res.indexOf(",");
        resolve(idx >= 0 ? res.slice(idx + 1) : res);
      };
      reader.onerror = () => reject(new Error("Не вдалося прочитати файл"));
      reader.readAsDataURL(file);
    });
  }

  /* ---- Event Wiring ---- */
  function bindEvents() {
    $("login-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const errEl = $("login-error");
      const passInput = $("login-pass");
      errEl.hidden = true;
      passInput.removeAttribute("aria-invalid");
      passInput.removeAttribute("aria-describedby");
      const btn = $("login-submit");
      btn.disabled = true;
      try {
        const res = await apiPost("/api/auth/login", {
          username: $("login-user").value.trim(),
          password: passInput.value,
        });
        state.user = res.user;
        enterConsole(true);
      } catch (err) {
        errEl.textContent =
          err.message === "too_many_attempts"
            ? "Забагато невдалих спроб. Зачекайте 1 хвилину."
            : "Невірний логін або пароль.";
        errEl.hidden = false;
        passInput.setAttribute("aria-invalid", "true");
        passInput.setAttribute("aria-describedby", "login-error");
        passInput.focus();
      } finally {
        btn.disabled = false;
      }
    });

    $("logout-btn").addEventListener("click", async () => {
      try {
        await apiPost("/api/auth/logout", {});
      } catch (_e) {
        /* ignore */
      }
      enterLoginGate();
    });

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

    document.querySelectorAll(".range-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const hrs = Number(btn.dataset.hours || 0);
        if (hrs === state.historyHours) return;
        state.historyHours = hrs;
        document.querySelectorAll(".range-btn").forEach((b) => {
          const active = Number(b.dataset.hours || 0) === hrs;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        if (state.selectedDev) {
          const reqSeq = ++state.selectSeq;
          try {
            const detail = await loadVehicleDetail(state.selectedDev);
            if (reqSeq !== state.selectSeq) return;
            state.vehicleDetail = detail;
            renderTrendChart(state.vehicleDetail.history);
          } catch (err) {
            if (!(err instanceof AuthError)) showToast("Помилка періоду: " + err.message);
          }
        }
      });
    });

    // Roving-tabindex ARIA Tablist keyboard navigation
    const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));
    tabBtns.forEach((btn, idx) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab, false));
      btn.addEventListener("keydown", (ev) => {
        if (ev.key === "ArrowRight") {
          ev.preventDefault();
          const next = tabBtns[(idx + 1) % tabBtns.length];
          switchTab(next.dataset.tab, true);
        } else if (ev.key === "ArrowLeft") {
          ev.preventDefault();
          const prev = tabBtns[(idx - 1 + tabBtns.length) % tabBtns.length];
          switchTab(prev.dataset.tab, true);
        } else if (ev.key === "Home") {
          ev.preventDefault();
          switchTab(tabBtns[0].dataset.tab, true);
        } else if (ev.key === "End") {
          ev.preventDefault();
          switchTab(tabBtns[tabBtns.length - 1].dataset.tab, true);
        }
      });
    });

    document.querySelectorAll(".scope-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.alertScope = btn.dataset.alertScope || "all";
        document.querySelectorAll(".scope-btn").forEach((b) => {
          const active = b.dataset.alertScope === state.alertScope;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        renderAlerts();
      });
    });

    function triggerExport(fmt) {
      const labeledOnly = $("export-labeled-only").checked ? "1" : "0";
      const url = `/api/export/ml?format=${encodeURIComponent(fmt)}&labeled_only=${labeledOnly}`;
      const a = document.createElement("a");
      a.href = url;
      a.download = "";
      document.body.appendChild(a);
      a.click();
      a.remove();
      showToast(`Експорт ${fmt.toUpperCase()} запущено`);
    }
    $("export-csv-btn").addEventListener("click", () => triggerExport("csv"));
    $("export-jsonl-btn").addEventListener("click", () => triggerExport("jsonl"));

    $("add-device-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const devId = $("new-dev-id").value.trim();
      const fleet = $("new-dev-fleet").value.trim();
      const label = $("new-dev-label").value.trim();
      try {
        const res = await apiPost("/api/devices", { dev_id: devId, fleet_name: fleet, label });
        $("new-dev-id").value = "";
        $("new-dev-label").value = "";
        showRevealedKey(res.device.dev_id, res.device_key);
        showToast("Борт зареєстровано: " + res.device.dev_id);
        await refreshAll();
      } catch (err) {
        showToast("Помилка реєстрації: " + err.message);
      }
    });

    $("key-reveal-close").addEventListener("click", () => {
      $("new-key-callout").hidden = true;
      $("reveal-key-value").textContent = "";
    });

    $("copy-key-btn").addEventListener("click", async () => {
      const secret = $("reveal-key-value").textContent || "";
      if (!secret) return;
      try {
        await navigator.clipboard.writeText(secret);
        showToast("Ключ скопійовано в буфер");
      } catch (_e) {
        showToast("Виділіть і скопіюйте ключ вручну");
      }
    });

    $("ota-upload-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fileInput = $("ota-file");
      const file = fileInput.files && fileInput.files[0];
      if (!file) {
        showToast("Оберіть .bin файл прошивки");
        return;
      }
      if (file.size > MAX_OTA_BYTES) {
        showToast("Файл перевищує ліміт 4 МБ");
        return;
      }
      const btn = $("ota-upload-btn");
      btn.disabled = true;
      try {
        const data_b64 = await fileToBase64(file);
        const res = await apiPost("/api/ota/releases", {
          version: $("ota-version").value.trim(),
          notes: $("ota-notes").value.trim(),
          sig: $("ota-sig").value.trim(),
          activate: $("ota-activate").checked,
          data_b64,
        });
        $("ota-version").value = "";
        $("ota-notes").value = "";
        $("ota-sig").value = "";
        fileInput.value = "";
        showToast("Завантажено OTA v" + res.release.version + (res.release.sig ? "" : ". " + UNSIGNED_TEXT));
        await refreshAll();
      } catch (err) {
        showToast("Помилка OTA: " + err.message);
      } finally {
        btn.disabled = false;
      }
    });

    // Demo popover menu with full ARIA keyboard navigation
    const demoBtn = $("demo-menu-btn");
    const demoPop = $("demo-popover");
    const menuItems = Array.from(demoPop.querySelectorAll('[role="menuitem"]'));

    demoBtn.addEventListener("click", () => {
      const open = demoPop.hidden;
      demoPop.hidden = !open;
      demoBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (open && menuItems.length > 0) menuItems[0].focus();
    });

    demoPop.addEventListener("keydown", (ev) => {
      const curIdx = menuItems.indexOf(document.activeElement);
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        menuItems[(curIdx + 1) % menuItems.length].focus();
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        menuItems[(curIdx - 1 + menuItems.length) % menuItems.length].focus();
      } else if (ev.key === "Home") {
        ev.preventDefault();
        menuItems[0].focus();
      } else if (ev.key === "End") {
        ev.preventDefault();
        menuItems[menuItems.length - 1].focus();
      }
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

    menuItems.forEach((btn) => {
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

  const hashMatch = /^#vehicle=([A-Za-z0-9_-]{3,24})$/.exec(window.location.hash || "");
  if (hashMatch) {
    state.selectedDev = hashMatch[1];
  }

  initTheme();
  bindEvents();
  bootAuth();
})();
