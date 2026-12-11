/* What a reader can check on the dashboard: where a plotted price comes from, what changed between two
   forecast issues, when two selling rules parted ways, and where each published forecast stands.
   Pure functions, no DOM: tested in node (tests/test_web.py). */
(function (g) {
  "use strict";
  const DAY = 86400000;
  const T = (s) => Date.parse(String(s).replace(" ", "T"));
  const dayT = (s) => Date.parse(`${s}T00:00:00Z`);
  const ok = (v) => v !== null && v !== undefined && Number.isFinite(+v);

  // one pool snapshot: price = TAO reserve / alpha reserve, and what the swap's own stored price said then.
  // frozen: [{start, end, value}] periods (UTC dates) in which the stored price did not move.
  function snapshotCalc(s, frozen) {
    if (!s || !ok(s.tao) || !ok(s.alpha) || +s.alpha <= 0) return null;
    const price = +s.tao / +s.alpha;
    let stored = { kind: "none" };
    if (ok(s.stored)) {
      const t = ok(s.t) ? +s.t : T(s.t), w = (frozen || []).find((f) => t >= dayT(f.start) && t < dayT(f.end) + DAY);
      const off = 100 * (+s.stored / price - 1);
      stored = w ? { kind: "frozen", value: +s.stored, off, since: w.start, until: w.end } : { kind: "match", value: +s.stored, off };
    }
    return { price, stored };
  }

  // the latest target the current and previous issues share, for one grid. Daily targets are the day's close,
  // so they match on the target day's label; 4-hour ones on the bar's label.
  //   cur: [{h, target, median, q}] at `levels`; prev: {issued, rows: [{freq, h, target, q}], levels}
  function compare(cur, prev, freq, h, levels) {
    if (!prev || !prev.rows) return { state: "none" };
    const pr = prev.rows.filter((r) => r.freq === freq);
    if (!pr.length) return { state: "noshared", issued: prev.issued, reason: "grid" };
    const li = (lv, x) => lv.findIndex((v) => Math.abs(v - x) < 1e-9);
    const pl = prev.levels || [0.025, 0.1, 0.5, 0.9, 0.975];
    const pairs = cur.map((c) => [c, pr.find((p) => T(p.target) === T(c.target))]).filter(([, p]) => p);
    if (!pairs.length) {
      const last = Math.max(...pr.map((p) => T(p.target))), first = Math.min(...cur.map((c) => T(c.target)));
      return { state: "noshared", issued: prev.issued, prevLast: last, curFirst: first };
    }
    const upTo = pairs.filter(([c]) => c.h <= h);
    const [c, p] = (upTo.length ? upTo : pairs)[upTo.length ? upTo.length - 1 : 0];
    const band = (q, lv) => ({ lo: +q[li(lv, 0.1)], hi: +q[li(lv, 0.9)], med: +q[li(lv, 0.5)] });
    const a = band(p.q, pl), b = { ...band(c.q, levels), med: +c.median };
    const w0 = a.hi - a.lo, w1 = b.hi - b.lo;
    return { state: "ok", issued: prev.issued, target: T(c.target), hCur: c.h, hPrev: p.h, exact: c.h === h,
      prev: a, cur: b, dMed: 100 * (b.med / a.med - 1), dWidth: 100 * (w1 / w0 - 1), n: pairs.length };
  }

  // two selling rules over the same replay: the gap between their values and when it opened for good.
  // first: first day the two were more than `tol` (share) apart; apart: first day from which they stayed apart.
  function divergence(a, b, tol = 0.01) {
    const n = Math.min(a.length, b.length), gap = [];
    let first = -1, apart = -1, maxI = 0;
    for (let i = 0; i < n; i++) {
      const base = Math.max(Math.abs(+a[i]), 1e-12), r = (+b[i] - +a[i]) / base;
      gap.push(+b[i] - +a[i]);
      const far = Math.abs(r) > tol;
      if (far && first < 0) first = i;
      if (far && apart < 0) apart = i;
      if (!far) apart = -1;
      if (Math.abs(gap[i]) > Math.abs(gap[maxI])) maxI = i;
    }
    return { gap, first, apart, maxI, final: n ? 100 * (+b[n - 1] / +a[n - 1] - 1) : 0 };
  }

  // a published forecast's three steps: issued, target reached, scored (each done or still ahead)
  function steps(r, now) {
    const tgt = T(r.target_obs_time), scored = ok(r.realised_price);
    const at = r.scored_at ? T(r.scored_at) : null;
    return {
      issued: { t: T(r.issued), done: true },
      target: { t: tgt, done: tgt <= now },
      scored: { t: at, done: scored, waiting: !scored && tgt <= now },
      inside: scored ? !!r.in80 : null,
    };
  }

  g.ACInsight = { snapshotCalc, compare, divergence, steps };
})(typeof window !== "undefined" ? window : globalThis);
