/* alphacast live data: reads the subnet's pool straight from the Bittensor chain in the browser.
   Storage keys and endpoints come from the bundle (meta.chain), so no hashing happens here.
   Price = SubnetTAO / SubnetAlphaIn (the runtime's spot price), as in the Python ingest. */
(function () {
  "use strict";
  const ACLive = (window.ACLive = { state: null, status: "idle", error: null });
  const subs = new Set();
  ACLive.subscribe = (fn) => { subs.add(fn); return () => subs.delete(fn); };
  const emit = () => subs.forEach((fn) => { try { fn(ACLive); } catch (e) { console.error(e); } });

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

  // ---------------------------------------------------------------- JSON-RPC with endpoint fallback
  let cfg = null, preferred = 0;
  async function call(url, method, params, ms = 9000) {
    const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), ms);
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, signal: ctl.signal,
        body: JSON.stringify({ id: 1, jsonrpc: "2.0", method, params }) });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const j = await r.json();
      if (j.error) throw new Error(j.error.message || "rpc error");
      return j.result;
    } finally { clearTimeout(t); }
  }
  async function rpc(method, params) {
    const eps = cfg.endpoints, n = eps.length;
    let last;
    for (let k = 0; k < n; k++) {
      const i = (preferred + k) % n;
      try { const res = await call(eps[i], method, params); preferred = i; return res; } catch (e) { last = e; }
    }
    throw last;
  }
  async function readPool(hash) {
    const K = cfg.keys, keys = [K.tao_in, K.alpha_in, K.moving, K.volume, K.time];
    const res = await rpc("state_queryStorageAt", [keys, hash]);
    const ch = Object.fromEntries((res[0] && res[0].changes) || []);
    const tao = u(ch[K.tao_in]), alpha = u(ch[K.alpha_in]);
    return { taoIn: tao / 1e9, alphaIn: alpha / 1e9, price: tao && alpha ? tao / alpha : null, moving: i96f32(ch[K.moving]),
             volume: u(ch[K.volume]) / 1e9, time: u(ch[K.time]) };
  }
  async function usd() {
    try {
      const r = await fetch("https://api.coingecko.com/api/v3/simple/price?ids=bittensor&vs_currencies=usd&include_24hr_change=true");
      const j = await r.json();
      return { usd: j.bittensor.usd, usd24: j.bittensor.usd_24h_change };
    } catch (e) { return null; }
  }

  async function refresh() {
    if (!cfg) return;
    if (!ACLive.state) { ACLive.status = "loading"; emit(); }
    try {
      const head = await rpc("chain_getHeader", []);
      const n = parseInt(head.number, 16);
      const [hNow, hDay] = await Promise.all([rpc("chain_getBlockHash", [n]), rpc("chain_getBlockHash", [n - cfg.blocks_per_day])]);
      const [now, day, fx] = await Promise.all([readPool(hNow), readPool(hDay).catch(() => null), usd()]);
      if (!now.price) throw new Error("no pool state");
      ACLive.state = { block: n, ...now, day, usd: fx && fx.usd, usd24: fx && fx.usd24, fetched: Date.now() };
      ACLive.status = "live"; ACLive.error = null;
    } catch (e) {
      ACLive.error = String(e.message || e);
      ACLive.status = ACLive.state ? "stale" : "offline";
    }
    emit();
  }

  let timer = null;
  ACLive.start = (chain) => {
    cfg = chain;
    if (!cfg || !cfg.endpoints || !cfg.keys) { ACLive.status = "offline"; emit(); return; }
    refresh();
    clearInterval(timer);
    timer = setInterval(() => { if (!document.hidden) refresh(); }, (cfg.refresh_s || 60) * 1000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && ACLive.state && Date.now() - ACLive.state.fetched > (cfg.refresh_s || 60) * 1000) refresh();
    });
  };
  ACLive.refresh = refresh;
})();
