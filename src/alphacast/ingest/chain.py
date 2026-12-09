"""Backfill subnet pool state from Bittensor archive nodes.

Two datasets are produced (both resumable / incremental):

* ``chain_sn{netuid}.parquet`` - the target subnet sampled every ``sample_every_blocks``:
  price, pool reserves, cumulative volume, emissions, moving price.
* ``network_daily.parquet``    - once a day, every subnet's moving price. Used to compute the
  target subnet's emission share, rank and the spec-440 emission-gate features.

Public archive nodes meter historical state reads aggressively (HTTP 429,
JSON-RPC -32029 "Too Many Requests", -32004 "historical work budget
exhausted"). The client therefore spreads reads over several endpoints, one
paced worker per endpoint, with exponential cool-down when an endpoint pushes
back. Block hashes are cheap and fetched in batches.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pandas as pd

from alphacast.config import Settings
from alphacast.ingest import substrate as sc

log = logging.getLogger(__name__)
MAX_NETUID = 128
RATE_LIMIT_CODES = {-32029, -32004, -32005, 429}


class RateLimited(Exception):
    pass


@dataclass
class Endpoint:
    url: str
    min_interval: float
    next_ok: float = 0.0
    strikes: int = 0
    served: int = 0
    stats: dict = field(default_factory=lambda: {"ok": 0, "limited": 0})

    def cooldown(self) -> float:
        self.strikes += 1
        self.stats["limited"] += 1
        wait = min(300.0, 15.0 * 2 ** (self.strikes - 1))
        self.next_ok = time.monotonic() + wait
        return wait

    def success(self) -> None:
        self.strikes = 0
        self.stats["ok"] += 1
        self.next_ok = time.monotonic() + self.min_interval


class ArchiveClient:
    def __init__(self, urls: list[str], min_interval: float = 0.25, timeout: float = 60.0):
        self.endpoints = [Endpoint(u, min_interval) for u in urls]
        # batched hash lookups go to the first endpoint only (others may reject batches),
        # tracked separately so its cool-downs never stall the storage workers
        self.hash_endpoint = Endpoint(urls[0], min_interval)
        self._client = httpx.AsyncClient(timeout=timeout, headers={"Content-Type": "application/json"})

    async def __aenter__(self) -> ArchiveClient:
        return self

    async def __aexit__(self, *exc) -> None:
        await self._client.aclose()

    async def _post(self, ep: Endpoint, payload):
        delay = ep.next_ok - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        try:
            resp = await self._client.post(ep.url, json=payload)
        except httpx.TransportError as exc:
            raise RateLimited(f"transport: {exc}") from exc
        if resp.status_code in (429, 503):
            raise RateLimited(f"HTTP {resp.status_code}")
        resp.raise_for_status()
        body = resp.json()
        items = body if isinstance(body, list) else [body]
        for it in items:
            err = it.get("error")
            if err and (err.get("code") in RATE_LIMIT_CODES or "limit" in str(err.get("message", "")).lower()):
                raise RateLimited(str(err)[:160])
        return body

    async def call(self, method: str, params: list, ep: Endpoint | None = None, attempts: int = 30):
        """Single JSON-RPC call; rotates endpoints and cools down on rate limits."""
        for _ in range(attempts):
            target = ep or min(self.endpoints, key=lambda e: e.next_ok)
            try:
                body = await self._post(target, {"id": 1, "jsonrpc": "2.0", "method": method, "params": params})
            except RateLimited as exc:
                wait = target.cooldown()
                log.debug("%s rate-limited (%s); cooling %.0fs", target.url, exc, wait)
                continue
            target.success()
            if "error" in body:
                raise RuntimeError(f"RPC error for {method}: {body['error']}")
            return body["result"]
        raise RuntimeError(f"{method}: gave up after {attempts} rate-limited attempts")

    async def head_block(self) -> int:
        header = await self.call("chain_getHeader", [])
        return int(header["number"], 16)

    async def block_hashes(self, blocks: list[int], chunk: int = 50) -> list[str]:
        """chain_getBlockHash is not metered as historical work: batch it."""
        out: list[str] = []
        for i in range(0, len(blocks), chunk):
            part = blocks[i : i + chunk]
            payload = [{"id": j, "jsonrpc": "2.0", "method": "chain_getBlockHash", "params": [b]} for j, b in enumerate(part)]
            for _ in range(30):
                ep = self.hash_endpoint
                try:
                    body = await self._post(ep, payload)
                    ep.success()
                    break
                except RateLimited:
                    ep.cooldown()
            else:
                raise RuntimeError("block hash batch kept failing")
            out += [r["result"] for r in sorted(body, key=lambda r: r["id"])]
        return out

    async def storage_at(self, block_hash: str, keys: list[str], ep: Endpoint | None = None) -> dict:
        res = await self.call("state_queryStorageAt", [keys, block_hash], ep=ep)
        return dict(res[0]["changes"]) if res else {}


# ------------------------------------------------------------------ row parsers
def parse_subnet(block: int, snap: dict, netuid: int) -> dict | None:
    keys = sc.subnet_keys(netuid)
    row = {"block": block, "timestamp_ms": sc.decode_uint(snap.get(sc.TIMESTAMP_KEY))}
    for col, *_rest, dec in sc.SUBNET_FIELDS:
        row[col] = dec(snap.get(keys[col]))
    # rows before the pool existed are kept (price None) so resumes don't refetch them
    row["price"] = sc.spot_price(row) if row["tao_in_rao"] is not None else None
    return row


def network_keys() -> dict[int, str]:
    return {n: sc.storage_key("SubtensorModule", "SubnetMovingPrice", sc.encode_netuid(n)) for n in range(1, MAX_NETUID + 1)}


def parse_network(block: int, snap: dict) -> list[dict]:
    ts = sc.decode_uint(snap.get(sc.TIMESTAMP_KEY))
    rows = []
    for n, key in network_keys().items():
        mp = snap.get(key)
        if mp is not None:
            rows.append({"block": block, "timestamp_ms": ts, "netuid": n, "moving_price": sc.decode_i96f32(mp)})
    # sentinel (netuid 0) marks the block as fetched even if no subnet had a moving price
    return rows or [{"block": block, "timestamp_ms": ts, "netuid": 0, "moving_price": None}]


# ------------------------------------------------------------------ backfill engine
def _save(path: Path, df: pd.DataFrame, key: list[str]) -> pd.DataFrame:
    df = df.drop_duplicates(subset=key, keep="last").sort_values(key).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)
    return df


async def _backfill(settings: Settings, path: Path, step: int, keys: list[str], parse, key_cols: list[str],
                    end_block: int | None, checkpoint_rows: int = 100) -> pd.DataFrame:
    existing = pd.read_parquet(path) if path.exists() else None
    async with ArchiveClient(settings.archive_rpc_urls, settings.rpc_min_interval) as client:
        head = end_block or await client.head_block()
        have = set() if existing is None else set(existing["block"].astype(int))
        # fetch every missing grid block (workers finish out of order, so gaps are possible)
        blocks = [b for b in range(settings.start_block, head + 1, step) if b not in have]
        log.info("%s: %d snapshots to fetch (up to block %s) via %d endpoints x %d workers",
                 path.name, len(blocks), head, len(client.endpoints), settings.rpc_workers_per_endpoint)
        if not blocks:
            return existing
        hashes = await client.block_hashes(blocks)
        queue: asyncio.Queue = asyncio.Queue()
        for item in zip(blocks, hashes, strict=True):
            queue.put_nowait(item)
        rows: list[dict] = []
        state = {"df": existing, "pending": 0, "done": 0}
        t0 = time.monotonic()

        def checkpoint():
            frames = [f for f in (state["df"], pd.DataFrame(rows)) if f is not None and len(f)]
            if frames:
                state["df"] = _save(path, pd.concat(frames), key_cols)
            rows.clear()
            state["pending"] = 0
            rate = state["done"] / max(1e-9, time.monotonic() - t0)
            log.info("  %s: %d/%d snapshots (%.2f/s, ~%.0f min left)", path.name, state["done"], len(blocks),
                     rate, (len(blocks) - state["done"]) / max(rate, 1e-9) / 60)

        async def worker(ep: Endpoint):
            while True:
                try:
                    block, bh = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                try:
                    snap = await client.storage_at(bh, keys, ep=ep)
                except RuntimeError:
                    queue.put_nowait((block, bh))  # give it to another endpoint later
                    await asyncio.sleep(30)
                    continue
                parsed = parse(block, snap)
                if parsed:
                    rows.extend(parsed if isinstance(parsed, list) else [parsed])
                state["done"] += 1
                state["pending"] += 1
                if state["pending"] >= checkpoint_rows:
                    checkpoint()

        await asyncio.gather(*(worker(ep) for ep in client.endpoints for _ in range(settings.rpc_workers_per_endpoint)))
        checkpoint()
        log.info("  endpoint stats: %s", {e.url: e.stats for e in client.endpoints})
    return state["df"]


def backfill_subnet(settings: Settings, end_block: int | None = None) -> pd.DataFrame:
    path = settings.raw_dir / f"chain_sn{settings.netuid}.parquet"
    keys = [sc.TIMESTAMP_KEY, *sc.subnet_keys(settings.netuid).values()]
    return asyncio.run(_backfill(settings, path, settings.sample_every_blocks, keys,
                                 lambda b, s: parse_subnet(b, s, settings.netuid), ["block"], end_block))


def backfill_network(settings: Settings, end_block: int | None = None) -> pd.DataFrame:
    path = settings.raw_dir / "network_daily.parquet"
    keys = [sc.TIMESTAMP_KEY, *network_keys().values()]
    return asyncio.run(_backfill(settings, path, settings.network_every_blocks, keys, parse_network,
                                 ["block", "netuid"], end_block, checkpoint_rows=25))


async def current_price_check(settings: Settings) -> tuple[float | None, float | None]:
    """Cross-check our decoded spot price against the runtime's swap_currentAlphaPrice."""
    async with ArchiveClient(settings.archive_rpc_urls[:1]) as client:
        head = await client.head_block() - 10
        bh = (await client.block_hashes([head]))[0]
        row = parse_subnet(head, await client.storage_at(bh, [sc.TIMESTAMP_KEY, *sc.subnet_keys(settings.netuid).values()]),
                           settings.netuid)
        rao = await client.call("swap_currentAlphaPrice", [settings.netuid, bh])
    return (row["price"] if row else None), (rao / sc.RAO_PER_TAO if rao is not None else None)
