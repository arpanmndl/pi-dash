/* PI//COMMAND 1.2 front end. No framework, no external requests.
   Data reaches the page only through textContent and attributes (never innerHTML), so a log line or a
   container name can't inject markup. The only markup built from strings is our own pixel icons. */
"use strict";
(() => {
  const SVGNS = "http://www.w3.org/2000/svg";
  const $ = (sel, root = document) => root.querySelector(sel);
  const main = $("#main");

  function viewOnly(me) {
    return me.via === "password"
      ? "View only: the password login can look but not change things (PUBLIC_CAN_ACT=1 in .env turns that on)."
      : `View only: ${me.login || "this login"} is not in ALLOWED_LOGINS.`;
  }
  async function signOut() {
    try { await fetch("/api/logout", { method: "POST", credentials: "same-origin", headers: { "X-Pi-Dash": "1" } }); } catch (e) { /* the cookie also expires by itself */ }
    location.replace("/");
  }

  function h(tag, attrs, ...kids) {
    const svg = tag.startsWith("svg:");
    const el = svg ? document.createElementNS(SVGNS, tag.slice(4)) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "text") el.textContent = v;
      else if (k === "style") Object.assign(el.style, v);
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(3)) {
      if (kid == null || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  // ------------------------------------------------------------------ preferences
  const pref = {
    get(k, d) { try { const v = localStorage.getItem("pidash-" + k); return v == null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("pidash-" + k, v); } catch (e) { /* private mode */ } },
  };
  const calm = () => document.documentElement.classList.contains("calm") ||
    (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);

  // ------------------------------------------------------------------ pixel icons (10 x 10)
  const BITMAPS = {
    prompt: ["..........", ".#........", "..#.......", "...#......", "....#.....", "...#......", "..#.......", ".#...####.", "..........", ".........."],
    home: ["....##....", "...####...", "..######..", ".########.", "##########", ".#......#.", ".#..##..#.", ".#..##..#.", ".#..##..#.", ".########."],
    chip: [".#.#..#.#.", "##########", "#........#", "##.####.##", "#..#..#..#", "#..#..#..#", "##.####.##", "#........#", "##########", ".#.#..#.#."],
    boxes: ["..........", "...####...", "...#..#...", "...####...", "..........", "####..####", "#..#..#..#", "#..#..#..#", "####..####", ".........."],
    pulse: ["..........", "...#......", "...#......", "..#.#.....", "..#.#.....", "##...#.###", ".....#.#..", "......#...", "......#...", ".........."],
    bell: ["....##....", "...####...", "..######..", "..######..", "..######..", ".########.", "##########", "..........", "....##....", ".........."],
    gear: ["....##....", ".#.####.#.", ".########.", "..##..##..", "###....###", "###....###", "..##..##..", ".########.", ".#.####.#.", "....##...."],
    sun: ["....##....", ".#......#.", "...####...", "..######..", "#.######.#", "#.######.#", "..######..", "...####...", ".#......#.", "....##...."],
    moon: ["...####...", "..###.....", ".###......", ".##.......", ".##.......", ".##.......", ".###....#.", "..######..", "...####...", ".........."],
    pause: ["..........", ".###..###.", ".###..###.", ".###..###.", ".###..###.", ".###..###.", ".###..###.", ".###..###.", ".###..###.", ".........."],
    play: ["..........", "..#.......", "..##......", "..###.....", "..####....", "..####....", "..###.....", "..##......", "..#.......", ".........."],
    check: ["..........", ".........#", "........##", ".......##.", "#.....##..", "##...##...", ".##.##....", "..###.....", "...#......", ".........."],
    warn: ["....##....", "...####...", "...#..#...", "..##..##..", "..##..##..", ".###..###.", ".########.", "####..####", "##########", ".........."],
    cross: ["..........", ".##....##.", ".###..###.", "..######..", "...####...", "...####...", "..######..", ".###..###.", ".##....##.", ".........."],
    info: [".########.", "##########", "####..####", "##########", "###...####", "####..####", "####..####", "###....###", "##########", ".########."],
    stop: ["..........", ".########.", ".########.", ".########.", ".########.", ".########.", ".########.", ".########.", ".########.", ".........."],
    ring: ["..........", "...####...", "..#....#..", ".#......#.", ".#......#.", ".#......#.", ".#......#.", "..#....#..", "...####...", ".........."],
    help: ["..######..", ".##....##.", ".##....##.", "......##..", ".....##...", "....##....", "....##....", "..........", "....##....", "....##...."],
    power: ["....##....", ".#..##..#.", "#...##...#", "#...##...#", "#........#", "#........#", "#........#", ".#......#.", "..######..", ".........."],
    restart: ["...####.#.", "..#....##.", ".#....###.", ".#........", ".#........", ".#......#.", ".#......#.", "..#....#..", "...####...", ".........."],
    arrow: ["..........", "......#...", "......##..", "#########.", "##########", "#########.", "......##..", "......#...", "..........", ".........."],
    search: [".####.....", "#....#....", "#....#....", "#....#....", "#....#....", ".####.....", ".....##...", "......##..", ".......##.", "........##"],
    thermo: ["....##....", "...#..#...", "...#..#...", "...#..#...", "...####...", "...####...", "..######..", "..######..", "...####...", ".........."],
    mem: ["..........", "..........", "##########", "#.##.##.##", "#.##.##.##", "##########", "#.#.#.#.#.", "..........", "..........", ".........."],
    disk: ["..........", ".########.", "#........#", "#........#", "#........#", "##########", "#.....##.#", "##########", "..........", ".........."],
    net: ["..#.......", ".###......", "#.#.#.....", "..#.......", "..#....#..", "..#....#..", "..#....#..", ".....#.#.#", "......###.", ".......#.."],
    clock: ["..######..", ".#......#.", "#....#...#", "#....#...#", "#....###.#", "#........#", "#........#", ".#......#.", "..######..", ".........."],
    lock: ["...####...", "..#....#..", "..#....#..", ".########.", ".###..###.", ".###..###.", ".####.###.", ".########.", ".########.", ".........."],
  };
  const PATHS = {};
  for (const [name, rows] of Object.entries(BITMAPS)) {
    let d = "";
    rows.forEach((row, y) => {
      let x = 0;
      while (x < row.length) {
        if (row[x] !== "#") { x++; continue; }
        let w = 0; while (row[x + w] === "#") w++;
        d += `M${x} ${y}h${w}v1h${-w}z`; x += w;
      }
    });
    PATHS[name] = d;
  }
  function px(name, cls = "") {
    const span = h("span", { class: `px-icon ${cls}`, "aria-hidden": "true" });
    span.append(h("svg:svg", { viewBox: "0 0 10 10" }, h("svg:path", { d: PATHS[name] || PATHS.ring })));
    span.dataset.icon = name;
    return span;
  }
  function setIcon(span, name) {
    if (span.dataset.icon === name && span.firstChild) return;
    span.replaceChildren(h("svg:svg", { viewBox: "0 0 10 10" }, h("svg:path", { d: PATHS[name] || PATHS.ring })));
    span.dataset.icon = name;
  }
  document.querySelectorAll(".px-icon[data-icon]").forEach((s) => setIcon(s, s.dataset.icon));

  // ------------------------------------------------------------------ formatting
  const fmt = {
    pct: (v) => (v == null ? "–" : v < 10 ? v.toFixed(1) : Math.round(v).toString()),
    bytes(b, d = 1) {
      if (b == null) return "–";
      const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0;
      while (Math.abs(b) >= 1024 && i < u.length - 1) { b /= 1024; i++; }
      return (i === 0 ? Math.round(b) : b.toFixed(b < 10 ? d : 0)) + " " + u[i];
    },
    rate: (b) => fmt.bytes(b) + "/s",
    temp: (v) => (v == null ? "–" : v.toFixed(1)),
    ms: (v) => (v == null ? "–" : v < 1 ? "<1 ms" : v >= 1000 ? (v / 1000).toFixed(1) + " s" : Math.round(v) + " ms"),
    dur(s) {
      if (s == null) return "–";
      const d = Math.floor(s / 86400), hr = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
      return d ? `${d}d ${String(hr).padStart(2, "0")}h` : hr ? `${hr}h ${String(m).padStart(2, "0")}m` : `${m}m`;
    },
    clock: (ms) => new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }),
    when: (ms) => new Date(ms).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }),
    ago(ms) {
      const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
      return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)}m ago` : s < 86400 ? `${Math.round(s / 3600)}h ago` : `${Math.round(s / 86400)}d ago`;
    },
  };

  function tween(el, to, f) {
    if (to == null || Number.isNaN(to)) { el.textContent = "–"; el._v = null; return; }
    const from = el._v == null ? to : el._v;
    el._v = to;
    cancelAnimationFrame(el._raf);
    if (calm() || from === to || document.hidden) { el.textContent = f(to); return; }
    const t0 = performance.now();
    const step = (t) => {
      const p = Math.min(1, (t - t0) / 600), e = 1 - Math.pow(1 - p, 3);
      el.textContent = f(from + (to - from) * e);
      if (p < 1) el._raf = requestAnimationFrame(step);
    };
    el._raf = requestAnimationFrame(step);
  }

  // ------------------------------------------------------------------ status levels
  const LV = {
    ok: { icon: "check", word: "OK", rank: 0 },
    info: { icon: "info", word: "Info", rank: 1 },
    idle: { icon: "ring", word: "Waiting", rank: 0 },
    pause: { icon: "stop", word: "Stopped", rank: 1 },
    warn: { icon: "warn", word: "Near limit", rank: 3 },
    crit: { icon: "cross", word: "Failing", rank: 4 },
  };
  const worst = (...lvs) => lvs.flat().reduce((a, b) => (LV[b] && LV[b].rank > LV[a].rank ? b : a), "ok");
  const metricLv = (v, pair) => (v == null || !pair ? "idle" : v >= pair[1] ? "crit" : v >= pair[0] ? "warn" : "ok");
  const levels = () => (App.snap && App.snap.levels) || { cpu: [72, 90], mem: [77, 90], temp: [65, 75], disk: [75, 85], slow_ms: 1000 };

  function containerLv(c) {
    if (c.state === "running") {
      if (c.health === "unhealthy") return ["crit", "Unhealthy"];
      const memPct = c.mem_limit ? (c.mem / c.mem_limit) * 100 : 0;
      if (memPct >= 95) return ["crit", "Memory full"];
      if (memPct >= 80) return ["warn", "Memory high"];
      if (c.health === "starting") return ["info", "Starting"];
      return ["ok", c.health === "healthy" ? "Healthy" : "Running"];
    }
    if (c.state === "restarting") return ["warn", "Restarting"];
    if (c.state === "paused") return ["pause", "Paused"];
    if (c.state === "created") return ["idle", "Created"];
    if (c.state === "exited") {
      const code = c.exit_code;
      return code == null || [0, 137, 143].includes(code) ? ["pause", "Stopped"] : ["crit", `Crashed (exit ${code})`];
    }
    if (c.state === "dead") return ["crit", "Dead"];
    return ["info", c.state || "unknown"];
  }
  function serviceLv(s) {
    if (s.ok == null) return ["idle", "Waiting"];
    if (!s.ok) return ["crit", "Down"];
    if (s.ms != null && s.ms >= levels().slow_ms) return ["warn", "Slow"];
    return ["ok", "Up"];
  }
  function hostItems(d) {
    const hst = d.host, L = levels(), out = [];
    if (!hst) return out;
    const add = (key, lv, text, href, tip) => { if (lv === "warn" || lv === "crit") out.push({ key, lv, text, href, tip }); };
    add("cpu", metricLv(hst.cpu, L.cpu), `CPU ${fmt.pct(hst.cpu)}%`, "#/system/cpu", `Amber from ${L.cpu[0]}%, red from ${L.cpu[1]}%`);
    add("mem", metricLv(hst.mem.pct, L.mem), `Memory ${fmt.pct(hst.mem.pct)}%`, "#/system/mem", `Amber from ${L.mem[0]}%, red from ${L.mem[1]}%`);
    add("temp", metricLv(hst.temp, L.temp), `Temperature ${fmt.temp(hst.temp)} °C`, "#/system/temp", `Amber from ${L.temp[0]} °C, red from ${L.temp[1]} °C`);
    add("disk", metricLv(hst.disk.pct, L.disk), `Disk ${fmt.pct(hst.disk.pct)}% full`, "#/system/disk", `Amber from ${L.disk[0]}%, red from ${L.disk[1]}%`);
    const th = hst.throttle;
    if (th && !th.ok) add("throttle", "crit", th.active[0] || "Throttled now", "#/system/temp", "The Pi is slowing itself down right now. Under-voltage means the power supply or cable is too weak.");
    else if (th && th.active.length) add("throttle", "warn", "Throttled since boot", "#/system/temp", `Since boot: ${th.active.join(", ")}`);
    return out;
  }
  function attention(d) {
    const items = [];
    if (!d.docker.ok) items.push({ lv: "crit", text: "Docker can't be read", href: "#/containers", tip: d.docker.error || "" });
    for (const a of d.alerts || []) items.push({ lv: "crit", text: a.msg, href: "#/alerts", tip: `${a.label}, since ${fmt.when(a.since)}` });
    for (const s of d.services) {
      const [lv, word] = serviceLv(s);
      if (lv === "crit" && !(d.alerts || []).some((a) => a.msg.includes(s.name))) items.push({ lv, text: `${s.name}: ${word.toLowerCase()}`, href: "#/services", tip: s.detail });
      if (lv === "warn") items.push({ lv, text: `${s.name}: slow (${fmt.ms(s.ms)})`, href: "#/services", tip: `Answered, but slower than ${fmt.ms(levels().slow_ms)}` });
    }
    for (const c of d.containers) {
      const [lv, word] = containerLv(c);
      if (lv === "crit" || lv === "warn") items.push({ lv, text: `${c.name}: ${word.toLowerCase()}`, href: `#/c/${encodeURIComponent(c.name)}`, tip: c.status });
    }
    items.push(...hostItems(d));
    return items.sort((a, b) => LV[b.lv].rank - LV[a.lv].rank);
  }

  function tag(lv, word, { solid = false, tip } = {}) {
    const ic = px(LV[lv].icon), w = h("span", { text: word || LV[lv].word });
    const el = h("span", { class: `tag s-${lv} ${solid ? "solid" : ""}`, "data-tip": tip || null }, ic, w);
    el.dataset.lv = lv;
    el.set = (nlv, nword, ntip) => {
      if (el.dataset.lv !== nlv) {
        el.className = `tag s-${nlv} ${solid ? "solid" : ""}`;
        setIcon(ic, LV[nlv].icon);
        if (el.dataset.lv && !calm()) { el.classList.remove("changed"); void el.offsetWidth; el.classList.add("changed"); }
        el.dataset.lv = nlv;
      }
      w.textContent = nword || LV[nlv].word;
      if (ntip !== undefined) { if (ntip) el.setAttribute("data-tip", ntip); else el.removeAttribute("data-tip"); }
    };
    return el;
  }
  const setLv = (el, lv) => { for (const k of Object.keys(LV)) el.classList.toggle(`s-${k}`, k === lv); };

  // ------------------------------------------------------------------ tooltips (comfortable delay, never on a quick pass)
  const Tip = (() => {
    const el = $("#tip"); let timer = 0, cur = null, hideTimer = 0;
    const DELAY = 480;
    function place(t) {
      const r = t.getBoundingClientRect(), w = el.offsetWidth, ht = el.offsetHeight;
      let top = r.top - ht - 10, below = false;
      if (top < 8) { top = r.bottom + 10; below = true; }
      const left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8);
      el.style.left = `${Math.round(left)}px`; el.style.top = `${Math.round(top)}px`;
      el.classList.toggle("below", below);
    }
    function show(t) {
      const text = t.getAttribute("data-tip");
      if (!text || !t.isConnected) return;
      cur = t; el.textContent = text; el.hidden = false; place(t);
      requestAnimationFrame(() => el.classList.add("show"));
    }
    function hide() {
      clearTimeout(timer); clearTimeout(hideTimer); cur = null; el.classList.remove("show");
      hideTimer = setTimeout(() => { if (!cur) el.hidden = true; }, 160);
    }
    function schedule(t, delay) { clearTimeout(timer); timer = setTimeout(() => show(t), delay); }
    document.addEventListener("pointerover", (e) => {
      if (e.pointerType === "touch") return;
      const t = e.target.closest("[data-tip]");
      if (t === cur) return;
      if (cur || timer) hide();
      if (t) schedule(t, cur ? 120 : DELAY);
    });
    document.addEventListener("pointerout", (e) => {
      const t = e.target.closest("[data-tip]");
      if (t && !t.contains(e.relatedTarget)) hide();
    });
    let press = 0;
    document.addEventListener("pointerdown", (e) => {
      hide();
      if (e.pointerType !== "touch") return;
      const t = e.target.closest("[data-tip]");
      if (t) press = setTimeout(() => show(t), 550); // long-press on a phone
    });
    const endPress = () => { clearTimeout(press); if (cur) setTimeout(hide, 1600); };
    document.addEventListener("pointerup", endPress); document.addEventListener("pointercancel", endPress);
    const keyboardFocus = (el) => { try { return el.matches(":focus-visible"); } catch (e) { return false; } };
    document.addEventListener("focusin", (e) => { const t = e.target.closest("[data-tip]"); if (t && keyboardFocus(e.target)) schedule(t, 650); });
    document.addEventListener("focusout", hide);
    window.addEventListener("scroll", hide, { passive: true, capture: true });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
    return { hide };
  })();

  // ------------------------------------------------------------------ toasts
  function toast(msg, lv = "ok", ms = 3800) {
    const t = h("div", { class: `toast s-${lv}` }, px(LV[lv].icon), h("span", { text: msg }));
    t.style.setProperty("--c", `var(--${lv === "pause" ? "pause" : lv})`);
    $("#toasts").append(t);
    setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), calm() ? 0 : 220); }, ms);
  }

  // ------------------------------------------------------------------ data
  const App = { snap: null, me: null, live: pref.get("live", "1") === "1", es: null, poll: null, view: null,
    lastSnapAt: 0, fails: 0, reboot: null, rings: {}, events: [], hiddenTimer: 0 };
  const RING = 150;
  const ringPush = (k, v) => { const r = (App.rings[k] = App.rings[k] || []); r.push(v); if (r.length > RING) r.shift(); };

  async function api(path, opts = {}) {
    const headers = { "X-Pi-Dash": "1", ...(opts.body ? { "Content-Type": "application/json" } : {}) };
    const r = await fetch(path, { credentials: "same-origin", cache: "no-store", ...opts, headers });
    let body = null;
    try { body = await r.json(); } catch (e) { /* not json */ }
    if (r.status === 401) { location.replace("/"); } // the password session ended: show the sign-in page
    if (!r.ok) throw new Error((body && (body.error || body.detail)) || `HTTP ${r.status}`);
    return body;
  }

  // One stream for every view. When the tab is hidden for a while, the stream closes and the Pi slows down.
  function connect() {
    disconnect();
    if (!App.live || document.hidden) return;
    if (!window.EventSource || App.fails > 3) { startPolling(); return; }
    const es = new EventSource("/api/stream");
    es.addEventListener("snap", (e) => { App.fails = 0; onSnap(JSON.parse(e.data)); });
    es.onerror = () => { App.fails++; if (App.fails > 3) { es.close(); App.es = null; startPolling(); } };
    App.es = es;
  }
  function startPolling() {
    stopPolling();
    const since = Date.now();
    const tick = async () => {
      try {
        onSnap(await api("/api/snapshot"));
        if (window.EventSource && Date.now() - since > 30000) { App.fails = 0; connect(); } // try the stream again
      } catch (e) { /* offline banner shows it */ }
    };
    tick(); App.poll = setInterval(tick, 2500);
  }
  function stopPolling() { if (App.poll) clearInterval(App.poll); App.poll = null; }
  function disconnect() { if (App.es) App.es.close(); App.es = null; stopPolling(); }
  document.addEventListener("visibilitychange", () => {
    clearTimeout(App.hiddenTimer);
    if (document.hidden) App.hiddenTimer = setTimeout(disconnect, 10000);
    else if (App.live && !App.es && !App.poll) { App.fails = 0; App.lastSnapAt = Date.now(); connect(); }
  });

  function onSnap(d) {
    const prevUp = App.snap && App.snap.host ? App.snap.host.uptime : null;
    App.snap = d; App.lastSnapAt = Date.now();
    if (d.host) {
      const hst = d.host;
      ringPush("cpu", hst.cpu); ringPush("mem", hst.mem.pct); ringPush("temp", hst.temp);
      ringPush("disk", hst.disk.pct); ringPush("rx", hst.net_rx); ringPush("tx", hst.net_tx);
    }
    $("#offline").hidden = true;
    chrome(d);
    if (App.reboot && d.host && prevUp != null && d.host.uptime < prevUp) rebootDone(d.host.uptime);
    if (App.view && App.view.update) App.view.update(d);
    const lp = $("#livepill"); lp.classList.add("beat"); setTimeout(() => lp.classList.remove("beat"), 180);
  }

  async function seedRings() {
    const keys = ["cpu", "mem", "temp", "disk", "rx", "tx"];
    await Promise.all(keys.map(async (k) => {
      try {
        const r = await api(`/api/history?key=${k}&range=30m`);
        App.rings[k] = r.points.map((p) => p[1]).slice(-RING).concat(App.rings[k] || []).slice(-RING);
      } catch (e) { /* first run: nothing yet */ }
    }));
  }

  // ------------------------------------------------------------------ header
  function applyTheme(p) {
    const light = p === "light" || (p === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches);
    document.documentElement.setAttribute("data-theme", light ? "light" : "dark");
    const meta = document.querySelector('meta[name="theme-color"]'); if (meta) meta.setAttribute("content", light ? "#e7e1cf" : "#060908");
    const tb = $("#themebtn"); setIcon(tb.firstElementChild, light ? "moon" : "sun");
    tb.setAttribute("aria-label", light ? "Switch to dark mode" : "Switch to light mode");
    document.querySelectorAll('.seg[aria-label="Theme"] button').forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === p)));
  }
  function setLive(on) {
    App.live = on; pref.set("live", on ? "1" : "0");
    const b = $("#pausebtn"); setIcon(b.firstElementChild, on ? "pause" : "play");
    b.setAttribute("aria-pressed", String(!on)); b.setAttribute("aria-label", on ? "Pause live updates" : "Resume live updates");
    b.setAttribute("data-tip", on ? "Pause live updates (p)" : "Resume live updates (p)");
    $("#livepill").classList.toggle("paused", !on);
    if (on) { App.fails = 0; connect(); } else disconnect();
    document.querySelectorAll("[data-live-switch]").forEach((s) => s.setOn(on));
  }
  const STATUS = { ok: ["ONLINE", "ok", "check"], warn: ["DEGRADED", "warn", "warn"], crit: ["ISSUES", "crit", "cross"] };
  function overall(d) {
    const server = d.summary.status === "down" ? "crit" : d.summary.status === "warn" ? "warn" : "ok";
    const items = attention(d);
    return { lv: worst(server, items.map((i) => i.lv)), items };
  }
  function chrome(d) {
    const { lv, items } = overall(d);
    const st = STATUS[lv];
    const pill = $("#statuspill"); pill.className = `chip s-${st[1]}`; $("#statustext").textContent = st[0];
    setIcon(pill.firstElementChild, st[2]);
    pill.setAttribute("data-tip", items.length ? items.slice(0, 4).map((i) => `• ${i.text}`).join("\n") : "Everything is fine");
    const s = d.static || {};
    $("#hostline").textContent = `${s.name || "pi"} · ${s.model || ""} · up ${fmt.dur(d.host && d.host.uptime)}`;
    $("#demopill").hidden = !d.demo;
    // tab badges: a count, coloured by the worst item behind it
    const host = hostItems(d), svc = d.services.map((x) => serviceLv(x)[0]).filter((x) => x === "warn" || x === "crit");
    const cts = d.containers.map((c) => containerLv(c)[0]).filter((x) => x === "warn" || x === "crit");
    badge("system", host.length, worst(host.map((i) => i.lv)));
    badge("containers", cts.length, worst(cts));
    badge("services", svc.length, worst(svc));
    badge("alerts", (d.alerts || []).length, "crit");
  }
  function badge(key, n, lv) {
    const b = document.querySelector(`[data-badge="${key}"]`);
    if (!b) return;
    b.hidden = !n; b.textContent = n;
    b.style.setProperty("--c", `var(--${lv === "crit" ? "crit" : "warn"})`);
  }
  setInterval(() => {
    $("#clock").textContent = App.live ? fmt.clock(Date.now()) : "PAUSED";
    if (App.live && !document.hidden && App.lastSnapAt && Date.now() - App.lastSnapAt > 12000 && !App.reboot) {
      $("#offline").hidden = false;
      const pill = $("#statuspill"); pill.className = "chip s-crit"; $("#statustext").textContent = "OFFLINE"; setIcon(pill.firstElementChild, "cross");
    }
  }, 1000);

  // ------------------------------------------------------------------ shared widgets
  function card(title, icon, right, ...body) {
    return h("section", { class: "card" }, h("div", { class: "hd" }, h("span", { class: "t" }, icon ? px(icon) : null, title), right || ""), ...body);
  }
  function bar(thin = false) { return h("div", { class: `bar ${thin ? "thin" : ""}` }, h("i")); }
  function setBar(b, pct, lv) {
    b.firstChild.style.width = Math.max(0, Math.min(100, pct || 0)).toFixed(1) + "%";
    if (lv) setLv(b, lv);
  }
  function marks(b, pair, max = 100) {
    b.querySelectorAll(".mark").forEach((m) => m.remove());
    if (!pair) return;
    b.append(h("i", { class: "mark", style: { left: `${(pair[0] / max) * 100}%` } }), h("i", { class: "mark c", style: { left: `${Math.min(99.5, (pair[1] / max) * 100)}%` } }));
  }

  function sparkline() {
    const a = h("svg:path", { class: "a" }), l = h("svg:path", { class: "l" });
    const el = h("svg:svg", { class: "spark", viewBox: "0 0 100 36", preserveAspectRatio: "none", "aria-hidden": "true" }, a, l);
    return {
      el,
      set(vals, max) { // steps, like an old oscilloscope
        const pts = vals.filter((v) => v != null);
        if (pts.length < 2) { l.setAttribute("d", ""); a.setAttribute("d", ""); return; }
        let top = max; if (!top) { top = 1; for (const v of pts) if (v > top) top = v; top *= 1.15; }
        const step = 100 / pts.length, y = (v) => (34 - (Math.min(v, top) / top) * 31).toFixed(1);
        let d = `M0,${y(pts[0])}`;
        pts.forEach((v, i) => { d += `V${y(v)}H${((i + 1) * step).toFixed(2)}`; });
        l.setAttribute("d", d); a.setAttribute("d", `${d}V36H0Z`);
      },
    };
  }

  function chart({ series, fmtv, max, height = 150, limits }) {
    const W = 600, H = height;
    const grid = [0.25, 0.5, 0.75].map((f) => h("svg:line", { class: "g", x1: 0, x2: W, y1: H * f, y2: H * f }));
    const lim = [h("svg:line", { class: "lim", x1: 0, x2: W, visibility: "hidden" }), h("svg:line", { class: "lim c", x1: 0, x2: W, visibility: "hidden" })];
    const cross = h("svg:line", { class: "x", x1: 0, x2: 0, y1: 0, y2: H, visibility: "hidden" });
    const paths = series.map((sr) => ({ ...sr, a: h("svg:path", { class: "a" }), l: h("svg:path", { class: "l" }), pt: h("svg:circle", { class: "pt", r: 4, visibility: "hidden" }) }));
    const svg = h("svg:svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", height: H, role: "img", "aria-label": series.map((s) => s.label).join(" and ") + " chart" },
      grid, lim, paths.map((p) => h("svg:g", { class: p.cls }, p.a, p.l)), cross);
    const dots = h("svg:svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", height: H, style: { position: "absolute", left: 0, top: "18px", width: "100%", pointerEvents: "none", overflow: "visible" } },
      paths.map((p) => h("svg:g", { class: p.cls }, p.pt)));
    const top = h("span", { class: "lbl l-max" }), now = h("span", { class: "lbl l-now" }), tipEl = h("div", { class: "ctip" });
    const box = h("div", { class: "chartbox" }, svg, dots, top, now, tipEl);
    let data = series.map(() => []), t0 = 0, t1 = 1, ymax = 1;
    const yOf = (v) => H - (v / ymax) * (H - 8);
    function draw() {
      let any = false; t0 = Infinity; t1 = -Infinity; let vmax = 0;
      for (const s of data) for (const [t, v] of s) if (v != null) { any = true; if (t < t0) t0 = t; if (t > t1) t1 = t; if (v > vmax) vmax = v; }
      if (!any) { paths.forEach((p) => { p.l.setAttribute("d", ""); p.a.setAttribute("d", ""); }); now.textContent = "no data yet"; top.textContent = ""; return; }
      if (t1 === t0) t1 = t0 + 1;
      ymax = max || vmax * 1.15 || 1;
      paths.forEach((p, i) => {
        let d = "", started = false;
        for (const [t, v] of data[i]) {
          if (v == null) { started = false; continue; }
          d += `${started ? "L" : "M"}${(((t - t0) / (t1 - t0)) * W).toFixed(1)},${yOf(v).toFixed(1)}`; started = true;
        }
        p.l.setAttribute("d", d); p.a.setAttribute("d", d ? `${d}L${W},${H}L0,${H}Z` : "");
      });
      const L = limits && limits();
      lim.forEach((ln, i) => {
        const v = L && L[i];
        if (v == null || v > ymax) { ln.setAttribute("visibility", "hidden"); return; }
        ln.setAttribute("y1", yOf(v)); ln.setAttribute("y2", yOf(v)); ln.setAttribute("visibility", "visible");
      });
      top.textContent = fmtv(ymax);
      now.textContent = data.map((s, i) => { for (let k = s.length - 1; k >= 0; k--) if (s[k][1] != null) return `${series[i].label} ${fmtv(s[k][1])}`; return ""; }).filter(Boolean).join(" · ");
    }
    function hover(ev) {
      const r = svg.getBoundingClientRect();
      const fx = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), t = t0 + fx * (t1 - t0);
      const parts = data.map((s, i) => {
        if (!s.length) return "";
        let best = s[0];
        for (const p of s) if (Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
        const pt = paths[i].pt;
        if (best[1] != null) { pt.setAttribute("cx", ((best[0] - t0) / (t1 - t0)) * W); pt.setAttribute("cy", yOf(best[1])); pt.setAttribute("visibility", "visible"); }
        return `${series[i].label} ${fmtv(best[1])}`;
      });
      cross.setAttribute("x1", fx * W); cross.setAttribute("x2", fx * W); cross.setAttribute("visibility", "visible");
      tipEl.textContent = `${fmt.when(t)} · ${parts.filter(Boolean).join(" · ")}`;
      tipEl.style.left = Math.min(Math.max(fx * 100, 20), 80) + "%";
      box.classList.add("hover");
    }
    svg.addEventListener("pointermove", hover);
    svg.addEventListener("pointerdown", hover);
    svg.addEventListener("pointerleave", () => { box.classList.remove("hover"); cross.setAttribute("visibility", "hidden"); paths.forEach((p) => p.pt.setAttribute("visibility", "hidden")); });
    return {
      el: box,
      set(...sets) { data = sets.map((s) => s || []); draw(); },
      push(...vals) { const t = Date.now(); data.forEach((s, i) => { s.push([t, vals[i]]); if (s.length > 1200) s.shift(); }); draw(); },
      redraw: draw,
    };
  }

  function seg(options, value, onChange, label) {
    const wrap = h("div", { class: "seg", role: "group", "aria-label": label });
    const set = (v) => { [...wrap.children].forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === v))); };
    for (const [v, text, tip] of options) wrap.append(h("button", { type: "button", "data-v": v, "data-tip": tip || null, onclick: () => { set(v); onChange(v); } }, text));
    set(value);
    return wrap;
  }
  const RANGE_OPTS = [["30m", "30m", "Last 30 minutes, every sample"], ["6h", "6h", "Last 6 hours, 1-minute averages"], ["24h", "24h", "Last 24 hours, 1-minute averages"], ["7d", "7d", "Last 7 days, 1-minute averages"]];

  function toggle(label, on, onChange, { disabled = false, tip } = {}) {
    const btn = h("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(!!on), disabled, "data-tip": tip || null },
      h("span", { class: "tr", "aria-hidden": "true" }), h("span", { class: "lb", text: label }));
    btn.addEventListener("click", () => { const v = btn.getAttribute("aria-checked") !== "true"; btn.setAttribute("aria-checked", String(v)); onChange(v, btn); });
    btn.setOn = (v) => btn.setAttribute("aria-checked", String(!!v));
    return btn;
  }

  function keyed(container, items, key, create, update) {
    container._map = container._map || new Map();
    const seen = new Set();
    items.forEach((it, i) => {
      const k = key(it); seen.add(k);
      let node = container._map.get(k);
      if (!node) { node = create(it); container._map.set(k, node); if (container._ready && !calm()) node.el.classList.add("fresh"); }
      update(node, it);
      if (container.children[i] !== node.el) container.insertBefore(node.el, container.children[i] || null);
    });
    for (const [k, node] of container._map) if (!seen.has(k)) { node.el.remove(); container._map.delete(k); }
    while (container.children.length > items.length) container.lastChild.remove();
    container._ready = true;
  }
  function emptyRow(body, cols, text) {
    body._map = new Map();
    body.replaceChildren(h("tr", {}, h("td", { colspan: cols }, h("div", { class: "empty" }, px("ring"), text))));
  }

  // ------------------------------------------------------------------ confirm once, then act
  function confirmAction({ title, text, impact = [], ok, icon = "power", run }) {
    const dlg = $("#confirm"), okBtn = $("#cf-ok"), cancel = $("#cf-cancel"), err = $("#cf-err");
    dlg.className = "danger";
    $("#cf-title").textContent = title; $("#cf-text").textContent = text;
    setIcon($("#cf-icon"), icon);
    $("#cf-impact").replaceChildren(...impact.map((x) => h("li", {}, px("warn"), h("span", { text: x }))));
    const me = App.me || {};
    $("#cf-who").textContent = me.login ? `Requested as ${me.login}. Logged on the Pi.` : "Logged on the Pi.";
    okBtn.replaceChildren(px(icon), h("span", { text: ok })); okBtn.disabled = false; okBtn.classList.remove("busy");
    err.textContent = "";
    const close = () => {
      if (calm() || !dlg.open) { if (dlg.open) dlg.close(); return; }
      dlg.classList.add("closing"); setTimeout(() => { dlg.classList.remove("closing"); dlg.close(); }, 150);
    };
    okBtn.onclick = async () => {
      okBtn.disabled = true; okBtn.classList.add("busy"); cancel.disabled = true;
      try { await run(); close(); } catch (ex) { err.textContent = ex.message; okBtn.disabled = false; } finally { okBtn.classList.remove("busy"); cancel.disabled = false; }
    };
    cancel.onclick = close;
    Tip.hide();
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
    cancel.focus(); // the safe choice has the focus: Enter alone never reboots anything
  }

  async function waitResult(id) {
    for (let i = 0; i < 40; i++) {
      const r = await api(`/api/actions/${id}`);
      if (r.status !== "pending" && r.status !== "unknown") return r;
      await new Promise((res) => setTimeout(res, 500));
    }
    return { status: "timeout", message: "No answer from the helper on the Pi. Is pi-dash-actions.path enabled?" };
  }

  function rebootBlock() {
    const me = App.me || { actions: {} }, p = (App.snap && App.snap.power) || {};
    if (!me.can_act) return viewOnly(me);
    if (!me.actions.reboot || p.reboot === false) return "Reboot is switched off (ALLOW_REBOOT in .env, or allow_reboot in actions.conf).";
    return "";
  }
  function restartBlock(name) {
    const me = App.me || { actions: {} }, p = (App.snap && App.snap.power) || {};
    if (!me.can_act) return viewOnly(me);
    if (!me.actions.restart) return "Restarts are switched off (ALLOW_RESTART=0 in .env).";
    if (p.restartable && !p.restartable.includes(name)) return `${name} is not on the restart list. Add it to /etc/pi-dash/actions.conf to allow it.`;
    return "";
  }

  function askReboot() {
    const names = ((App.snap && App.snap.containers) || []).filter((c) => c.state === "running").map((c) => c.name);
    confirmAction({
      title: "Reboot the Pi?", icon: "power", ok: "Reboot now",
      text: "The Pi restarts. Everything on it is down for about a minute, then comes back by itself.",
      impact: [
        `${names.length} running container${names.length === 1 ? "" : "s"} stop and start again${names.length ? `: ${names.slice(0, 5).join(", ")}${names.length > 5 ? "…" : ""}` : ""}`,
        "Devices that use Pi-hole for DNS can't look up websites until it's back",
        "This page shows the progress and reconnects on its own",
      ],
      run: async () => {
        const r = await api("/api/actions", { method: "POST", body: JSON.stringify({ action: "reboot", confirm: "reboot" }) });
        const res = await waitResult(r.id);
        if (res.status !== "done" && res.status !== "accepted") throw new Error(res.message || "The Pi refused the reboot");
        startReboot(res.message);
      },
    });
  }
  function askRestart(name, after) {
    confirmAction({
      title: `Restart ${name}?`, icon: "restart", ok: "Restart",
      text: "The container stops and starts again. It's usually back within seconds.",
      impact: [name === "pihole" ? "Pi-hole stops answering DNS for a few seconds" : `Anything ${name} is doing right now is interrupted`,
        "Its logs and data stay as they are"],
      run: async () => {
        const r = await api("/api/actions", { method: "POST", body: JSON.stringify({ action: "restart", target: name, confirm: name }) });
        const res = await waitResult(r.id);
        if (res.status !== "done") throw new Error(res.message || "Restart failed");
        toast(`${name} restarted`, "ok");
        if (after) after();
      },
    });
  }

  function startReboot(msg) {
    const log = $("#ov-log"), lines = [];
    const add = (text) => { lines.push(`[${fmt.clock(Date.now())}] ${text}`); log.textContent = lines.join("\n"); };
    App.reboot = { at: Date.now(), add, lost: false };
    $("#overlay").hidden = false; Tip.hide();
    add("Reboot confirmed. The helper on the Pi accepted it.");
    if (msg) add(`Helper: ${msg}`);
    add("Waiting for the Pi to go down…");
    const tick = () => {
      if (!App.reboot) { clearInterval(t); return; }
      const s = Math.round((Date.now() - App.reboot.at) / 1000);
      $("#ov-timer").textContent = `${s}s`;
      if (!App.reboot.lost && Date.now() - App.lastSnapAt > 6000) { App.reboot.lost = true; add("Connection lost: the Pi is restarting."); }
      if (App.me && App.me.demo && s >= 6) { add("Demo mode: nothing was rebooted."); setTimeout(() => { App.reboot = null; $("#overlay").hidden = true; toast("Demo mode: nothing was rebooted", "info"); }, 900); clearInterval(t); }
      if (s === 360) add("Still not back after 6 minutes. Check the Pi's power and network.");
    };
    const t = setInterval(tick, 1000); tick();
  }
  function rebootDone(uptime) {
    if (!App.reboot) return;
    App.reboot.add(`The Pi is back (up ${fmt.dur(uptime)}).`);
    setTimeout(() => { App.reboot = null; $("#overlay").hidden = true; toast("The Pi is back online", "ok"); }, 1500);
  }

  function powerCard() {
    const state = h("div", { class: "notebox s-info" }, px("info"), h("span"));
    const btn = h("button", { type: "button", class: "btn danger", onclick: () => askReboot() }, px("power"), "Reboot the Pi");
    function refresh() {
      const why = rebootBlock();
      btn.disabled = !!why;
      btn.setAttribute("data-tip", why || "Asks you to confirm once, then reboots");
      state.lastChild.textContent = why || "Reboot asks once before it goes. The request goes to a small helper on the Pi that knows only two jobs: reboot, or restart a container on your list. At most one reboot every 10 minutes.";
      setLv(state, why ? "warn" : "info");
    }
    refresh();
    const el = card("Power", "power", h("span", { class: "tag s-crit" }, px("warn"), "Stops everything for a minute"), h("div", { class: "stack" }, h("div", { class: "row" }, btn), state));
    el.id = "power";
    return { el, refresh };
  }

  // ------------------------------------------------------------------ pieces used on several views
  function kpiTile({ href, label, icon, unit, key, max, tip, small = false }) {
    const v = h("span", { class: "num" }), sub = h("div", { class: "s" }), sp = sparkline(), st = tag("idle", "–");
    const el = h("a", { class: "card click kpi", href, "data-tip": tip },
      h("div", { class: "top-row" }, h("span", { class: "hd" }, h("span", { class: "t" }, px(icon), label)), st),
      h("div", { class: `v ${small ? "sm" : ""}` }, v, h("span", { class: "u", text: unit })), sub, h("div", { class: "spark" }, sp.el));
    return { el, v, sub, sp, st, key, max };
  }
  function serviceTile() {
    const nm = h("span"), st = tag("idle", "Waiting"), beats = h("div", { class: "beats", "aria-hidden": "true" });
    const lat = h("span", { class: "num" }), up = h("span", { class: "num" }), src = h("span", { class: "src" });
    const el = h("a", { class: "card click svc", href: "#/services" }, h("div", { class: "name" }, nm, st), beats, h("div", { class: "meta" }, h("span", {}, lat, " ", src), up));
    for (let i = 0; i < 30; i++) beats.append(h("i"));
    let lastTs = 0;
    return {
      el, update(s) {
        const [lv, word] = serviceLv(s);
        nm.textContent = s.name; st.set(lv, word);
        setLv(el, lv === "ok" || lv === "idle" ? null : lv);
        el.setAttribute("data-tip", `${s.type} check · ${s.target}\nEvery ${s.interval}s · ${s.detail}${s.ts ? ` · ${fmt.ago(s.ts)}` : ""}${s.source === "label" ? `\nAdded by labels on the ${s.owner} container` : ""}`);
        lat.textContent = s.ok === false ? s.detail : fmt.ms(s.ms);
        src.textContent = s.source === "label" ? "label" : "";
        up.textContent = s.uptime && s.uptime["24h"] != null ? `${s.uptime["24h"]}% · 24h` : "new";
        const rec = s.recent || [], kids = beats.children;
        for (let i = 0; i < 30; i++) {
          const v = rec[rec.length - 30 + i];
          kids[i].className = v == null ? "" : v === 0 ? "bad" : v === 2 ? "slow" : "ok";
        }
        if (s.ts && s.ts !== lastTs && lastTs && !calm()) kids[29].classList.add("new");
        lastTs = s.ts || lastTs;
      },
    };
  }
  function eventLine(e) {
    const lv = e.level === "alert" ? "crit" : e.level === "ok" ? "ok" : e.level === "action" ? "info" : "idle";
    const word = e.active ? "ACTIVE" : e.level === "alert" ? "ALERT" : e.level === "ok" ? "RESOLVED" : e.level === "action" ? "ACTION" : "EVENT";
    return h("div", { class: "ln" }, h("time", { text: fmt.when(e.ts) }), tag(lv, word), h("span", { text: e.msg }));
  }
  function pageHead(title, sub, right) {
    return h("div", { class: "page-head" }, h("div", {}, h("h1", { text: title }), sub ? h("div", { class: "sub", text: sub }) : null), right || null);
  }

  // ------------------------------------------------------------------ views
  function HomeView() {
    const bIcon = h("div", { class: "b-icon" }, px("ring")), big = h("div", { class: "big" }), small = h("div", { class: "sub" }), attn = h("div", { class: "attn" });
    const facts = h("div", { class: "facts" });
    const banner = h("section", { class: "card banner" }, bIcon, h("div", {}, big, small, attn), facts);
    const tiles = [
      kpiTile({ href: "#/system/cpu", label: "CPU", icon: "chip", unit: "%", key: "cpu", max: 100, tip: "CPU use across all cores. Click for per-core bars, load and top processes." }),
      kpiTile({ href: "#/system/mem", label: "Memory", icon: "mem", unit: "%", key: "mem", max: 100, tip: "Memory in use, without the cache Linux can free at any time." }),
      kpiTile({ href: "#/system/temp", label: "Temp", icon: "thermo", unit: "°C", key: "temp", max: 90, tip: "The Pi's processor temperature, and whether it has had to slow down." }),
      kpiTile({ href: "#/system/disk", label: "Disk", icon: "disk", unit: "%", key: "disk", max: 100, tip: "How full the boot drive is." }),
      kpiTile({ href: "#/system/net", label: "Network", icon: "net", unit: "", key: "rx", small: true, tip: "Traffic in and out of the Pi, all interfaces together." }),
      kpiTile({ href: "#/system/info", label: "Uptime", icon: "clock", unit: "", key: null, small: true, tip: "Time since the Pi last started." }),
    ];
    const svcGrid = h("div", { class: "grid g-svc" });
    const ctBody = h("tbody"), alertsBox = h("div", { class: "events" });
    const el = h("div", { class: "view stack" }, banner,
      h("div", { class: "grid g-kpi" }, tiles.map((t) => t.el)),
      h("div", {}, h("div", { class: "section-h" }, h("span", { class: "hd" }, h("span", { class: "t" }, px("pulse"), "Services")), h("a", { href: "#/services", text: "all checks →" })), svcGrid),
      h("div", { class: "grid g-2" },
        card("Containers", "boxes", h("a", { href: "#/containers", text: "all →" }), h("div", { class: "tablebox" }, h("table", {}, h("thead", {}, h("tr", {}, ["Name", "State", "CPU", "Memory"].map((x) => h("th", { text: x })))), ctBody))),
        card("Alerts and events", "bell", h("a", { href: "#/alerts", text: "all →" }), alertsBox)));
    let evSig = null;
    async function loadEvents() { try { App.events = (await api("/api/alerts")).events; draw(App.snap); } catch (e) { /* later */ } }
    const evTimer = setInterval(loadEvents, 20000); loadEvents();
    function draw(d) {
      if (!d) return;
      const { lv, items } = overall(d), sum = d.summary, Lv = levels();
      setLv(banner, lv); setIcon(bIcon.firstChild, LV[lv].icon);
      const nCrit = items.filter((i) => i.lv === "crit").length, nWarn = items.length - nCrit;
      big.textContent = lv === "ok" ? "All systems nominal" : nCrit ? `${nCrit} thing${nCrit === 1 ? "" : "s"} failing` : `${nWarn} thing${nWarn === 1 ? "" : "s"} near a limit`;
      small.textContent = d.docker.ok ? (lv === "ok" ? `Nothing needs you. Last update ${fmt.clock(d.ts)}.` : "Tap an item to see more.") : `Docker: ${d.docker.error}`;
      keyed(attn, items.slice(0, 8), (i) => i.text.split(":")[0] + i.lv, (i) => ({ el: h("a", { class: "chip" }, px("warn"), h("span")) }), (n, i) => {
        n.el.className = `chip s-${i.lv}`; n.el.setAttribute("href", i.href); n.el.setAttribute("data-tip", i.tip || i.text);
        setIcon(n.el.firstChild, LV[i.lv].icon); n.el.lastChild.textContent = i.text;
      });
      const fact = (label, value, tip) => h("div", { class: "fact", "data-tip": tip }, h("b", { text: value }), h("span", { text: label }));
      facts.replaceChildren(
        fact("services", `${sum.services_up}/${sum.services_total}`, "Service checks answering right now"),
        fact("containers", `${sum.containers_running}/${sum.containers_total}`, "Containers running, out of all on the Pi"),
        fact("alerts", String((d.alerts || []).length), "Alerts active right now"),
        fact("load", d.host ? d.host.load[0].toFixed(2) : "–", "Load average over 1 minute. Below the number of cores is relaxed."));
      const hst = d.host;
      if (hst) {
        const [cpu, mem, temp, disk, net, up] = tiles;
        const kset = (t, v, f, lvv, word, sub) => { tween(t.v, v, f); setLv(t.el, lvv === "ok" ? null : lvv); t.st.set(lvv, word); t.sub.textContent = sub; };
        const lc = metricLv(hst.cpu, Lv.cpu);
        kset(cpu, hst.cpu, fmt.pct, lc, lc === "ok" ? "OK" : lc === "warn" ? "Busy" : "High", `load ${hst.load.join(" ")}${hst.freq_mhz ? ` · ${hst.freq_mhz} MHz` : ""}`);
        const lm = metricLv(hst.mem.pct, Lv.mem);
        kset(mem, hst.mem.pct, fmt.pct, lm, lm === "ok" ? "OK" : "High", `${fmt.bytes(hst.mem.used)} of ${fmt.bytes(hst.mem.total)}`);
        const th = hst.throttle;
        let lt = metricLv(hst.temp, Lv.temp);
        if (th && !th.ok) lt = "crit"; else if (th && th.active.length && lt === "ok") lt = "warn";
        kset(temp, hst.temp, fmt.temp, lt, lt === "ok" ? "Cool" : th && !th.ok ? "Throttled" : lt === "crit" ? "Hot" : "Warm",
          !th ? "sensor only" : th.ok ? (th.active.length ? "throttled since boot" : "no throttling") : th.active[0]);
        const ld = metricLv(hst.disk.pct, Lv.disk);
        kset(disk, hst.disk.pct, fmt.pct, ld, ld === "ok" ? "OK" : "Filling", `${fmt.bytes(hst.disk.used)} of ${fmt.bytes(hst.disk.total)}`);
        net.v.textContent = fmt.rate(hst.net_rx); net.sub.textContent = `in · out ${fmt.rate(hst.net_tx)}`; net.st.set("info", "Live");
        up.v.textContent = fmt.dur(hst.uptime); up.sub.textContent = `since ${fmt.when(d.static.boot)}`; up.st.set("ok", "Up");
        for (const t of tiles) if (t.key) t.sp.set(App.rings[t.key] || [], t.max);
      }
      keyed(svcGrid, d.services, (s) => s.name, () => serviceTile(), (n, s) => n.update(s));
      const ranked = d.containers.map((c) => ({ c, lv: containerLv(c) }))
        .filter((x) => x.c.state === "running" || x.lv[0] === "crit" || x.lv[0] === "warn")
        .sort((a, b) => LV[b.lv[0]].rank - LV[a.lv[0]].rank || b.c.cpu - a.c.cpu).slice(0, 6);
      const maxMem = Math.max(1, ...ranked.map((x) => x.c.mem_limit || x.c.mem));
      keyed(ctBody, ranked, (x) => x.c.name, (x) => {
        const nm = h("div", { class: "n" }), im = h("div", { class: "i" }), st = tag("idle"), cb = bar(), mb = bar(), cv = h("span"), mv = h("span");
        const go = () => (location.hash = `#/c/${encodeURIComponent(x.c.name)}`);
        const el = h("tr", { class: "click", tabindex: "0", role: "link", onclick: go, onkeydown: (e) => { if (e.key === "Enter") go(); } },
          h("td", {}, nm, im), h("td", {}, st), h("td", {}, h("div", { class: "cellbar" }, cb, cv)), h("td", {}, h("div", { class: "cellbar" }, mb, mv)));
        return { el, nm, im, st, cb, mb, cv, mv };
      }, (n, x) => {
        const c = x.c, [lv, word] = x.lv, run = c.state === "running";
        n.nm.textContent = c.name; n.im.textContent = c.image; n.st.set(lv, word, c.status);
        setBar(n.cb, Math.min(100, c.cpu), c.cpu >= 80 ? "warn" : "ok"); n.cv.textContent = run ? `${c.cpu.toFixed(1)}%` : "–";
        const mp = c.mem_limit ? (c.mem / c.mem_limit) * 100 : 0;
        setBar(n.mb, c.mem_limit ? mp : (c.mem / maxMem) * 100, mp >= 95 ? "crit" : mp >= 80 ? "warn" : "info");
        n.mv.textContent = run ? (c.mem_limit ? `${fmt.bytes(c.mem)} · ${mp.toFixed(0)}%` : fmt.bytes(c.mem)) : "–";
      });
      const evs = [...(d.alerts || []).map((a) => ({ ts: a.since, level: "alert", msg: a.msg, active: true })), ...App.events.slice(0, 8)].slice(0, 8);
      const sig = evs.map((e) => e.ts + e.msg + (e.active ? 1 : 0)).join("|");
      if (sig !== evSig) {
        evSig = sig;
        alertsBox.replaceChildren(...(evs.length ? evs.map(eventLine) : [h("div", { class: "empty" }, px("check"), "No alerts. Quiet is good.")]));
      }
    }
    return { el, update: draw, destroy: () => clearInterval(evTimer) };
  }

  function rangeChart(label, cls, key, opts) {
    const c = chart({ series: [{ label, cls }], fmtv: opts.fmtv, max: opts.max, limits: opts.limits });
    let range = "30m";
    async function load() { try { c.set((await api(`/api/history?key=${key}&range=${range}`)).points); } catch (e) { /* retry later */ } }
    const s = seg(RANGE_OPTS, range, (v) => { range = v; load(); }, `${label} range`);
    const t = setInterval(() => { if (!document.hidden) load(); }, 10000); load();
    return { el: h("div", { class: "mt" }, h("div", { class: "row between" }, h("span", { class: "sub", text: "history" }), s), c.el), destroy: () => clearInterval(t) };
  }

  function SystemView(focus) {
    const cleanups = [];
    const rc = (...a) => { const r = rangeChart(...a); cleanups.push(r.destroy); return r.el; };
    const L = () => levels();
    const bigNum = (unit) => { const v = h("span", { class: "num" }); return { v, el: h("div", { class: "kpi" }, h("div", { class: "v", style: { marginTop: 0 } }, v, h("span", { class: "u", text: unit }))) }; };
    const cpu = bigNum("%"), mem = bigNum("%"), tmp = bigNum("°C"), dsk = bigNum("%");
    const cpuTag = tag("idle"), memTag = tag("idle"), tmpTag = tag("idle"), dskTag = tag("idle");
    const cores = h("div", { class: "cores" }), cpuSub = h("div", { class: "sub" });
    const memBars = h("div", { class: "stack" }), memSub = h("div", { class: "sub" });
    const flags = h("div", { class: "stack" }), diskBar = bar(), diskSub = h("div", { class: "sub" });
    const nets = h("tbody"), procs = h("tbody"), info = h("dl", { class: "kv" });
    const netChart = chart({ series: [{ label: "in", cls: "s-info" }, { label: "out", cls: "s-ok" }], fmtv: fmt.rate });
    let netRange = "30m";
    async function loadNet() {
      try { const [a, b] = await Promise.all([api(`/api/history?key=rx&range=${netRange}`), api(`/api/history?key=tx&range=${netRange}`)]); netChart.set(a.points, b.points); } catch (e) { /* later */ }
    }
    const nt = setInterval(() => { if (!document.hidden) loadNet(); }, 10000); loadNet(); cleanups.push(() => clearInterval(nt));
    const pw = powerCard();
    const sec = (id, title, icon, right, ...body) => { const c = card(title, icon, right, ...body); c.id = id; return c; };
    const sCpu = sec("cpu", "CPU", "chip", cpuTag, cpu.el, cpuSub, h("div", { class: "mt" }, cores), rc("CPU", "", "cpu", { fmtv: (v) => `${fmt.pct(v)}%`, max: 100, limits: () => L().cpu }));
    const sMem = sec("mem", "Memory", "mem", memTag, mem.el, memSub, h("div", { class: "mt" }, memBars), rc("Memory", "", "mem", { fmtv: (v) => `${fmt.pct(v)}%`, max: 100, limits: () => L().mem }));
    const sTmp = sec("temp", "Temperature", "thermo", tmpTag, tmp.el, flags, rc("Temperature", "", "temp", { fmtv: (v) => `${fmt.temp(v)} °C`, max: 90, limits: () => L().temp }));
    const sDsk = sec("disk", "Disk", "disk", dskTag, dsk.el, h("div", { class: "mt" }, diskBar), diskSub, rc("Disk", "", "disk", { fmtv: (v) => `${fmt.pct(v)}%`, max: 100, limits: () => L().disk }));
    const el = h("div", { class: "view stack" },
      pageHead("System", "Everything about the Pi itself. Hover or touch a chart for exact values; dashed lines are the amber and red limits."),
      h("div", { class: "grid g-2" }, sCpu, sMem, sTmp, sDsk),
      sec("net", "Network", "net", seg(RANGE_OPTS, netRange, (v) => { netRange = v; loadNet(); }, "Network range"),
        netChart.el, h("div", { class: "tablebox mt" }, h("table", {}, h("thead", {}, h("tr", {}, ["Interface", "State", "In", "Out", "Total in", "Total out"].map((x) => h("th", { text: x })))), nets))),
      h("div", { class: "grid g-2" },
        sec("procs", "Top processes", "chip", h("span", { class: "sub", text: "by CPU" }), h("div", { class: "tablebox" }, h("table", {}, h("thead", {}, h("tr", {}, ["Process", "PID", "CPU", "Memory"].map((x) => h("th", { text: x })))), procs)),
          h("p", { class: "note mt", text: "Names only: command lines can contain passwords, so they're never collected." })),
        sec("info", "This Pi", "info", "", info)),
      pw.el);
    function draw(d) {
      const hst = d.host; if (!hst) return;
      const Lv = L();
      const lc = metricLv(hst.cpu, Lv.cpu); tween(cpu.v, hst.cpu, fmt.pct); cpuTag.set(lc, null, `Amber from ${Lv.cpu[0]}%, red from ${Lv.cpu[1]}%`); setLv(sCpu, lc === "ok" ? null : lc);
      cpuSub.textContent = `load ${hst.load.join(" / ")} (1, 5, 15 min)${hst.freq_mhz ? ` · ${hst.freq_mhz} MHz` : ""} · ${hst.procs} processes`;
      keyed(cores, hst.cores.map((v, i) => ({ i, v })), (c) => c.i, () => { const b = bar(true), t = h("span"); return { el: h("div", {}, t, b), b, t }; },
        (n, c) => { n.t.textContent = `core ${c.i} · ${c.v.toFixed(0)}%`; setBar(n.b, c.v, metricLv(c.v, Lv.cpu)); });
      const lm = metricLv(hst.mem.pct, Lv.mem); tween(mem.v, hst.mem.pct, fmt.pct); memTag.set(lm, null, `Amber from ${Lv.mem[0]}%, red from ${Lv.mem[1]}%`); setLv(sMem, lm === "ok" ? null : lm);
      memSub.textContent = `${fmt.bytes(hst.mem.used)} used of ${fmt.bytes(hst.mem.total)} · ${fmt.bytes(hst.mem.available)} available`;
      keyed(memBars, [["used", hst.mem.pct, lm], ["swap", hst.swap.pct, hst.swap.pct >= 50 ? "warn" : "info"]], (r) => r[0],
        () => { const b = bar(true), t = h("span", { class: "sub" }); return { el: h("div", {}, t, b), b, t }; },
        (n, r) => { n.t.textContent = r[0] === "swap" ? `swap ${fmt.bytes(hst.swap.used)} of ${fmt.bytes(hst.swap.total)}` : `in use ${r[1].toFixed(0)}%`; setBar(n.b, r[1], r[2]); });
      const th = hst.throttle;
      let lt = metricLv(hst.temp, Lv.temp); if (th && !th.ok) lt = "crit"; else if (th && th.active.length && lt === "ok") lt = "warn";
      tween(tmp.v, hst.temp, fmt.temp); tmpTag.set(lt, null, `Amber from ${Lv.temp[0]} °C, red from ${Lv.temp[1]} °C`); setLv(sTmp, lt === "ok" ? null : lt);
      const sig = th ? th.raw : "none";
      if (flags._sig !== sig) {
        flags._sig = sig;
        flags.replaceChildren(...(!th ? [h("div", { class: "notebox s-idle" }, px("info"), h("span", { text: "Throttle flags aren't readable on this machine: temperature only." }))]
          : th.ok && !th.active.length ? [h("div", { class: "row" }, tag("ok", "No throttling"), h("span", { class: "sub", text: `firmware flags ${th.raw}` }))]
            : th.active.map((t) => h("div", { class: "row" }, tag(t.endsWith("now") ? "crit" : "warn", t.endsWith("now") ? "Now" : "Since boot"), h("span", { text: t })))));
      }
      const ld = metricLv(hst.disk.pct, Lv.disk); tween(dsk.v, hst.disk.pct, fmt.pct); dskTag.set(ld, null, `Amber from ${Lv.disk[0]}%, red from ${Lv.disk[1]}%`); setLv(sDsk, ld === "ok" ? null : ld);
      setBar(diskBar, hst.disk.pct, ld); if (!diskBar._m) { marks(diskBar, Lv.disk); diskBar._m = true; }
      diskSub.textContent = `${fmt.bytes(hst.disk.used)} of ${fmt.bytes(hst.disk.total)} · read ${fmt.rate(hst.disk.read)} · write ${fmt.rate(hst.disk.write)}`;
      keyed(nets, hst.net, (n) => n.name, () => { const c = [0, 1, 2, 3, 4, 5].map(() => h("td")); c[1].append(tag("idle")); return { el: h("tr", {}, c), c, t: c[1].firstChild }; }, (n, x) => {
        n.c[0].textContent = x.name; n.t.set(x.up ? "ok" : "idle", x.up ? "Up" : "Down", x.up ? null : "Not connected. Normal for a cable that isn't plugged in.");
        n.c[2].textContent = fmt.rate(x.rx); n.c[3].textContent = fmt.rate(x.tx); n.c[4].textContent = fmt.bytes(x.rx_total); n.c[5].textContent = fmt.bytes(x.tx_total);
      });
      keyed(procs, d.procs || [], (p) => p.pid, () => { const c = [0, 1, 2, 3].map(() => h("td")); return { el: h("tr", {}, c), c }; }, (n, p) => {
        n.c[0].textContent = p.name; n.c[1].textContent = p.pid; n.c[2].textContent = `${p.cpu.toFixed(1)}%`; n.c[3].textContent = `${p.mem.toFixed(1)}%`;
      });
      const s = d.static;
      const rows = [["Name", s.name], ["Model", s.model], ["OS", s.os], ["Kernel", s.kernel], ["Architecture", s.arch], ["CPU cores", s.cores],
        ["Booted", fmt.when(s.boot)], ["Uptime", fmt.dur(hst.uptime)], ["Docker", d.docker.ok ? "connected, read-only" : d.docker.error],
        ["Pace", d.watching ? `live: every 2 s (${d.watching} watching)` : "resting: every 5 s"]];
      info.replaceChildren(...rows.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v == null ? "–" : String(v) })]));
      pw.refresh();
    }
    if (focus) setTimeout(() => { const t = document.getElementById(focus); if (t) t.scrollIntoView({ behavior: calm() ? "auto" : "smooth", block: "start" }); }, 80);
    return { el, update: draw, destroy: () => cleanups.forEach((f) => f()) };
  }

  function ContainersView() {
    let filter = pref.get("ctfilter", "all"), sort = pref.get("sort", "cpu"), q = "";
    const body = h("tbody"), counts = {};
    const fbtn = (v, label, tip) => { const b = h("button", { type: "button", "data-v": v, "data-tip": tip, onclick: () => { filter = v; pref.set("ctfilter", v); setF(); draw(App.snap); } }, label, " ", counts[v] = h("b", { text: "0" })); return b; };
    const filters = h("div", { class: "filters", role: "group", "aria-label": "Show containers" },
      fbtn("all", "All", "Every container on the Pi"), fbtn("running", "Running", "Running right now"),
      fbtn("issues", "Needs a look", "Red or amber: crashed, unhealthy, restarting or near its memory limit"), fbtn("stopped", "Stopped", "Stopped on purpose, paused or never started"));
    const setF = () => [...filters.children].forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === filter)));
    setF();
    const search = h("input", { type: "search", placeholder: "filter by name  ( / )", "aria-label": "Filter containers by name", id: "ct-search", oninput: (e) => { q = e.target.value.toLowerCase(); draw(App.snap); } });
    const summary = h("div", { class: "row" });
    const el = h("div", { class: "view stack" },
      pageHead("Containers", "Live from Docker every 5 seconds. New containers appear here on their own. Click a row for charts, details and logs.", summary),
      h("section", { class: "card" },
        h("div", { class: "row between" }, h("div", { class: "row" }, h("label", { class: "search" }, px("search"), search), filters),
          seg([["cpu", "CPU", "Busiest first"], ["mem", "Memory", "Biggest first"], ["name", "Name", "A to Z"]], sort, (v) => { sort = v; pref.set("sort", v); draw(App.snap); }, "Sort containers")),
        h("div", { class: "tablebox mt" }, h("table", { class: "ct-table" }, h("thead", {}, h("tr", {}, ["Name", "State", "CPU", "Memory", "Network", "Disk I/O", "Status"].map((x) => h("th", { text: x })))), body))));
    function draw(d) {
      if (!d) return;
      const all = d.containers.map((c) => ({ c, lv: containerLv(c) }));
      const groups = {
        all: all, running: all.filter((x) => x.c.state === "running"),
        issues: all.filter((x) => x.lv[0] === "crit" || x.lv[0] === "warn"),
        stopped: all.filter((x) => x.c.state !== "running" && x.lv[0] !== "crit" && x.lv[0] !== "warn"),
      };
      for (const k of Object.keys(groups)) counts[k].textContent = groups[k].length;
      let list = groups[filter] || all;
      if (q) list = list.filter((x) => x.c.name.toLowerCase().includes(q) || x.c.image.toLowerCase().includes(q));
      list = [...list].sort((a, b) => sort === "name" ? a.c.name.localeCompare(b.c.name) : sort === "mem" ? b.c.mem - a.c.mem : b.c.cpu - a.c.cpu);
      const totalCpu = d.containers.reduce((s, c) => s + c.cpu, 0), totalMem = d.containers.reduce((s, c) => s + c.mem, 0);
      summary.replaceChildren(h("span", { class: "chip s-info", "data-tip": "CPU of all containers together. 100% = one full core." }, px("chip"), `CPU ${totalCpu.toFixed(1)}%`),
        h("span", { class: "chip s-info", "data-tip": "Memory of all containers together" }, px("mem"), `RAM ${fmt.bytes(totalMem)}`));
      if (!list.length) { emptyRow(body, 7, q ? "Nothing matches that filter." : filter === "issues" ? "Nothing needs a look. Every container is fine." : "No containers to show."); return; }
      if (body._map && body._map.size === 0) body.replaceChildren();
      keyed(body, list, (x) => x.c.name, (x) => {
        const cells = { nm: h("div", { class: "n" }), im: h("div", { class: "i" }), st: tag("idle"), cb: bar(), cv: h("span"), mb: bar(), mv: h("span"), net: h("td"), io: h("td"), up: h("td", { class: "sub" }) };
        const open = () => (location.hash = `#/c/${encodeURIComponent(x.c.name)}`);
        cells.el = h("tr", { class: "click", tabindex: "0", role: "link", onclick: open, onkeydown: (e) => { if (e.key === "Enter") open(); } },
          h("td", {}, cells.nm, cells.im), h("td", {}, cells.st), h("td", {}, h("div", { class: "cellbar" }, cells.cb, cells.cv)),
          h("td", {}, h("div", { class: "cellbar" }, cells.mb, cells.mv)), cells.net, cells.io, cells.up);
        return cells;
      }, (n, x) => {
        const c = x.c, run = c.state === "running", [lv, word] = x.lv;
        n.nm.textContent = c.name; n.im.textContent = c.image;
        n.st.set(lv, word, `${c.status}${c.labels && c.labels["pidash.check"] ? `\nHas its own check: ${c.labels["pidash.name"] || c.name}` : ""}`);
        setBar(n.cb, Math.min(100, c.cpu), c.cpu >= 80 ? "warn" : "ok"); n.cv.textContent = run ? `${c.cpu.toFixed(1)}%` : "–";
        const mp = c.mem_limit ? (c.mem / c.mem_limit) * 100 : null;
        setBar(n.mb, mp != null ? mp : Math.min(100, (c.mem / (d.host ? d.host.mem.total : 1)) * 100 * 4), mp >= 95 ? "crit" : mp >= 80 ? "warn" : "info");
        n.mv.textContent = run ? (mp != null ? `${fmt.bytes(c.mem)} · ${mp.toFixed(0)}%` : fmt.bytes(c.mem)) : "–";
        n.mb.setAttribute("data-tip", mp != null ? `${mp.toFixed(0)}% of its ${fmt.bytes(c.mem_limit, 0)} limit. Amber from 80%, red from 95%.` : "No memory limit set: the bar is scaled to a quarter of the Pi's memory");
        n.net.textContent = run ? `↓${fmt.rate(c.net_rx)} ↑${fmt.rate(c.net_tx)}` : "–";
        n.io.textContent = run ? `r ${fmt.rate(c.blk_r)} w ${fmt.rate(c.blk_w)}` : "–";
        n.up.textContent = c.status;
      });
    }
    return { el, update: draw };
  }

  function ContainerView(name) {
    const cleanups = [];
    let range = "30m", follow = pref.get("follow", "1") === "1", errOnly = false, tail = 200, filter = "", lastLog = 0, lines = [];
    const st = tag("idle"), state = h("div", { class: "sub" });
    const cpuV = h("span", { class: "num" }), memV = h("span", { class: "num" }), netV = h("div", { class: "num" }), ioV = h("div", { class: "num" });
    const memSub = h("div", { class: "s" }), memBar = bar(true);
    const cpuChart = chart({ series: [{ label: "CPU", cls: "" }], fmtv: (v) => `${(v || 0).toFixed(1)}%` });
    const memChart = chart({ series: [{ label: "Memory", cls: "s-info" }], fmtv: (v) => fmt.bytes(v) });
    const kv = h("dl", { class: "kv" }), mounts = h("div", { class: "stack" }), health = h("p", { class: "note" }), checkBox = h("div");
    const term = h("div", { class: "term", role: "log", "aria-live": "off", tabindex: "0", "aria-label": `${name} logs` });
    const restartBtn = h("button", { type: "button", class: "btn danger", onclick: () => askRestart(name, () => setTimeout(loadMeta, 1500)) }, px("restart"), "Restart container");
    const restartNote = h("div", { class: "notebox s-info" }, px("info"), h("span"));
    function refreshRestart() {
      const why = restartBlock(name);
      restartBtn.disabled = !!why; restartBtn.setAttribute("data-tip", why || "Asks you to confirm once, then restarts it");
      restartNote.lastChild.textContent = why || "Restart asks once before it goes. Restarts are logged with your login; at most one per container every 30 seconds.";
      setLv(restartNote, why ? "warn" : "info");
    }
    async function loadMeta() {
      try {
        const r = await api(`/api/containers/${encodeURIComponent(name)}?range=${range}`);
        cpuChart.set(r.series.cpu); memChart.set(r.series.mem);
        const dt = r.detail;
        kv.replaceChildren(...[["Image", dt.image], ["State", dt.state], ["Started", dt.started ? fmt.when(Date.parse(dt.started)) : "–"], ["Restarts", dt.restarts],
          ["Restart policy", dt.restart_policy || "none"], ["Health", dt.health || "no healthcheck"], ["Runs as", dt.user], ["Read-only files", dt.read_only ? "yes" : "no"],
          ["Network", dt.network_mode], ["Memory limit", dt.mem_limit ? fmt.bytes(dt.mem_limit, 0) : "none"], ["CPU limit", dt.cpu_limit ? `${dt.cpu_limit} CPU` : "none"]]
          .flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: String(v) })]));
        mounts.replaceChildren(...(dt.mounts.length ? dt.mounts.map((m) => h("div", { class: "sub", text: `${m.src} → ${m.dst} ${m.rw ? "(read-write)" : "(read-only)"}` })) : [h("div", { class: "sub", text: "No mounts" })]));
        health.textContent = dt.health_log.length ? `Last health checks: ${dt.health_log.map((x) => x.trim() || "ok").join(" | ")}` : "";
        const lab = dt.labels || {};
        const svc = App.snap && App.snap.services.find((s) => s.owner === name);
        checkBox.replaceChildren(lab["pidash.check"]
          ? h("div", { class: `notebox ${svc ? "s-ok" : "s-warn"}` }, px(svc ? "check" : "warn"), h("span", { text: svc ? `Checked as "${svc.name}" from its pidash.check label: ${lab["pidash.check"]}, every ${svc.interval}s.` : `The pidash.check label "${lab["pidash.check"]}" isn't valid. Use http://…, tcp://host:port or container.` }))
          : h("div", { class: "notebox s-idle" }, px("info"), h("span", { text: "No service check of its own. Add a pidash.check label to this container's compose file to get one (guide, Part 8)." })));
      } catch (e) { state.textContent = e.message; }
    }
    function renderLog(fresh = 0) {
      const shown = lines.filter((l) => (!errOnly || l.stream === "stderr") && (!filter || l.line.toLowerCase().includes(filter)));
      const atBottom = term.scrollTop + term.clientHeight >= term.scrollHeight - 30;
      const rows = shown.slice(-tail);
      term.replaceChildren(...rows.map((l, i) => h("div", { class: `ln ${l.stream === "stderr" ? "err" : ""} ${i >= rows.length - fresh ? "new" : ""}` }, h("time", { text: l.ts ? fmt.clock(l.ts) : "" }), l.line)));
      if (!shown.length) term.append(h("div", { class: "empty" }, px("ring"), "No log lines match."));
      if (follow || atBottom) term.scrollTop = term.scrollHeight;
    }
    async function loadLogs(initial) {
      try {
        const since = initial || !lastLog ? 0 : Math.floor(lastLog / 1000) + 1;
        const r = await api(`/api/containers/${encodeURIComponent(name)}/logs?tail=${tail}${since ? `&since=${since}` : ""}`);
        lines = initial ? r.lines : lines.concat(r.lines).slice(-1000);
        if (r.lines.length) lastLog = Math.max(lastLog, ...r.lines.map((l) => l.ts || 0));
        if (initial || r.lines.length) renderLog(initial ? 0 : r.lines.length);
      } catch (e) { term.replaceChildren(h("div", { class: "ln err", text: e.message })); }
    }
    const t1 = setInterval(() => { if (!document.hidden) loadMeta(); }, 15000);
    const t2 = setInterval(() => { if (follow && App.live && !document.hidden) loadLogs(false); }, 2500);
    cleanups.push(() => clearInterval(t1), () => clearInterval(t2));
    loadMeta(); loadLogs(true);
    const tile = (label, icon, v, sub, tip, size = 32) => h("div", { class: "card kpi", "data-tip": tip }, h("div", { class: "hd" }, h("span", { class: "t" }, px(icon), label)), h("div", { class: "v", style: { fontSize: `${size}px`, marginTop: 0 } }, v), sub || null);
    const el = h("div", { class: "view stack" },
      h("div", {}, h("div", { class: "crumb" }, h("a", { href: "#/containers", text: "containers" }), " / ", name),
        h("div", { class: "page-head" }, h("div", {}, h("h1", { text: name }), state), st)),
      h("div", { class: "grid g-kpi" },
        tile("CPU", "chip", h("span", { style: { display: "flex", alignItems: "baseline", gap: "6px" } }, cpuV, h("span", { class: "u", text: "%" })), h("div", { class: "s", text: "100% = one full core" }), "This container's CPU. The Pi has several cores, so it can go above 100%."),
        tile("Memory", "mem", memV, h("div", {}, memSub, h("div", { class: "mt" }, memBar)), "Memory in use, and how close it is to its limit"),
        tile("Network", "net", netV, null, "Traffic in (↓) and out (↑)", 16),
        tile("Disk I/O", "disk", ioV, null, "Reading from and writing to disk", 16)),
      card("Usage", "pulse", seg(RANGE_OPTS, range, (v) => { range = v; loadMeta(); }, "Chart range"),
        h("div", { class: "grid g-2" }, h("div", {}, h("div", { class: "sub", text: "CPU" }), cpuChart.el), h("div", {}, h("div", { class: "sub", text: "Memory" }), memChart.el))),
      h("div", { class: "grid g-2" }, card("Details", "info", "", kv, health),
        card("Check, mounts and restart", "gear", "", h("div", { class: "stack" }, checkBox, mounts, h("div", { class: "row" }, restartBtn), restartNote,
          h("p", { class: "note", text: "Environment variables are never shown here: they often contain passwords and tokens." })))),
      card("Logs", "prompt", h("span", { class: "row" },
        toggle("Follow", follow, (v) => { follow = v; pref.set("follow", v ? "1" : "0"); if (v) loadLogs(false); }, { tip: "Keep adding new lines as they arrive" }),
        toggle("Errors only", errOnly, (v) => { errOnly = v; renderLog(); }, { tip: "Only lines written to the error stream (stderr)" })),
        h("div", { class: "row" }, h("label", { class: "search" }, px("search"), h("input", { type: "search", id: "log-search", placeholder: "filter lines  ( / )", "aria-label": "Filter log lines", oninput: (e) => { filter = e.target.value.toLowerCase(); renderLog(); } })),
          h("select", { "aria-label": "Lines to show", onchange: (e) => { tail = +e.target.value; loadLogs(true); } }, [100, 200, 500, 1000].map((n) => h("option", { value: n, selected: n === tail, text: `last ${n}` })))),
        h("div", { class: "mt" }, term)));
    function draw(d) {
      const c = d.containers.find((x) => x.name === name);
      refreshRestart();
      if (!c) { state.textContent = "Not found. It may have been removed."; st.set("idle", "Gone"); return; }
      const run = c.state === "running", [lv, word] = containerLv(c);
      state.textContent = `${c.image} · ${c.status}`; st.set(lv, word);
      tween(cpuV, run ? c.cpu : null, (v) => v.toFixed(1));
      memV.textContent = run ? fmt.bytes(c.mem) : "–";
      const mp = c.mem_limit ? (c.mem / c.mem_limit) * 100 : null;
      memSub.textContent = mp != null ? `limit ${fmt.bytes(c.mem_limit, 0)} · ${mp.toFixed(0)}% used` : "no limit set";
      setBar(memBar, mp || 0, mp >= 95 ? "crit" : mp >= 80 ? "warn" : "info");
      netV.textContent = run ? `↓ ${fmt.rate(c.net_rx)}  ↑ ${fmt.rate(c.net_tx)}` : "–";
      ioV.textContent = run ? `r ${fmt.rate(c.blk_r)}  w ${fmt.rate(c.blk_w)}` : "–";
      if (range === "30m" && run) { cpuChart.push(c.cpu); memChart.push(c.mem); }
    }
    return { el, update: draw, destroy: () => cleanups.forEach((f) => f()) };
  }

  function ServicesView() {
    const list = h("div", { class: "stack" });
    let hist = {};
    async function load() { try { for (const s of (await api("/api/services")).services) hist[s.name] = s.history; draw(App.snap); } catch (e) { /* later */ } }
    const t = setInterval(() => { if (!document.hidden) load(); }, 10000); load();
    const how = card("Add a check", "help", "", h("div", { class: "stack" },
      h("p", { class: "note", text: "Two ways, no code changes:" }),
      h("div", { class: "notebox s-info" }, px("info"), h("span", { text: "1. A line in services.json (in /docker/pi-dash), then: docker compose restart pi-dash" })),
      h("div", { class: "notebox s-info" }, px("info"), h("span", { text: "2. Labels in the new container's own compose file: pidash.check=http://127.0.0.1:8080/ (or tcp://127.0.0.1:5432, or container) and pidash.name=My app. It shows up here by itself." }))));
    const el = h("div", { class: "view stack" }, pageHead("Services", "Each service is checked on its own timer. Green answered, amber answered slowly, red failed."), list, how);
    function draw(d) {
      if (!d) return;
      keyed(list, d.services, (s) => s.name, () => {
        const n = { name: h("b"), type: h("span", { class: "tag s-idle" }), src: h("span", { class: "src" }), st: tag("idle"), target: h("div", { class: "sub" }), now: h("span", { class: "num" }),
          u24: h("span", { class: "num" }), u7: h("span", { class: "num" }), beats: h("div", { class: "beats" }), sp: sparkline(), detail: h("span", { class: "sub" }) };
        n.beats.style.gridTemplateColumns = "repeat(60, 1fr)";
        for (let i = 0; i < 60; i++) n.beats.append(h("i"));
        n.el = h("section", { class: "card" },
          h("div", { class: "row between" }, h("div", { class: "row" }, n.name, n.type, n.src), n.st),
          n.target, h("div", { class: "mt" }, n.beats),
          h("div", { class: "row between mt" }, n.detail, h("div", { class: "row" },
            h("span", { class: "sub", text: "latency" }), n.now, h("span", { class: "sub", text: "24h" }), n.u24, h("span", { class: "sub", text: "7d" }), n.u7,
            h("div", { class: "spark", style: { width: "140px", height: "28px", color: "var(--info)" } }, n.sp.el))));
        return n;
      }, (n, s) => {
        const [lv, word] = serviceLv(s);
        n.name.textContent = s.name; n.type.textContent = s.type; n.st.set(lv, word);
        n.src.textContent = s.source === "label" ? `label on ${s.owner}` : "services.json";
        n.src.setAttribute("data-tip", s.source === "label" ? "Comes from pidash.* labels on that container. Remove the labels to remove the check." : "Comes from services.json");
        setLv(n.el, lv === "ok" || lv === "idle" ? null : lv);
        n.target.textContent = `${s.target} · every ${s.interval}s`; n.now.textContent = fmt.ms(s.ms);
        n.u24.textContent = s.uptime["24h"] == null ? "–" : `${s.uptime["24h"]}%`; n.u7.textContent = s.uptime["7d"] == null ? "–" : `${s.uptime["7d"]}%`;
        n.detail.textContent = s.ts ? `${s.ok ? "OK" : "FAILED"}: ${s.detail} · checked ${fmt.ago(s.ts)}` : "waiting for the first check";
        const hs = hist[s.name] || [], kids = n.beats.children, slow = levels().slow_ms;
        for (let i = 0; i < 60; i++) {
          const r = hs[hs.length - 60 + i], b = kids[i];
          b.className = r == null ? "" : !r.ok ? "bad" : r.ms >= slow ? "slow" : "ok";
          if (r) b.setAttribute("data-tip", `${fmt.clock(r.ts)} · ${r.ok ? "OK" : "failed"} · ${fmt.ms(r.ms)}`); else b.removeAttribute("data-tip");
        }
        n.sp.set(hs.map((r) => r.ms));
      });
    }
    return { el, update: draw, destroy: () => clearInterval(t) };
  }

  function AlertsView() {
    const active = h("div", { class: "stack" }), events = h("div", { class: "events" }), rulesBox = h("div");
    let data = null, sig = "";
    async function load() {
      try { data = await api("/api/alerts"); drawRules(); drawEvents(); } catch (e) { rulesBox.replaceChildren(h("div", { class: "err", text: e.message })); }
    }
    const t = setInterval(async () => { if (document.hidden || !data) return; try { data.events = (await api("/api/alerts")).events; drawEvents(); } catch (e) { /* later */ } }, 15000);
    function drawEvents() {
      events.replaceChildren(...(data.events.length ? data.events.map(eventLine) : [h("div", { class: "empty" }, px("ring"), "Nothing has happened yet.")]));
    }
    function drawRules() {
      const me = App.me || {}, edits = {};
      const save = h("button", { type: "button", class: "btn", disabled: !me.can_act }, px("check"), "Save alert settings");
      const rows = Object.entries(data.rules).map(([k, r]) => {
        edits[k] = {};
        const sw = toggle(r.label, r.enabled, (v) => { edits[k].enabled = v; save.classList.add("dirty"); }, { disabled: !me.can_act, tip: "Turn this alert on or off. Colours on the page still use the limit." });
        const num = (field, label, val, unit, tip) => h("label", { "data-tip": tip }, label, h("input", { type: "number", min: 0, max: field === "for_s" ? 3600 : 1000, value: val, disabled: !me.can_act,
          oninput: (e) => { const v = Number(e.target.value); if (!Number.isNaN(v)) edits[k][field] = v; } }), unit);
        const showThreshold = !["container_down", "throttle"].includes(k);
        return h("div", { class: "rule" }, sw, showThreshold ? num("threshold", "limit", r.threshold, r.unit, "Red from this value. Amber starts a little below it.") : h("span"),
          num("for_s", "for", r.for_s, "s", "How long it must last before the alert fires. Stops short spikes from bothering you."));
      });
      const notify = me.telegram ? toggle("Also send alerts to Telegram", data.notify.telegram, (v) => { edits.__telegram = v; }, { disabled: !me.can_act, tip: "One message when an alert fires, one when it resolves" })
        : h("p", { class: "note", text: "Telegram: set TELEGRAM_TOKEN and TELEGRAM_CHAT_ID in .env to switch this on." });
      save.addEventListener("click", async () => {
        const rules = {}; for (const [k, v] of Object.entries(edits)) if (k !== "__telegram" && Object.keys(v).length) rules[k] = v;
        const body = { rules }; if (edits.__telegram !== undefined) body.notify = { telegram: edits.__telegram };
        try { const r = await api("/api/settings/alerts", { method: "PUT", body: JSON.stringify(body) }); data.rules = r.rules; data.notify = r.notify; toast("Alert settings saved", "ok"); drawRules(); }
        catch (e) { toast(e.message, "crit"); }
      });
      rulesBox.replaceChildren(...rows, h("div", { class: "row between mt" }, notify, save),
        me.can_act ? "" : h("div", { class: "notebox s-warn mt" }, px("lock"), h("span", { text: viewOnly(me) })));
    }
    load();
    const el = h("div", { class: "view stack" }, pageHead("Alerts", "An alert fires once when a limit is passed for its hold time, and resolves once. Amber on the page is the early warning."),
      card("Active now", "warn", "", active), h("div", { class: "grid g-2" }, card("Rules", "gear", "", rulesBox), card("History", "clock", h("span", { class: "sub", text: "last 100" }), events)));
    function draw(d) {
      const list = d.alerts || [];
      const s = list.map((a) => a.key + a.since).join("|");
      if (s === sig && active.children.length) return;
      sig = s;
      active.replaceChildren(...(list.length ? list.map((a) => h("div", { class: "notebox s-crit" }, px("cross"), h("span", {}, h("b", { text: a.label }), ` · ${a.msg} · since ${fmt.when(a.since)}`)))
        : [h("div", { class: "row" }, tag("ok", "All clear"), h("span", { class: "sub", text: "No active alerts" }))]));
    }
    return { el, update: draw, destroy: () => clearInterval(t) };
  }

  function legend() {
    return h("div", { class: "legend" },
      h("div", {}, tag("ok", "OK"), h("span", { text: "Working, inside its limits" })),
      h("div", {}, tag("warn", "Near limit"), h("span", { text: "Getting close, or slow: have a look soon" })),
      h("div", {}, tag("crit", "Failing"), h("span", { text: "Down, crashed, unhealthy or over its limit" })),
      h("div", {}, tag("info", "Info"), h("span", { text: "Neutral: traffic, starting up, an action" })),
      h("div", {}, tag("pause", "Stopped"), h("span", { text: "Stopped or paused on purpose" })),
      h("div", {}, tag("idle", "Waiting"), h("span", { text: "No data yet, or switched off" })));
  }
  function keysList() {
    const k = [["1 … 6", "Home, System, Containers, Services, Alerts, Settings"], ["t", "Light or dark"], ["p", "Pause or resume live updates"], ["/", "Search containers or logs"], ["?", "This help"], ["Esc", "Close a dialog"]];
    return h("dl", { class: "keys" }, k.flatMap(([a, b]) => [h("dt", {}, h("kbd", { text: a })), h("dd", { style: { margin: 0 }, text: b })]));
  }

  function SettingsView() {
    const me = App.me || {};
    const pw = powerCard();
    const theme = pref.get("theme", "auto");
    const liveSw = toggle("Live updates", App.live, (v) => setLive(v), { tip: "Off: the page stops updating and the Pi rests (p)" }); liveSw.setAttribute("data-live-switch", "");
    const el = h("div", { class: "view stack" }, pageHead("Settings", "Display choices are saved in this browser only."),
      h("div", { class: "grid g-2" },
        card("Appearance", "sun", "", h("div", { class: "stack" },
          h("div", { class: "row between" }, h("span", { text: "Theme" }), seg([["dark", "Dark", "Phosphor green on black"], ["light", "Light", "Beige workstation"], ["auto", "Auto", "Follow your device"]], theme, (v) => { pref.set("theme", v); applyTheme(v); }, "Theme")),
          toggle("Scanlines", document.documentElement.classList.contains("scan"), (v) => { document.documentElement.classList.toggle("scan", v); pref.set("scan", v ? "1" : "0"); }, { tip: "A faint CRT texture over the page" }),
          toggle("Reduce motion", document.documentElement.classList.contains("calm"), (v) => { document.documentElement.classList.toggle("calm", v); pref.set("calm", v ? "1" : "0"); }, { tip: "No animations. Your device's own setting is followed too." }),
          liveSw)),
        card("You", "lock", "", h("dl", { class: "kv" }, ...[[me.via === "password" ? "Signed in with" : "Tailscale login", me.via === "password" ? "dashboard password" : (me.login || "(none: local or demo)")], ["Name", me.name || "–"], ["Can change things", me.can_act ? "yes" : "no, view only"],
          ["Reboot allowed", me.actions && me.actions.reboot ? "yes" : "no"], ["Restarts allowed", me.actions && me.actions.restart ? "yes" : "no"], ["Version", me.version || "–"]]
          .flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })])),
          me.via === "password" ? h("div", { class: "row mt" }, h("button", { type: "button", class: "btn", onclick: signOut }, px("lock"), "Sign out")) : "")),
      pw.el,
      h("div", { class: "grid g-2" },
        card("Colour key", "info", "", legend()),
        card("Keyboard", "prompt", "", keysList())),
      card("Privacy", "lock", "", h("ul", { class: "note", style: { margin: 0, paddingLeft: "18px" } },
        h("li", { text: "Only reachable through your Tailscale network. Nothing is published to the internet." }),
        h("li", { text: "This page loads nothing from other websites: fonts and code come from the Pi." }),
        h("li", { text: "Container environment variables and process command lines are never collected." }),
        h("li", { text: "History stays on the Pi for 7 days, then it's deleted." }))));
    return { el, update: () => pw.refresh() };
  }

  // ------------------------------------------------------------------ help
  function openHelp() {
    const dlg = $("#help");
    $("#help-body").replaceChildren(keysList(), h("div", { class: "hd" }, h("span", { class: "t" }, px("info"), "Colour key")), legend(),
      h("p", { class: "note mt", text: "Hover anything (or long-press on a phone) for a short explanation." }));
    $("#help-close").onclick = () => dlg.close();
    Tip.hide();
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }

  // ------------------------------------------------------------------ router
  const ROUTES = { "": HomeView, system: SystemView, containers: ContainersView, c: ContainerView, services: ServicesView, alerts: AlertsView, settings: SettingsView };
  function render() {
    const parts = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
    const [name, arg] = parts;
    const View = ROUTES[name] || HomeView;
    if (App.view && App.view.destroy) App.view.destroy();
    Tip.hide();
    App.view = View(arg);
    [...App.view.el.children].forEach((c, i) => c.style.setProperty("--i", Math.min(i, 8)));
    main.replaceChildren(App.view.el);
    if (App.snap && App.view.update) App.view.update(App.snap);
    const key = name === "c" ? "containers" : name || "home";
    document.querySelectorAll(".nav a").forEach((a) => { if (a.dataset.route === key) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    document.title = `PI//COMMAND · ${name ? (arg || name) : "home"}`;
    if (render.done) { main.focus({ preventScroll: true }); if (!(name === "system" && arg)) window.scrollTo(0, 0); }
    render.done = true;
  }
  window.addEventListener("hashchange", render);
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, select, textarea, dialog") || e.metaKey || e.ctrlKey || e.altKey) return;
    const map = { 1: "#/", 2: "#/system", 3: "#/containers", 4: "#/services", 5: "#/alerts", 6: "#/settings" };
    if (map[e.key]) location.hash = map[e.key];
    else if (e.key === "t") $("#themebtn").click();
    else if (e.key === "p") $("#pausebtn").click();
    else if (e.key === "?") openHelp();
    else if (e.key === "/") { const s = $("#ct-search") || $("#log-search"); if (s) { e.preventDefault(); s.focus(); } }
  });
  if (window.matchMedia) {
    const mq = matchMedia("(prefers-color-scheme: light)");
    if (mq.addEventListener) mq.addEventListener("change", () => { if (pref.get("theme", "auto") === "auto") applyTheme("auto"); });
  }

  // ------------------------------------------------------------------ start
  $("#themebtn").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    pref.set("theme", next); applyTheme(next);
  });
  $("#pausebtn").addEventListener("click", () => setLive(!App.live));
  $("#helpbtn").addEventListener("click", openHelp);
  applyTheme(pref.get("theme", "auto"));
  (async () => {
    try { App.me = await api("/api/me"); } catch (e) { App.me = { can_act: false, actions: {} }; }
    try { onSnap(await api("/api/snapshot")); } catch (e) { /* stream will retry */ }
    render();
    setLive(App.live);
    await seedRings();
    if (App.snap && App.view && App.view.update) App.view.update(App.snap);
  })();
})();
