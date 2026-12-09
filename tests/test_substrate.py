"""Storage-key encoding and fixed-point decoding, pinned to values read from mainnet."""

import pytest

from alphacast.ingest import substrate as sc


def test_storage_key_identity_hasher():
    # SubtensorModule.SubnetTAO(61) - verified against archive.chain.opentensor.ai
    assert sc.subnet_keys(61)["tao_in_rao"] == (
        "0x658faa385070e074c85bf6b568cf05557a57dce016211512d1700561066b85a33d00")


def test_storage_key_twox64concat_hasher():
    # Swap.AlphaSqrtPrice(61)
    assert sc.subnet_keys(61)["alpha_sqrt_price"] == (
        "0x746cc6d1e9dbcf1d03868e492c1d836e0366558e06667059cde5be67d7c3e2d1d6a0348c0be043743d00")


def test_u64f64_sqrt_price_matches_runtime():
    # block 6,500,000: runtime swap_currentAlphaPrice(61) returned 2_201_233 rao
    sqrt_price = sc.decode_u64f64("0x5c908e91b7c5020c0000000000000000")
    assert sqrt_price**2 * 1e9 == pytest.approx(2_201_233, abs=1)


def test_i96f32_moving_price():
    assert sc.decode_i96f32("0xb35b9100000000000000000000000000") == pytest.approx(0.00221799, rel=1e-5)


def test_uint_decoding_little_endian():
    assert sc.decode_uint("0xb7cbaf9f25000000") == 161_592_888_247
    assert sc.decode_uint(None) is None


def test_spot_price_uses_reserves_and_ignores_stale_sqrt_price():
    # block 8,589,200 (2026-07-10): AlphaSqrtPrice^2 was frozen at 0.004071 but the
    # runtime's swap_currentAlphaPrice returned 0.007081175 = SubnetTAO / SubnetAlphaIn
    row = {"swap_v3_initialized": True, "alpha_sqrt_price": 0.004071**0.5,
           "tao_in_rao": 7_081_175, "alpha_in_rao": 1_000_000_000}
    assert sc.spot_price(row) == pytest.approx(0.007081175)
    assert sc.spot_price({"tao_in_rao": None, "alpha_in_rao": 5}) is None
