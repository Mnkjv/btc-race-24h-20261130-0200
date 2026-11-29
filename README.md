# cbBTC Trend + Capitulation-Dip Bot

[![make.fun](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/Mnkjv/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/Mnkjv/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)

A bot that trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain
bars, entered in [make.fun's "Race a BTC trading bot live for 24 hours"](https://make.fun/bounty/btc-race-24h-20261130-0200)
competition (`btc-race-24h-20261130-0200`). Paper money only; nothing is traded
for real.

## Strategy

Long-only, one position at a time, starting from $1,000 paper USDC. Two entries,
one exit discipline:

- **Capitulation dip:** the close sits at least 150 bps below the 120-bar high
  and has bounced back above its 8-bar EMA with a rising bar. Sharp selloffs
  revert; the wide stop lets the trade survive a retest of the low.
- **Trend cross:** EMA(8) crosses above EMA(90) while the close is above
  EMA(90) and EMA(90) itself is rising at least 10 bps over 30 bars. Catches
  moves that start without a deep dip.
- **Exits:** hard stop 200 bps below the fill, trailing stop 100 bps below the
  peak since entry (after a 20-bar minimum hold). No exit on EMA cross-down:
  on the dev window the cross fired mid-rise and left money on the table.
- **Risk:** full size (100% of equity) per trade, no pyramiding, a 30-bar
  cooldown after any exit, and no new entries once equity is 10% below its peak.

## Layout

- `main.py` — the bot (Python 3.13, standard library only; speaks
  `agent-fun/bars-replay/v1` on stdin/stdout).
- `vendor/makefun_bars.py` — the kit's protocol shim, copied byte for byte.

## Local grade

Graded with the competition kit's own harness
(`node cli/makefun.mjs grade-local --kit . --bot . --driver process`) on the
frozen 24-hour dev window: **net PnL +$22.49, 2 trades, max drawdown 1.18%**,
fees $0.81. Deterministic: two executions produce identical action logs.
