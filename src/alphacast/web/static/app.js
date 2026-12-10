/* alphacast dashboard: routing, pages and the analyst. Reads one bundle (data.json).
   Served by the API (live: the analyst asks the RAG endpoint) or as a static site (the analyst
   searches the knowledge base in the browser). */
(function () {
  "use strict";
  const AC = window.ACCharts;
  const $ = (s, r = document) => r.querySelector(s);
  let D = null;
  const state = { fanSpan: 30, histSpan: 182, accH: 1, ptH: 1, wH: 7, hidden: {}, chat: [], busy: false };

  // ------------------------------------------------------------------ icons (24px, stroke)
  const ICONS = {
    outlook: '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    history: '<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>',
    target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    gem: '<path d="M6 3h12l4 6-10 12L2 9z"/><path d="M2 9h20"/><path d="M10 3 8 9l4 12 4-12-2-6"/>',
    chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 9h8M8 13h5"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    down: '<path d="M12 5v14M6 13l6 6 6-6"/>',
    right: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    chev: '<path d="M6 9l6 6 6-6"/>',
    send: '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/>',
    spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
    coins: '<ellipse cx="9" cy="7" rx="6" ry="3"/><path d="M3 7v5c0 1.7 2.7 3 6 3s6-1.3 6-3V7"/><path d="M9 15v2c0 1.7 2.7 3 6 3s6-1.3 6-3v-5c0-1.7-2.7-3-6-3"/>',
    range: '<path d="M4 12h16"/><path d="M4 8v8M20 8v8"/><circle cx="12" cy="12" r="2"/>',
    shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    flow: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
    download: '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M5 21h14"/>',
    ext: '<path d="M14 4h6v6"/><path d="M20 4 10 14"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
  };
  const GITHUB = '<path fill="currentColor" stroke="none" d="M12 .5a11.5 11.5 0 0 0-3.6 22.4c.6.1.8-.3.8-.6v-2c-3.2.7-3.9-1.5-3.9-1.5-.5-1.3-1.3-1.7-1.3-1.7-1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.7 1.3 3.4 1 .1-.8.4-1.3.7-1.6-2.6-.3-5.3-1.3-5.3-5.7 0-1.3.5-2.3 1.2-3.1-.1-.3-.5-1.5.1-3.1 0 0 1-.3 3.2 1.2a11 11 0 0 1 5.8 0C17.3 4.8 18.3 5.1 18.3 5.1c.6 1.6.2 2.8.1 3.1.8.8 1.2 1.8 1.2 3.1 0 4.4-2.7 5.4-5.3 5.7.4.4.8 1.1.8 2.2v3.2c0 .3.2.7.8.6A11.5 11.5 0 0 0 12 .5z"/>';
  const MARK = '<svg viewBox="0 0 36 36"><path d="M5 18 L33 3 L33 33 Z" fill="#4a9af2" fill-opacity=".28"/><path d="M5 18 L33 8 L33 28 Z" fill="#4a9af2" fill-opacity=".55"/><path d="M5 18 L33 13 L33 23 Z" fill="#4a9af2"/><circle cx="5" cy="18" r="4" fill="#ef7a3a"/></svg>';
  const icon = (n, cls = "i") => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${n === "github" ? GITHUB : ICONS[n]}</svg>`;

  // ------------------------------------------------------------------ formatting
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tau = (x, d = 6) => `τ${(+x).toFixed(d)}`;
  const chg = (x, b) => 100 * (x / b - 1);
  const MINUS = "−";
  const sgn = (v, d = 1) => `${v >= 0 ? "+" : MINUS}${Math.abs(v).toFixed(d)}%`;
  const pct = (v, d = 0) => `${(v * 100).toFixed(d)}%`;
  const axisNum = (v) => String(+(+v).toPrecision(3));
  const num = (v, d = 0) => (+v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }).replace("-", MINUS);
  function pill(v, eps = 0.05) {
    if (Math.abs(v) < eps) return `<span class="pill flat">${icon("right")}0.0%</span>`;
    return v > 0 ? `<span class="pill up">${icon("up")}${sgn(v)}</span>` : `<span class="pill down">${icon("down")}${sgn(v)}</span>`;
  }
  const fmtD = (t, o) => new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...o }).format(new Date(t));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const dd2 = (d) => String(d.getUTCDate()).padStart(2, "0");
  const dShort = (t) => { const d = new Date(t); return `${WD[d.getUTCDay()]} ${dd2(d)} ${MON[d.getUTCMonth()]}`; };
  const dLong = (t) => { const d = new Date(t); return `${dd2(d)} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  const hhmm = (t) => fmtD(t, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  const dayT = (s) => Date.parse(`${s}T00:00:00Z`);
  const T = (iso) => Date.parse(iso);

  // ------------------------------------------------------------------ data helpers
  const L = () => D.meta.levels;
  const q = (r, lvl) => r.q[L().findIndex((x) => Math.abs(x - lvl) < 1e-9)];
  const label = (m) => D.meta.labels[m] || m;
  const modelColor = (m) => { const i = D.meta.models.indexOf(m); const p = AC.palette(); return i >= 0 ? p.s[i] : p.neutral; };
  const metric = (freq, h, model) => D.metrics.find((r) => r.freq === freq && r.h === h && r.model === model);
  const leaning = (p) => p >= 0.56 ? "tilted upward" : p <= 0.44 ? "tilted downward" : "a toss-up: a rise and a fall are about equally likely";
  const whenD = (h) => (h === 1 ? "1 day ahead" : `${h} days ahead`);

  // ------------------------------------------------------------------ live chain data (live.js reads the pool every block, ~12 s)
  const LIVE = window.ACLive || null;
  const lstatus = () => (LIVE ? LIVE.status : "offline");
  const lv = () => (LIVE && LIVE.state && (LIVE.status === "live" || LIVE.status === "stale") ? LIVE.state : null);
  const snap = () => { const f = D.forecast["1d"] || [], d = D.daily; return f.length ? f[0].last : d.close[d.close.length - 1]; };
  const ltime = (s) => s.time || s.fetched;
  const chg24 = (s) => (s && s.day && s.day.price ? chg(s.price, s.day.price) : null);
  const upColor = () => getComputedStyle(document.documentElement).getPropertyValue("--up").trim();
  function ago(t) {
    const s = Math.max(0, Math.round((Date.now() - t) / 1000));
    if (s < 60) return `${s}s ago`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m} min ago`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h}h ${String(m % 60).padStart(2, "0")}m ago`;
    const dd = Math.floor(h / 24);
    return dd < 7 ? `${dd}d ${h % 24}h ago` : `${dd} days ago`;
  }
  const agoEl = (t) => `<span class="tnum" data-ago="${t}">${ago(t)}</span>`;
  // A daily row is labelled by its date (00:00 UTC) but its close is the last price of that day.
  const DAY = 86400000;
  const closeT = (label) => label + DAY;
  // the daily forecast whose close is the next one still ahead of time t
  const nextRow = (f, t) => f.find((r) => closeT(T(r.target)) > t);
  const dataTo = () => `end of ${dLong(T(D.meta.asof))}`;
  const updated = () => (D.meta.made ? ` · updated ${agoEl(T(D.meta.made))}` : "");
  // countdown to the next scheduled forecast run (forecast.yml: daily at 00:23 UTC)
  function until(t) {
    let s = Math.round((t - Date.now()) / 1000);
    if (s <= 0) return "due now";
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    s %= 60;
    return `in ${h ? `${h}h ` : ""}${String(m).padStart(h ? 2 : 1, "0")}m ${String(s).padStart(2, "0")}s`;
  }
  const untilEl = (t) => `<span class="tnum" data-until="${t}">${until(t)}</span>`;
  function nextRun() {
    const base = D.meta.made ? T(D.meta.made) : Date.now();
    let t = Math.floor(base / DAY) * DAY + 23 * 60000;
    while (t <= base) t += DAY;
    return t;
  }
  // a number that follows the chain: when it changes, it counts to the new value and flashes (animateTicks)
  const TICK_FMT = { tau: (v) => tau(v), block: (v) => `#${num(Math.round(v))}`, usd: (v) => `$${v.toFixed(v < 10 ? 3 : 2)}` };
  const tickEl = (key, v, fmt) => `<span data-tick="${key}" data-v="${v}" data-fmt="${fmt}">${TICK_FMT[fmt](v)}</span>`;
  const tickPrev = {};
  const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  function animateTicks() {
    document.querySelectorAll("[data-tick]").forEach((e) => {
      const k = e.dataset.tick, v = +e.dataset.v, prev = tickPrev[k], fmt = TICK_FMT[e.dataset.fmt];
      tickPrev[k] = v;
      if (prev === undefined || fmt(prev) === fmt(v)) return;
      e.classList.add("tick", v > prev ? "up" : "down");
      if (reduceMotion()) return;
      const t0 = performance.now(), dur = 700;
      const step = (now) => {
        const a = Math.min(1, (now - t0) / dur);
        e.textContent = fmt(prev + (v - prev) * (1 - (1 - a) ** 3));
        if (a < 1 && e.isConnected) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  }

  // ------------------------------------------------------------------ islands (re-renderable parts of a page)
  let islands = {};
  const island = (id, fn, cls = "stack") => { islands[id] = fn; return `<div id="${id}" class="${cls}"></div>`; };
  const runIsland = (id) => { const e = document.getElementById(id); if (e && islands[id]) islands[id](e); };
  const seg = (key, isl, opts) => `<div class="seg" role="tablist">${opts.map(([v, t]) =>
    `<button type="button" data-set="${key}" data-val="${v}" data-island="${isl}" class="${String(state[key]) === String(v) ? "on" : ""}">${t}</button>`).join("")}</div>`;

  // ------------------------------------------------------------------ shared components
  function head(title, sub, chips) {
    return `<header class="phead"><div class="eyebrow">Bittensor · Subnet ${D.meta.netuid} (RedTeam) · dTAO alpha</div>
      <h1>${title}</h1><p>${sub}</p>${chips ? `<div class="chips">${chips.map((c) => `<span class="chip">${c}</span>`).join("")}</div>` : ""}</header>`;
  }
  const sec = (title, sub, right = "") => `<div class="sec"><div><h2>${title}</h2>${sub ? `<p>${sub}</p>` : ""}</div>${right}</div>`;
  const kpi = (lbl, val, foot, ic, gold, attr = "") => `<div class="card kpi" ${attr}><div class="lbl">${lbl}</div>${ic ? `<div class="ico ${gold ? "gold" : ""}">${icon(ic)}</div>` : ""}
      <div class="val">${val}</div>${foot ? `<div class="kfoot">${foot}</div>` : ""}</div>`;
  const callout = (k, body, muted, ic = "spark") => `<div class="callout"><div class="ico">${icon(ic)}</div><div><h4>${k}</h4><p>${body}</p>${muted ? `<p class="muted">${muted}</p>` : ""}</div></div>`;
  const cardH = (title, sub, right = "") => `<div class="card-h"><div><h3>${title}</h3>${sub ? `<p>${sub}</p>` : ""}</div>${right}</div>`;
  const more = (title, sub, body) => `<details class="more"><summary>${title}${sub ? `<small>${sub}</small>` : ""}<span class="chev">${icon("chev")}</span></summary><div class="body">${body}</div></details>`;

  // parts of a page that follow the chain: re-rendered in place (outerHTML) on every live update
  function heroStat() {
    const s = lv(), c0 = snap(), asof = T(D.meta.asof);
    if (!s) {
      const wait = lstatus() === "loading" ? " · reading the chain…" : "";
      return `<div class="stat" data-live="hero"><div class="l">Price the forecast starts from<small>TAO per alpha · close of ${dLong(asof)}${wait}</small></div><div class="r">${tau(c0)}</div></div>`;
    }
    const r = nextRow(D.forecast["1d"], ltime(s));
    const where = r ? (s.price < q(r, 0.1) ? "below" : s.price > q(r, 0.9) ? "above" : "inside")
      + ` the 80% range for ${dShort(T(r.target))}` : "";
    return `<div class="stat" data-live="hero"><div class="l"><span class="live ${lstatus() === "live" ? "pulsing" : "off"}">Price now</span>
      <small>Block #${num(s.block)} · ${agoEl(ltime(s))}${where ? `<br>${sgn(chg(s.price, c0))} since the forecast, ${where}` : ""}</small></div>
      <div class="r">${tickEl("hero-price", s.price, "tau")}</div></div>`;
  }
  function priceKpi(kind) {
    const s = lv(), tag = `data-live="${kind}"`;
    if (s) {
      const c = chg24(s);
      return kpi("Price now", tickEl(`${kind}-price`, s.price, "tau"), `${c !== null ? `${pill(c)} over 24 hours · ` : ""}block #${num(s.block)}, ${agoEl(ltime(s))}`, "coins", true, tag);
    }
    if (kind === "kpi-hist") {
      const d = D.daily, n = d.date.length, c30 = d.close[Math.max(0, n - 31)];
      return kpi("Last close", tau(d.close[n - 1]), `${pill(chg(d.close[n - 1], c30))} change over the last 30 days`, "coins", true, tag);
    }
    const f = D.forecast["4h"], t0 = T(f[0].asof);
    return kpi("Price at forecast time", tau(f[0].last), `${dLong(t0)}, ${hhmm(t0)} UTC`, "coins", true, tag);
  }

  // ------------------------------------------------------------------ live market: the pool over the last 24 hours
  function lmHead() {
    const s = lv();
    if (!s) return '<div data-live="lm-head"></div>';
    const c = chg24(s);
    return `<div data-live="lm-head"><div class="lm-head"><div class="lm-price">${tickEl("lm-price", s.price, "tau")}</div>
      ${c !== null ? `${pill(c)}<span style="font-size:12.5px;color:var(--text-3)">over 24 hours</span>` : ""}</div>
      <div class="lm-meta"><span class="live ${lstatus() === "live" ? "pulsing" : "off"}"></span> Block ${tickEl("lm-block", s.block, "block")} · ${agoEl(ltime(s))}</div></div>`;
  }
  function lmSide() {
    const s = lv();
    if (!s) return '<div class="lm-side" data-live="lm-side"></div>';
    const st = (l, sub, r) => `<div class="stat"><div class="l">${l}${sub ? `<small>${sub}</small>` : ""}</div><div class="r">${r}</div></div>`;
    const H = (LIVE.history || []).filter((p) => p.time >= ltime(s) - DAY);
    const hrs = H.length > 1 ? (H[H.length - 1].time - H[0].time) / 3600000 : 0;
    const win = hrs >= 23 ? "24 h" : hrs >= 1 ? `${Math.round(hrs)} h` : `${Math.max(1, Math.round(hrs * 60))} min`;
    const ps = [...H.map((p) => p.price), s.price];
    return `<div class="lm-side" data-live="lm-side">
      ${H.length > 1 ? st(`High · ${win}`, "", tau(Math.max(...ps))) + st(`Low · ${win}`, "", tau(Math.min(...ps))) : ""}
      ${s.vol24 !== null && s.vol24 >= 0 ? st("Volume · 24 h", "TAO traded through the pool", `${num(s.vol24)} τ`) : ""}
      ${st("Pool depth", `and ${num(s.alphaIn)} alpha`, `${num(s.taoIn)} τ`)}
      ${s.moving ? st("Moving price", "the chain's smoothed price", tau(s.moving)) : ""}
      ${s.usd ? st("TAO in US dollars", s.usd24 !== null && s.usd24 !== undefined ? `${sgn(s.usd24)} over 24 hours` : "", `$${num(s.usd, 2)}`) : ""}
    </div>`;
  }
  function lmSpec() {
    const s = lv(), P = AC.palette(), up = upColor(), ref = snap();
    const H = LIVE.history.filter((p) => p.time >= ltime(s) - DAY), xs = H.map((p) => p.time), ys = H.map((p) => p.price);
    return {
      height: 270, right: 16, label: "SN61 pool price over the last 24 hours",
      x: { type: "time" }, y: { fmt: axisNum, title: "TAO per alpha", n: 4 },
      series: [{ name: "price", x: xs, y: ys, color: P.blue, width: 2, area: 0.08 },
        { name: "now", x: xs.slice(-1), y: ys.slice(-1), color: up, markers: true, r: 5, pulse: true }],
      hlines: [{ y: ref, label: `close of ${dLong(T(D.meta.asof))}` }],
      hoverX: xs,
      tooltip: (i, t) => ({ title: `${dShort(t)}, ${hhmm(t)} UTC`, rows: [{ color: P.blue, label: "Price", value: tau(ys[i]) },
        { label: `vs close of ${dShort(T(D.meta.asof))}`, value: sgn(chg(ys[i], ref)) }], note: `Block #${num(H[i].block)}` }),
    };
  }
  function liveMarket(el) {
    const s = lv(), head = cardH("Live market", "The SN61 pool, read from the chain in your browser. A new point arrives with every block, about every 12 seconds.");
    if (!s) {
      el.innerHTML = head + (lstatus() === "offline"
        ? '<p class="lm-meta">The chain could not be reached from this browser, so live prices are off. Everything else on this page still works.</p>'
        : '<div class="skel">Reading the pool from the chain…</div>');
      return;
    }
    const enough = LIVE.history.filter((p) => p.time >= ltime(s) - DAY).length >= 3;
    el.innerHTML = `${head}<div class="lm"><div>${lmHead()}${enough ? '<div class="ch"></div>' : '<div class="skel" style="height:270px">Loading the last 24 hours…</div>'}</div>${lmSide()}</div>`;
    if (enough) { const c = AC.xy($(".ch", el), lmSpec()); liveHooks["isl-lm"] = () => c && c.update(lmSpec()); }
  }
  const LIVE_PARTS = { hero: heroStat, "kpi-hist": priceKpi, "kpi-intra": priceKpi, "lm-head": lmHead, "lm-side": lmSide };

  function rangeTable(rows, freq) {
    const lo0 = Math.min(...rows.map((r) => q(r, 0.025))), hi0 = Math.max(...rows.map((r) => q(r, 0.975)));
    const pad = (hi0 - lo0) * 0.04, lo = lo0 - pad, hi = hi0 + pad, x = (v) => (100 * (v - lo)) / (hi - lo);
    const c0 = rows[0].last;
    const body = rows.map((r) => {
      const t = T(r.target);
      const w = freq === "1d" ? whenD(r.h) : `In ${4 * r.h} hours`;
      const sub = freq === "1d" ? dShort(t) : `${dShort(t)}, ${hhmm(t)} UTC`;
      const bar = `<div class="rb"><div class="r95" style="left:${x(q(r, 0.025))}%;width:${x(q(r, 0.975)) - x(q(r, 0.025))}%"></div>
        <div class="r80" style="left:${x(q(r, 0.1))}%;width:${x(q(r, 0.9)) - x(q(r, 0.1))}%"></div>
        <div class="now" style="left:${x(c0)}%"></div><div class="med" style="left:${x(r.median)}%"></div></div>`;
      return `<tr><td><span class="strong">${w}</span><span class="sub">${sub}</span></td><td class="strong">${tau(r.median)}</td>
        <td>${pill(chg(r.median, c0))}</td><td class="tnum" style="color:var(--text-2)">${q(r, 0.1).toFixed(5)} – ${q(r, 0.9).toFixed(5)}</td>
        <td style="width:34%">${bar}</td><td class="r strong">${pct(r.p_up)}</td></tr>`;
    }).join("");
    return `<div class="tbl-wrap days"><table class="tbl"><thead><tr><th>Horizon</th><th>Median</th><th>Change</th>
      <th title="The price should land in this range 8 times out of 10">80% range</th><th>On a shared scale</th>
      <th class="r" title="Probability the price ends above today's">Chance up</th></tr></thead><tbody>${body}</tbody></table></div>
      <div class="legend" style="margin-top:14px"><span><i class="bx" style="background:rgba(var(--c-blue-rgb),.62)"></i>80% range</span>
      <span><i class="bx" style="background:rgba(var(--c-blue-rgb),.18)"></i>95% range</span>
      <span><i class="dt" style="background:var(--c-2)"></i>median</span><span><i class="dash"></i>current price</span></div>`;
  }

  function accuracyTable(freq) {
    const rows = D.metrics.filter((r) => r.freq === freq && r.model === D.meta.headline).sort((a, b) => a.h - b.h);
    const unit = (h) => (freq === "1d" ? `${h} day${h > 1 ? "s" : ""}` : `${4 * h} hours`);
    const prog = (v, target) => `<div class="prog"><div class="bar"><i style="width:${v * 100}%"></i><u style="left:${target}%"></u></div><span>${pct(v, 1)}</span></div>`;
    const body = rows.map((r) => `<tr><td class="strong">${unit(r.h)}</td><td>${prog(r.cov80, 80)}</td><td>${prog(r.cov95, 95)}</td>
      <td class="r">${r.w80.toFixed(1)}%</td><td class="r">${r.mape.toFixed(2)}%</td><td class="r strong">${sgn(r.skill * 100)}</td>
      <td class="r">${r.p !== null && r.p < 0.05 ? '<span class="badge yes">yes</span>' : '<span class="badge no">not yet</span>'}</td></tr>`).join("");
    return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Horizon</th>
      <th title="How often the real price landed inside the 80% range. Close to 80% (the tick) means the ranges are honest.">80% range held</th>
      <th title="How often the real price landed inside the 95% range. Close to 95% means honest.">95% range held</th>
      <th class="r" title="Average width of the 80% range as a share of the price. Narrower is more useful.">Typical 80% width</th>
      <th class="r" title="Typical distance between the median forecast and the real price.">Median miss</th>
      <th class="r" title="CRPS skill: how much better the whole forecast distribution scored than a random walk with historical volatility. Above 0 beats it.">vs random walk</th>
      <th class="r" title="Diebold-Mariano test on CRPS: yes when p < 0.05, i.e. the edge is unlikely to be luck.">Solid?</th>
      </tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function skillChart(el, freq) {
    const models = D.meta.models.filter((m) => D.metrics.some((r) => r.freq === freq && r.model === m));
    const hs = [...new Set(D.metrics.filter((r) => r.freq === freq).map((r) => r.h))].sort((a, b) => a - b);
    const hidden = state.hidden[freq] || (state.hidden[freq] = {});
    const unit = (h) => (freq === "1d" ? `${h} day${h > 1 ? "s" : ""} ahead` : `${4 * h} hours ahead`);
    el.innerHTML = `<div class="legend click" style="margin-bottom:12px">${models.map((m) =>
      `<span data-hide="${m}" data-freq="${freq}" class="${hidden[m] ? "off" : ""}"><i class="ln" style="background:${modelColor(m)};${m === D.meta.headline ? "height:4px" : ""}"></i>${esc(label(m))}</span>`).join("")}
      </div><div class="ch"></div>`;
    const series = models.map((m) => {
      const rows = hs.map((h) => metric(freq, h, m));
      return { name: m, x: hs, y: rows.map((r) => (r ? r.skill * 100 : null)), color: modelColor(m), width: m === D.meta.headline ? 3.2 : 1.8,
        markers: true, r: m === D.meta.headline ? 4.5 : 3.2, hidden: !!hidden[m] };
    });
    AC.xy($(".ch", el), {
      height: 380, series, label: "Forecast skill by horizon",
      x: { type: "linear", min: hs[0] - 0.25, max: hs[hs.length - 1] + 0.25, ticks: hs, fmt: (h) => (freq === "1d" ? `${h}d` : `${4 * h}h`), title: freq === "1d" ? "days ahead" : "hours ahead" },
      y: { fmt: (v) => `${v > 0 ? "+" : v < 0 ? MINUS : ""}${Math.abs(v)}%`, title: "CRPS skill vs random walk" },
      hlines: [{ y: 0, dash: "3 4" }], hoverX: hs,
      tooltip: (i, h) => ({
        title: unit(h),
        rows: series.filter((s) => !s.hidden && s.y[i] !== null).sort((a, b) => b.y[i] - a.y[i])
          .map((s) => ({ color: s.color, label: esc(label(s.name)), value: sgn(s.y[i]) })),
      }),
    });
  }

  // ------------------------------------------------------------------ page: 7-day outlook
  function pageOutlook() {
    const f = D.forecast["1d"];
    if (!f || !f.length) return head("7-day outlook", "No forecast yet. Run <code>alphacast train-prob</code> first.");
    const c0 = f[0].last, r1 = f[0], r7 = f[f.length - 1], asof = T(D.meta.asof);
    const lo95 = q(r7, 0.025), hi95 = q(r7, 0.975), span = hi95 - lo95, pos = (v) => (100 * (v - lo95)) / span;
    const nModels = Object.keys(r1.weights || {}).length;
    const acc = D.metrics.filter((r) => r.freq === "1d" && r.model === D.meta.headline).sort((a, b) => a.h - b.h);
    const solid = acc.filter((r) => r.p !== null && r.p < 0.05).map((r) => r.h);
    const rN = nextRow(f, Date.now()) || r7;  // the first forecast day still ahead (tomorrow, when the forecast is fresh)

    const hero = `<section class="hero"><div class="hero-grid"><div>
        <div class="eyebrow">Bottom line · next 7 days</div>
        <div class="big"><small>τ</small>${r7.median.toFixed(6)}</div>
        <div class="meta">Expected price on <b style="color:var(--text)">${dShort(T(r7.target))}</b> ${pill(chg(r7.median, c0))}</div>
        <p class="lead">An <b>80% chance</b> it lands between <b>${tau(q(r7, 0.1), 5)}</b> and <b>${tau(q(r7, 0.9), 5)}</b>,
          that is ${sgn(chg(q(r7, 0.1), c0), 0)} to ${sgn(chg(q(r7, 0.9), c0), 0)} from today.</p>
        <div class="ruler" aria-hidden="true"><div class="track">
          <div class="b95" style="left:0;width:100%"></div>
          <div class="b80" style="left:${pos(q(r7, 0.1))}%;width:${pos(q(r7, 0.9)) - pos(q(r7, 0.1))}%"></div>
          <div class="b50" style="left:${pos(q(r7, 0.25))}%;width:${pos(q(r7, 0.75)) - pos(q(r7, 0.25))}%"></div>
          <div class="now" style="left:${pos(c0)}%"></div><div class="med" style="left:${pos(r7.median)}%"></div></div>
          <div class="ticks"><span style="left:${pos(q(r7, 0.1))}%"><b>${q(r7, 0.1).toFixed(5)}</b>10th pct</span>
          ${Math.min(Math.abs(pos(c0) - pos(q(r7, 0.1))), Math.abs(pos(c0) - pos(q(r7, 0.9)))) > 17 ? `<span style="left:${pos(c0)}%"><b>${c0.toFixed(5)}</b>today</span>` : ""}
          <span style="left:${pos(q(r7, 0.9))}%"><b>${q(r7, 0.9).toFixed(5)}</b>90th pct</span></div></div>
        <p class="muted">The direction is ${leaning(r7.p_up)} (${pct(r7.p_up)} chance of ending higher). Treat the ranges as the
          useful part: in backtests they held about as often as promised, while day-to-day direction stayed close to a coin flip.</p>
      </div><div class="hero-side">
        ${heroStat()}
        <div class="stat"><div class="l">Next forecast close<small>${dShort(T(rN.target))} · 80% range ${q(rN, 0.1).toFixed(5)} – ${q(rN, 0.9).toFixed(5)}</small></div><div class="r">${tau(rN.median)}${pill(chg(rN.median, c0))}</div></div>
        <div class="stat"><div class="l">Chance of ending higher<small>after 7 days</small></div><div class="r">${pct(r7.p_up)}<div class="meter"><i style="width:${r7.p_up * 100}%"></i></div></div></div>
        <div class="stat"><div class="l">A 10%+ move in 7 days<small>chance of ending ≥10% below · above today</small></div><div class="r">${pct(r7.p_dn10)} ↓ · ${pct(r7.p_up10)} ↑</div></div>
      </div></div></section>`;

    const fan = (el) => {
      el.innerHTML = cardH("Forecast fan", "Recent price and the forecast distribution: darker bands are more likely. Hover for exact values.",
        seg("fanSpan", "isl-fan", [[30, "1M"], [60, "2M"], [90, "3M"], [180, "6M"], [365, "1Y"]])) +
        `<div class="legend" style="margin-bottom:10px"><span><i class="ln" style="background:var(--c-1)"></i>Actual</span>
        <span><i class="ln" style="background:var(--c-2)"></i>Median forecast</span><span><i class="bx" style="background:rgba(var(--c-blue-rgb),.45)"></i>50%</span>
        <span><i class="bx" style="background:rgba(var(--c-blue-rgb),.26)"></i>80%</span><span><i class="bx" style="background:rgba(var(--c-blue-rgb),.14)"></i>95%</span>
        ${lv() ? '<span><i class="dt" style="background:var(--up)"></i>Live price now</span>' : ""}</div><div class="ch"></div>`;
      const dd = D.daily, n = dd.date.length, k = Math.min(n, state.fanSpan);
      const hx = dd.date.slice(n - k).map((d) => closeT(dayT(d))), hy = dd.close.slice(n - k);
      const x0 = closeT(T(f[0].asof)), fx = [x0, ...f.map((r) => closeT(T(r.target)))];
      const band = (a, b, alpha) => ({ x: fx, lo: [c0, ...f.map((r) => q(r, a))], hi: [c0, ...f.map((r) => q(r, b))], alpha });
      const mk = () => {
      const s = lv(), tl = s && ltime(s), up = upColor();
      const hoverX = [...hx, ...fx.slice(1), ...(s ? [tl] : [])];
      const lastX = Math.max(fx[fx.length - 1], tl || 0);
      return {
        height: 420, right: 118, label: "Price history and 7-day forecast fan",
        x: { type: "time", min: hx[0], max: lastX + Math.max(1, k / 40) * DAY },
        y: { fmt: axisNum, title: "TAO per alpha", n: 5 },
        bands: [band(0.025, 0.975, 0.14), band(0.1, 0.9, 0.26), band(0.25, 0.75, 0.45)],
        series: [{ name: "actual", x: hx, y: hy, color: AC.palette().blue, width: 2 },
          { name: "median", x: fx, y: [c0, ...f.map((r) => r.median)], color: AC.palette().orange, width: 2, markers: true, r: 3.5 },
          ...(s ? [{ name: "live", x: [tl], y: [s.price], color: up, markers: true, r: 5.5, pulse: true }] : [])],
        vlines: s ? [{ x: tl, label: "now" }] : [],
        endLabels: [{ y: q(r7, 0.9), text: `90th ${q(r7, 0.9).toFixed(5)}` }, { y: r7.median, text: `median ${r7.median.toFixed(5)}`, bold: true },
          { y: q(r7, 0.1), text: `10th ${q(r7, 0.1).toFixed(5)}` }],
        hoverX,
        tooltip: (i, t) => {
          if (s && i === hoverX.length - 1) {
            const r = nextRow(f, tl);
            return { title: `Now · ${dShort(t)}, ${hhmm(t)} UTC`, rows: [{ color: up, label: "Live price", value: tau(s.price) },
              { label: "Since the forecast", value: sgn(chg(s.price, c0)) },
              ...(r ? [{ label: `80% range, ${dShort(T(r.target))}`, value: `${q(r, 0.1).toFixed(5)} – ${q(r, 0.9).toFixed(5)}` }] : [])],
              note: `Read from block #${num(s.block)}` };
          }
          if (i < hx.length) return { title: `Close of ${dShort(t - DAY)}`, rows: [{ color: AC.palette().blue, label: "Actual", value: tau(hy[i]) }] };
          const r = f[i - hx.length];
          return { title: `Close of ${dShort(t - DAY)} · ${whenD(r.h)}`, rows: [
            { color: AC.palette().orange, label: "Median", value: tau(r.median) },
            { label: "80% range", value: `${q(r, 0.1).toFixed(5)} – ${q(r, 0.9).toFixed(5)}` },
            { label: "95% range", value: `${q(r, 0.025).toFixed(5)} – ${q(r, 0.975).toFixed(5)}` },
            { label: "Chance up", value: pct(r.p_up) }] };
        },
      };
      };
      const chart = AC.xy($(".ch", el), mk());
      liveHooks["isl-fan"] = () => chart && chart.update(mk());
    };

    const lvls = [0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.975];
    const qtab = `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Horizon</th>${lvls.map((l) => `<th class="r">${+(l * 100).toFixed(1)}%</th>`).join("")}</tr></thead>
      <tbody>${f.map((r) => `<tr><td><span class="strong">${whenD(r.h)}</span><span class="sub">${dShort(T(r.target))}</span></td>${lvls.map((l) =>
        `<td class="r ${l === 0.5 ? "strong" : ""}">${q(r, l).toFixed(6)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;

    const weights = (el) => {
      const r = f.find((x) => x.h === state.wH) || r7;
      const rows = Object.entries(r.weights).sort((a, b) => b[1] - a[1]).map(([m, w]) => ({ label: label(m), value: w * 100, color: modelColor(m) }));
      el.innerHTML = `<div class="card-h"><div><p style="margin:0">Weights chosen out of sample by minimising CRPS on earlier data, per horizon.</p></div>${
        seg("wH", "isl-w", f.map((x) => [x.h, `${x.h}d`]))}</div><div class="ch"></div>`;
      AC.hbar($(".ch", el), { rows, fmt: (v) => `${v.toFixed(1)}%`, valueLabel: "weight", xTitle: "weight in the headline blend (%)", label: "Model weights" });
    };

    return `<div class="view">${head("7-day <em>outlook</em>",
      "Where the SN61 alpha price is likely to be over the next week, shown as ranges rather than a single guess. Built from on-chain pool data and tested day by day without look-ahead.",
      [`Data to <b>${dataTo()}</b>${updated()}`, `Next update ${untilEl(nextRun())}`, `<b>${nModels}</b> models combined`,
        ...(D.meta.n_oos ? [`Backtested on <b>${D.meta.n_oos}</b> out-of-sample days`] : [])])}
      ${hero}
      <div class="card">${island("isl-lm", liveMarket)}</div>
      ${sec("The week ahead", "Median forecast and the range the price should land in, for each of the next 7 days.")}
      <div class="card">${rangeTable(f, "1d")}</div>
      <div class="card">${island("isl-fan", fan)}</div>
      ${sec("How reliable have these ranges been?", "Scored on every day of the out-of-sample backtest. Hover a column name for what it means.")}
      <div class="grid g3">
        ${kpi("80% ranges held, 1 day ahead", acc[0] ? pct(acc[0].cov80) : "n/a", "Target 80%. Close means the ranges are honest.", "shield", true)}
        ${kpi("Better than a random walk, 1 day", acc[0] ? sgn(acc[0].skill * 100) : "n/a", "CRPS skill; above 0 beats the standard baseline.", "target")}
        ${kpi("Edge is statistically solid up to", solid.length ? `${Math.max(...solid)} day${Math.max(...solid) > 1 ? "s" : ""}` : "n/a", "Beyond that the forecast is about as good as the baseline.", "range")}
      </div>
      <div class="card">${accuracyTable("1d")}</div>
      ${more("How the headline forecast is blended", "· model weights per horizon", island("isl-w", weights))}
      ${more("Full quantile table", "· TAO per alpha, by percentile", qtab)}
    </div>`;
  }

  // ------------------------------------------------------------------ page: next 24 hours
  function pageIntraday() {
    const f = D.forecast["4h"];
    if (!f || !f.length) return head("Next 24 hours", "No intraday forecast yet. Run <code>alphacast train-prob --intraday</code>.");
    const c0 = f[0].last, t0 = T(f[0].asof), last = f[f.length - 1];
    const cards = f.map((r) => kpi(`In ${4 * r.h} hours · ${hhmm(T(r.target))} UTC`, tau(r.median),
      `${pill(chg(r.median, c0))} 80% range ${q(r, 0.1).toFixed(5)} – ${q(r, 0.9).toFixed(5)} · ${pct(r.p_up)} chance up`, "clock")).join("");
    return `<div class="view">${head("Next <em>24 hours</em>", "A short-range outlook built on 4-hour on-chain bars.",
      [`Data to <b>${dLong(t0)}, ${hhmm(t0)} UTC</b>${updated()}`])}
      ${callout("Next 24 hours", `By <b>${dShort(T(last.target))}, ${hhmm(T(last.target))} UTC</b> the price should most likely sit between
        <b>${tau(q(last, 0.1), 5)}</b> and <b>${tau(q(last, 0.9), 5)}</b> (80% range, ${sgn(chg(q(last, 0.1), c0))} to ${sgn(chg(q(last, 0.9), c0))}).`,
        "Built on 4-hour bars. Best used as a guide to how much the price may swing, not to which way it will go.", "clock")}
      <div class="card">${island("isl-lm", liveMarket)}</div>
      <div class="grid g4">${priceKpi("kpi-intra")}${cards}</div>
      ${sec("Range by horizon")}
      <div class="card">${rangeTable(f, "4h")}</div>
      ${sec("How reliable the intraday ranges have been", "Out-of-sample scores of the headline intraday forecast.")}
      <div class="card">${accuracyTable("4h")}</div>
      <div class="card">${cardH("Accuracy by horizon, per model", "Above 0 beats a random walk. Click a name to hide or show it.")}${island("isl-sk4", (el) => skillChart(el, "4h"))}</div>
    </div>`;
  }

  // ------------------------------------------------------------------ page: market history
  function pageHistory() {
    const spans = [[90, "3M"], [182, "6M"], [365, "1Y"], [0, "All"]];
    const body = (el) => {
      const d = D.daily, n = d.date.length, k = state.histSpan ? Math.min(n, state.histSpan + 1) : n, s0 = n - k;
      const xs = d.date.slice(s0).map(dayT), close = d.close.slice(s0), flow = d.net_tao_flow.slice(s0), rank = (d.net_rank || []).slice(s0);
      const spanLbl = spans.find((s) => s[0] === state.histSpan)[1];
      let hi = -Infinity, lo = Infinity, hiI = 0, loI = 0;
      close.forEach((v, i) => { if (v > hi) { hi = v; hiI = i; } if (v < lo) { lo = v; loI = i; } });
      const flow30 = d.net_tao_flow.slice(n - 30).reduce((a, b) => a + (b || 0), 0);
      const regimes = D.regimes.filter((r) => dayT(r.date) >= xs[0]);
      el.innerHTML = `<div class="grid g4">
          ${priceKpi("kpi-hist")}
          ${kpi(`High · ${spanLbl}`, tau(hi), dLong(xs[hiI]), "up")}
          ${kpi(`Low · ${spanLbl}`, tau(lo), dLong(xs[loI]), "down")}
          ${kpi("Net TAO flow, last 30 days", `${flow30 >= 0 ? "+" : MINUS}${num(Math.abs(flow30))} <small>τ</small>`, "Staked minus unstaked, excluding emission. Positive = buying pressure.", "flow")}
        </div>
        <div class="card">${cardH("Alpha price", "Log scale. Grey lines mark protocol changes that shift how emissions work.")}<div class="ch-price"></div></div>
        <div class="grid g2">
          <div class="card">${cardH("Net TAO flow into the pool", "Blue = net staking (buying), red = net unstaking (selling).")}<div class="ch-flow"></div></div>
          <div class="card">${cardH("Emission-share rank among all subnets", "Lower is better. Dotted line: the emission-gate bar at rank 32 (live from 27 Jul 2026); above it earns emission.")}<div class="ch-rank"></div></div>
        </div>`;
      const P = AC.palette(), s = lv(), tl = s && ltime(s);
      AC.xy($(".ch-price", el), {
        height: 400, label: "Alpha price history", x: { type: "time" }, y: { type: "log", fmt: axisNum, title: "TAO per alpha" },
        series: [{ name: "close", x: xs, y: close, color: P.blue, width: 2, area: 0.07 },
          ...(s ? [{ name: "live", x: [tl], y: [s.price], color: upColor(), markers: true, r: 4.5 }] : [])],
        vlines: regimes.map((r) => ({ x: dayT(r.date), label: r.short, dash: r.approximate ? "3 3" : null })),
        tooltip: (i, t) => {
          const reg = D.regimes.find((r) => r.date === d.date[s0 + i]);
          return { title: dLong(t), rows: [{ color: P.blue, label: "Close", value: tau(close[i]) },
            ...(flow[i] !== null ? [{ label: "Net TAO flow", value: `${flow[i] >= 0 ? "+" : MINUS}${num(Math.abs(flow[i]), 1)} τ` }] : [])],
            note: reg ? `<b>${esc(reg.title)}</b>` : "" };
        },
      });
      AC.xy($(".ch-flow", el), {
        height: 300, label: "Net TAO flow", x: { type: "time" }, y: { fmt: (v) => num(v), zero: true, title: "TAO / day" },
        series: [{ name: "flow", kind: "bars", x: xs, y: flow, pos: P.blue, neg: P.red }],
        tooltip: (i, t) => (flow[i] === null ? null : { title: dLong(t), rows: [{ color: flow[i] >= 0 ? P.blue : P.red, label: flow[i] >= 0 ? "Net staking" : "Net unstaking", value: `${flow[i] >= 0 ? "+" : MINUS}${num(Math.abs(flow[i]), 1)} τ` }] }),
        hoverX: xs,
      });
      AC.xy($(".ch-rank", el), {
        height: 300, label: "Emission-share rank", x: { type: "time" }, y: { invert: true, fmt: (v) => `#${v}`, title: "rank", min: 1 },
        series: [{ name: "rank", x: xs, y: rank, color: P.blue, width: 2 }],
        hlines: [{ y: 32 }],
        tooltip: (i, t) => (rank[i] === null || rank[i] === undefined ? null : { title: dLong(t), rows: [{ color: P.blue, label: "Rank", value: `#${rank[i]}` },
          ...(d.net_n_subnets ? [{ label: "of subnets", value: num(d.net_n_subnets[s0 + i]) }] : [])] }),
      });
      const rows = xs.map((t, i) => i).reverse().slice(0, 30);
      $("#isl-htab").innerHTML = `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Date</th><th class="r">Close</th><th class="r">High</th><th class="r">Low</th>
        <th class="r">Net TAO flow</th><th class="r">Rank</th><th class="r">Volume (τ)</th></tr></thead><tbody>${rows.map((i) => {
          const j = s0 + i, v = (c, dd) => (d[c] && d[c][j] !== null && d[c][j] !== undefined ? num(d[c][j], dd) : "–");
          return `<tr><td class="strong">${dLong(xs[i])}</td><td class="r">${d.close[j].toFixed(6)}</td><td class="r">${d.high ? d.high[j].toFixed(6) : "–"}</td>
            <td class="r">${d.low ? d.low[j].toFixed(6) : "–"}</td><td class="r">${v("net_tao_flow", 1)}</td><td class="r">${v("net_rank", 0)}</td><td class="r">${v("volume_tao", 0)}</td></tr>`;
        }).join("")}</tbody></table></div>`;
    };
    const timeline = `<ol class="tl">${D.regimes.map((r) => `<li><div class="d">${dLong(dayT(r.date))}${r.approximate ? " · approximate" : ""}</div>
      <h5>${esc(r.title)}</h5><p>${esc(r.description)}</p>${r.source ? `<a class="src" href="${esc(r.source)}" target="_blank" rel="noopener">Source ${icon("ext")}</a>` : ""}</li>`).join("")}</ol>`;
    return `<div class="view">${head("Market <em>history</em>", "Price, staking flows and emission rank, with the protocol changes that shaped them.")}
      <div style="margin:-8px 0 18px">${seg("histSpan", "isl-hist", spans)}</div>
      ${island("isl-hist", body)}
      ${sec("Protocol timeline", "Changes to how dTAO emits and prices alpha. They are features in the models and markers on the chart above.")}
      <div class="card">${timeline}</div>
      ${more("Daily data", "· the 30 most recent days of the selected period", `<div id="isl-htab"></div><button class="btn" data-action="csv">${icon("download")}Download the period as CSV</button>`)}
    </div>`;
  }

  // ------------------------------------------------------------------ page: model accuracy
  function pageAccuracy() {
    if (!D.metrics.length) return head("Model accuracy", "No metrics yet. Run <code>alphacast train-prob</code>.");
    const hs = [...new Set(D.metrics.filter((r) => r.freq === "1d").map((r) => r.h))].sort((a, b) => a - b);
    const compare = (el) => {
      const h = state.accH, P = AC.palette();
      const ms = D.metrics.filter((r) => r.freq === "1d" && r.h === h).sort((a, b) => b.skill - a.skill);
      const maxAbs = Math.max(...ms.map((r) => Math.abs(r.skill))) || 1;
      const dbar = (v) => { const w = (Math.abs(v) / maxAbs) * 50; return `<span class="dbar"><u></u><i style="${v >= 0 ? `left:50%;width:${w}%;background:${P.blue}` : `right:50%;width:${w}%;background:${P.red}`}"></i></span>`; };
      el.innerHTML = `<div class="grid g-7-5" style="align-items:start">
        <div class="card">${cardH("All models at this horizon", "Best first. The headline forecast is highlighted.")}
          <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Model</th><th title="CRPS skill vs the random walk">Skill</th>
          <th class="r" title="Diebold-Mariano test vs the random walk; < 0.05 = solid">p-value</th><th class="r" title="Target 80%">80% held</th>
          <th class="r" title="Average width of the 80% range">80% width</th></tr></thead><tbody>${ms.map((r) => `<tr class="${r.model === D.meta.headline ? "hl" : ""}">
            <td class="strong"><span class="sw" style="background:${modelColor(r.model)}"></span>${esc(label(r.model))}</td>
            <td class="tnum" style="white-space:nowrap">${dbar(r.skill)}${sgn(r.skill * 100)}</td>
            <td class="r">${r.p === null ? '<span class="badge gold">baseline</span>' : r.p < 0.05 ? `<span class="badge yes">${r.p.toFixed(3)}</span>` : r.p.toFixed(3)}</td>
            <td class="r">${pct(r.cov80, 1)}</td><td class="r">${r.w80.toFixed(1)}%</td></tr>`).join("")}</tbody></table></div></div>
        <div class="card">${cardH("Calibration", "On the dotted diagonal = honest probabilities.")}<div class="legend" style="margin-bottom:8px">
          <span><i class="ln" style="background:${modelColor(D.meta.headline)}"></i>${esc(label(D.meta.headline))}</span>
          <span><i class="ln" style="background:${P.neutral}"></i>${esc(label(D.meta.baseline))}</span><span><i class="dash"></i>perfect</span></div><div class="ch"></div></div></div>`;
      const cal = (D.calibration["1d"] || {})[String(h)] || {};
      const lv = (cal[D.meta.headline] || []).map((p) => p[0]);
      const ser = [D.meta.headline, D.meta.baseline].filter((m) => cal[m]).map((m) => ({
        name: m, x: cal[m].map((p) => p[0]), y: cal[m].map((p) => p[1]), color: m === D.meta.headline ? modelColor(m) : P.neutral, width: 2, markers: true, r: 3 }));
      AC.xy($(".ch", el), {
        height: 340, label: "Calibration", x: { type: "linear", min: 0, max: 1, ticks: [0, 0.25, 0.5, 0.75, 1], fmt: (v) => `${v * 100}%`, title: "forecast quantile level" },
        y: { min: 0, max: 1, ticks: [0, 0.25, 0.5, 0.75, 1], fmt: (v) => `${v * 100}%`, title: "observed share below" },
        series: [{ name: "perfect", x: [0, 1], y: [0, 1], color: P.tick, width: 1, dash: "3 4", noDot: true }, ...ser], hoverX: lv,
        tooltip: (i, l) => ({ title: `${+(l * 100).toFixed(1)}% quantile`, rows: ser.map((s) => ({ color: s.color, label: esc(label(s.name)), value: pct(s.y[i], 1) })),
          note: `Ideally ${+(l * 100).toFixed(1)}% of outcomes fall below it.` }),
      });
    };
    const point = (el) => {
      const pt = D.point;
      if (!pt) { el.innerHTML = "<p>No point-model run in this snapshot.</p>"; return; }
      const phs = [...new Set(pt.metrics.map((r) => r.horizon))].sort((a, b) => a - b);
      if (!phs.includes(state.ptH)) state.ptH = phs[0];
      const reg = pt.metrics.filter((r) => r.horizon === state.ptH && r.kind === "regressor").sort((a, b) => b.r2_oos_vs_rw - a.r2_oos_vs_rw);
      const cls = pt.metrics.filter((r) => r.horizon === state.ptH && r.kind === "classifier");
      el.innerHTML = `<div class="card-h"><div><p style="margin:0">Ten learners stacked to forecast the log return directly. None beats the random walk out of sample, and the stack shrinks toward it.</p></div>
        ${seg("ptH", "isl-pt", phs.map((h) => [h, `${h}d`]))}</div>
        <div class="grid g2" style="align-items:start"><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Learner</th><th class="r" title="Out-of-sample R² vs the random walk; above 0 beats it">R² vs RW</th>
        <th class="r">RMSE</th><th class="r" title="Share of days the sign of the move was right">Direction</th><th class="r">DM p</th></tr></thead><tbody>
        ${reg.map((r) => `<tr class="${r.model === "stack_nnls" ? "hl" : ""}"><td class="strong">${esc(r.model)}</td><td class="r">${r.r2_oos_vs_rw >= 0 ? "+" : MINUS}${Math.abs(r.r2_oos_vs_rw).toFixed(3)}</td>
          <td class="r">${r.rmse.toFixed(4)}</td><td class="r">${r.directional_accuracy !== null ? pct(r.directional_accuracy, 1) : "–"}</td><td class="r">${r.dm_pvalue_vs_rw !== null ? r.dm_pvalue_vs_rw.toFixed(3) : "–"}</td></tr>`).join("")}
        ${cls.map((r) => `<tr><td class="strong">${esc(r.model)} <span class="badge no">classifier</span></td><td class="r">–</td><td class="r">–</td><td class="r">${pct(r.directional_accuracy, 1)}</td><td class="r">–</td></tr>`).join("")}
        </tbody></table></div><div><h3 style="margin:0 0 4px;font-size:14px">Top features</h3><p style="margin:0 0 8px;color:var(--text-2);font-size:13px">XGBoost gain, ${state.ptH}-day model.</p><div class="ch"></div></div></div>`;
      const imp = (pt.importance[String(state.ptH)] || []).map(([f, g]) => ({ label: f, value: g }));
      if (imp.length) AC.hbar($(".ch", el), { rows: imp, rowH: 26, fmt: (v) => v.toFixed(3), valueLabel: "gain", label: "Feature importance" });
    };
    return `<div class="view">${head("Model <em>accuracy</em>", "How every model scored out of sample, and how the headline forecast is put together.")}
      ${callout("How the forecasts are scored", `Every model forecasts a full range of outcomes and is scored with <b>CRPS</b>, which rewards ranges that are both tight and right.
        "Skill" is how much better a model scored than a random walk that only knows past volatility; above 0 beats it.`,
        "The headline forecast blends the models with weights chosen out of sample, so it is never tuned on the days it is scored on.", "target")}
      <div class="card">${cardH("Forecast skill by horizon", "Thick line = the combined headline forecast; dotted line = the random walk. Click a name to hide or show it.")}${island("isl-sk1", (el) => skillChart(el, "1d"))}</div>
      ${sec("Compare models at one horizon", "", seg("accH", "isl-cmp", hs.map((h) => [h, `${h} day${h > 1 ? "s" : ""}`])))}
      ${island("isl-cmp", compare)}
      ${more("Point-forecast models", "· the original single-number stack: leaderboard and drivers", island("isl-pt", point))}
    </div>`;
  }

  // ------------------------------------------------------------------ page: miner strategy
  function pageMiner() {
    const sb = D.selling;
    if (!sb) return head("Miner strategy", "Run <code>alphacast backtest-selling</code>.");
    const N = D.meta.strategies, recv = sb.tao_received, vs = sb.vs_sell_daily_pct;
    const real = Object.keys(recv).filter((k) => k !== "oracle_upper_bound");
    const best = real.reduce((a, b) => (recv[b] > recv[a] ? b : a));
    const order = Object.keys(recv).sort((a, b) => recv[b] - recv[a]);
    const max = Math.max(...Object.values(recv));
    const rows = order.map((k) => `<div class="strat ${k === best ? "best" : ""} ${k === "oracle_upper_bound" ? "ghost" : ""}">
      <div class="n">${esc(N[k] || k)}${k === best ? ' <span class="badge gold">best rule</span>' : ""}<small>${k === "oracle_upper_bound" ? "not achievable: sells on the best days in hindsight" : k === "sell_daily" ? "baseline" : ""}</small></div>
      <div class="bar"><i style="width:${(100 * recv[k]) / max}%"></i></div>
      <div class="v">${num(recv[k])} <small style="color:var(--text-3);font-weight:500">τ</small></div>
      <div style="text-align:right">${k === "sell_daily" ? '<span class="pill flat">baseline</span>' : pill(vs[k])}</div></div>`).join("");
    const chart = (el) => {
      const P = AC.palette();
      const rws = Object.keys(vs).filter((k) => k !== "sell_daily").sort((a, b) => vs[b] - vs[a])
        .map((k) => ({ label: N[k] || k, value: vs[k], color: vs[k] >= 0 ? P.blue : P.red }));
      el.innerHTML = `<div class="ch"></div>`;
      AC.hbar($(".ch", el), { rows: rws, rowH: 46, fmt: (v) => sgn(v), tickFmt: (v) => `${v}%`, valueLabel: "vs selling daily", xTitle: "TAO received vs selling every day", label: "Selling rules compared" });
    };
    return `<div class="view">${head("Miner <em>strategy</em>", "What the backtest says about when to sell mined alpha.")}
      ${callout("The question", `A miner earns <b>${num(sb.daily_alpha)} alpha a day</b>. Over ${sb.days} days (${dLong(dayT(sb.period[0]))} to ${dLong(dayT(sb.period[1]))}), which selling rule turned it into the most TAO?`,
        `Answer: <b>${esc(N[best] || best)}</b>. Holding lost ${Math.abs(vs.hold_until_end).toFixed(0)}%, and timing sales with the model did not beat simply selling daily.`, "gem")}
      ${sec("TAO received by each rule", "Same mined alpha, different selling rules. Hatched = perfect hindsight, an upper bound no rule can reach.")}
      <div class="card">${rows}</div>
      <div class="card">${cardH("Compared with selling every day", "Percentage more (or less) TAO than the daily-selling baseline.")}${island("isl-sell", chart)}</div>
      ${more("Raw backtest output", "· JSON", `<pre class="json">${esc(JSON.stringify(sb, null, 2))}</pre>`)}
    </div>`;
  }

  // ------------------------------------------------------------------ page: analyst
  const EXAMPLES = ["What happened to the alpha price in September 2026 and why?", "Which model performs best at the 7-day horizon?",
    "How did the emission gate affect SN61?", "Should a miner sell daily or hold?"];
  function mdLite(text) {
    const lines = esc(text).split(/\r?\n/), out = [];
    let list = false, para = [];
    const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
    const flush = () => { if (para.length) { out.push(`<p>${inline(para.join(" "))}</p>`); para = []; } };
    for (const raw of lines) {
      const ln = raw.trim();
      if (/^[-*] /.test(ln)) { flush(); if (!list) { out.push("<ul>"); list = true; } out.push(`<li>${inline(ln.slice(2))}</li>`); continue; }
      if (list) { out.push("</ul>"); list = false; }
      if (!ln) { flush(); continue; }
      const h = ln.match(/^#+\s*(.+)$/);
      if (h) { flush(); out.push(`<p><b>${inline(h[1])}</b></p>`); continue; }
      para.push(ln);
    }
    flush(); if (list) out.push("</ul>");
    return out.join("");
  }
  const psgHtml = (p) => `<div class="psg"><div class="src">${icon("book")}${esc(p.source)}</div><div class="txt">${mdLite(p.text)}</div></div>`;
  function turnHtml(t) {
    const qh = `<div class="msg q"><div class="av">You</div><div class="bubble">${esc(t.q)}</div></div>`;
    let a;
    if (!t.res) a = `<div class="typing"><i></i><i></i><i></i></div>`;
    else if (t.res.error) a = `<p class="intro">${esc(t.res.error)}</p>`;
    else if (t.res.mode === "generative") a = `<div class="answer">${mdLite(t.res.answer)}</div><div class="srcs">${(t.res.sources || []).map((s) => `<span class="chip">${icon("book")}${esc(s)}</span>`).join("")}</div>`;
    else {
      const ps = t.res.passages || [];
      a = ps.length ? `<p class="intro">The most relevant passages from the knowledge base:</p>${ps.slice(0, 3).map(psgHtml).join("")}${ps.length > 3 ? more(`${ps.length - 3} more passages`, "", ps.slice(3).map(psgHtml).join("")) : ""}`
        : `<p class="intro">Nothing in the knowledge base matches that question. Try asking about prices, flows, protocol changes or the models.</p>`;
    }
    return `${qh}<div class="msg a"><div class="av">${MARK}</div><div class="body">${a}</div></div>`;
  }
  function renderChat() {
    const log = $("#chat-log");
    if (!log) return;
    log.innerHTML = state.chat.length ? state.chat.map(turnHtml).join("")
      : `<div class="empty"><div class="orb">${icon("chat")}</div><h3>Ask about SN61</h3><p>Market history, protocol changes or the models. Answers come from weekly market notes, the model report and the methodology, with sources.</p>
         <div class="sugg">${EXAMPLES.map((e) => `<button type="button" data-ask="${esc(e)}">${esc(e)}</button>`).join("")}</div></div>`;
    const last = log.lastElementChild;
    if (state.chat.length && last) last.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  // in-browser retrieval for the static site: BM25 over the knowledge passages
  let KB = null;
  const STOP = new Set("a an the and or of to in on for with is are was were be by at as it its this that what which how why when who did does do from about into than then there their sn61 subnet alpha".split(" "));
  const toks = (s) => (s.toLowerCase().match(/[a-z0-9]+/g) || []).filter((w) => w.length > 1 && !STOP.has(w));
  async function kb() {
    if (KB) return KB;
    const docs = await (await fetch("knowledge.json")).json();
    const tf = docs.map((d) => { const m = new Map(); for (const w of toks(`${d.source} ${d.text}`)) m.set(w, (m.get(w) || 0) + 1); return m; });
    const df = new Map(); tf.forEach((m) => m.forEach((_, w) => df.set(w, (df.get(w) || 0) + 1)));
    const len = tf.map((m) => [...m.values()].reduce((a, b) => a + b, 0)), avg = len.reduce((a, b) => a + b, 0) / len.length;
    return (KB = { docs, tf, df, len, avg });
  }
  async function localAnswer(question, k = 6) {
    const { docs, tf, df, len, avg } = await kb(), qs = [...new Set(toks(question))], N = docs.length;
    const scores = docs.map((_, i) => qs.reduce((s, w) => {
      const f = tf[i].get(w); if (!f) return s;
      const idf = Math.log(1 + (N - df.get(w) + 0.5) / (df.get(w) + 0.5));
      return s + (idf * f * 2.2) / (f + 1.2 * (0.25 + (0.75 * len[i]) / avg));
    }, 0));
    const top = scores.map((s, i) => [s, i]).filter((x) => x[0] > 0).sort((a, b) => b[0] - a[0]).slice(0, k);
    return { mode: "extractive", passages: top.map(([, i]) => docs[i]), sources: top.map(([, i]) => docs[i].source) };
  }
  async function ask(question) {
    question = question.trim();
    if (!question || state.busy) return;
    state.busy = true;
    const turn = { q: question, res: null };
    state.chat.push(turn); renderChat();
    const input = $("#ask-in"); if (input) input.value = "";
    try {
      if (D.meta.live) {
        const r = await fetch(new URL("../ask", location.href), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
        turn.res = r.ok ? await r.json() : { error: `The analyst is unavailable (${r.status}).` };
      } else turn.res = await localAnswer(question);
    } catch (e) { turn.res = { error: "The analyst could not be reached. Try again in a moment." }; }
    state.busy = false;
    renderChat();
  }
  function pageAnalyst() {
    const note = D.meta.live ? "Answered by the alphacast API: retrieval over the knowledge base, with written answers when an OpenAI key is configured."
      : "Runs in your browser: finds the most relevant passages in the knowledge base (weekly market notes, model report, methodology). Run the API locally for written answers.";
    setTimeout(renderChat, 0);
    return `<div class="view">${head("Ask the <em>analyst</em>", "Questions about SN61's market history, protocol changes or the models, answered from weekly market notes, the model report and the methodology, with sources.")}
      <div class="card chat"><div class="log" id="chat-log"></div>
        <form class="composer" id="ask-form"><input id="ask-in" autocomplete="off" placeholder="Ask about SN61 prices, flows, regimes or models" aria-label="Your question">
        <button class="send" type="submit">${icon("send")}Ask</button></form><div class="mode-note">${note}</div></div></div>`;
  }

  // ------------------------------------------------------------------ shell: nav, sidebar card, theme, router
  const ROUTES = [
    { id: "", group: "Forecast", title: "7-day outlook", icon: "outlook", render: pageOutlook },
    { id: "next-24h", group: "Forecast", title: "Next 24 hours", icon: "clock", render: pageIntraday },
    { id: "history", group: "Research", title: "Market history", icon: "history", render: pageHistory },
    { id: "accuracy", group: "Research", title: "Model accuracy", icon: "target", render: pageAccuracy },
    { id: "miner", group: "Research", title: "Miner strategy", icon: "gem", render: pageMiner },
    { id: "analyst", group: "Assistant", title: "Ask the analyst", icon: "chat", render: pageAnalyst },
  ];
  function shell() {
    const groups = [...new Set(ROUTES.map((r) => r.group))];
    $("#nav").innerHTML = groups.map((g) => `<div class="nav-label">${g}</div>${ROUTES.filter((r) => r.group === g).map((r) =>
      `<a href="#/${r.id}" data-route="${r.id}">${icon(r.icon)}<span>${r.title}</span></a>`).join("")}`).join("");
    pulse(); chip();
    $("#gh").href = D.meta.repo;
    $("#foot").innerHTML = `<span>alphacast · forecasts for Bittensor subnet ${D.meta.netuid} alpha, built from raw on-chain pool data.</span>
      <span><a href="${D.meta.repo}" target="_blank" rel="noopener">Source</a> ·
      <a href="${D.meta.repo}/blob/main/knowledge/methodology.md" target="_blank" rel="noopener">Methodology</a></span>`;
  }
  // sidebar card: the live pool price when the chain answers, else the snapshot the forecast was made from
  function pulse() {
    const s = lv(), st = lstatus(), f = D.forecast["1d"] || [], r7 = f[f.length - 1], d = D.daily, n = d.date.length, asof = T(D.meta.asof);
    const p = s ? s.price : snap(), c = chg24(s);
    const row = (k, v, title = "") => `<div class="row"${title ? ` title="${title}"` : ""}><span>${k}</span><b>${v}</b></div>`;
    const badge = s ? `<span class="live ${st === "live" ? "pulsing" : "off"}">${st === "live" ? "Live" : "Delayed"}</span>`
      : st === "loading" ? '<span class="live wait">Connecting</span>' : `<span class="live off">Snapshot</span>`;
    $("#pulse").innerHTML = `<div class="k"><span>SN${D.meta.netuid} alpha · TAO</span>${badge}</div>
      <div class="v">${s ? tickEl("side-price", p, "tau") : tau(p)}${c !== null ? pill(c) : ""}</div>
      <div class="when">${s ? `Block #${num(s.block)} · ${agoEl(ltime(s))}` : `Close of ${dLong(asof)}`}</div>
      <div class="spark" id="spark"></div>
      ${s && s.usd ? row("In US dollars", `$${(p * s.usd).toFixed(p * s.usd < 10 ? 3 : 2)}`, `At ${s.usd.toLocaleString("en-US")} USD per TAO (CoinGecko)`) : ""}
      ${s ? row("Pool depth", `${num(s.taoIn)} τ`, "TAO held in the subnet's liquidity pool") : ""}
      ${r7 ? row("In 7 days", `${tau(r7.median)} ${pill(chg(r7.median, p))}`, "Median forecast for the last day of the outlook, vs the price shown above")
        + row("80% range", `${q(r7, 0.1).toFixed(5)} – ${q(r7, 0.9).toFixed(5)}`) : ""}`;
    AC.spark($("#spark"), s ? [...d.close.slice(n - 44), p] : d.close.slice(n - 45), s ? { pulse: st === "live", dot: upColor() } : {});
  }
  // top-bar status: which block the numbers come from, and how long ago
  function chip() {
    const s = lv(), st = lstatus(), asof = T(D.meta.asof), el = $("#asof-chip"), err = LIVE && LIVE.error;
    if (s && st === "live") el.innerHTML = `<span class="live pulsing"></span>Live · block <b>${tickEl("chip-block", s.block, "block")}</b> · ${agoEl(ltime(s))}`;
    else if (s) el.innerHTML = `<span class="live off"></span>Delayed · block <b>#${num(s.block)}</b> · ${agoEl(ltime(s))}`;
    else if (st === "loading") el.innerHTML = '<span class="live wait"></span>Reading the chain…';
    else el.innerHTML = `<span class="live off"></span>Snapshot · data to <b>${dataTo()}</b>`;
    el.title = s ? `SN${D.meta.netuid} pool read from the Bittensor chain; refreshes every block (about 12 s)${err ? `. Last attempt failed: ${err}` : ""}`
      : err ? `The chain could not be reached (${err}); showing the snapshot the forecast was made from.` : "";
  }
  // A live update. Every block: repaint the shell and the [data-live] parts, update the live charts in place
  // (liveHooks: no re-render, so a tooltip survives) and count the changed numbers. When the status changes
  // or the 24-hour history arrives, re-render the islands that depend on it.
  let liveHooks = {};
  const LIVE_ISLANDS = ["isl-lm", "isl-fan", "isl-hist"];
  function rerun(id, animate) {
    if (!document.getElementById(id)) return;
    AC.quiet = !animate;
    try { runIsland(id); } finally { AC.quiet = false; }
  }
  function paintLive(L) {
    if (!D) return;
    const ch = (L && L.changed) || {};
    AC.quiet = true;
    try {
      pulse(); chip();
      document.querySelectorAll("[data-live]").forEach((e) => { const fn = LIVE_PARTS[e.dataset.live]; if (fn) e.outerHTML = fn(e.dataset.live); });
    } finally { AC.quiet = false; }
    if (ch.status) LIVE_ISLANDS.forEach((id) => rerun(id, id === "isl-lm"));
    else if (ch.history) rerun("isl-lm", true);
    else if (ch.block || ch.point) {
      ["isl-lm", "isl-fan"].forEach((id) => {
        if (!document.getElementById(id)) return;
        if (liveHooks[id]) liveHooks[id](); else rerun(id, false);
      });
    }
    if (ch.block) { const c = $("#asof-chip"); c.classList.remove("beat"); void c.offsetWidth; c.classList.add("beat"); }
    animateTicks();
  }
  setInterval(() => {
    document.querySelectorAll("[data-ago]").forEach((e) => { e.textContent = ago(+e.dataset.ago); });
    document.querySelectorAll("[data-until]").forEach((e) => { e.textContent = until(+e.dataset.until); });
  }, 1000);

  function route() {
    const id = (location.hash.replace(/^#\/?/, "").split("?")[0] || "").replace(/\/$/, "");
    const r = ROUTES.find((x) => x.id === id) || ROUTES[0];
    islands = {};
    liveHooks = {};
    AC.hideTip();
    $("#view").innerHTML = r.render();
    Object.keys(islands).forEach(runIsland);
    AC.gc();
    document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.route === r.id));
    animateTicks();
    $("#crumb-page").textContent = r.title;
    document.title = `${r.title} · alphacast`;
    $("#app").classList.remove("nav-open");
    window.scrollTo({ top: 0 });
  }
  function setTheme(t, save) {
    document.documentElement.setAttribute("data-theme", t);
    if (save) try { localStorage.setItem("ac-theme", t); } catch (e) { /* private mode */ }
    $("#theme").innerHTML = icon(t === "dark" ? "sun" : "moon");
    $("#theme").title = t === "dark" ? "Switch to light mode" : "Switch to dark mode";
    requestAnimationFrame(() => {
      AC.redrawAll();
      if (D && lv()) {
        LIVE_ISLANDS.forEach((id) => rerun(id, false));
        AC.quiet = true; try { pulse(); } finally { AC.quiet = false; }
      }
    });
  }
  function csv() {
    const d = D.daily, n = d.date.length, k = state.histSpan ? Math.min(n, state.histSpan + 1) : n;
    const cols = ["date", ...Object.keys(d).filter((c) => c !== "date")];
    const lines = [cols.join(",")];
    for (let i = n - k; i < n; i++) lines.push(cols.map((c) => (d[c][i] ?? "")).join(","));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    a.download = `sn${D.meta.netuid}_daily.csv`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  document.addEventListener("click", (e) => {
    const s = e.target.closest("[data-set]");
    if (s) { const v = s.dataset.val; state[s.dataset.set] = /^-?\d+$/.test(v) ? +v : v; runIsland(s.dataset.island);
      s.parentElement.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === s)); return; }
    const h = e.target.closest("[data-hide]");
    if (h) { const fq = h.dataset.freq, hid = state.hidden[fq]; hid[h.dataset.hide] = !hid[h.dataset.hide]; runIsland(fq === "1d" ? "isl-sk1" : "isl-sk4"); return; }
    const q2 = e.target.closest("[data-ask]");
    if (q2) { ask(q2.dataset.ask); return; }
    if (e.target.closest("[data-action=csv]")) { csv(); return; }
    if (e.target.closest("#theme")) { setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark", true); return; }
    if (e.target.closest("#menu")) { $("#app").classList.toggle("nav-open"); return; }
    if (e.target.closest("#scrim")) $("#app").classList.remove("nav-open");
  });
  document.addEventListener("submit", (e) => { if (e.target.id === "ask-form") { e.preventDefault(); ask($("#ask-in").value); } });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
    let saved = null; try { saved = localStorage.getItem("ac-theme"); } catch (err) { /* ignore */ }
    if (!saved) setTheme(e.matches ? "dark" : "light", false);
  });
  window.addEventListener("hashchange", route);

  fetch("data.json").then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then((data) => {
    D = data;
    shell();
    setTheme(document.documentElement.getAttribute("data-theme") || "light", false);
    route();
    if (LIVE) { LIVE.subscribe(paintLive); LIVE.start(D.meta.chain); }
  }).catch((err) => {
    $("#view").innerHTML = `<div class="loading">Could not load the forecast data (${esc(err.message)}).</div>`;
  });
})();
