/* alphacast charts: small SVG charts drawn from the theme's CSS tokens.
   Rules kept: one y-axis per chart, 2px lines, thin bars, recessive grid, text in text inks,
   direct labels only where they matter, crosshair + tooltip on every chart.
   Charts redraw on resize and on theme change (colours are read from CSS at draw time). */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const AC = (window.ACCharts = {});
  const live = new Set();

  // ---------------------------------------------------------------- utilities
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  function palette() {
    return {
      s: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => css("--c-" + i)), blue: css("--c-1"), orange: css("--c-2"),
      red: css("--c-8"), rgb: css("--c-blue-rgb"), grid: css("--c-grid"), axis: css("--c-axis"),
      tick: css("--c-tick"), ink: css("--c-ink"), ink2: css("--c-ink-2"), surface: css("--c-surface"),
      neutral: css("--c-neutral"),
    };
  }
  AC.palette = palette;
  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  const ctx = document.createElement("canvas").getContext("2d");
  function textW(s, size = 11.5, weight = 400) {
    ctx.font = `${weight} ${size}px Inter, system-ui, sans-serif`;
    return ctx.measureText(String(s)).width;
  }
  const finite = (v) => v !== null && v !== undefined && Number.isFinite(v);

  function linear(d0, d1, r0, r1) {
    const k = (r1 - r0) / (d1 - d0 || 1);
    const f = (v) => r0 + (v - d0) * k;
    f.inv = (p) => d0 + (p - r0) / k;
    return f;
  }
  function logScale(d0, d1, r0, r1) {
    const a = Math.log(d0), b = Math.log(d1), k = (r1 - r0) / (b - a || 1);
    const f = (v) => r0 + (Math.log(v) - a) * k;
    f.inv = (p) => Math.exp(a + (p - r0) / k);
    return f;
  }
  function niceTicks(min, max, n = 5) {
    const span = max - min || Math.abs(max) || 1;
    const raw = span / n, mag = 10 ** Math.floor(Math.log10(raw)), err = raw / mag;
    const step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag;
    const out = [];
    for (let v = Math.ceil(min / step - 1e-9) * step; v <= max + step * 1e-9; v += step) out.push(+v.toPrecision(12));
    return out;
  }
  function logTicks(min, max, maxN = 6) {
    for (const ms of [[1, 1.5, 2, 3, 4, 5, 6, 8], [1, 2, 3, 5], [1, 2, 5], [1, 3], [1]]) {
      const out = [];
      for (let k = Math.floor(Math.log10(min)) - 1; k <= Math.ceil(Math.log10(max)) + 1; k++)
        for (const m of ms) { const v = +(m * 10 ** k).toPrecision(6); if (v >= min && v <= max) out.push(v); }
      if (out.length <= maxN) return out;
    }
    return [min, max];
  }
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAY = 864e5;
  function timeTicks(t0, t1, width) {
    const want = Math.max(2, Math.floor(width / 96)), spanD = (t1 - t0) / DAY;
    const hStep = spanD <= 3 && [1, 2, 3, 4, 6, 12].find((s) => (spanD * 24) / s <= want);
    if (hStep) {  // hours (UTC); midnight shows the date
      const H = 3600000, out = [];
      for (let t = Math.ceil(t0 / (hStep * H)) * hStep * H; t <= t1; t += hStep * H) {
        const d = new Date(t);
        out.push({ t, label: d.getUTCHours() ? `${String(d.getUTCHours()).padStart(2, "0")}:00` : fmtDay(t) });
      }
      return out;
    }
    const dayStep = [1, 2, 7, 14].find((s) => spanD / s <= want);
    if (dayStep) {
      const out = [], s0 = Math.ceil(t0 / (dayStep * DAY)) * dayStep * DAY;
      for (let t = s0; t <= t1; t += dayStep * DAY) out.push({ t, label: fmtDay(t) });
      return out;
    }
    const mStep = [1, 2, 3, 6, 12].find((s) => spanD / (30.4 * s) <= want) || 12;
    const d = new Date(t0), out = [];
    let y = d.getUTCFullYear(), m = d.getUTCMonth() + 1;
    if (m > 11) { m = 0; y++; }
    while (m % mStep) { m++; if (m > 11) { m = 0; y++; } }
    for (;;) {
      const t = Date.UTC(y, m, 1);
      if (t > t1) break;
      if (t >= t0) out.push({ t, label: m === 0 || !out.length ? `${MON[m]} ${y}` : MON[m] });
      m += mStep; while (m > 11) { m -= 12; y++; }
    }
    return out;
  }
  function fmtDay(t) { const d = new Date(t); return `${String(d.getUTCDate()).padStart(2, "0")} ${MON[d.getUTCMonth()]}`; }
  AC.fmtDay = fmtDay;

  // ---------------------------------------------------------------- tooltip
  let tipEl = null;
  function tip() {
    if (!tipEl) { tipEl = document.createElement("div"); tipEl.className = "tip"; document.body.appendChild(tipEl); }
    return tipEl;
  }
  function showTip(evt, content) {
    if (!content) return hideTip();
    const t = tip();
    const rows = (content.rows || []).map((r) =>
      `<div class="rw"><span>${r.color ? `<i style="background:${r.color}"></i>` : ""}${r.label}</span><b>${r.value}</b></div>`).join("");
    t.innerHTML = `${content.title ? `<div class="t">${content.title}</div>` : ""}${rows}${content.note ? `<div class="note">${content.note}</div>` : ""}`;
    t.classList.add("on");
    const pad = 16, w = t.offsetWidth, h = t.offsetHeight;
    let x = evt.clientX + pad, y = evt.clientY + pad;
    if (x + w > window.innerWidth - 8) x = evt.clientX - w - pad;
    if (y + h > window.innerHeight - 8) y = evt.clientY - h - pad;
    t.style.left = `${Math.max(8, x)}px`; t.style.top = `${Math.max(8, y)}px`;
  }
  function hideTip() { if (tipEl) tipEl.classList.remove("on"); }
  AC.hideTip = hideTip;

  // ---------------------------------------------------------------- lifecycle
  const ro = new ResizeObserver((entries) => {
    for (const e of entries) {
      const c = e.target.__ac;
      if (c && Math.abs((c.w || 0) - e.contentRect.width) > 2) { c.w = e.contentRect.width; draw(c); }
    }
  });
  // Motion: a chart animates in on its first draw only (lines draw, bands fade, bars grow); redraws on
  // resize, theme change or live data are static. Set AC.quiet = true around a mount to skip it.
  AC.quiet = false;
  function draw(c) {
    const w = c.el.clientWidth;
    if (!w) return;
    c.w = w;
    c.el.textContent = "";
    c.el.classList.toggle("ac-anim", !!c.animate);
    c.animate = false;
    c.render(c.el, w, palette(), c.spec);
  }
  function mount(el, spec, render) {
    if (!el) return null;
    const c = { el, spec, render, animate: !AC.quiet };
    el.__ac = c; el.classList.add("chart");
    live.add(c); ro.observe(el); draw(c);
    return { update(next) { c.spec = { ...c.spec, ...next }; draw(c); }, spec: () => c.spec };
  }
  AC.redrawAll = () => live.forEach((c) => (document.body.contains(c.el) ? draw(c) : (ro.unobserve(c.el), live.delete(c))));
  AC.gc = () => live.forEach((c) => { if (!document.body.contains(c.el)) { ro.unobserve(c.el); live.delete(c); } });

  // ---------------------------------------------------------------- XY chart (time or numeric x)
  AC.xy = (target, spec) => mount(target, spec, renderXY);

  function renderXY(host, W, P, spec) {
    const H = spec.height || 360;
    const xs = spec.x || {}, ys = spec.y || {};
    const series = (spec.series || []).filter((s) => !s.hidden);
    const bands = spec.bands || [];

    // ---- domains
    let xmin = xs.min, xmax = xs.max, ymin = Infinity, ymax = -Infinity;
    const allX = [];
    for (const s of [...series, ...bands]) for (const v of s.x) allX.push(v);
    if (xmin === undefined) xmin = Math.min(...allX);
    if (xmax === undefined) xmax = Math.max(...allX);
    const inX = (v) => v >= xmin && v <= xmax;
    for (const s of series) s.y.forEach((v, i) => { if (finite(v) && inX(s.x[i])) { ymin = Math.min(ymin, v); ymax = Math.max(ymax, v); } });
    for (const b of bands) b.x.forEach((xv, i) => { if (inX(xv)) { if (finite(b.lo[i])) ymin = Math.min(ymin, b.lo[i]); if (finite(b.hi[i])) ymax = Math.max(ymax, b.hi[i]); } });
    for (const h of spec.hlines || []) { ymin = Math.min(ymin, h.y); ymax = Math.max(ymax, h.y); }
    for (const e of spec.errors || []) { if (finite(e.lo)) ymin = Math.min(ymin, e.lo); if (finite(e.hi)) ymax = Math.max(ymax, e.hi); }
    if (ys.zero) { ymin = Math.min(ymin, 0); ymax = Math.max(ymax, 0); }
    if (ys.min !== undefined) ymin = ys.min;
    if (ys.max !== undefined) ymax = ys.max;
    if (!Number.isFinite(ymin)) { ymin = 0; ymax = 1; }
    const isLog = ys.type === "log";
    if (isLog) { const f = ys.pad ?? 0.05; ymin = ymin / (1 + f); ymax = ymax * (1 + f); }
    else if (ys.min === undefined || ys.max === undefined) {
      const pad = (ymax - ymin || Math.abs(ymax) || 1) * (ys.pad ?? 0.08);
      if (ys.min === undefined && !(ys.zero && ymin === 0)) ymin -= pad;
      if (ys.max === undefined) ymax += pad;
    }
    const yt = ys.ticks || (isLog ? logTicks(ymin, ymax) : niceTicks(ymin, ymax, ys.n || 5));
    if (!isLog && ys.snap !== false && ys.min === undefined && ys.max === undefined) {
      ymin = Math.min(ymin, yt[0]); ymax = Math.max(ymax, yt[yt.length - 1]);
    }
    const yf = ys.fmt || ((v) => String(v));

    // ---- margins
    const tickW = Math.max(...yt.map((v) => textW(yf(v))));
    const mL = Math.ceil(tickW) + 12 + (ys.title ? 20 : 0);
    const mR = spec.right ?? 14, mT = spec.top ?? 12, mB = 30 + (xs.title ? 20 : 0);
    const pw = Math.max(40, W - mL - mR), ph = H - mT - mB;
    const X = linear(xmin, xmax, mL, mL + pw);
    const Y = isLog ? logScale(ymin, ymax, ys.invert ? mT : mT + ph, ys.invert ? mT + ph : mT)
      : linear(ymin, ymax, ys.invert ? mT : mT + ph, ys.invert ? mT + ph : mT);

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": spec.label || "chart" }, host);
    const cid = "c" + Math.random().toString(36).slice(2, 8);
    el("rect", { x: mL, y: mT - 2, width: pw, height: ph + 4 }, el("clipPath", { id: cid }, el("defs", {}, svg)));

    // ---- grid + axes
    const g = el("g", {}, svg);
    for (const v of yt) {
      const y = Y(v);
      if (y < mT - 1 || y > mT + ph + 1) continue;
      el("line", { x1: mL, x2: mL + pw, y1: y, y2: y, stroke: P.grid, "stroke-width": 1 }, g);
      el("text", { x: mL - 10, y: y + 4, "text-anchor": "end", "font-size": 11.5, fill: P.tick }, g).textContent = yf(v);
    }
    el("line", { x1: mL, x2: mL + pw, y1: mT + ph, y2: mT + ph, stroke: P.axis, "stroke-width": 1 }, g);
    const xt = xs.type === "time" ? timeTicks(xmin, xmax, pw)
      : (xs.ticks || niceTicks(xmin, xmax, Math.max(2, Math.floor(pw / 80)))).map((t) => ({ t, label: (xs.fmt || String)(t) }));
    for (const t of xt) {
      const x = X(t.t);
      el("line", { x1: x, x2: x, y1: mT + ph, y2: mT + ph + 5, stroke: P.axis }, g);
      el("text", { x, y: mT + ph + 19, "text-anchor": "middle", "font-size": 11.5, fill: P.tick }, g).textContent = t.label;
    }
    if (ys.title) {
      const ty = mT + ph / 2;
      el("text", { x: 12, y: ty, transform: `rotate(-90 12 ${ty})`, "text-anchor": "middle", "font-size": 11.5, fill: P.tick }, g).textContent = ys.title;
    }
    if (xs.title) el("text", { x: mL + pw / 2, y: H - 4, "text-anchor": "middle", "font-size": 11.5, fill: P.tick }, g).textContent = xs.title;

    const plot = el("g", { class: "ac-reveal" }, el("g", { "clip-path": `url(#${cid})` }, svg));
    // marks outside the plot group appear as the sweep reaches their x position
    const at = (x) => `--d:${(0.2 + (1.5 * (x - mL)) / pw).toFixed(3)}s`;

    // ---- shaded periods (an annotated stretch of time), labelled along their top edge
    for (const sp of spec.spans || []) {
      const a = Math.max(X(sp.x0), mL), b = Math.min(X(sp.x1), mL + pw);
      if (b <= a) continue;
      el("rect", { x: a, y: mT, width: b - a, height: ph, fill: P.ink, "fill-opacity": 0.06 }, plot);
      for (const x of [a, b]) el("line", { x1: x, x2: x, y1: mT, y2: mT + ph, stroke: P.axis, "stroke-dasharray": "2 3" }, plot);
      // the full label when it fits inside; else the short one, which may run past a narrow span. Second row:
      // the first belongs to vertical markers.
      const lab = [sp.label, sp.short].find((t) => t && textW(t, 11, 600) + 12 <= b - a) || (b - a >= 14 ? sp.short : null);
      if (lab) {
        const w = textW(lab, 11, 600), lx = Math.min(a + 6, mL + pw - w - 2);
        el("text", { x: lx, y: mT + 27, "font-size": 11, "font-weight": 600, fill: P.ink2, stroke: P.surface, "stroke-width": 4,
          "stroke-linejoin": "round", "paint-order": "stroke" }, svg).textContent = lab;
      }
    }
    // ---- bands (outline: an earlier range drawn as a thin edge, no fill)
    for (const b of bands) {
      const pts = [], back = [];
      b.x.forEach((xv, i) => { if (finite(b.lo[i]) && finite(b.hi[i])) { pts.push(`${X(xv)},${Y(b.hi[i])}`); back.push(`${X(xv)},${Y(b.lo[i])}`); } });
      if (b.outline) el("polygon", { points: pts.concat(back.reverse()).join(" "), fill: "none", stroke: b.color || P.ink2, "stroke-width": 1.3,
        "stroke-dasharray": b.dash || "4 3", "stroke-linejoin": "round" }, plot);
      else el("polygon", { points: pts.concat(back.reverse()).join(" "), fill: b.color || `rgba(${P.rgb}, ${b.alpha ?? 0.2})`, class: "ac-fade" }, plot);
    }
    // ---- error bars (an interval per x, with caps and an optional label above it)
    const errs = (spec.errors || []).filter((e) => inX(e.x) && finite(e.lo) && finite(e.hi));
    const ex = errs.map((e) => X(e.x)).sort((a, b) => a - b);
    const gap = ex.length > 1 ? Math.min(...ex.slice(1).map((v, i) => v - ex[i])) : pw;
    for (const e of errs) {
      const x = X(e.x), y1 = Y(e.hi), y2 = Y(e.lo), col = e.color || P.blue;
      el("line", { x1: x, x2: x, y1, y2, stroke: col, "stroke-width": 2, "stroke-linecap": "round", class: "ac-fade" }, plot);
      for (const y of [y1, y2]) el("line", { x1: x - 7, x2: x + 7, y1: y, y2: y, stroke: col, "stroke-width": 2, "stroke-linecap": "round", class: "ac-fade" }, plot);
      // a label that would collide with its neighbour falls back to the short form; it never leaves the plot
      const txt = e.label && e.short && textW(e.label, 11.5, 600) + 12 > gap ? e.short : e.label;
      if (txt) {
        const w = textW(txt, 11.5, 600), tx = Math.min(Math.max(x, mL + w / 2), mL + pw - w / 2);
        el("text", { x: tx, y: y1 - 9, "text-anchor": "middle", "font-size": 11.5, "font-weight": 600, fill: P.ink, class: "ac-late" }, svg).textContent = txt;
      }
    }
    // ---- vertical markers
    for (const v of spec.vlines || []) {
      if (!inX(v.x)) continue;
      const x = X(v.x);
      el("line", { x1: x, x2: x, y1: mT, y2: mT + ph, stroke: P.axis, "stroke-width": 1, "stroke-dasharray": v.dash || null }, plot);
      if (v.label && v.flat) {  // a horizontal label beside the line, flipped to the left near the right edge
        const w = textW(v.label, 11, 600), right = x + 6 + w <= mL + pw, lx = right ? x + 6 : Math.max(x - 6, mL + w + 4);
        el("text", { x: lx, y: mT + 11, "text-anchor": right ? "start" : "end", "font-size": 11, "font-weight": 600,
          fill: P.ink2, stroke: P.surface, "stroke-width": 4, "stroke-linejoin": "round", "paint-order": "stroke" }, svg).textContent = v.label;
      } else if (v.label) {
        const t = el("text", { x: x - 5, y: mT + 4, transform: `rotate(-90 ${x - 5} ${mT + 4})`, "text-anchor": "end",
          "font-size": 10.5, fill: P.ink2 }, svg);
        t.textContent = v.label;
      }
    }
    // ---- series
    for (const s of series) {
      const color = s.color || P.blue;
      if (s.kind === "bars") {
        const n = s.x.filter(inX).length || 1, bw = Math.max(1, (pw / n) * (s.gap ?? 0.62)), y0 = Y(0);
        s.y.forEach((v, i) => {
          if (!finite(v) || !inX(s.x[i])) return;
          const x = X(s.x[i]) - bw / 2, y = Y(v);
          el("rect", { x, y: Math.min(y, y0), width: bw, height: Math.max(0.5, Math.abs(y - y0)), rx: Math.min(2, bw / 2),
            fill: v >= 0 ? (s.pos || P.blue) : (s.neg || P.red), class: v >= 0 ? "ac-grow" : "ac-grow neg", style: at(x) }, plot);
        });
        continue;
      }
      let d = "", pen = false;
      s.y.forEach((v, i) => {
        if (!finite(v)) { pen = false; return; }
        d += `${pen ? "L" : "M"}${X(s.x[i]).toFixed(2)},${Y(v).toFixed(2)}`; pen = true;
      });
      if (s.area) {
        const firstI = s.y.findIndex(finite), lastI = s.y.length - 1 - [...s.y].reverse().findIndex(finite);
        el("path", { d: `${d}L${X(s.x[lastI])},${mT + ph}L${X(s.x[firstI])},${mT + ph}Z`, fill: `rgba(${P.rgb}, ${s.area})`, class: "ac-fade" }, plot);
      }
      el("path", { d, fill: "none", stroke: color, "stroke-width": s.width || 2, "stroke-linejoin": "round",
        "stroke-linecap": "round", "stroke-dasharray": s.dash || null, opacity: s.opacity ?? 1,
        pathLength: s.dash ? null : 1, class: s.dash ? null : "ac-line" }, plot);
      if (s.markers) s.y.forEach((v, i) => {
        if (!finite(v)) return;
        // a live point pulses: a ring that grows and fades behind the marker
        if (s.pulse) el("circle", { cx: X(s.x[i]), cy: Y(v), r: s.r || 4, fill: color, class: "ac-pulse" }, svg);
        el("circle", { cx: X(s.x[i]), cy: Y(v), r: s.r || 4, fill: color, stroke: P.surface, "stroke-width": 2, class: "ac-pop", style: at(X(s.x[i])) }, svg);
      });
    }
    // ---- horizontal reference lines
    for (const h of spec.hlines || []) {
      const y = Y(h.y);
      el("line", { x1: mL, x2: mL + pw, y1: y, y2: y, stroke: h.color || P.tick, "stroke-width": 1, "stroke-dasharray": h.dash ?? "3 4" }, svg);
      if (h.label) el("text", { x: mL + 6, y: y - 6, "font-size": 11, fill: P.ink2, stroke: P.surface, "stroke-width": 4,
        "stroke-linejoin": "round", "paint-order": "stroke" }, svg).textContent = h.label;
    }
    // ---- single labelled points (a live price, an outcome): text in ink, the mark carries the colour.
    // flash: a ring that pings twice, for a value that just changed
    for (const p of spec.points || []) {
      if (!finite(p.y) || !inX(p.x)) continue;
      const cx = X(p.x), cy = Y(p.y), col = p.color || P.blue, r = p.r || 5;
      if (p.flash) el("circle", { cx, cy, r, fill: col, class: "ac-flash" }, svg);
      if (p.ring) el("circle", { cx, cy, r: r + 3.5, fill: "none", stroke: col, "stroke-width": 1.5, opacity: p.ringOpacity ?? 0.55 }, svg);
      el("circle", { cx, cy, r, fill: p.hollow ? P.surface : col, stroke: p.hollow ? col : P.surface, "stroke-width": p.hollow ? 2.5 : 2 }, svg);
      if (p.label) {
        const w = textW(p.label, 11.5, 600), right = p.side ? p.side === "right" : cx + 10 + w <= W - 2;
        const ly = Math.min(Math.max(cy + 4 + (p.dy || 0), mT + 10), mT + ph - 2);
        el("text", { x: right ? cx + 10 : cx - 10, y: ly, "text-anchor": right ? "start" : "end", "font-size": 11.5, "font-weight": 600,
          fill: P.ink, stroke: P.surface, "stroke-width": 4, "stroke-linejoin": "round", "paint-order": "stroke" }, svg).textContent = p.label;
      }
    }
    // ---- direct labels at the right end
    // labels that would overlap are pushed apart (at least one line between them), keeping their order
    const ends = (spec.endLabels || []).map((l) => ({ ...l, py: Y(l.y) + 4 })).sort((p1, p2) => p1.py - p2.py);
    for (let i = 1; i < ends.length; i++) ends[i].py = Math.max(ends[i].py, ends[i - 1].py + 14);
    const over = ends.length ? ends[ends.length - 1].py - (mT + ph) : 0;
    if (over > 0) ends.forEach((l) => { l.py -= over; });
    for (const l of ends) {
      el("text", { x: mL + pw + 8, y: l.py, "font-size": 11.5, fill: P.ink, "font-weight": l.bold ? 600 : 400, class: "ac-late" }, svg).textContent = l.text;
    }

    // ---- hover layer
    if (!spec.tooltip) return;
    const hx = spec.hoverX || (series[0] && series[0].x) || [];
    const cross = el("line", { y1: mT, y2: mT + ph, stroke: P.tick, "stroke-width": 1, "stroke-dasharray": "2 3", opacity: 0 }, svg);
    const dots = el("g", {}, svg);
    const hit = el("rect", { x: mL, y: mT, width: pw, height: ph, fill: "transparent", class: "hit" }, svg);
    const nearest = (evt) => {
      const r = svg.getBoundingClientRect(), px = ((evt.clientX - r.left) / r.width) * W, xv = X.inv(px);
      let best = -1, bd = Infinity;
      hx.forEach((v, i) => { const dd = Math.abs(v - xv); if (inX(v) && dd < bd) { bd = dd; best = i; } });
      return best;
    };
    const move = (evt) => {
      const best = nearest(evt);
      if (best < 0) return;
      const content = spec.tooltip(best, hx[best]);
      if (!content) { leave(); return; }
      const cx = X(hx[best]);
      cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("opacity", 1);
      dots.textContent = "";
      for (const s of series) {
        if (s.kind === "bars" || s.noDot) continue;
        const j = s.x.indexOf(hx[best]);
        if (j >= 0 && finite(s.y[j])) el("circle", { cx, cy: Y(s.y[j]), r: 4.5, fill: s.color || P.blue, stroke: P.surface, "stroke-width": 2 }, dots);
      }
      showTip(evt, content);
    };
    const leave = () => { cross.setAttribute("opacity", 0); dots.textContent = ""; hideTip(); };
    hit.addEventListener("pointermove", move);
    hit.addEventListener("pointerdown", move);
    hit.addEventListener("pointerleave", leave);
    if (spec.onClick) {  // the nearest hover point is selectable (the page offers a keyboard route as well)
      hit.style.cursor = "pointer";
      hit.addEventListener("click", (evt) => { const best = nearest(evt); if (best >= 0) spec.onClick(best, hx[best]); });
    }
  }

  // ---------------------------------------------------------------- horizontal bars
  AC.hbar = (target, spec) => mount(target, spec, renderHBar);

  function renderHBar(host, W, P, spec) {
    const rows = spec.rows, rh = spec.rowH || 34, mT = 6, mB = spec.xTitle ? 46 : 28;
    const H = rows.length * rh + mT + mB;
    const fmt = spec.fmt || ((v) => String(v));
    const vals = rows.map((r) => r.value);
    let lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
    const pad = (hi - lo || 1) * 0.08;
    if (lo < 0) lo -= pad;
    hi += pad;
    const labelW = Math.min(W * 0.45, Math.max(...rows.map((r) => textW(r.label, 12.5, 500))) * 1.06 + 18);
    const valW = Math.max(...rows.map((r) => textW(fmt(r.value), 12, 600))) + 12;
    const mL = labelW, mR = valW + 6, pw = Math.max(60, W - mL - mR);
    const X = linear(lo, hi, mL, mL + pw), x0 = X(0);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": spec.label || "bar chart" }, host);
    const ticks = niceTicks(lo, hi, Math.max(2, Math.floor(pw / 90)));
    for (const t of ticks) {
      if (t < lo || t > hi) continue;
      el("line", { x1: X(t), x2: X(t), y1: mT, y2: mT + rows.length * rh, stroke: P.grid }, svg);
      el("text", { x: X(t), y: mT + rows.length * rh + 18, "text-anchor": "middle", "font-size": 11.5, fill: P.tick }, svg).textContent = (spec.tickFmt || fmt)(t);
    }
    el("line", { x1: x0, x2: x0, y1: mT, y2: mT + rows.length * rh, stroke: P.axis }, svg);
    if (spec.xTitle) el("text", { x: mL + pw / 2, y: H - 6, "text-anchor": "middle", "font-size": 11.5, fill: P.tick }, svg).textContent = spec.xTitle;
    rows.forEach((r, i) => {
      const yc = mT + i * rh + rh / 2, bh = Math.min(16, rh * 0.5), x1 = X(r.value);
      el("text", { x: mL - 12, y: yc + 4, "text-anchor": "end", "font-size": 12.5, fill: P.ink, "font-weight": r.bold ? 600 : 400 }, svg).textContent = r.label;
      const color = r.color || (r.value >= 0 ? P.blue : P.red);
      el("rect", { x: Math.min(x0, x1), y: yc - bh / 2, width: Math.max(1, Math.abs(x1 - x0)), height: bh, rx: 4, fill: color,
        class: r.value >= 0 ? "ac-growx" : "ac-growx neg", style: `animation-delay:${0.1 + i * 0.07}s` }, svg);
      const right = r.value >= 0;
      el("text", { x: right ? x1 + 7 : x1 - 7, y: yc + 4, "text-anchor": right ? "start" : "end", "font-size": 12, "font-weight": 600, fill: P.ink }, svg).textContent = fmt(r.value);
      const hit = el("rect", { x: 0, y: yc - rh / 2, width: W, height: rh, fill: "transparent" }, svg);
      hit.addEventListener("pointermove", (e) => showTip(e, { title: r.label, rows: [{ color, label: spec.valueLabel || "value", value: fmt(r.value) }], note: r.note }));
      hit.addEventListener("pointerleave", hideTip);
    });
  }

  // ---------------------------------------------------------------- sparkline (no axes, no hover)
  AC.spark = (target, values, opts = {}) => mount(target, { values, ...opts }, (host, W, P, spec) => {
    const H = spec.height || 38, v = spec.values.filter(finite);
    const lo = Math.min(...v), hi = Math.max(...v), X = linear(0, v.length - 1, 1, W - 4), Y = linear(lo, hi, H - 3, 3);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H }, host);
    const d = v.map((y, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(y).toFixed(1)}`).join("");
    const gid = "g" + Math.random().toString(36).slice(2, 8);
    const grad = el("linearGradient", { id: gid, x1: 0, y1: 0, x2: 0, y2: 1 }, el("defs", {}, svg));
    el("stop", { offset: "0%", "stop-color": `rgba(${P.rgb}, .28)` }, grad);
    el("stop", { offset: "100%", "stop-color": `rgba(${P.rgb}, 0)` }, grad);
    el("path", { d: `${d}L${X(v.length - 1)},${H}L${X(0)},${H}Z`, fill: `url(#${gid})`, class: "ac-fade" }, svg);
    el("path", { d, fill: "none", stroke: P.blue, "stroke-width": 1.75, "stroke-linejoin": "round", pathLength: 1, class: "ac-line" }, svg);
    const end = { cx: X(v.length - 1), cy: Y(v[v.length - 1]), r: 3, fill: spec.dot || P.blue };
    if (spec.pulse) el("circle", { ...end, class: "ac-pulse" }, svg);
    el("circle", { ...end, stroke: P.surface, "stroke-width": 1.5 }, svg);
  });
})();
