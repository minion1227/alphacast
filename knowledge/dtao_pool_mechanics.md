# Dynamic TAO pool mechanics

Since dTAO launched on 2025-02-13 every subnet has its own alpha token and an on-chain liquidity pool
that holds TAO reserves (SubnetTAO, "tao_in") and alpha reserves (SubnetAlphaIn, "alpha_in").

## Price

The spot price is tao_in / alpha_in TAO per alpha. During the swap-v3 (concentrated liquidity) period,
roughly July 2025 to June 2026 on SN61, the pool also tracked a square-root price (AlphaSqrtPrice), and
its square agreed with the reserve ratio to within 0.03%. From late June 2026 the stored sqrt price
froze at 0.004071 on SN61 while the real price kept moving, and the swap-v3 storage was removed in
mid-August 2026. This project therefore uses the reserve ratio, validated against the runtime call
swap_currentAlphaPrice.

## Staking and unstaking

Staking TAO into a subnet is a buy of alpha: TAO enters the pool, alpha leaves, the price rises.
Unstaking is a sell: alpha enters the pool, TAO leaves, the price falls. A sale of `a` alpha against a
constant-product pool returns tao_in * a / (alpha_in + a) TAO, so large sells suffer price impact.

## Emission injection

Each block the protocol emits TAO to subnets. A subnet's TAO emission is injected into its pool together
with freshly minted alpha (alpha_in emission), and further alpha is minted to participants (alpha_out:
miners, validators, subnet owner). Injecting TAO raises the pool's TAO reserve without anyone buying, so
higher TAO emission supports the price, while alpha_out emission is future sell pressure.

## Net TAO flow

Net TAO flow = change in the pool TAO reserve minus the TAO injected by emission. It measures organic
buying minus selling by stakers, and is one of this project's main features (flow_1d, flow_7d, flow_ema_30).

## Moving price and emission share

The chain keeps an exponential moving average of each subnet's price (SubnetMovingPrice). Under the
price-based emission regimes, a subnet's emission share is its moving price divided by the sum of all
subnets' moving prices. Under the spec-440 emission gate (from 2026-07-27) that share passes through
g(s) = s^3 / (s^3 + theta^3), where theta is the share of the 32nd-ranked subnet, so subnets ranked
below roughly 32 receive sharply reduced emission. This creates a feedback loop: a falling price lowers
rank, which lowers emission, which lowers TAO injection and price support.
