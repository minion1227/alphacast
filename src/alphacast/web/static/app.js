/* alphacast dashboard: routing, pages and the analyst. Reads one bundle (data.json).
   Served by the API (live: the analyst asks the RAG endpoint) or as a static site (the analyst
   searches the knowledge base in the browser). */
(function () {
  "use strict";
  const AC = window.ACCharts;
  const $ = (s, r = document) => r.querySelector(s);
  let D = null;
  const state = { heroH: "1d:7", heroSpan: 30, heroCmp: false, insp: null, msA: "sell_daily", msB: null, rpSrc: "bt", rpFreq: "1d", rpPick: null, rpShown: null, rpK: 0, histSpan: 182, accH: 1, ptH: 1, wH: 7, accFreq: "4h", accAll: 0, hidden: {}, chat: [], busy: false };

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
    play: '<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l6-3.5z"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  };
  const GITHUB = '<path fill="currentColor" stroke="none" d="M12 .5a11.5 11.5 0 0 0-3.6 22.4c.6.1.8-.3.8-.6v-2c-3.2.7-3.9-1.5-3.9-1.5-.5-1.3-1.3-1.7-1.3-1.7-1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.7 1.3 3.4 1 .1-.8.4-1.3.7-1.6-2.6-.3-5.3-1.3-5.3-5.7 0-1.3.5-2.3 1.2-3.1-.1-.3-.5-1.5.1-3.1 0 0 1-.3 3.2 1.2a11 11 0 0 1 5.8 0C17.3 4.8 18.3 5.1 18.3 5.1c.6 1.6.2 2.8.1 3.1.8.8 1.2 1.8 1.2 3.1 0 4.4-2.7 5.4-5.3 5.7.4.4.8 1.1.8 2.2v3.2c0 .3.2.7.8.6A11.5 11.5 0 0 0 12 .5z"/>';
  const MARK = '<svg viewBox="0 1.2 36 36"><path d="M4.5 10H27.5" stroke="#fff" stroke-width="4.2" stroke-linecap="round"/><path d="M15.5 10V23.5Q15.5 28.5 20.5 28.5" fill="none" stroke="#fff" stroke-width="4.2" stroke-linecap="round"/><path d="M24.6 26.4L29.4 21.6" stroke="#fff" stroke-opacity=".55" stroke-width="2.6" stroke-linecap="round" stroke-dasharray="0 3.4"/><circle cx="31.4" cy="19.6" r="2.9" fill="#ef7a3a"/></svg>';
  const icon = (n, cls = "i") => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${n === "github" ? GITHUB : ICONS[n]}</svg>`;

  // ------------------------------------------------------------------ formatting
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tau = (x, d = 6) => `τ${(+x).toFixed(d)}`;
  const chg = (x, b) => 100 * (x / b - 1);
  const MINUS = "−";
  const sgn = (v, d = 1) => `${v >= 0 ? "+" : MINUS}${Math.abs(v).toFixed(d)}%`;
  const pct = (v, d = 0) => `${(v * 100).toFixed(d)}%`;
  // a probability beyond the outermost forecast quantiles is a bound ("<2.5%"), never "0%"
  const pb = (v, b, d = 0) => (b ? `${b === "<" ? "&lt;" : "&gt;"}${pct(v, 1)}` : pct(v, d));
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
  // A daily row is labelled by its UTC date, but its close is that day's last pool snapshot (about 21:10 UTC).
  // Forecasts carry the snapshot times (obs, tobs); older bundles only the labels, so the close falls at the day's end.
  const DAY = 86400000;
  const closeOff = () => { const r = (D.forecast["1d"] || [])[0]; return r && r.obs ? T(r.obs) - T(r.asof) : DAY; };
  const closeT = (label) => label + closeOff();
  const obsT = (r) => (r.tobs ? T(r.tobs) : closeT(T(r.target)));  // the snapshot a forecast is for
  const originT = (r) => (r.obs ? T(r.obs) : closeT(T(r.asof)));  // the snapshot it is built on
  // the daily forecast whose target snapshot is the next one still ahead of time t
  const nextRow = (f, t) => f.find((r) => obsT(r) > t);
  const stamp = (t) => `${dShort(t)}, ${hhmm(t)} UTC`;
  // a forecast's target status: due / passed / scored, re-evaluated every second (see the ticker)
  const outcomeOf = (r, freq) => ((D.track && D.track.rows) || []).find((x) => x.freq === freq && x.horizon === r.h
    && r.obs_block && x.obs_block === r.obs_block && x.in80 !== null && x.in80 !== undefined) || null;
  const statusEl = (r, freq) => {
    const t = obsT(r), o = outcomeOf(r, freq), st = window.ACTime.targetStatus(t, Date.now(), o);
    return `<span class="st ${st.kind}"${o ? "" : ` data-due="${t}"`}>${st.text}</span>`;
  };
  // which price a percentage is measured from, written beside it
  const vs = (txt, title = "") => `<span class="vs"${title ? ` title="${title}"` : ""}>${txt}</span>`;
  const VS_ORIGIN = "Measured from the price the forecast starts from: the pool snapshot it was built on. It does not move with the live price.";
  const issuedT = () => { const i = D.meta.issued || D.meta.made; return i ? T(i) : null; };
  const dataTo = () => { const r = (D.forecast["1d"] || [])[0];
    return r && r.obs ? `${stamp(T(r.obs))} · block #${num(r.obs_block)}` : `end of ${dLong(T(D.meta.asof))}`; };
  const updated = () => (issuedT() ? ` · issued ${agoEl(issuedT())}` : "");
  const period = () => (D.meta.oos ? `${dLong(T(D.meta.oos[0]))} – ${dLong(T(D.meta.oos[1]))}` : "");
  // the edge counts as solid when its 95% block-bootstrap interval stays above zero
  const hasCI = (r) => r.lo !== null && r.lo !== undefined;
  const solidEdge = (r) => (hasCI(r) ? r.lo > 0 : r.p !== null && r.p < 0.05);
  const ci = (r) => (hasCI(r) ? `<small class="ci">${sgn(r.lo * 100)} to ${sgn(r.hi * 100)}</small>` : "");
  const isOracle = (k) => k === "sign_oracle_7d" || k === "oracle_upper_bound";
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
    const base = issuedT() || Date.now();
    let t = Math.floor(base / DAY) * DAY + 23 * 60000;
    while (t <= base) t += DAY;
    return t;
  }
  // a number that follows the chain: when it changes, the new value shows at once and the digits that changed
  // flash green (up) or red (down). A number never passes through values it did not have (animateTicks).
  const TICK_FMT = { tau: (v) => tau(v), block: (v) => `#${num(Math.round(v))}`, usd: (v) => `$${v.toFixed(v < 10 ? 3 : 2)}` };
  const tickEl = (key, v, fmt) => `<span data-tick="${key}" data-v="${v}" data-fmt="${fmt}">${TICK_FMT[fmt](v)}</span>`;
  const tickPrev = {};
  const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  function animateTicks() {
    document.querySelectorAll("[data-tick]").forEach((e) => {
      const k = e.dataset.tick, v = +e.dataset.v, prev = tickPrev[k], fmt = TICK_FMT[e.dataset.fmt];
      tickPrev[k] = v;
      if (prev === undefined || fmt(prev) === fmt(v)) return;
      const a = fmt(prev), b = fmt(v);
      let i = 0;
      while (i < b.length && a[i] === b[i]) i++;
      e.innerHTML = `${esc(b.slice(0, i))}<span class="tick ${v > prev ? "up" : "down"}">${esc(b.slice(i))}</span>`;
    });
  }
  // row index for staggered bars and cards (CSS reads --i)
  function stagger(root) {
    if (!root) return;
    [".tbl tbody tr", ".strat", ".grid > .kpi"].forEach((sel) => {
      const groups = new Map();
      root.querySelectorAll(sel).forEach((e) => {
        const g = e.parentElement, i = groups.get(g) || 0;
        groups.set(g, i + 1);
        e.style.setProperty("--i", i);
      });
    });
  }
  // numbers render with their real value on first paint; only rows and cards are staggered in
  const opened = (root) => stagger(root);

  // ------------------------------------------------------------------ islands (re-renderable parts of a page)
  let islands = {};
  const island = (id, fn, cls = "stack") => { islands[id] = fn; return `<div id="${id}" class="${cls}"></div>`; };
  const runIsland = (id) => { const e = document.getElementById(id); if (e && islands[id]) islands[id](e); };
  const seg = (key, isl, opts, lbl = "") => `<div class="seg" role="group"${lbl ? ` aria-label="${lbl}"` : ""}>${opts.map(([v, t]) => {
    const on = String(state[key]) === String(v);
    return `<button type="button" data-set="${key}" data-val="${v}" data-island="${isl}" aria-pressed="${on}" class="${on ? "on" : ""}">${t}</button>`;
  }).join("")}</div>`;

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
    const s = lv(), c0 = snap();
    if (!s) {
      const wait = lstatus() === "loading" ? " · reading the chain…" : "";
      return `<div class="stat" data-live="hero"><div class="l">Price the forecast starts from<small>TAO per alpha · pool snapshot ${dataTo()}${wait}</small></div><div class="r">${tau(c0)}</div></div>`;
    }
    const r = nextRow(D.forecast["1d"], ltime(s));
    const where = r ? (s.price < q(r, 0.1) ? "below" : s.price > q(r, 0.9) ? "above" : "inside")
      + ` the 80% range for ${stamp(obsT(r))}` : "";
    return `<div class="stat" data-live="hero"><div class="l"><span class="live ${lstatus() === "live" ? "pulsing" : "off"}">Price now</span>
      <small>Block #${num(s.block)} · ${agoEl(ltime(s))}${where ? `<br>${sgn(chg(s.price, c0))} vs the forecast-origin price, ${where}` : ""}</small></div>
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

  const LIVE_PARTS = { hero: heroStat, "kpi-hist": priceKpi, "kpi-intra": priceKpi };

  function rangeTable(rows, freq) {
    const lo0 = Math.min(...rows.map((r) => q(r, 0.025))), hi0 = Math.max(...rows.map((r) => q(r, 0.975)));
    const pad = (hi0 - lo0) * 0.04, lo = lo0 - pad, hi = hi0 + pad, x = (v) => (100 * (v - lo)) / (hi - lo);
    const c0 = rows[0].last;
    const body = rows.map((r) => {
      const t = obsT(r);
      const w = freq === "1d" ? `${r.h}-day forecast` : `${4 * r.h}-hour forecast`;
      const sub = freq === "1d" ? `${dShort(t)}<span class="hm">, ${hhmm(t)} UTC</span>` : stamp(t);
      const bar = `<div class="rb"><div class="r95" style="left:${x(q(r, 0.025))}%;width:${x(q(r, 0.975)) - x(q(r, 0.025))}%"></div>
        <div class="r80" style="left:${x(q(r, 0.1))}%;width:${x(q(r, 0.9)) - x(q(r, 0.1))}%"></div>
        <div class="now" style="left:${x(c0)}%"></div><div class="med" style="left:${x(r.median)}%"></div></div>`;
      return `<tr><td><span class="strong">${w}</span><span class="sub">${sub}</span><span class="sub stl">${statusEl(r, freq)}</span></td>
        <td class="strong tnum rng">${q(r, 0.1).toFixed(5)} – ${q(r, 0.9).toFixed(5)}</td><td class="tnum">${tau(r.median, 5)}</td>
        <td class="opt">${pill(chg(r.median, c0))}</td><td class="opt" style="width:34%">${bar}</td><td class="r strong opt">${pb(r.p_up, r.p_up_b)}</td></tr>`;
    }).join("");
    return `<div class="tbl-wrap days"><table class="tbl"><thead><tr><th title="Each forecast is settled by the pool snapshot at the time shown (UTC)">Forecast · target</th>
      <th title="TAO per alpha. The price should land in this range 8 times out of 10">80% range</th><th>Median</th><th class="opt" title="${VS_ORIGIN}">Change vs origin</th>
      <th class="opt">On a shared scale</th><th class="r opt" title="Probability the price ends above today's">Chance up</th></tr></thead><tbody>${body}</tbody></table></div>
      <div class="legend" style="margin-top:14px"><span><i class="bx" style="background:rgba(var(--c-blue-rgb),.62)"></i>80% range</span>
      <span><i class="bx" style="background:rgba(var(--c-blue-rgb),.18)"></i>95% range</span>
      <span><i class="dt" style="background:var(--c-2)"></i>median</span><span><i class="dash"></i>current price</span></div>`;
  }

  function accuracyTable(freq) {
    const rows = D.metrics.filter((r) => r.freq === freq && r.model === D.meta.headline).sort((a, b) => a.h - b.h);
    const unit = (h) => (freq === "1d" ? `${h} day${h > 1 ? "s" : ""}` : `${4 * h} hours`);
    const prog = (v, target) => `<div class="prog"><div class="bar"><i style="width:${v * 100}%"></i><u style="left:${target}%"></u></div><span>${pct(v, 1)}</span></div>`;
    const body = rows.map((r) => `<tr><td class="strong">${unit(r.h)}</td><td>${prog(r.cov80, 80)}</td><td>${prog(r.cov95, 95)}</td>
      <td class="r">${r.w80.toFixed(1)}%</td><td class="r">${r.mape.toFixed(2)}%</td><td class="r strong">${sgn(r.skill * 100)}${ci(r)}</td>
      <td class="r">${solidEdge(r) ? '<span class="badge yes">yes</span>' : '<span class="badge no">within noise</span>'}</td>
      <td class="r">${(D.forecast[freq] || []).some((x) => x.h === r.h) ? `<a href="#/" data-hero="${freq}:${r.h}">Open →</a>` : ""}</td></tr>`).join("");
    return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Horizon</th>
      <th title="How often the real price landed inside the 80% range. Close to 80% (the tick) means the ranges are honest.">80% range held</th>
      <th title="How often the real price landed inside the 95% range. Close to 95% means honest.">95% range held</th>
      <th class="r" title="Average width of the 80% range as a share of the price. Narrower is more useful.">Typical 80% width</th>
      <th class="r" title="Typical distance between the median forecast and the real price.">Median miss</th>
      <th class="r" title="CRPS skill vs the tougher of two random-walk baselines that re-estimate their spread at every forecast origin. Above 0 beats it. Underneath: the 95% block-bootstrap interval.">vs baseline</th>
      <th class="r" title="Yes when the 95% bootstrap interval for the skill stays above 0.">Solid?</th>
      <th class="r" title="Open the outlook at this horizon: today's range and the live price against it">Forecast now</th>
      </tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function skillChart(el, freq) {
    const models = D.meta.models.filter((m) => D.metrics.some((r) => r.freq === freq && r.model === m));
    const hs = [...new Set(D.metrics.filter((r) => r.freq === freq).map((r) => r.h))].sort((a, b) => a - b);
    const hidden = state.hidden[freq] || (state.hidden[freq] = {});
    const unit = (h) => (freq === "1d" ? `${h} day${h > 1 ? "s" : ""} ahead` : `${4 * h} hours ahead`);
    el.innerHTML = `<div class="legend click" role="group" aria-label="Show or hide a model's line" style="margin-bottom:12px">${models.map((m) =>
      `<button type="button" data-hide="${m}" data-freq="${freq}" aria-pressed="${!hidden[m]}" class="${hidden[m] ? "off" : ""}"><i class="ln" style="background:${modelColor(m)};${m === D.meta.headline ? "height:4px" : ""}"></i>${esc(label(m))}</button>`).join("")}
      </div><div class="ch"></div>`;
    const series = models.map((m) => {
      const rows = hs.map((h) => metric(freq, h, m));
      return { name: m, x: hs, y: rows.map((r) => (r ? r.skill * 100 : null)), color: modelColor(m), width: m === D.meta.headline ? 3.2 : 1.8,
        markers: true, r: m === D.meta.headline ? 4.5 : 3.2, hidden: !!hidden[m] };
    });
    AC.xy($(".ch", el), {
      height: 380, series, label: "Forecast skill by horizon",
      x: { type: "linear", min: hs[0] - 0.25, max: hs[hs.length - 1] + 0.25, ticks: hs, fmt: (h) => (freq === "1d" ? `${h}d` : `${4 * h}h`), title: freq === "1d" ? "days ahead" : "hours ahead" },
      y: { fmt: (v) => `${v > 0 ? "+" : v < 0 ? MINUS : ""}${Math.abs(v)}%`, title: "CRPS skill vs baseline" },
      hlines: [{ y: 0, dash: "3 4" }], hoverX: hs,
      tooltip: (i, h) => ({
        title: unit(h),
        rows: series.filter((s) => !s.hidden && s.y[i] !== null).sort((a, b) => b.y[i] - a.y[i])
          .map((s) => ({ color: s.color, label: esc(label(s.name)), value: sgn(s.y[i]) })),
      }),
    });
  }

  // the combined forecast's skill with its 95% interval, per horizon, against a labelled zero line
  function ensembleChart(el, freq) {
    const rows = D.metrics.filter((r) => r.freq === freq && r.model === D.meta.headline).sort((a, b) => a.h - b.h);
    const hs = rows.map((r) => r.h), P = AC.palette();
    const hl = (h) => (freq === "1d" ? `${h} day${h > 1 ? "s" : ""}` : `${4 * h} hours`);
    const list = (xs) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs.join(""));
    const solid = rows.filter(solidEdge).map((r) => hl(r.h)), weak = rows.filter((r) => !solidEdge(r)).map((r) => hl(r.h));
    const verdict = !rows.length ? "" : solid.length
      ? `The interval clears zero at <b>${list(solid)}</b>${weak.length ? `; from ${weak[0]} on it includes zero, so the evidence weakens as the horizon extends` : ""}.`
      : `No interval clears zero on this grid: ${freq === "1d" ? "the daily results are exploratory" : "no edge is shown"}.`;
    const open = rows.filter((r) => (D.forecast[freq] || []).some((x) => x.h === r.h));
    el.innerHTML = `<div class="ch"></div><p class="verdict">${verdict}</p>${open.length ? `<p class="hz-links">Open the current forecast:
      ${open.map((r) => `<a href="#/" data-hero="${freq}:${r.h}">${hl(r.h)}</a>`).join(" · ")} <span class="muted">(or select a point on the chart)</span></p>` : ""}`;
    if (!rows.length) return;
    AC.xy($(".ch", el), {
      height: 340, label: `Combined forecast skill with 95% intervals, ${freq === "1d" ? "daily" : "4-hour"} grid`,
      x: { type: "linear", min: hs[0] - 0.6, max: hs[hs.length - 1] + 0.6, ticks: hs, fmt: (h) => (freq === "1d" ? `${h}d` : `${4 * h}h`),
        title: freq === "1d" ? "days ahead" : "hours ahead" },
      y: { fmt: (v) => `${v > 0 ? "+" : v < 0 ? MINUS : ""}${Math.abs(v)}%`, title: "CRPS skill vs tougher baseline", zero: true, pad: 0.16 },
      hlines: [{ y: 0, dash: "4 4", color: P.ink2, label: "0 = no better than the tougher baseline" }],
      errors: rows.filter(hasCI).map((r) => ({ x: r.h, lo: r.lo * 100, hi: r.hi * 100, color: solidEdge(r) ? P.blue : P.neutral,
        label: `${sgn(r.skill * 100)} [${sgn(r.lo * 100)}, ${sgn(r.hi * 100)}]`, short: sgn(r.skill * 100) })),
      series: [{ name: D.meta.headline, x: hs, y: rows.map((r) => r.skill * 100), color: P.blue, width: 2.4, markers: true, r: 5 }],
      hoverX: hs,
      onClick: (i, h) => { if ((D.forecast[freq] || []).some((x) => x.h === h)) openHero(freq, h); },
      tooltip: (i, h) => {
        const r = rows[i];
        return { title: `${hl(h)} ahead`, rows: [
          { color: P.blue, label: "Skill", value: sgn(r.skill * 100) },
          ...(hasCI(r) ? [{ label: "95% interval", value: `${sgn(r.lo * 100)} to ${sgn(r.hi * 100)}` }] : []),
          ...(r.p !== null && r.p !== undefined ? [{ label: "p-value (Holm)", value: `${r.p < 0.001 ? "<0.001" : r.p.toFixed(3)}${r.p_holm !== null && r.p_holm !== undefined ? ` (${r.p_holm < 0.001 ? "<0.001" : r.p_holm.toFixed(3)})` : ""}` }] : []),
          { label: "80% range held", value: pct(r.cov80, 1) },
          ...(r.n ? [{ label: "Forecasts scored", value: num(r.n) }] : [])],
          note: `Against ${esc(label(r.base || "rw_historical"))}. Select to open the current ${hl(h)} forecast.` };
      },
    });
  }

  // ------------------------------------------------------------------ the outlook hero: one wide chart
  // The chart takes the full width. Along its top edge: the subnet, the horizon, the history span, the
  // comparison with the previous issue and the units. Beside it (below it on a phone): where the selected
  // price comes from, block by block. The issued forecast never moves; the live price is a single point,
  // redrawn only when the price itself changes.
  const IN = window.ACInsight;
  const HERO_OPTS = [["4h:1", "4h"], ["4h:3", "12h"], ["1d:1", "1d"], ["1d:7", "7d"]];
  const SPAN_OPTS = [[30, "1M"], [91, "3M"], [182, "6M"], [365, "1Y"]];
  const hzShort = (freq, h) => (freq === "1d" ? `${h}d` : `${4 * h}h`);
  const hzLong = (freq, h) => (freq === "1d" ? `${h}-day` : `${4 * h}-hour`);
  const hzHours = (k) => { const [fq, h] = k.split(":"); return (fq === "1d" ? 24 : 4) * +h + (fq === "1d" ? 0.5 : 0); };
  const sgnR = (v) => sgn(v, Math.abs(v) < 10 ? 1 : 0);
  function heroPick() {
    let [freq, h] = String(state.heroH).split(":");
    h = +h;
    if (!(D.forecast[freq] || []).some((r) => r.h === h)) {
      const d = D.forecast["1d"];
      freq = "1d"; h = d[d.length - 1].h; state.heroH = `1d:${h}`;
    }
    const f = D.forecast[freq];
    return { freq, h, f, r: f.find((x) => x.h === h) };
  }
  // the observations plotted before the forecast origin, each with a reference to its pool snapshot:
  // daily closes for daily horizons (span chosen above the chart), 4-hour snapshots for intraday ones
  function heroHistory(freq, h, t0, c0) {
    const P = D.pool || {}, out = { x: [], y: [], ref: [] };
    const add = (x, y, ref) => { out.x.push(x); out.y.push(y); out.ref.push(ref); };
    if (freq === "4h") {
      const R = P.recent;
      if (R) R.t.map((t, i) => i).filter((i) => T(R.t[i]) <= t0 + 60000).slice(-(h <= 1 ? 13 : 19)).forEach((i) => add(T(R.t[i]), R.price[i], { src: "r", i }));
      else if (D.replay && D.replay["4h"]) {
        [...window.ACReplay.series4h(D.replay["4h"]).entries()].filter(([t]) => t < t0 - 60000).sort((a, b) => a[0] - b[0])
          .slice(-(h <= 1 ? 12 : 18)).forEach(([t, v]) => add(t, v, null));
      }
    }
    if (!out.x.length) {
      const d = D.daily, n = d.date.length, at = (i) => (P.daily && P.daily.t[i] ? T(P.daily.t[i]) : closeT(dayT(d.date[i])));
      const days = freq === "4h" ? 4 : state.heroSpan;
      const idx = d.date.map((s, i) => i).filter((i) => at(i) <= t0 + 60000).slice(-(days + 1));  // never past the origin
      idx.forEach((i) => add(at(i), d.close[i], P.daily ? { src: "d", i } : null));
    }
    if (!out.x.length || out.x[out.x.length - 1] < t0 - 60000) add(t0, c0, null);
    return out;
  }
  // a pool snapshot by reference: {src: "d" (daily close) | "r" (4-hour snapshot) | "live", i}
  function snapOf(ref) {
    if (!ref) return null;
    if (ref.src === "live") {
      const s = lv();
      return s ? { kind: "live", t: ltime(s), block: s.block, tao: s.taoIn, alpha: s.alphaIn, stored: null } : null;
    }
    const R = D.pool && (ref.src === "d" ? D.pool.daily : D.pool.recent);
    if (!R || ref.i < 0 || ref.i >= R.t.length) return null;
    return { kind: ref.src === "d" ? "close" : "bar", t: T(R.t[ref.i]), block: R.block[ref.i], tao: R.tao[ref.i], alpha: R.alpha[ref.i],
      stored: R.stored ? R.stored[ref.i] : null };
  }
  const originRef = (freq) => {
    const f = D.forecast[freq], b = f && f[0].obs_block, P = D.pool;
    if (!P || !b) return null;
    const i = P.daily.block.lastIndexOf(b);
    if (i >= 0) return { src: "d", i };
    const j = P.recent ? P.recent.block.lastIndexOf(b) : -1;
    return j >= 0 ? { src: "r", i: j } : null;
  };
  const sameRef = (a, b) => !!a && !!b && a.src === b.src && (a.src === "live" || a.i === b.i);
  const fx6 = (v, d) => (+v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  // the "Inspect this block" panel
  function inspector(freq) {
    const ref = state.insp, s = snapOf(ref), A = D.annotations || {}, fr = A.frozen || [];
    const nav = (R) => {
      const atLive = ref && ref.src === "live";
      const len = ref && R ? R.t.length : 0, i = ref && !atLive ? ref.i : -1;
      return `<div class="insp-nav" role="group" aria-label="Choose an observation">
        <button type="button" class="btn sm" data-insp="prev"${i <= 0 ? " disabled" : ""}>‹ Earlier</button>
        <button type="button" class="btn sm" data-insp="next"${i < 0 || i >= len - 1 ? " disabled" : ""}>Later ›</button>
        <button type="button" class="btn sm ghost" data-insp="origin">Origin</button>
        ${lv() ? `<button type="button" class="btn sm ghost" data-insp="live"${atLive ? ' aria-pressed="true"' : ""}>Live</button>` : ""}</div>`;
    };
    const hd = `<div class="insp-h"><span>Inspect this block</span></div>`;
    if (!D.pool) {
      return `${hd}<p class="insp-note">This snapshot of the data predates the block details. The next nightly build adds the block,
        reserves and price calculation for every plotted close.</p>`;
    }
    if (!s) return `${hd}<p class="insp-note">Select a point on the price line to see the block it was read from.</p>${nav(null)}`;
    const R = ref.src === "d" ? D.pool.daily : ref.src === "r" ? D.pool.recent : null;
    const c = IN.snapshotCalc(s, fr), isOrigin = sameRef(ref, originRef(freq));
    const kind = s.kind === "live" ? "Live · read in your browser" : isOrigin ? "Forecast origin · the snapshot the forecast is built on"
      : s.kind === "close" ? "Daily close · the day's last snapshot" : "4-hour snapshot";
    const end = fr.length ? fr[fr.length - 1].end : null;
    const note = !c ? "" : c.stored.kind === "frozen"
      ? `The swap's own stored price read <b>${c.stored.value.toFixed(6)}</b> here (${sgn(c.stored.off, 1)} from the reserves): it was frozen at that value
         from ${dLong(dayT(c.stored.since))} to ${dLong(dayT(c.stored.until))} while the reserves kept moving, so every price on this page comes from the reserves.`
      : c.stored.kind === "match" ? `The swap's own stored price agreed: ${c.stored.value.toFixed(7)} (${sgn(c.stored.off, 2)}).`
        : s.kind === "live" ? "Read from the chain's storage at this block by this page, with the same division."
          : end && s.t > dayT(end) + DAY ? `No stored swap price at this block: that storage was removed after ${dLong(dayT(end))}. The reserves are the source.`
            : "No stored swap price at this block. The reserves are the source.";
    return `${hd}<div class="insp-kind">${kind}</div>
      <div class="insp-t">${dLong(s.t)}, ${fmtD(s.t, { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" })} UTC</div>
      <div class="insp-b">Block <b class="tnum">#${num(s.block)}</b>${s.kind === "live" ? ` · ${agoEl(s.t)}` : ""}</div>
      <dl class="insp-dl"><dt>TAO reserve</dt><dd class="tnum">${fx6(s.tao, 4)} τ</dd><dt>Alpha reserve</dt><dd class="tnum">${fx6(s.alpha, 4)} α</dd></dl>
      ${c ? `<div class="insp-calc"><div class="lbl">Price = TAO reserve ÷ alpha reserve</div>
        <div class="tnum">${fx6(s.tao, 4)} ÷ ${fx6(s.alpha, 4)}</div><div class="eq tnum">= <b>${tau(c.price, 7)}</b> per alpha</div></div>` : ""}
      ${note ? `<p class="insp-note">${note}</p>` : ""}${nav(R)}`;
  }
  // events the price line explains, found in the data: the frozen stored price and the emission-bar crossings
  function annotationsFor(P, xAt, yAt) {
    const A = D.annotations || {};
    const spans = (A.frozen || []).map((f) => ({ x0: xAt(f.start), x1: xAt(f.end),
      label: `Swap's stored price frozen at ${(+f.value).toFixed(6)} · the reserves kept moving`, short: "Stored price frozen" }));
    const points = (A.bar || []).map((b) => {
      const y = yAt(b.date);
      return y === null ? null : { x: xAt(b.date), y, r: 4, hollow: true, color: P.ink2, dy: b.dir === "above" ? -16 : 18,
        label: `${b.dir === "above" ? "Above" : "Below"} the emission bar${b.rank ? ` · rank ${b.rank}` : ""}` };
    }).filter(Boolean);
    return { spans, points };
  }
  let heroLast = null, heroChartRef = null;
  function heroChart(host, freq, h) {
    const f = D.forecast[freq], rows = f.filter((r) => r.h <= h), c0 = f[0].last, t0 = originT(f[0]), P = AC.palette();
    const hist = heroHistory(freq, h, t0, c0), fx = [t0, ...rows.map(obsT)], span = fx[fx.length - 1] - hist.x[0];
    const band = (a, b, alpha) => ({ x: fx, lo: [c0, ...rows.map((r) => q(r, a))], hi: [c0, ...rows.map((r) => q(r, b))], alpha });
    const r = rows[rows.length - 1];
    const dIdx = new Map(D.daily.date.map((s, i) => [s, i]));
    const ann = freq === "1d" ? annotationsFor(P, (s) => (D.pool && dIdx.has(s) ? T(D.pool.daily.t[dIdx.get(s)]) : closeT(dayT(s))),
      (s) => (dIdx.has(s) ? D.daily.close[dIdx.get(s)] : null)) : { spans: [], points: [] };
    // the earlier issue's 80% range, drawn only when the two issues share a target (else there is nothing to compare)
    const cmp = state.heroCmp ? IN.compare(f, D.previous, freq, h, L()) : null;
    const prev = cmp && cmp.state === "ok" ? D.previous.rows.filter((p) => p.freq === freq && T(p.target) <= cmp.target) : [];
    const prevBand = prev.length ? [{ outline: true, color: P.ink2, x: [T(prev[0].obs), ...prev.map((p) => T(p.tobs))],
      lo: [prev[0].last, ...prev.map((p) => p.q[1])], hi: [prev[0].last, ...prev.map((p) => p.q[3])] }] : [];
    const issued = issuedT();
    const mk = (flash) => {
      const s = lv(), tl = s && ltime(s), narrow = host.clientWidth < 560;
      const hoverX = [...hist.x, ...fx.slice(1), ...(s ? [tl] : [])];
      const selI = hist.ref.findIndex((x) => sameRef(x, state.insp));
      const sel = state.insp && state.insp.src === "live" && s ? { x: tl, y: s.price } : selI >= 0 ? { x: hist.x[selI], y: hist.y[selI] } : null;
      return {
        height: narrow ? 260 : 360, top: 22, right: narrow ? 14 : 104, label: `Observed price and the ${hzLong(freq, h)} forecast range`,
        x: { type: "time", min: hist.x[0], max: Math.max(fx[fx.length - 1], tl || 0) + span * (narrow ? 0.18 : 0.03) },
        y: { fmt: axisNum, n: 5 },
        spans: ann.spans,
        bands: [band(0.025, 0.975, 0.13), band(0.1, 0.9, 0.28), band(0.25, 0.75, 0.42), ...prevBand],
        series: [{ name: "observed", x: hist.x, y: hist.y, color: P.blue, width: 2.2 },
          { name: "median", x: fx, y: [c0, ...rows.map((x) => x.median)], color: P.orange, width: 1.8, dash: "4 4" }],
        vlines: [{ x: t0, label: !issued ? "Forecast origin" : narrow ? `Issued ${hhmm(issued)} UTC` : `Forecast issued ${dShort(issued)}, ${hhmm(issued)} UTC`, flat: true, dash: "3 3" }],
        points: [...ann.points,
          ...(sel ? [{ x: sel.x, y: sel.y, r: 4.5, color: P.ink, ring: true, ringOpacity: 0.9 }] : []),
          ...(s ? [{ x: tl, y: s.price, color: upColor(), r: 5.5, ring: true, flash, dy: 16, label: narrow || (freq === "1d" && state.heroSpan > 31) ? "" : `Live ${tau(s.price, 5)}` }] : [])],
        endLabels: narrow ? [] : [{ y: q(r, 0.9), text: `90% ${q(r, 0.9).toFixed(5)}` }, { y: r.median, text: `median ${r.median.toFixed(5)}`, bold: true },
          { y: q(r, 0.1), text: `10% ${q(r, 0.1).toFixed(5)}` }],
        hoverX,
        onClick: (i) => {
          if (i < hist.x.length && hist.ref[i]) heroSelect(hist.ref[i]);
          else if (s && i === hoverX.length - 1) heroSelect({ src: "live" });
        },
        tooltip: (i, t) => {
          if (s && i === hoverX.length - 1) {
            const rr = nextRow(f, tl) || rows[rows.length - 1];
            return { title: `Now · ${stamp(t)}`, rows: [{ color: upColor(), label: "Live price", value: tau(s.price) },
              { label: "vs forecast-origin price", value: sgn(chg(s.price, c0)) },
              { label: `80% range, ${stamp(obsT(rr))}`, value: `${q(rr, 0.1).toFixed(5)} – ${q(rr, 0.9).toFixed(5)}` }], note: `Block #${num(s.block)} · select to inspect` };
          }
          if (i < hist.x.length) {
            const sn = snapOf(hist.ref[i]), fz = sn && IN.snapshotCalc(sn, (D.annotations || {}).frozen);
            return { title: i === hist.x.length - 1 ? `Forecast origin · ${stamp(t)}` : stamp(t),
              rows: [{ color: P.blue, label: "Observed", value: tau(hist.y[i]) }],
              note: [fz && fz.stored.kind === "frozen" ? `The swap's stored price was frozen at ${fz.stored.value.toFixed(6)} here; this price comes from the reserves.` : "",
                sn ? `Block #${num(sn.block)} · select to inspect` : (i === hist.x.length - 1 && issued ? `Published ${stamp(issued)}.` : "")].filter(Boolean).join("<br>") };
          }
          const rr = rows[i - hist.x.length];
          return { title: `${stamp(t)} · ${hzLong(freq, rr.h)} target`, rows: [
            { color: P.orange, label: "Median", value: tau(rr.median) },
            { label: "80% range", value: `${q(rr, 0.1).toFixed(5)} – ${q(rr, 0.9).toFixed(5)}` },
            { label: "95% range", value: `${q(rr, 0.025).toFixed(5)} – ${q(rr, 0.975).toFixed(5)}` }] };
        },
      };
    };
    const chart = AC.xy(host, mk(false));
    heroChartRef = { chart, mk, freq };
    const s0 = lv();
    heroLast = s0 ? tau(s0.price) : null;
    // A new block whose price reads the same (to the 6 decimals shown) changes nothing on the chart: the pool
    // price drifts by ~1e-12 every block. An inspected live snapshot follows every block (its number changes).
    liveHooks["isl-hero"] = () => {
      const s = lv();
      if (!s || !chart) return;
      if (state.insp && state.insp.src === "live") paintInspector();
      if (tau(s.price) === heroLast) return;
      const flash = heroLast !== null && !reduceMotion();
      heroLast = tau(s.price);
      chart.update(mk(flash));
    };
  }
  function paintInspector() { const e = $("#insp"); if (e && heroChartRef) e.innerHTML = inspector(heroChartRef.freq); }
  function heroSelect(ref) {
    state.insp = ref;
    paintInspector();
    if (heroChartRef) heroChartRef.chart.update(heroChartRef.mk(false));
  }
  function inspAction(a) {
    const ref = state.insp, freq = heroChartRef ? heroChartRef.freq : "1d";
    if (a === "origin") heroSelect(originRef(freq));
    else if (a === "live") heroSelect({ src: "live" });
    else if (ref && ref.src !== "live") {
      const R = ref.src === "d" ? D.pool.daily : D.pool.recent, i = ref.i + (a === "next" ? 1 : -1);
      if (i >= 0 && i < R.t.length) heroSelect({ src: ref.src, i });
    }
    const b = document.querySelector(`#insp [data-insp="${a}"]`);
    if (b && !b.disabled) b.focus();
  }
  // what changed since the previous issue, for the target both issues share
  function compareOut(freq, h) {
    const f = D.forecast[freq], c = IN.compare(f, D.previous, freq, h, L()), grid = freq === "1d" ? "daily" : "4-hour";
    if (c.state === "none") {
      const t = D.track;
      return `<p class="cmp-note">No earlier issue to compare with yet. ${t && t.n_issued ? `The ledger has recorded issues since ${stamp(T(t.since))}; the comparison appears once it holds two.`
        : "The ledger records each nightly issue; the comparison appears after its second one."}</p>`;
    }
    if (c.state === "noshared") {
      return `<p class="cmp-note">The previous issue (${stamp(T(c.issued))}) has no ${grid} target in common with this one${c.prevLast
        ? `: its last ${grid} target was ${stamp(c.prevLast)}, before this issue's first` : ""}. ${freq === "4h" ? "Daily issues overlap: choose 1d or 7d to compare." : ""}</p>`;
    }
    const row = f.find((x) => x.h === c.hCur), when = stamp(obsT(row)), rng = (b) => `${b.lo.toFixed(5)} – ${b.hi.toFixed(5)}`;
    const wd = Math.abs(c.dWidth) < 0.05 ? "kept its width" : `${c.dWidth < 0 ? "narrowed" : "widened"} by <b>${Math.abs(c.dWidth).toFixed(1)}%</b>`;
    return `<div class="cmp-rows">
        <div><i class="bx outline"></i><span>Previous issue · <b>${stamp(T(c.issued))}</b></span><span class="tnum">80% ${rng(c.prev)}</span><span class="tnum">median ${tau(c.prev.med, 5)}</span></div>
        <div><i class="bx" style="background:rgba(var(--c-blue-rgb),.38)"></i><span>This issue · <b>${issuedT() ? stamp(issuedT()) : "latest"}</b></span><span class="tnum">80% ${rng(c.cur)}</span><span class="tnum">median ${tau(c.cur.med, 5)}</span></div></div>
      <p class="cmp-note">For the target both issues share, <b>${when}</b> (the ${hzLong(freq, c.hPrev)} forecast then, the ${hzLong(freq, c.hCur)} one now),
        the median moved <b>${sgn(c.dMed, 1)}</b> and the 80% range ${wd}.${c.exact ? "" : ` This issue's ${hzLong(freq, h)} target is new: the previous issue did not reach it.`}</p>`;
  }
  function heroMain(el) {
    const { freq, h, f, r } = heroPick(), c0 = f[0].last, key = `${freq}:${h}`;
    const opts = HERO_OPTS.filter(([k]) => { const [fq, hh] = k.split(":"); return (D.forecast[fq] || []).some((x) => x.h === +hh); });
    if (!opts.some(([k]) => k === key)) opts.push([key, hzShort(freq, h)]);  // e.g. 24h or 3d, opened from the accuracy page
    opts.sort((a, b) => hzHours(a[0]) - hzHours(b[0]));
    if (!state.insp || (state.insp.src === "r" && freq === "1d") || (state.insp.src === "d" && freq === "4h")) state.insp = originRef(freq);
    const m = metric(freq, h, D.meta.headline);
    const evidence = m && m.cov80 !== null && m.cov80 !== undefined
      ? `In backtesting, <b>${pct(m.cov80, 1)}</b> of ${num(m.n)} ${hzLong(freq, h)} closes landed inside the model's 80% range. <a href="#/accuracy">View accuracy →</a>` : "";
    const P = AC.palette();
    el.innerHTML = `<div class="hero-top">
        <div class="hero-title"><h2>SN${D.meta.netuid} · ${hzLong(freq, h)} forecast</h2><span class="unit">TAO per alpha · times in UTC</span></div>
        <div class="hero-ctl"><span class="ctl-g"><span class="ctl-l">Forecast</span>${seg("heroH", "isl-hero", opts, "Forecast horizon")}</span>
          ${freq === "1d" ? `<span class="ctl-g"><span class="ctl-l">History</span>${seg("heroSpan", "isl-hero", SPAN_OPTS, "History shown")}</span>` : ""}
          <button type="button" class="btn sm ${state.heroCmp ? "on" : "ghost"}" data-cmp aria-pressed="${!!state.heroCmp}">Compare with previous issue</button></div></div>
      <div class="hero-read"><div class="big range">${q(r, 0.1).toFixed(5)}<span class="to">–</span>${q(r, 0.9).toFixed(5)}</div>
        <div class="meta rmeta">80% forecast range for <b style="color:var(--text)">${stamp(obsT(r))}</b><br>${statusEl(r, freq)} · Median ${tau(r.median, 5)} ${pill(chg(r.median, c0))} ${vs("vs forecast-origin price", VS_ORIGIN)}</div></div>
      <div class="hero-body"><div class="hero-plot"><div class="hero-chart"></div>
        <div class="legend hero-legend"><span><i class="ln" style="background:${P.blue}"></i>Observed (${freq === "4h" && D.pool && D.pool.recent ? "4-hour snapshots" : "daily closes"})</span>
          <span><i class="bx" style="background:rgba(var(--c-blue-rgb),.5)"></i>50%</span><span><i class="bx" style="background:rgba(var(--c-blue-rgb),.32)"></i>80% range</span>
          <span><i class="bx" style="background:rgba(var(--c-blue-rgb),.15)"></i>95%</span><span><i class="dash" style="border-color:${P.orange}"></i>Median</span>
          ${state.heroCmp && IN.compare(f, D.previous, freq, h, L()).state === "ok" ? '<span><i class="bx outline"></i>Previous issue, 80%</span>' : ""}
          ${lv() ? '<span><i class="dt" style="background:var(--up)"></i>Live price</span>' : ""}<span class="muted">Select a point to inspect its block</span></div>
        ${state.heroCmp ? `<div class="cmp-out" aria-live="polite">${compareOut(freq, h)}</div>` : ""}</div>
        <aside class="insp" id="insp" aria-live="polite">${inspector(freq)}</aside></div>
      ${evidence ? `<p class="lead evidence">${evidence}</p>` : ""}
      <p class="muted">That is ${sgnR(chg(q(r, 0.1), c0))} to ${sgnR(chg(q(r, 0.9), c0))} from the forecast-origin price ${tau(c0, 5)}. The direction is
        ${leaning(r.p_up)} (${pb(r.p_up, r.p_up_b)} chance of ending higher), so read the range, not the median.</p>`;
    heroChart($(".hero-chart", el), freq, h);
  }
  // open the outlook at one horizon (from the accuracy page)
  function openHero(freq, h) {
    state.heroH = `${freq}:${h}`;
    if (/^#?\/?$/.test(location.hash)) route(); else location.hash = "#/";
  }

  // ------------------------------------------------------------------ page: 7-day outlook
  function pageOutlook() {
    const f = D.forecast["1d"];
    if (!f || !f.length) return head("7-day outlook", "No forecast yet. Run <code>alphacast train-prob</code> first.");
    const c0 = f[0].last, r1 = f[0], r7 = f[f.length - 1];
    const nModels = Object.keys(r1.weights || {}).length;
    const acc = D.metrics.filter((r) => r.freq === "1d" && r.model === D.meta.headline).sort((a, b) => a.h - b.h);
    const solid = acc.filter(solidEdge).map((r) => r.h);
    const solid4h = D.metrics.filter((r) => r.freq === "4h" && r.model === D.meta.headline && solidEdge(r)).map((r) => r.h * 4);
    const edge = solid.length
      ? [`${Math.max(...solid)} day${Math.max(...solid) > 1 ? "s" : ""}`, "The longest daily horizon whose 95% interval for the skill stays above 0."]
      : solid4h.length
        ? [`${Math.max(...solid4h)} hours`, "On the 4-hour grid, where the 95% interval stays above 0. No daily horizon clears 0 yet."]
        : ["none yet", "No horizon's 95% interval for the skill stays above 0."];
    const rNext = nextRow(f, Date.now()), rN = rNext || r7;  // the first target still ahead; else the last one

    const hero = `<section class="hero">${island("isl-hero", heroMain, "hero-main")}<div class="hero-stats">
        ${heroStat()}
        <div class="stat"><div class="l">${rNext ? "Next forecast target" : "Last forecast target"}<small>${stamp(obsT(rN))} · ${statusEl(rN, "1d")}<br>80% range ${q(rN, 0.1).toFixed(5)} – ${q(rN, 0.9).toFixed(5)}</small></div><div class="r">${tau(rN.median)}${pill(chg(rN.median, c0))}<small class="vs-b">vs origin</small></div></div>
        <div class="stat"><div class="l">Chance of ending higher<small>after 7 days</small></div><div class="r">${pb(r7.p_up, r7.p_up_b)}<div class="meter"><i style="width:${r7.p_up * 100}%"></i></div></div></div>
        <div class="stat"><div class="l">A 10%+ move in 7 days<small>chance of ending ≥10% below · above today</small></div><div class="r">${pb(r7.p_dn10, r7.p_dn10_b)} ↓ · ${pb(r7.p_up10, r7.p_up10_b)} ↑</div></div>
      </div></section>`;

    const lvls = [0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.975];
    const qtab = `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Horizon</th>${lvls.map((l) => `<th class="r">${+(l * 100).toFixed(1)}%</th>`).join("")}</tr></thead>
      <tbody>${f.map((r) => `<tr><td><span class="strong">${whenD(r.h)}</span><span class="sub">${stamp(obsT(r))}</span></td>${lvls.map((l) =>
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
      [`Built on the pool snapshot <b>${dataTo()}</b>`, ...(issuedT() ? [`Issued <b>${stamp(issuedT())}</b> · ${agoEl(issuedT())}`] : []),
        `Next update ${untilEl(nextRun())}`, `<b>${nModels}</b> models combined`,
        ...(D.meta.n_oos ? [`Backtested on <b>${D.meta.n_oos}</b> out-of-sample days`] : [])])}
      ${hero}
      ${sec("The week ahead", "Median forecast and the range the price should land in, for each of the next 7 days.")}
      <div class="card">${rangeTable(f, "1d")}</div>
      ${sec("How reliable have these ranges been?", `Walk-forward backtest${period() ? `, ${period()}` : ""}: every day scored without look-ahead. For forecasts scored after they were published, see the <a href="#/track">track record</a>, or <a href="#/replay">replay a single forecast</a>.`)}
      <div class="grid g3">
        ${kpi("80% ranges held, 1 day ahead", acc[0] ? pct(acc[0].cov80) : "n/a", "Target 80%. Close means the ranges are honest.", "shield", true)}
        ${kpi("Better than the baseline, 1 day", acc[0] ? sgn(acc[0].skill * 100) : "n/a", `CRPS skill vs the tougher of two adaptive random walks${acc[0] && hasCI(acc[0]) ? `; 95% interval ${sgn(acc[0].lo * 100)} to ${sgn(acc[0].hi * 100)}` : ""}.`, "target")}
        ${kpi("Edge holds up to", edge[0], edge[1], "range")}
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
    const cards = f.map((r) => kpi(`${4 * r.h}-hour forecast`, tau(r.median),
      `Target <b>${stamp(obsT(r))}</b> · ${statusEl(r, "4h")}<br>${pill(chg(r.median, c0))} ${vs("vs origin", VS_ORIGIN)} · 80% range ${q(r, 0.1).toFixed(5)} – ${q(r, 0.9).toFixed(5)} · ${pb(r.p_up, r.p_up_b)} chance up`, "clock")).join("");
    return `<div class="view">${head("Next <em>24 hours</em>", "A short-range outlook built on 4-hour on-chain bars.",
      [`Built on the pool snapshot <b>${stamp(t0)}${f[0].obs_block ? ` · block #${num(f[0].obs_block)}` : ""}</b>${updated()}`])}
      ${callout(`SN${D.meta.netuid} · 24-hour forecast`, `By <b>${stamp(obsT(last))}</b> (${statusEl(last, "4h")}) the price should most likely sit between
        <b>${tau(q(last, 0.1), 5)}</b> and <b>${tau(q(last, 0.9), 5)}</b> (80% range, ${sgn(chg(q(last, 0.1), c0))} to ${sgn(chg(q(last, 0.9), c0))} vs the forecast-origin price).`,
        "Built on 4-hour bars. Best used as a guide to how much the price may swing, not to which way it will go.", "clock")}
      <div class="grid g4" style="margin-top:18px">${priceKpi("kpi-intra")}${cards}</div>
      ${sec("Range by horizon")}
      <div class="card">${rangeTable(f, "4h")}</div>
      ${sec("How reliable the intraday ranges have been", "Out-of-sample scores of the headline intraday forecast.")}
      <div class="card">${accuracyTable("4h")}</div>
      <div class="card">${cardH("Accuracy by horizon, per model", "Above 0 beats the tougher baseline. Click a name to hide or show it.")}${island("isl-sk4", (el) => skillChart(el, "4h"))}</div>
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
      const base = (metric("1d", h, D.meta.headline) || {}).base || "rw_historical";
      const maxAbs = Math.max(...ms.map((r) => Math.abs(r.skill))) || 1;
      const dbar = (v) => { const w = (Math.abs(v) / maxAbs) * 50; return `<span class="dbar"><u></u><i style="${v >= 0 ? `left:50%;width:${w}%;background:${P.blue}` : `right:50%;width:${w}%;background:${P.red}`}"></i></span>`; };
      el.innerHTML = `<div class="grid g-7-5" style="align-items:start">
        <div class="card">${cardH("All models at this horizon", "Best first. The headline forecast is highlighted.")}
          <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Model</th><th title="CRPS skill vs the tougher baseline at this horizon; underneath, the 95% block-bootstrap interval">Skill</th>
          <th class="r" title="Two-sided Diebold-Mariano test vs the tougher baseline; in brackets, Holm-adjusted for testing the model at every horizon">p-value</th><th class="r" title="Target 80%">80% held</th>
          <th class="r" title="Average width of the 80% range">80% width</th></tr></thead><tbody>${ms.map((r) => `<tr class="${r.model === D.meta.headline ? "hl" : ""}">
            <td class="strong"><span class="sw" style="background:${modelColor(r.model)}"></span>${esc(label(r.model))}</td>
            <td class="tnum" style="white-space:nowrap">${dbar(r.skill)}${sgn(r.skill * 100)}${ci(r)}</td>
            <td class="r">${r.model === base || r.p === null ? '<span class="badge gold">baseline</span>' : `${solidEdge(r) ? `<span class="badge yes">${r.p < 0.001 ? "<0.001" : r.p.toFixed(3)}</span>` : r.p.toFixed(3)}${r.p_holm !== null && r.p_holm !== undefined ? `<small class="ci">(${r.p_holm.toFixed(3)})</small>` : ""}`}</td>
            <td class="r">${pct(r.cov80, 1)}</td><td class="r">${r.w80.toFixed(1)}%</td></tr>`).join("")}</tbody></table></div></div>
        <div class="card">${cardH("Calibration", "On the dotted diagonal = honest probabilities.")}<div class="legend" style="margin-bottom:8px">
          <span><i class="ln" style="background:${modelColor(D.meta.headline)}"></i>${esc(label(D.meta.headline))}</span>
          <span><i class="ln" style="background:${P.neutral}"></i>${esc(label(base))}</span><span><i class="dash"></i>perfect</span></div><div class="ch"></div></div></div>`;
      const cal = (D.calibration["1d"] || {})[String(h)] || {};
      const lv = (cal[D.meta.headline] || []).map((p) => p[0]);
      const ser = [D.meta.headline, base].filter((m) => cal[m]).map((m) => ({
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
    const fl = D.flows, flRows = (rs) => rs.map((r) => `<tr><td class="strong">${r.freq === "1d" ? `${r.h} day${r.h > 1 ? "s" : ""}` : `${4 * r.h} hours`}</td>
      <td class="r strong">${sgn(r.gain * 100, 2)}</td><td class="r">${sgn(r.lo95 * 100, 2)} to ${sgn(r.hi95 * 100, 2)}</td><td class="r">${r.dm_p < 0.001 ? "<0.001" : r.dm_p.toFixed(3)}</td></tr>`).join("");
    const flowTbl = (title, rs) => `<div><h3 style="margin:0 0 8px;font-size:14px">${title}</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Horizon</th>
      <th class="r" title="1 − CRPS with flows / CRPS without. Above 0 = the flow information improved the forecast.">Gain from flows</th><th class="r">95% interval</th><th class="r" title="Two-sided Diebold-Mariano">p-value</th></tr></thead>
      <tbody>${flRows(rs)}</tbody></table></div></div>`;
    const flows = fl ? `${sec("Do flows help forecast the next move?", "Net TAO flow and the price move together by construction: TAO entering the pool lifts its price in the same block. The forecasting question is whether flows known <i>at the forecast origin</i> improve the next distribution. Same model, same folds, with and without the flow features.")}
      <div class="card"><div class="grid g2" style="align-items:start">${flowTbl("Quantile regression ± net flow and turnover", fl.quantile_regression)}
      ${fl.chronos_covariates && fl.chronos_covariates.length ? flowTbl("Chronos-3 mini ± covariates (flow, turnover, TAO/USD, gate)", fl.chronos_covariates) : ""}</div></div>` : "";
    return `<div class="view">${head("Model <em>accuracy</em>", "How every model scored out of sample, and how the headline forecast is put together.",
      [...(period() ? [`Walk-forward backtest <b>${period()}</b>`] : []), `Forecasts scored after publication: <a href="#/track">track record</a>`])}
      <div class="card">${island("isl-sk", (el) => {
        const fq = state.accFreq, all = !!state.accAll;
        el.innerHTML = cardH(all ? "Every model's skill by horizon" : "Where the combined forecast beats the baseline",
          all ? "Thick line = the combined headline forecast; dotted line = the tougher baseline. Press a name to hide or show it."
            : "CRPS skill of the combined forecast against the tougher random-walk baseline, with 95% block-bootstrap intervals. Above the zero line beats it.",
          `<div class="ctl">${seg("accFreq", "isl-sk", [["4h", "4h · 12h · 24h"], ["1d", "Daily horizons"]], "Forecast grid")}
           ${seg("accAll", "isl-sk", [[0, "Combined"], [1, "Compare all models"]], "Models shown")}</div>`) + `<div class="body-sk"></div>`;
        (all ? skillChart : ensembleChart)($(".body-sk", el), fq);
      })}</div>
      ${callout("How the forecasts are scored", `Every model forecasts a full range of outcomes and is scored with <b>CRPS</b>, which rewards ranges that are both tight and right.
        "Skill" is how much better a model scored than the <b>tougher of two baselines</b>: random walks whose spread is re-estimated at every forecast origin, one from the past year's moves and one from exponentially weighted recent volatility. Above 0 beats both.`,
        "Intervals are 95% block-bootstrap intervals over week-long blocks. The headline blends the models with weights chosen out of sample, so it is never tuned on the days it is scored on.", "target")}
      ${sec("Compare models at one horizon", "", seg("accH", "isl-cmp", hs.map((h) => [h, `${h} day${h > 1 ? "s" : ""}`])))}
      ${island("isl-cmp", compare)}
      ${flows}
      ${more("Point-forecast models", "· the original single-number stack: leaderboard and drivers", island("isl-pt", point))}
    </div>`;
  }

  // ------------------------------------------------------------------ page: track record
  function pageTrack() {
    const t = D.track;
    const intro = "Every forecast is saved exactly as it was published, then scored once the pool snapshot it forecast exists. Unlike the backtest, nothing here could have seen the outcome.";
    if (!t || !t.n_issued) {
      return `<div class="view">${head("Track <em>record</em>", intro)}
        ${callout("Recording starts with the next daily run", `The daily job (00:23 UTC) appends its forecasts to <code>ledger/issued.csv</code> and scores matured ones into <code>ledger/outcomes.csv</code>, both committed by the bot, so git time-stamps every row.`, "", "shield")}</div>`;
    }
    const unit = (r) => (r.freq === "1d" ? `${r.h} day${r.h > 1 ? "s" : ""}` : `${4 * r.h} hours`);
    const few = (r) => (r.scored || 0) < t.min_judge;
    const by = [...t.by_horizon].sort((a, b) => (a.freq === b.freq ? a.h - b.h : a.freq === "4h" ? -1 : 1));
    const val = (r, v, f) => (r.scored ? f(v) : "–");
    const body = by.map((r) => `<tr><td class="strong">${unit(r)}</td><td class="r">${r.issued}</td><td class="r">${r.scored}</td><td class="r">${r.pending}</td>
      <td class="r">${val(r, r.cov80, (v) => pct(v))}</td><td class="r">${val(r, r.cov95, (v) => pct(v))}</td><td class="r">${val(r, r.w80, (v) => `${v.toFixed(1)}%`)}</td>
      <td class="r strong">${r.scored ? sgn(r.skill * 100) : "–"}</td><td class="r">${r.scored ? (few(r) ? '<span class="badge no">too few to judge</span>' : '<span class="badge yes">enough to judge</span>') : ""}</td></tr>`).join("");
    // the log: one group per nightly issue (newest first), one line per forecast: issued -> target reached -> scored
    const now = Date.now(), byIssue = new Map();
    (t.rows || []).forEach((r) => { const k = r.issued; if (!byIssue.has(k)) byIssue.set(k, []); byIssue.get(k).push(r); });
    const issues = [...byIssue.entries()].sort((x, y) => T(y[0]) - T(x[0]));
    const hz = (r) => (r.freq === "1d" ? `${r.horizon}-day` : `${4 * r.horizon}-hour`);
    const step = (done, txt) => `<span class="step ${done ? "done" : "wait"}">${done ? icon("check") : ""}${txt}</span>`;
    const logRow = (r) => {
      const st = IN.steps(r, now), tg = st.target.t;
      const target = st.target.done ? `Target reached ${stamp(tg)}` : `Target ${stamp(tg)} · <span data-due="${tg}" class="st">${window.ACTime.targetStatus(tg, now, null).text}</span>`;
      const scored = st.scored.done ? `Scored ${st.scored.t ? stamp(st.scored.t) : ""}` : st.scored.waiting ? "Scored by the next daily run" : "Scored after the target";
      const out = st.scored.done
        ? `<span class="tnum">${(+r.realised_price).toFixed(5)}</span> <span class="badge ${st.inside ? "yes" : "gold"}">${st.inside ? "inside" : "outside"}</span>`
        : '<span class="badge no">pending</span>';
      return `<li class="flog-row"><span class="flog-h">${hz(r)}</span>
        <span class="flog-steps">${step(true, `Issued ${hhmm(st.issued.t)}`)}<i class="arr">→</i>${step(st.target.done, target)}<i class="arr">→</i>${step(st.scored.done, scored)}</span>
        <span class="flog-rng tnum">80% ${(+r.q100).toFixed(5)} – ${(+r.q900).toFixed(5)}<small>median ${(+r.q500).toFixed(5)}</small></span>
        <span class="flog-out">${out}</span></li>`;
    };
    const log = issues.map(([iss, rs]) => {
      const o = rs[0], sorted = [...rs].sort((x, y) => T(x.target_obs_time) - T(y.target_obs_time));
      return `<li class="flog-issue"><div class="flog-ih"><b>Issued ${stamp(T(iss))}</b><span>built on the pool snapshot of ${stamp(T(o.obs_time))} · block #${num(o.obs_block)}
        · price ${tau(o.last_close, 6)}</span></div><ol>${sorted.map(logRow).join("")}</ol></li>`;
    }).join("");
    return `<div class="view">${head("Track <em>record</em>", intro,
      [`Specification <b>${esc(t.spec)}</b>`, `Since <b>${stamp(T(t.since))}</b>`, `<b>${t.n_issued}</b> issued · <b>${t.n_scored}</b> scored · ${t.n_pending} pending`,
        `Daily runs missed: <b>${t.runs_missed}</b> of ${t.runs_expected}`])}
      ${callout("Two views of accuracy", `The <a href="#/accuracy">backtest</a>${period() ? ` (${period()})` : ""} replays history without look-ahead. This page only counts forecasts that were public before their outcome.
        Below ${t.min_judge} scored forecasts per horizon, coverage and skill are too noisy to judge.`, "Skill is vs the tougher of the two random-walk baselines, whose own forecasts are saved with each issue.", "shield")}
      <div class="card"><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Horizon</th><th class="r">Issued</th><th class="r">Scored</th><th class="r">Pending</th>
        <th class="r" title="Share of scored forecasts whose 80% range held. Target 80%.">80% held</th><th class="r" title="Target 95%.">95% held</th><th class="r">Avg 80% width</th>
        <th class="r" title="CRPS skill vs the tougher baseline, on the scored forecasts only">vs baseline</th><th class="r"></th></tr></thead><tbody>${body}</tbody></table></div></div>
      ${sec("Forecast log", "Newest issue first. Each line follows one forecast: issued, its target snapshot reached, scored against it. Prices in TAO per alpha; the range is the one published.")}
      <div class="card"><ol class="flog">${log}</ol></div>
    </div>`;
  }

  // ------------------------------------------------------------------ page: replay a forecast
  const RP = window.ACReplay;
  let rpTimer = null, rpChart = null;
  const rpCtx = () => ({ daily: D.daily, closeOff: closeOff(), levels: (D.replay || {}).levels, R4: (D.replay || {})["4h"] });
  const rpPublished = () => ((D.track && D.track.rows) || []).filter((r) => r.realised_price !== null && r.realised_price !== undefined
    && r.q100 !== null && r.q100 !== undefined).sort((a, b) => T(b.target_obs_time) - T(a.target_obs_time));
  // the forecasts on offer for the current source and grid, newest first
  function rpItems() {
    const fq = state.rpFreq;
    if (state.rpSrc === "pub") {
      return rpPublished().filter((r) => r.freq === fq).map((r, k) => ({ key: `p:${fq}:${k}`,
        label: `${fq === "1d" ? whenD(r.horizon) : `${4 * r.horizon} hours ahead`} · from ${stamp(T(String(r.obs_time).replace(" ", "T")))}`,
        miss: !r.in80, make: () => RP.fromPublished(r, rpCtx()) }));
    }
    const R = D.replay && D.replay[fq];
    if (!R) return [];
    const L = D.replay.levels, lo = L.indexOf(0.1), hi = L.indexOf(0.9), last = R.h.length - 1;
    return RP.completed(R).reverse().map((i) => {
      const y = R.y[i][last], qq = R.q[i][last];
      return { key: `b:${fq}:${i}`, label: fq === "1d" ? `${dShort(dayT(R.t[i]))} close` : stamp(T(R.t[i])),
        miss: !(y >= qq[lo] && y <= qq[hi]), make: () => RP.fromBacktest(R, i, fq, rpCtx()) };
    });
  }
  function rpStop() { if (rpTimer) { clearTimeout(rpTimer); rpTimer = null; } }
  function rpSpec(it, k) {
    const P = AC.palette(), steps = it.path.x.length - 1, done = k >= steps, rev = RP.upTo(it, k), host = $("#isl-rp .rp-chart");
    const narrow = host && host.clientWidth < 560, v = it.verdict, tg = it.target;
    const ys = [...it.hist.y, ...it.path.y, ...[it.fan.lo95, it.fan.hi95, it.fan.lo80, it.fan.hi80].flat()].filter((x) => x !== null && Number.isFinite(x));
    const lo = Math.min(...ys), hi = Math.max(...ys), pad = (hi - lo) * 0.08;
    const bands = [...(it.fan.lo95.every((x) => x !== null) ? [{ x: it.fan.x, lo: it.fan.lo95, hi: it.fan.hi95, alpha: 0.13 }] : []),
      { x: it.fan.x, lo: it.fan.lo80, hi: it.fan.hi80, alpha: 0.3 }];
    const hoverX = [...it.hist.x, ...it.path.x.slice(1, k + 1)];
    const end = it.fan.x[it.fan.x.length - 1], span = end - it.hist.x[0];
    return {
      height: narrow ? 290 : 360, top: 20, right: 14, label: "Replay: the forecast and what the price did next",
      x: { type: "time", min: it.hist.x[0], max: end + span * (narrow ? 0.22 : 0.14) },
      y: { fmt: axisNum, n: 5, min: lo - pad, max: hi + pad },
      bands,
      series: [{ name: "known", x: it.hist.x, y: it.hist.y, color: P.blue, width: 2.2 },
        { name: "median", x: it.fan.x, y: it.fan.med, color: P.orange, width: 1.8, dash: "4 4" },
        ...(k > 0 ? [{ name: "after", x: rev.x, y: rev.y, color: P.ink, width: 2.4, markers: !narrow, r: 2.6 }] : [])],
      vlines: [{ x: it.t0, label: it.kind === "bt" ? "Forecast origin" : "Forecast issued", flat: true, dash: "3 3" }],
      points: done ? [{ x: tg.t, y: tg.y, r: 6.5, color: v.inside ? P.blue : P.red, ring: true, dy: -22, side: "left",
        label: `Actual ${tau(tg.y, 5)} · ${v.inside ? "inside" : `${v.side} the`} 80% range` }]
        : k > 0 ? [{ x: rev.x[k], y: rev.y[k], r: 4.5, color: P.ink }] : [],
      hoverX,
      tooltip: (i, t) => {
        if (i < it.hist.x.length) return { title: stamp(t), rows: [{ color: P.blue, label: "Known at the time", value: tau(it.hist.y[i]) }] };
        const j = i - it.hist.x.length + 1, f = it.fan.x.indexOf(t);
        return { title: stamp(t), rows: [{ color: P.ink, label: "What happened", value: tau(it.path.y[j]) },
          ...(f > 0 ? [{ label: "Forecast 80% range", value: `${it.fan.lo80[f].toFixed(5)} – ${it.fan.hi80[f].toFixed(5)}` }] : [])] };
      },
    };
  }
  function rpPaint(it, k) {
    const steps = it.path.x.length - 1, done = k >= steps, v = it.verdict, tg = it.target;
    const unit = it.freq === "1d" ? (steps === 1 ? "day" : "days") : (steps === 1 ? "bar" : "4-hour bars");
    const sc = $("#rp-scrub"), at = $("#rp-at"), out = $("#rp-out"), btn = $('#isl-rp [data-rp="reveal"]');
    if (sc) { sc.value = k; sc.setAttribute("aria-valuetext", k ? `Revealed to ${stamp(it.path.x[k])}` : "Only what was known at the forecast origin"); }
    if (at) at.textContent = k ? `Revealed to ${stamp(it.path.x[k])} · ${k} of ${steps} ${unit}` : `Known: data up to ${stamp(it.t0)}`;
    if (btn) btn.lastChild.textContent = done ? "Replay again" : "Reveal outcome";
    if (out) {
      const rng = `${tg.lo.toFixed(5)} – ${tg.hi.toFixed(5)}`, when = stamp(tg.t);
      out.innerHTML = !done
        ? `<b>What happened next?</b> The forecast put the price most likely between <b>${rng}</b> by ${when} (80% range), with a median of ${tau(tg.med, 5)}.
           Press <b>Reveal outcome</b> to watch the path, drag the slider to step through it, or jump to the final outcome.`
        : `<span class="badge ${v.inside ? "yes" : "gold"}">${v.inside ? "Inside the 80% range" : "Outside the 80% range"}</span>
           The price at ${when} was <b>${tau(tg.y, 5)}</b>${v.inside ? `, inside the forecast range ${rng}` : `, ${v.miss.toFixed(1)}% ${v.side} the forecast range ${rng}`}
           (${sgn(chg(tg.y, it.c0))} from the forecast-origin price).${v.n > 1 ? ` Along the way it was inside the range at ${v.hits} of ${v.n} horizons.` : ""}
           <span class="muted">An honest 80% range misses about one time in five, so a single miss is expected; the rate over many forecasts is what counts.</span>`;
    }
    if (rpChart) rpChart.update(rpSpec(it, k));
  }
  let rpCurrent = null;
  function rpSet(k) { if (!rpCurrent) return; state.rpK = Math.max(0, Math.min(k, rpCurrent.path.x.length - 1)); rpPaint(rpCurrent, state.rpK); }
  function rpReveal() {
    rpStop();
    if (!rpCurrent) return;
    const steps = rpCurrent.path.x.length - 1;
    if (reduceMotion()) { rpSet(steps); return; }
    let k = state.rpK >= steps ? 0 : state.rpK;
    const dt = Math.max(180, Math.min(650, 2600 / steps));
    const tick = () => { k += 1; rpSet(k); if (k < steps) rpTimer = setTimeout(tick, dt); else rpTimer = null; };
    rpSet(k); rpTimer = setTimeout(tick, 250);
  }
  function pubEmpty() {
    const t = D.track;
    const pend = ((t && t.rows) || []).filter((r) => r.freq === state.rpFreq && (r.realised_price === null || r.realised_price === undefined))
      .sort((a, b) => T(String(a.target_obs_time).replace(" ", "T")) - T(String(b.target_obs_time).replace(" ", "T")));
    const first = pend[0];
    return callout("No published forecast has matured yet", t && t.n_issued
      ? `The ledger has recorded ${num(t.n_issued)} forecasts since ${stamp(T(t.since))}.${first ? ` The first ${state.rpFreq === "1d" ? "daily" : "4-hour"} one to mature targets
         <b>${stamp(T(String(first.target_obs_time).replace(" ", "T")))}</b> and is scored by the next daily run after that.` : ""} Until then, the backtest replays show the same model on past data.`
      : "The daily job starts the ledger with its next run; each forecast becomes replayable here once its target snapshot is scored.",
      `<a href="#/track">Track record →</a>`, "shield");
  }
  function replayView(el) {
    rpStop();
    rpChart = null; rpCurrent = null;
    const pubN = rpPublished().length;
    const ctl = `<div class="rp-ctl">${seg("rpSrc", "isl-rp", [["bt", "Backtest replay"], ["pub", `Published forecasts${pubN ? ` (${pubN})` : ""}`]], "Which forecasts")}
      ${seg("rpFreq", "isl-rp", [["4h", "Next 24 hours"], ["1d", "Next 7 days"]], "Forecast grid")}</div>`;
    const items = rpItems();
    if (!items.length) {
      el.innerHTML = ctl + (state.rpSrc === "pub" ? pubEmpty() : "<p>No backtest replays in this snapshot. Run <code>alphacast train-prob</code>.</p>");
      return;
    }
    let k = items.findIndex((x) => x.key === state.rpPick);
    if (k < 0) { k = 0; state.rpPick = items[0].key; }
    if (state.rpShown !== state.rpPick) { state.rpShown = state.rpPick; state.rpK = 0; }  // a new forecast starts hidden
    const it = items[k].make(), steps = it.path.x.length - 1;
    rpCurrent = it;
    state.rpK = Math.min(state.rpK, steps);
    const hits = items.filter((x) => !x.miss).length, since = items[items.length - 1].label;
    const P = AC.palette();
    el.innerHTML = `${ctl}
      <div class="rp-pick">
        <button type="button" class="btn" data-rp="older"${k >= items.length - 1 ? " disabled" : ""}>← Earlier</button>
        <select id="rp-select" aria-label="Choose a forecast to replay">${items.map((x, j) => `<option value="${x.key}"${j === k ? " selected" : ""}>${esc(x.label)}${j === 0 ? " · latest" : ""}</option>`).join("")}</select>
        <button type="button" class="btn" data-rp="newer"${k === 0 ? " disabled" : ""}>Later →</button>
        <span class="rp-more"><button type="button" class="btn ghost" data-rp="latest">Latest completed</button>
        <button type="button" class="btn ghost" data-rp="random">Surprise me</button>
        ${items.some((x) => x.miss) ? '<button type="button" class="btn ghost" data-rp="miss">Show me a miss</button>' : ""}</span>
      </div>
      <p class="rp-kind"><span class="badge ${it.kind === "bt" ? "no" : "gold"}">${it.kind === "bt" ? "Backtest replay" : "Published forecast"}</span>
        ${it.kind === "bt" ? `Walk-forward backtest: the model was fitted only on data up to ${stamp(it.t0)}. It was not published at the time.`
          : `Published ${stamp(it.issued)} from the pool snapshot of ${stamp(it.t0)}, and saved in the ledger before its outcome existed.`}</p>
      <div class="rp-chart"></div>
      <div class="legend" style="margin-top:6px"><span><i class="ln" style="background:${P.blue}"></i>Known at the time</span>
        <span><i class="bx" style="background:rgba(var(--c-blue-rgb),.38)"></i>Forecast 80% range</span>${it.fan.lo95.every((x) => x !== null) ? '<span><i class="bx" style="background:rgba(var(--c-blue-rgb),.15)"></i>95%</span>' : ""}
        <span><i class="dash" style="border-color:${P.orange}"></i>Median</span><span><i class="ln" style="background:${P.ink}"></i>What happened</span></div>
      <div class="rp-play">
        <button type="button" class="btn primary" data-rp="reveal">${icon("play")}<span>Reveal outcome</span></button>
        <input type="range" id="rp-scrub" min="0" max="${steps}" step="1" value="${state.rpK}" aria-label="Step through what happened after the forecast">
        <button type="button" class="btn" data-rp="final">Show final outcome</button>
        <span class="rp-at" id="rp-at"></span>
      </div>
      <div class="rp-out" id="rp-out" aria-live="polite"></div>
      <p class="rp-stats">${it.kind === "bt"
        ? `Across the <b>${num(items.length)}</b> completed backtest forecasts offered here (from ${esc(since)}), the ${state.rpFreq === "1d" ? "7-day" : "24-hour"} 80% range held <b>${pct(hits / items.length, 1)}</b> of the time; target 80%. Misses are included.`
        : `${num(items.length)} scored published forecast${items.length > 1 ? "s" : ""} on this grid; the 80% range held ${num(hits)} time${hits === 1 ? "" : "s"}.`}</p>`;
    rpChart = AC.xy($(".rp-chart", el), rpSpec(it, state.rpK));
    rpPaint(it, state.rpK);
  }
  function rpAction(a) {
    const items = rpItems();
    let k = items.findIndex((x) => x.key === state.rpPick);
    if (a === "reveal") { rpReveal(); return; }
    if (a === "final") { rpStop(); if (rpCurrent) rpSet(rpCurrent.path.x.length - 1); return; }
    if (a === "older") k = Math.min(items.length - 1, k + 1);
    else if (a === "newer") k = Math.max(0, k - 1);
    else if (a === "latest") k = 0;
    else if (a === "random" && items.length > 1) { let j = k; while (j === k) j = Math.floor(Math.random() * items.length); k = j; }
    else if (a === "miss") { const m = items.map((x, j) => (x.miss && j !== k ? j : -1)).filter((j) => j >= 0); if (m.length) k = m[Math.floor(Math.random() * m.length)]; }
    state.rpPick = items[Math.max(0, k)].key;
    runIsland("isl-rp");
    const again = document.querySelector(`#isl-rp [data-rp="${a}"]`);
    if (again && !again.disabled) again.focus(); else { const sel = $("#rp-select"); if (sel) sel.focus(); }
  }
  function pageReplay() {
    const R = D.replay || {}, n1 = R["1d"] ? RP.completed(R["1d"]).length : 0, n4 = R["4h"] ? RP.completed(R["4h"]).length : 0;
    return `<div class="view">${head("Replay a <em>forecast</em>",
      "Pick a forecast whose outcome is known. See exactly what it said with only the data available then, and reveal what the price did next. Misses are included.",
      [...(n1 ? [`<b>${n1}</b> daily backtest forecasts`] : []), ...(n4 ? [`<b>${n4}</b> four-hour backtest forecasts`] : []),
        `Published forecasts come from the <a href="#/track">track record</a>`])}
      <div class="card">${island("isl-rp", replayView, "rp")}</div>
    </div>`;
  }

  // ------------------------------------------------------------------ page: miner strategy
  // two rules on the replay's path: value so far (TAO received + unsold alpha priced in that day's pool)
  function msView(el) {
    const C = D.selling_curves, N = D.meta.strategies, P = AC.palette();
    const rules = Object.keys(C.value).sort((a, b) => isOracle(a) - isOracle(b));
    if (!rules.includes(state.msA)) state.msA = rules[0];
    if (!state.msB || !rules.includes(state.msB) || state.msB === state.msA) state.msB = ["dist_guided", "hold_until_end", "model_guided"].find((k) => rules.includes(k) && k !== state.msA) || rules.find((k) => k !== state.msA);
    const A = state.msA, B = state.msB, xs = C.date.map(dayT), ya = C.value[A], yb = C.value[B];
    const dv = IN.divergence(ya, yb, 0.01), nm = (k) => esc(N[k] || k);
    const opt = (sel, id) => `<select id="${id}" aria-label="${id === "ms-a" ? "First rule" : "Second rule"}">${rules.map((k) =>
      `<option value="${k}"${k === sel ? " selected" : ""}${(id === "ms-a" ? B : A) === k ? " disabled" : ""}>${nm(k)}${isOracle(k) ? " (hindsight)" : ""}</option>`).join("")}</select>`;
    const at = (i) => dLong(xs[i]), last = xs.length - 1;
    const verdict = dv.first < 0 ? `The two never drifted more than 1% apart: on this path the choice between them hardly mattered.`
      : `<b>${nm(B)}</b> ended <b>${sgn(dv.final, 1)}</b> against <b>${nm(A)}</b>. They were first more than 1% apart on ${at(dv.first)}${
        dv.apart >= 0 ? (dv.apart === dv.first ? ", and stayed apart from then on" : `; from ${at(dv.apart)} on they never came back within 1%`) : ", but ended within 1% of each other"}.
        The widest gap was ${num(Math.abs(dv.gap[dv.maxI]), 1)} τ on ${at(dv.maxI)}.`;
    el.innerHTML = `<div class="ms-pick"><label><i class="ln" style="background:${P.blue}"></i>${opt(A, "ms-a")}</label><span class="muted">vs</span>
        <label><i class="ln" style="background:${P.orange}"></i>${opt(B, "ms-b")}</label></div>
      <p class="ms-verdict">${verdict}</p>
      <div class="ch ms-val"></div>
      <h3 class="ms-sub">Gap: ${nm(B)} minus ${nm(A)}, in TAO</h3><div class="ch ms-gap"></div>
      <p class="muted" style="margin:8px 0 0">Value so far = TAO received + the alpha still held, priced as if sold into that day's pool (after its slippage).
        On the last day every rule has sold everything, so the end values match the totals below.</p>`;
    const mark = dv.apart >= 0 ? [{ x: xs[dv.apart], label: `Apart from ${AC.fmtDay(xs[dv.apart])} on`, flat: true, dash: "3 3" }] : [];
    const tipRows = (i) => [A, B].map((k, j) => ({ color: j ? P.orange : P.blue, label: nm(k), value: `${num(C.value[k][i], 1)} τ` }));
    const narrow = el.clientWidth < 560;
    AC.xy($(".ms-val", el), {
      height: narrow ? 260 : 320, right: narrow ? 14 : 150, label: "Value of two selling rules over the replay", x: { type: "time" },
      y: { fmt: (v) => num(v), title: "TAO" },
      series: [{ name: A, x: xs, y: ya, color: P.blue, width: 2 }, { name: B, x: xs, y: yb, color: P.orange, width: 2 }],
      vlines: mark, hoverX: xs,
      endLabels: narrow ? [] : [{ y: ya[last], text: `${num(ya[last])} τ`, bold: true }, { y: yb[last], text: `${num(yb[last])} τ`, bold: true }],
      tooltip: (i, t) => ({ title: dLong(t), rows: [...tipRows(i), { label: "Gap", value: `${dv.gap[i] >= 0 ? "+" : MINUS}${num(Math.abs(dv.gap[i]), 1)} τ` }],
        note: [A, B].map((k) => `${nm(k)}: ${num(C.received[k][i], 1)} τ received, ${num(C.value[k][i] - C.received[k][i], 1)} τ still in alpha`).join("<br>") }),
    });
    AC.xy($(".ms-gap", el), {
      height: narrow ? 150 : 170, right: narrow ? 14 : 150, label: "Gap between the two rules", x: { type: "time" },
      y: { fmt: (v) => num(v), zero: true }, hlines: [{ y: 0, dash: "3 3" }], vlines: mark, hoverX: xs,
      series: [{ name: "gap", kind: "bars", x: xs, y: dv.gap, pos: P.orange, neg: P.blue, gap: 0.9 }],
      tooltip: (i, t) => ({ title: dLong(t), rows: [{ color: dv.gap[i] >= 0 ? P.orange : P.blue, label: dv.gap[i] >= 0 ? `${nm(B)} ahead` : `${nm(A)} ahead`,
        value: `${num(Math.abs(dv.gap[i]), 1)} τ` }] }),
    });
  }
  function pageMiner() {
    const sb = D.selling;
    if (!sb) return head("Miner strategy", "Run <code>alphacast backtest-selling</code>.");
    const N = D.meta.strategies, recv = sb.tao_received, vs = sb.vs_sell_daily_pct;
    const real = Object.keys(recv).filter((k) => !isOracle(k));
    const best = real.reduce((a, b) => (recv[b] > recv[a] ? b : a));
    const tied = real.filter((k) => recv[best] / recv[k] - 1 < 0.005);  // within 0.5% of the best rule: a tie, not a winner
    const top = (k) => tied.includes(k);
    const listAnd = (xs) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs.join(""));
    const badge = tied.length > 1 ? "tied best" : "best rule";
    const order = Object.keys(recv).sort((a, b) => recv[b] - recv[a]);
    const max = Math.max(...Object.values(recv));
    const rows = order.map((k) => `<div class="strat ${top(k) ? "best" : ""} ${isOracle(k) ? "ghost" : ""}">
      <div class="n">${esc(N[k] || k)}${top(k) ? ` <span class="badge gold">${badge}</span>` : ""}<small>${isOracle(k) ? "hindsight: holds while the next 7 days end higher, then sells everything; not an upper bound" : k === "sell_daily" ? "baseline" : ""}</small></div>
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
    const rb = sb.robustness, rules = Object.keys(vs).filter((k) => k !== "sell_daily" && !isOracle(k));
    const kinds = { fee_pct: (v) => `Fee ${v}% per sale`, daily_alpha: (v) => `${num(v)} alpha a day`,
      delay_snapshots: (v) => (v ? `Sell ${v} snapshot${v > 1 ? "s" : ""} (${4 * v}h) after the close` : "Sell at the close itself (optimistic)") };
    const be = sb.breakeven_cost_per_sale_tao || {}, sales = sb.sales || {};
    const cases = rb ? [...rb.scenarios, ...rb.start_dates].map((c) => c.vs_sell_daily_pct) : [];
    const guided = rules.filter((k) => k === "model_guided" || k === "dist_guided");
    const beat = (ks) => cases.filter((c) => ks.some((k) => c[k] > 0));
    const gBeat = beat(guided), gMax = Math.max(...cases.flatMap((c) => guided.map((k) => c[k] ?? -Infinity)));
    const wk = cases.map((c) => c.sell_weekly).filter((v) => v !== undefined);
    const summary = [
      guided.length ? (gBeat.length ? `A forecast-guided rule beat selling daily in <b>${gBeat.length} of ${cases.length}</b> variations, by at most ${sgn(gMax, 2)}.`
        : `No forecast-guided rule beat selling daily in any of the <b>${cases.length}</b> variations.`) : "",
      wk.length ? `Weekly selling beat it in ${beat(["sell_weekly"]).length} (from ${sgn(Math.min(...wk), 1)} to ${sgn(Math.max(...wk), 1)}): a tie.` : "",
      be.model_guided > 0 ? `The point-forecast rule would only catch up if every sale cost more than <b>${be.model_guided.toFixed(3)} τ</b>.` : "",
      sales.sell_weekly && sales.sell_daily ? `Weekly selling makes ${num(sales.sell_weekly)} sales instead of ${num(sales.sell_daily)}, so a fixed cost per sale only helps it.` : "",
    ].filter(Boolean).join(" ");
    const robust = rb ? `${sec("Does the ordering hold?", `One subnet, one period, so the replay is rerun with fees, slower execution, different issuance sizes and later start dates.${sb.execution ? ` Base case: sales execute at the ${esc(sb.execution)}.` : ""}`)}
      <div class="card"><p style="margin:0 0 12px">${summary}</p>
        <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Variation</th>${rules.map((k) => `<th class="r">${esc(N[k] || k)}</th>`).join("")}</tr></thead><tbody>
        ${rb.scenarios.map((s) => `<tr><td class="strong">${kinds[s.kind] ? kinds[s.kind](s.value) : esc(s.kind)}</td>${rules.map((k) => `<td class="r">${s.vs_sell_daily_pct[k] === undefined ? "–" : sgn(s.vs_sell_daily_pct[k], 2)}</td>`).join("")}</tr>`).join("")}
        <tr><td class="strong">Later start dates that beat daily<span class="sub">of ${rb.start_dates.length}, each run to the end</span></td>${rules.map((k) => `<td class="r">${rb.start_summary[k] ? rb.start_summary[k].beats_daily : "–"}</td>`).join("")}</tr>
        </tbody></table></div><p class="muted" style="margin:10px 0 0">TAO received vs selling daily under the same conditions. A fee proportional to each sale scales every rule equally, so the fee rows match.</p></div>` : "";
    const pathCard = D.selling_curves && D.selling_curves.value ? `${sec("Two rules on the same path", "Pick two selling rules and follow the TAO each had at every point of the replay, and where they parted ways.")}
      <div class="card">${island("isl-ms", msView)}</div>` : "";
    return `<div class="view">${head("Miner <em>strategy</em>", "What a replay of SN61 says about when to sell mined alpha.")}
      ${callout(`SN${D.meta.netuid} miner · ${num(sb.daily_alpha)} alpha a day`, `A miner earns <b>${num(sb.daily_alpha)} alpha a day</b>. Over ${sb.days} days (${dLong(dayT(sb.period[0]))} to ${dLong(dayT(sb.period[1]))}), which selling rule turned it into the most TAO?`,
        `In this SN61 replay, ${tied.length > 1 ? `${listAnd(tied.map((k) => `<b>${esc((N[k] || k).toLowerCase())}</b>`))} were tied (within 0.5%) for the most TAO` : `<b>${esc(N[best] || best)}</b> earned the most TAO of the rules tested`}. Holding lost ${Math.abs(vs.hold_until_end).toFixed(0)}%, and timing sales with the forecasts did not beat selling daily.`, "gem")}
      ${pathCard}
      ${sec("TAO received by each rule", "Same mined alpha, different selling rules. Hatched = the seven-day sign oracle, a hindsight rule; other schedules, such as partial sales, could do better.")}
      <div class="card">${rows}</div>
      <div class="card">${cardH("Compared with selling every day", "Percentage more (or less) TAO than the daily-selling baseline.")}${island("isl-sell", chart)}</div>
      ${robust}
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
    { id: "track", group: "Research", title: "Track record", icon: "shield", render: pageTrack },
    { id: "replay", group: "Research", title: "Replay a forecast", icon: "play", render: pageReplay },
    { id: "miner", group: "Research", title: "Miner strategy", icon: "gem", render: pageMiner },
    { id: "analyst", group: "Assistant", title: "Ask the analyst", icon: "chat", render: pageAnalyst },
  ];
  function shell() {
    const groups = [...new Set(ROUTES.map((r) => r.group))];
    $("#nav").innerHTML = groups.map((g) => `<div class="nav-label"><span>${g}</span></div>${ROUTES.filter((r) => r.group === g).map((r) =>
      `<a href="#/${r.id}" data-route="${r.id}">${icon(r.icon)}<span>${r.title}</span></a>`).join("")}`).join("");
    pulse(); chip();
    $("#gh").href = D.meta.repo;
    $("#foot").innerHTML = `<span>alphacast · forecasts for Bittensor subnet ${D.meta.netuid} alpha, built from raw on-chain pool data.</span>
      <span><a href="${D.meta.repo}" target="_blank" rel="noopener">Source</a> ·
      <a href="${D.meta.repo}/blob/main/knowledge/methodology.md" target="_blank" rel="noopener">Methodology</a></span>`;
  }
  // sidebar card: the live pool price when the chain answers, else the snapshot the forecast was made from
  function pulse() {
    const s = lv(), st = lstatus(), f = D.forecast["1d"] || [], r7 = f[f.length - 1], d = D.daily, n = d.date.length;
    const p = s ? s.price : snap(), c = chg24(s);
    const row = (k, v, title = "") => `<div class="row"${title ? ` title="${title}"` : ""}><span>${k}</span><b>${v}</b></div>`;
    const badge = s ? `<span class="live ${st === "live" ? "pulsing" : "off"}">${st === "live" ? "Live" : "Delayed"}</span>`
      : st === "loading" ? '<span class="live wait">Connecting</span>' : `<span class="live off">Snapshot</span>`;
    $("#pulse").innerHTML = `<div class="k"><span>SN${D.meta.netuid} alpha · TAO</span>${badge}</div>
      <div class="v">${s ? tickEl("side-price", p, "tau") : tau(p)}${c !== null ? pill(c) : ""}</div>
      <div class="when">${s ? `${c !== null ? "24h change · " : ""}Block #${num(s.block)} · ${agoEl(ltime(s))}` : f.length ? `Snapshot of ${stamp(originT(f[0]))}` : ""}</div>
      <div class="spark" id="spark"></div>
      ${s && s.usd ? row("In US dollars", `$${(p * s.usd).toFixed(p * s.usd < 10 ? 3 : 2)}`, `At ${s.usd.toLocaleString("en-US")} USD per TAO (CoinGecko)`) : ""}
      ${s ? row("Pool depth", `${num(s.taoIn)} τ`, "TAO held in the subnet's liquidity pool") : ""}
      ${r7 ? row("7-day median", tau(r7.median), "Median forecast for the last day of the outlook")
        + row(s ? "vs live price" : "vs forecast-origin price", pill(chg(r7.median, p)), s
          ? "The 7-day median measured from the live price above; it moves with every block. The outlook page measures it from the forecast-origin price, which stays fixed."
          : VS_ORIGIN)
        + row("80% range", `${q(r7, 0.1).toFixed(5)} – ${q(r7, 0.9).toFixed(5)}`) : ""}`;
    AC.spark($("#spark"), s ? [...d.close.slice(n - 44), p] : d.close.slice(n - 45), s ? { dot: upColor() } : {});
  }
  // top-bar status: which block the numbers come from, and how long ago
  function chip() {
    const s = lv(), st = lstatus(), el = $("#asof-chip"), err = LIVE && LIVE.error;
    if (s && st === "live") {
      const since = Math.max(0, (Date.now() - ltime(s)) / 1000);
      el.innerHTML = `<span class="live pulsing"></span>Live · block <b>${tickEl("chip-block", s.block, "block")}</b> · ${agoEl(ltime(s))}`
        + `<i class="blk" style="animation-delay:-${since.toFixed(1)}s" title="Time until the next block, about 12 s"></i>`;
    }
    else if (s) el.innerHTML = `<span class="live off"></span>Delayed · block <b>#${num(s.block)}</b> · ${agoEl(ltime(s))}`;
    else if (st === "loading") el.innerHTML = '<span class="live wait"></span>Reading the chain…';
    else el.innerHTML = `<span class="live off"></span>Snapshot · <b>${dataTo()}</b>`;
    el.title = s ? `SN${D.meta.netuid} pool read from the Bittensor chain; refreshes every block (about 12 s)${err ? `. Last attempt failed: ${err}` : ""}`
      : err ? `The chain could not be reached (${err}); showing the snapshot the forecast was made from.` : "";
  }
  // A live update. Every block: repaint the shell and the [data-live] parts, update the live charts in place
  // (liveHooks: no re-render, so a tooltip survives) and count the changed numbers. When the status changes,
  // re-render the islands that depend on it.
  let liveHooks = {};
  const LIVE_ISLANDS = ["isl-hist", "isl-hero"];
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
    if (ch.status) LIVE_ISLANDS.forEach((id) => rerun(id, false));
    else if (ch.block) {
      Object.entries(liveHooks).forEach(([id, fn]) => { if (document.getElementById(id)) fn(); });
    }
    if (ch.block) { const c = $("#asof-chip"); c.classList.remove("beat"); void c.offsetWidth; c.classList.add("beat"); }
    animateTicks();
  }
  setInterval(() => {
    document.querySelectorAll("[data-ago]").forEach((e) => { e.textContent = ago(+e.dataset.ago); });
    document.querySelectorAll("[data-until]").forEach((e) => { e.textContent = until(+e.dataset.until); });
    document.querySelectorAll("[data-due]").forEach((e) => {
      const st = window.ACTime.targetStatus(+e.dataset.due, Date.now(), null);
      if (e.textContent !== st.text) { e.textContent = st.text; e.className = `st ${st.kind}`; }
    });
  }, 1000);

  function route() {
    const id = (location.hash.replace(/^#\/?/, "").split("?")[0] || "").replace(/\/$/, "");
    const r = ROUTES.find((x) => x.id === id) || ROUTES[0];
    islands = {};
    liveHooks = {};
    rpStop();
    AC.hideTip();
    $("#view").innerHTML = r.render();
    Object.keys(islands).forEach(runIsland);
    opened($("#view"));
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
      opened(document.getElementById(s.dataset.island));
      s.parentElement.querySelectorAll("button").forEach((b) => { b.classList.toggle("on", b === s); b.setAttribute("aria-pressed", String(b === s)); });
      const again = document.querySelector(`#${s.dataset.island} [data-set="${s.dataset.set}"][data-val="${v}"]`);
      if (again && again !== s && document.activeElement !== again) again.focus();  // the control was redrawn with its island
      return; }
    const h = e.target.closest("[data-hide]");
    if (h) {
      const fq = h.dataset.freq, m = h.dataset.hide, hid = state.hidden[fq], isl = h.closest('[id^="isl-"]').id;
      hid[m] = !hid[m]; runIsland(isl);
      const b = document.querySelector(`#${isl} [data-hide="${m}"]`); if (b) b.focus();  // keep keyboard focus on the same toggle
      return;
    }
    const hz = e.target.closest("[data-hero]");
    if (hz) { e.preventDefault(); const [fq, h] = hz.dataset.hero.split(":"); openHero(fq, +h); return; }
    const cm = e.target.closest("[data-cmp]");
    if (cm) { state.heroCmp = !state.heroCmp; runIsland("isl-hero"); const b = $("#isl-hero [data-cmp]"); if (b) b.focus(); return; }
    const ins = e.target.closest("[data-insp]");
    if (ins) { inspAction(ins.dataset.insp); return; }
    const rp = e.target.closest("[data-rp]");
    if (rp) { rpAction(rp.dataset.rp); return; }
    const q2 = e.target.closest("[data-ask]");
    if (q2) { ask(q2.dataset.ask); return; }
    if (e.target.closest("[data-action=csv]")) { csv(); return; }
    if (e.target.closest("#theme")) { setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark", true); return; }
    if (e.target.closest("#menu")) { $("#app").classList.toggle("nav-open"); return; }
    if (e.target.closest("#side-fold")) { setRail(!isRail()); return; }
    if (e.target.closest("#scrim")) $("#app").classList.remove("nav-open");
  });
  document.addEventListener("input", (e) => { if (e.target.id === "rp-scrub") { rpStop(); rpSet(+e.target.value); } });
  document.addEventListener("change", (e) => {
    if (e.target.id === "ms-a" || e.target.id === "ms-b") {
      state[e.target.id === "ms-a" ? "msA" : "msB"] = e.target.value; runIsland("isl-ms");
      const sel = document.getElementById(e.target.id); if (sel) sel.focus(); return;
    }
    if (e.target.id === "rp-select") { state.rpPick = e.target.value; runIsland("isl-rp"); const sel = $("#rp-select"); if (sel) sel.focus(); }
  });
  document.addEventListener("submit", (e) => { if (e.target.id === "ask-form") { e.preventDefault(); ask($("#ask-in").value); } });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
    let saved = null; try { saved = localStorage.getItem("ac-theme"); } catch (err) { /* ignore */ }
    if (!saved) setTheme(e.matches ? "dark" : "light", false);
  });
  window.addEventListener("hashchange", route);

  // ---------------------------------------------------------------- navigation layout
  // Full sidebar or an icon rail, and the sidebar's width; both saved. The page head applies them before first paint.
  const SIDE = { min: 220, max: 420, def: 268, rail: 72, snap: 150 };
  const isRail = () => document.documentElement.getAttribute("data-side") === "rail";
  const sideW = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--side-w")) || SIDE.def;
  const store = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } };
  function syncSide() {
    const rail = isRail(), b = $("#side-fold"), g = $("#side-grip");
    const label = rail ? "Expand navigation" : "Collapse navigation";
    b.setAttribute("aria-expanded", String(!rail)); b.setAttribute("aria-label", label); b.title = `${label} ( [ )`;
    g.setAttribute("aria-valuenow", String(Math.round(rail ? SIDE.rail : sideW())));
  }
  function setRail(on, save = true) {
    if (on) document.documentElement.setAttribute("data-side", "rail"); else document.documentElement.removeAttribute("data-side");
    AC.hideTip(); railTip(null); syncSide();
    if (save) store("ac-side", on ? "rail" : "full");
  }
  function setSideW(w, save = true) {
    w = Math.round(Math.min(SIDE.max, Math.max(SIDE.min, w)));
    document.documentElement.style.setProperty("--side-w", `${w}px`); syncSide();
    if (save) store("ac-side-w", w);
  }
  (function sideGrip() {
    const g = $("#side-grip"), app = $("#app");
    g.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault(); g.setPointerCapture(e.pointerId); app.classList.add("resizing");
      const move = (ev) => {  // left of the snap point the sidebar folds to the rail; right of it, it follows the pointer
        if (ev.clientX < SIDE.snap) { if (!isRail()) setRail(true, false); return; }
        if (isRail()) setRail(false, false);
        setSideW(ev.clientX, false);
      };
      const up = () => {
        g.removeEventListener("pointermove", move); g.removeEventListener("pointerup", up); g.removeEventListener("pointercancel", up);
        app.classList.remove("resizing");
        store("ac-side", isRail() ? "rail" : "full"); if (!isRail()) store("ac-side-w", Math.round(sideW()));
      };
      g.addEventListener("pointermove", move); g.addEventListener("pointerup", up); g.addEventListener("pointercancel", up);
    });
    g.addEventListener("dblclick", () => { setRail(false); setSideW(SIDE.def); });
    g.addEventListener("keydown", (e) => {
      const step = e.shiftKey ? 48 : 16;
      if (e.key === "ArrowRight") { if (isRail()) setRail(false); else setSideW(sideW() + step); }
      else if (e.key === "ArrowLeft") { if (!isRail() && sideW() <= SIDE.min) setRail(true); else if (!isRail()) setSideW(sideW() - step); }
      else if (e.key === "Enter" || e.key === " ") setRail(!isRail());
      else if (e.key === "Home") { setRail(false); setSideW(SIDE.def); }
      else return;
      e.preventDefault();
    });
    document.addEventListener("keydown", (e) => {  // "[" folds or unfolds the navigation, unless typing
      if (e.key !== "[" || e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable]")) return;
      if (matchMedia("(max-width: 980px)").matches) return;
      e.preventDefault(); setRail(!isRail());
    });
    syncSide();
  })();
  // In the rail a page's name shows beside its icon on hover or keyboard focus: one floating label outside the
  // sidebar, so nothing in the sidebar changes when it folds.
  const tipEl = document.createElement("div");
  tipEl.className = "rail-tip"; tipEl.setAttribute("aria-hidden", "true"); document.body.appendChild(tipEl);
  function railTip(a) {
    if (!a || !isRail() || matchMedia("(max-width: 980px)").matches) { tipEl.classList.remove("on"); return; }
    const r = a.getBoundingClientRect();
    tipEl.textContent = a.textContent.trim();
    tipEl.style.left = `${$("#side").getBoundingClientRect().right + 8}px`; tipEl.style.top = `${r.top + r.height / 2}px`;
    tipEl.classList.add("on");
  }
  const navEl = $("#nav");
  navEl.addEventListener("mouseover", (e) => { const a = e.target.closest("a"); if (a) railTip(a); });
  navEl.addEventListener("mouseout", (e) => { const a = e.target.closest("a"); if (a && !a.contains(e.relatedTarget)) railTip(null); });
  navEl.addEventListener("focusin", (e) => { const a = e.target.closest("a"); if (a && a.matches(":focus-visible")) railTip(a); });
  navEl.addEventListener("focusout", () => railTip(null));
  navEl.addEventListener("click", () => railTip(null));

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
