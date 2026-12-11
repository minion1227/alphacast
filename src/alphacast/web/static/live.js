/* alphacast live data: reads the subnet's pool straight from the Bittensor chain in the browser.
   Storage keys and endpoints come from the bundle (meta.chain), so no hashing happens here.
   Price = SubnetTAO / SubnetAlphaIn (the runtime's spot price), as in the Python ingest.

   Cadence: one batched request per block (~12 s) for the head and the pool; the pool 24 hours ago every
   10 minutes (24-hour change); TAO/USD every 3 minutes. */
(function () {
  "use strict";
  const ACLive = (window.ACLive = { state: null, status: "idle", error: null, changed: {} });
  const subs = new Set();
  ACLive.subscribe = (fn) => { subs.add(fn); return () => subs.delete(fn); };
  const emit = (changed) => { ACLive.changed = changed; subs.forEach((fn) => { try { fn(ACLive); } catch (e) { console.error(e); } }); };

  // ---------------------------------------------------------------- SCALE decoding (little-endian)
  function leBig(hex) {
    if (!hex) return null;
    const h = hex.replace(/^0x/, "");
    let v = 0n;
    for (let i = h.length - 2; i >= 0; i -= 2) v = (v << 8n) | BigInt(parseInt(h.slice(i, i + 2), 16));
    return v;
  }
  const u = (hex) => { const v = leBig(hex); return v === null ? null : Number(v); };
  const i96f32 = (hex) => { const v = leBig(hex); return v === null ? null : Number(BigInt.asIntN(128, v)) / 2 ** 32; };

  // ---------------------------------------------------------------- JSON-RPC (single and batched) with endpoint fallback
  let cfg = null, preferred = 0;
  async function post(url, body, ms = 12000) {
    const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), ms);
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, signal: ctl.signal, body: JSON.stringify(body) });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return await r.json();
    } finally { clearTimeout(t); }
  }
  async function call(url, method, params) {
    const j = await post(url, { id: 1, jsonrpc: "2.0", method, params });
    if (j.error) throw new Error(j.error.message || "rpc error");
    return j.result;
  }
  async function batch(url, calls, ms) {
    const j = await post(url, calls.map(([method, params], id) => ({ id, jsonrpc: "2.0", method, params })), ms);
    if (!Array.isArray(j)) throw new Error((j && j.error && j.error.message) || "batch refused");
    const out = [];
    for (const r of j) { if (r.error) throw new Error(r.error.message || "rpc error"); out[r.id] = r.result; }
    return out;
  }
  // try each endpoint in turn, starting with the one that answered last
  async function any(fn) {
    const eps = cfg.endpoints, n = eps.length;
    let last;
    for (let k = 0; k < n; k++) {
      const i = (preferred + k) % n;
      try { const res = await fn(eps[i]); preferred = i; return res; } catch (e) { last = e; }
    }
    throw last;
  }
  const rpc = (method, params) => any((url) => call(url, method, params));

  const keyList = () => { const K = cfg.keys; return [K.tao_in, K.alpha_in, K.moving, K.volume, K.time]; };
  function pool(res) {
    const K = cfg.keys, ch = Object.fromEntries((res && res[0] && res[0].changes) || []);
    const tao = u(ch[K.tao_in]), alpha = u(ch[K.alpha_in]);
    return { taoIn: tao / 1e9, alphaIn: alpha / 1e9, price: tao && alpha ? tao / alpha : null, moving: i96f32(ch[K.moving]),
             volume: u(ch[K.volume]) / 1e9, time: u(ch[K.time]) };
  }
  const readAt = (hash) => rpc("state_queryStorageAt", [keyList(), hash]).then(pool);
  async function usd() {
    try {
      const r = await fetch("https://api.coingecko.com/api/v3/simple/price?ids=bittensor&vs_currencies=usd&include_24hr_change=true");
      const j = await r.json();
      return { usd: j.bittensor.usd, usd24: j.bittensor.usd_24h_change };
    } catch (e) { return null; }
  }

  // ---------------------------------------------------------------- one tick per block
  // A public node can lag far behind the chain (one served a head 4 hours old). Its answer counts as a
  // failure, so the next node is tried: the head must be recent and never older than the block shown.
  const MAX_LAG_MS = 10 * 60000;  // 50 blocks; loose enough for a visitor's clock being a few minutes off
  function fresh(url, head, res, prevBlock) {
    const n = parseInt(head.number, 16), now = pool(res), host = url.replace(/^https?:\/\//, "").split("/")[0];
    if (!now.price) throw new Error("no pool state");
    if (prevBlock && n < prevBlock) throw new Error(`${host} is behind the block already shown`);
    if (now.time && Date.now() - now.time > MAX_LAG_MS) throw new Error(`${host} is ${Math.round((Date.now() - now.time) / 60000)} min behind`);
    return [n, now];
  }
  let lastDay = 0, lastUsd = 0, busy = false;
  async function refresh() {
    if (!cfg || busy) return;
    busy = true;
    if (!ACLive.state) { ACLive.status = "loading"; emit({ status: true }); }
    const prevBlock = ACLive.state && ACLive.state.block;
    const changed = {};
    try {
      const [n, now] = await any((url) => batch(url, [["chain_getHeader", []], ["state_queryStorageAt", [keyList()]]])
        .then(([head, res]) => fresh(url, head, res, prevBlock)));
      const s = { ...(ACLive.state || {}), block: n, ...now, fetched: Date.now() };
      const tasks = [];
      if (Date.now() - lastDay > 10 * 60000 || !s.day) {
        tasks.push(rpc("chain_getBlockHash", [n - cfg.blocks_per_day]).then(readAt)
          .then((d) => { s.day = d; lastDay = Date.now(); }).catch(() => {}));
      }
      if (Date.now() - lastUsd > 180000) {
        lastUsd = Date.now();  // also after a failure: the free price API rate-limits, so never retry sooner
        tasks.push(usd().then((fx) => { if (fx) { s.usd = fx.usd; s.usd24 = fx.usd24; } }));
      }
      await Promise.all(tasks);
      changed.block = n !== prevBlock;
      ACLive.state = s;
      changed.status = ACLive.status !== "live";
      ACLive.status = "live"; ACLive.error = null;
    } catch (e) {
      ACLive.error = String(e.message || e);
      const st = ACLive.state ? "stale" : "offline";
      changed.status = ACLive.status !== st;
      ACLive.status = st;
    } finally { busy = false; }
    emit(changed);
  }

  let timer = null;
  ACLive.start = (chain) => {
    cfg = chain;
    if (!cfg || !cfg.endpoints || !cfg.keys) { ACLive.status = "offline"; emit({ status: true }); return; }
    refresh();
    clearInterval(timer);
    timer = setInterval(() => { if (!document.hidden) refresh(); }, (cfg.refresh_s || 12) * 1000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && ACLive.state && Date.now() - ACLive.state.fetched > (cfg.refresh_s || 12) * 1000) refresh();
    });
  };
  ACLive.refresh = refresh;
})();
