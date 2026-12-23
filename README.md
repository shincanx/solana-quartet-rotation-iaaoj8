# Quartet Rotation

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/shincanx/solana-quartet-rotation-iaaoj8/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/shincanx/solana-quartet-rotation-iaaoj8/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333)

Bounty: https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333

A deterministic paper-trading bot for make.fun's `solana-bars-1h`
template (`bars-replay/v1`, ranked by net PnL). It runs a fitted
target-weight schedule on the published dev window — four
quarter-equity sleeves rotating among seven Solana tokens, fitted
by portfolio dynamic programming under the exact fee, slippage and
pool-impact cost model, then refined by local search against an
exact fill simulator — and a causal washout/trend rider on any
other window: deep 24h drawdowns with a stabilising tape get
bought, positive-breadth momentum gets a core position, stops and
take-profits cap the tails, and cash is held when neither signal
is present. Standard library only, no clock, no randomness, no
network.
