/* Replay a forecast: turn a backtest origin or a scored published forecast into what the chart needs
   (the history known at the time, the forecast fan, the path that followed and the verdict).
   Pure functions, no DOM: tested in node (tests/test_web.py). */
(function (g) {
  "use strict";
  const DAY = 86400000, BAR4H = 4 * 3600000;
  const T = (s) => Date.parse(String(s).replace(" ", "T"));
  const dayT = (s) => Date.parse(`${s}T00:00:00Z`);
  const iso = (t) => new Date(t).toISOString().slice(0, 10);
  const ok = (v) => v !== null && v !== undefined && Number.isFinite(+v);

  // indices of origins whose every horizon has been observed, oldest first
  function completed(R) {
    if (!R) return [];
    const out = [];
    R.y.forEach((ys, i) => { if (ys && ys.length && ys.every(ok)) out.push(i); });
    return out;
  }

  // the 4-hour close series held in the replay data (each origin's close), as a time -> price map
  function series4h(R4) {
    const m = new Map();
    if (R4) R4.t.forEach((t, i) => { if (ok(R4.c[i])) m.set(T(t), +R4.c[i]); });
    return m;
  }
  const near = (m, t) => { for (const d of [0, 60000, -60000, 120000, -120000]) if (m.has(t + d)) return m.get(t + d); return null; };

  function verdict(it) {
    const tg = it.target, inside = tg.y >= tg.lo && tg.y <= tg.hi;
    const side = inside ? "inside" : tg.y > tg.hi ? "above" : "below";
    const miss = inside ? 0 : 100 * (side === "above" ? tg.y / tg.hi - 1 : 1 - tg.y / tg.lo);
    const hits = it.marks.filter((m) => m.inside).length;
    return { inside, side, miss, hits, n: it.marks.length };
  }

  // ctx: { daily: {date: [], close: []}, closeOff: ms from a day label to its close snapshot, levels, R4 }
  function fromBacktest(R, i, freq, ctx) {
    const lv = R.levels || ctx.levels, li = (x) => lv.findIndex((v) => Math.abs(v - x) < 1e-9);
    const L = { lo95: li(0.025), lo80: li(0.1), med: li(0.5), hi80: li(0.9), hi95: li(0.975) };
    const step = freq === "1d" ? DAY : BAR4H, H = Math.max(...R.h);
    const t0 = freq === "1d" ? dayT(R.t[i]) + ctx.closeOff : T(R.t[i]), c0 = +R.c[i];
    let hist;
    if (freq === "1d") {
      const d = ctx.daily, end = d.date.indexOf(R.t[i]), a = Math.max(0, end - (ctx.histDays || 30));
      hist = { x: d.date.slice(a, end + 1).map((s) => dayT(s) + ctx.closeOff), y: d.close.slice(a, end + 1) };
    } else {
      const a = Math.max(0, i - (ctx.histBars || 18));
      hist = { x: R.t.slice(a, i + 1).map(T), y: R.c.slice(a, i + 1).map(Number) };
    }
    const fan = { x: [t0], lo95: [c0], lo80: [c0], med: [c0], hi80: [c0], hi95: [c0] };
    const marks = [];
    R.h.forEach((h, j) => {
      const qs = R.q[i][j];
      if (!qs) return;
      fan.x.push(t0 + h * step);
      for (const k of Object.keys(L)) fan[k].push(+qs[L[k]]);
      const y = R.y[i][j];
      if (ok(y)) marks.push({ t: t0 + h * step, h, y: +y, lo: +qs[L.lo80], hi: +qs[L.hi80], inside: +y >= +qs[L.lo80] && +y <= +qs[L.hi80] });
    });
    // the path after the origin, one bar at a time (daily closes; 4-hour closes from the replay data)
    const dmap = freq === "1d" ? new Map(ctx.daily.date.map((s, k) => [s, ctx.daily.close[k]])) : null;
    const m4 = freq === "4h" ? series4h(R) : null;
    const path = { x: [t0], y: [c0] };
    for (let k = 1; k <= H; k++) {
      const j = R.h.indexOf(k), t = t0 + k * step;
      let y = j >= 0 && ok(R.y[i][j]) ? +R.y[i][j] : null;
      if (y === null) y = freq === "1d" ? (dmap.get(iso(dayT(R.t[i]) + k * DAY)) ?? null) : near(m4, t);
      if (y !== null) { path.x.push(t); path.y.push(+y); }
    }
    const last = marks[marks.length - 1];
    const it = { kind: "bt", freq, t0, c0, step, hist, fan, path, marks,
      target: { t: last.t, y: last.y, lo: last.lo, hi: last.hi, med: fan.med[fan.med.length - 1], h: last.h } };
    it.verdict = verdict(it);
    return it;
  }

  // a published forecast from the ledger (one horizon), once its target snapshot has been scored
  function fromPublished(r, ctx) {
    const freq = r.freq, t0 = T(r.obs_time), t1 = T(r.target_obs_time), c0 = +r.last_close;
    let hist, between;
    if (freq === "1d") {
      const d = ctx.daily, xs = d.date.map((s) => dayT(s) + ctx.closeOff);
      const idx = xs.map((x, k) => k).filter((k) => xs[k] <= t0 + 60000).slice(-(ctx.histDays || 30) - 1);
      hist = { x: idx.map((k) => xs[k]), y: idx.map((k) => d.close[k]) };
      between = xs.map((x, k) => [x, d.close[k]]).filter(([x]) => x > t0 + 60000 && x < t1 - 60000);
    } else {
      const m = [...series4h(ctx.R4).entries()].sort((a, b) => a[0] - b[0]);
      const before = m.filter(([x]) => x <= t0 + 60000).slice(-(ctx.histBars || 18) - 1);
      hist = { x: before.map((p) => p[0]), y: before.map((p) => p[1]) };
      between = m.filter(([x]) => x > t0 + 60000 && x < t1 - 60000);
    }
    if (!hist.x.length || hist.x[hist.x.length - 1] < t0 - 60000) { hist.x.push(t0); hist.y.push(c0); }
    const lo = +r.q100, hi = +r.q900, y = +r.realised_price;
    const it = { kind: "pub", freq, t0, c0, step: t1 - t0, hist,
      fan: { x: [t0, t1], lo95: [null, null], lo80: [c0, lo], med: [c0, +r.q500], hi80: [c0, hi], hi95: [null, null] },
      path: { x: [t0, ...between.map((p) => p[0]), t1], y: [c0, ...between.map((p) => +p[1]), y] },
      marks: [{ t: t1, h: r.horizon, y, lo, hi, inside: y >= lo && y <= hi }],
      target: { t: t1, y, lo, hi, med: +r.q500, h: r.horizon }, issued: T(r.issued) };
    it.verdict = verdict(it);
    return it;
  }

  // the revealed part of the path after k steps (k = 0: nothing beyond the origin)
  const upTo = (it, k) => ({ x: it.path.x.slice(0, k + 1), y: it.path.y.slice(0, k + 1) });

  g.ACReplay = { completed, fromBacktest, fromPublished, verdict, upTo, series4h };
})(typeof window !== "undefined" ? window : globalThis);
