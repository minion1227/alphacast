# Subnet 61 - RedTeam

RedTeam (netuid 61) is a Bittensor subnet built by Innerworks (theredteam.io). It is a decentralised
platform for cybersecurity innovation through competitive programming challenges.

## How mining works

Miners submit code solutions to security challenges published by the subnet. Validators run the
submissions in sandboxed environments and score them. A similarity check rejects submissions that copy
past or same-day solutions, so miners must produce original work. Scoring happens once a day with
softmax normalisation across miners, and a decay mechanism reduces the score of stale submissions, which
forces miners to keep improving and resubmitting.

## Why this matters for the alpha price

Miners are paid in subnet-61 alpha. Most miners sell part of their alpha emission to TAO to cover costs,
which creates steady sell pressure in the SN61 pool. Stakers buy alpha (TAO flows into the pool) when they
expect future emissions or price appreciation. The alpha price therefore depends on (1) how much TAO the
protocol injects into the pool through emission, (2) net staking flows, and (3) miner selling.

Code: https://github.com/RedTeamSubnet/RedTeam - Docs: https://docs.theredteam.io
