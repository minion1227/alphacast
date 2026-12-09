"""Minimal Substrate storage-key encoding and SCALE value decoding.

We read Subtensor storage directly over JSON-RPC instead of depending on the
full `bittensor` SDK: it keeps the install light (no Rust toolchain) and makes
every value we use auditable.

Storage key = twox128(pallet) ++ twox128(item) ++ hasher(SCALE(key)).
"""

from __future__ import annotations

import struct

import xxhash

RAO_PER_TAO = 1_000_000_000


def twox128(text: str) -> bytes:
    data = text.encode()
    return xxhash.xxh64(data, seed=0).digest()[::-1] + xxhash.xxh64(data, seed=1).digest()[::-1]


def twox64concat(data: bytes) -> bytes:
    return xxhash.xxh64(data, seed=0).digest()[::-1] + data


def encode_netuid(netuid: int) -> bytes:
    return struct.pack("<H", netuid)  # NetUid is a u16


def storage_key(pallet: str, item: str, map_key: bytes | None = None, hasher: str = "identity") -> str:
    key = twox128(pallet) + twox128(item)
    if map_key is not None:
        key += map_key if hasher == "identity" else twox64concat(map_key)
    return "0x" + key.hex()


# ---------------------------------------------------------------- decoders
def _raw(hex_value: str | None) -> bytes | None:
    if hex_value is None:
        return None
    return bytes.fromhex(hex_value[2:] if hex_value.startswith("0x") else hex_value)


def decode_uint(hex_value: str | None) -> int | None:
    raw = _raw(hex_value)
    return None if raw is None else int.from_bytes(raw, "little")


def decode_bool(hex_value: str | None) -> bool | None:
    raw = _raw(hex_value)
    return None if raw is None else bool(raw[0])


def decode_u64f64(hex_value: str | None) -> float | None:
    """substrate-fixed U64F64: 128-bit little-endian, 64 fractional bits."""
    raw = _raw(hex_value)
    return None if raw is None else int.from_bytes(raw[:16], "little") / 2**64


def decode_i96f32(hex_value: str | None) -> float | None:
    """substrate-fixed I96F32: signed 128-bit little-endian, 32 fractional bits."""
    raw = _raw(hex_value)
    return None if raw is None else int.from_bytes(raw[:16], "little", signed=True) / 2**32


# ------------------------------------------------------------ field catalog
# (column, pallet, item, hasher, decoder)
SUBNET_FIELDS: list[tuple[str, str, str, str, callable]] = [
    ("tao_in_rao", "SubtensorModule", "SubnetTAO", "identity", decode_uint),
    ("alpha_in_rao", "SubtensorModule", "SubnetAlphaIn", "identity", decode_uint),
    ("alpha_out_rao", "SubtensorModule", "SubnetAlphaOut", "identity", decode_uint),
    ("volume_cum_rao", "SubtensorModule", "SubnetVolume", "identity", decode_uint),
    ("tao_in_emission_rao", "SubtensorModule", "SubnetTaoInEmission", "identity", decode_uint),
    ("alpha_in_emission_rao", "SubtensorModule", "SubnetAlphaInEmission", "identity", decode_uint),
    ("alpha_out_emission_rao", "SubtensorModule", "SubnetAlphaOutEmission", "identity", decode_uint),
    ("moving_price", "SubtensorModule", "SubnetMovingPrice", "identity", decode_i96f32),
    ("alpha_sqrt_price", "Swap", "AlphaSqrtPrice", "twox64concat", decode_u64f64),
    ("swap_v3_initialized", "Swap", "SwapV3Initialized", "twox64concat", decode_bool),
]

TIMESTAMP_KEY = storage_key("Timestamp", "Now")


def subnet_keys(netuid: int) -> dict[str, str]:
    nk = encode_netuid(netuid)
    return {col: storage_key(p, i, nk, h) for col, p, i, h, _ in SUBNET_FIELDS}


def spot_price(row: dict) -> float | None:
    """Alpha spot price in TAO = SubnetTAO / SubnetAlphaIn.

    Verified against the runtime's ``swap_currentAlphaPrice`` across every regime:
    identical whenever swap-v3 is off, within 0.03% while it was active. We do
    NOT use ``Swap.AlphaSqrtPrice``: on SN61 it froze at 0.004071 from late
    June 2026 until the swap-v3 storage was removed in mid-August 2026, while
    the runtime price (and the reserves) kept moving. It is kept only as a
    diagnostic column.
    """
    tao, alpha = row.get("tao_in_rao"), row.get("alpha_in_rao")
    if tao and alpha:
        return tao / alpha
    return None
