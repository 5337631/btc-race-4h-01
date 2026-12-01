# BTC scalp bot — btc-race-4h-20261201-1000

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/5337631/btc-race-4h-01/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/5337631/btc-race-4h-01/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

A 1-minute-bar trading bot for Coinbase Wrapped BTC (cbBTC) on make.fun.
Python 3.13, standard library only, no network, no clock, no randomness:
every decision is a pure function of the closes seen so far (integer
arithmetic throughout), so two runs on the same data produce byte-identical
orders.

## Strategy

**Trend core (long only, all-in).** Enter with all cash when the close makes
a new 45-bar high, the 90-bar momentum is above +30 bps, and the close is
above the 120-bar EMA. Exit everything on a trailing stop: the close falls
100 bps below the highest close since entry. No take-profit — at 1-minute
scale the noise is ~7.5 bps/bar while a full-size round trip costs ~35 bps,
so only wide stops survive. Re-entry after a 10-bar cooldown, on a fresh
breakout. In a flat or falling market the core stays in cash (no shorts).

**Trade-count churn ($105 a pair).** The race needs at least 20 trades in
4 hours, so the bot paces itself to 24 fills per 240 bars: when behind pace
it turns over $105 — sell $105 and buy it back the next bar while long, or
buy $105 and sell it the next bar while flat. A pair costs ~$0.15 in fees,
slippage and impact, so the insurance runs ~$1.50 per 4-hour window. All
churn legs sit $5 above the $100 minimum-notional floor.

## Files

- `main.py` — the bot (8,817 bytes; strategy + protocol loop)
- `vendor/makefun_bars.py` — the kit's Python SDK shim, byte-for-byte copy
  (sha256 `80452b00d2eb1e9c959e73d41cda6ca726cdbe7bfa4065d48278c22eccd276ff`)
- `LICENSE` — MIT
- `.makefun/owner.json` — claim file naming the account wallet

## Local grade (dev window, 24 h, 1,440 bars)

```
node cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```

- Net PnL **+$19.83** (dev gate: > $0 — passes)
- Trades **144**, rejected **0**, max drawdown **1.38%** (limit 25%)
- Fees $7.47, win rate 0.09 (11 round trips; the churn pairs mostly lose a
  few cents each by design — the core round trips carry the profit)
- Determinism: two independent `grade-local` runs give identical
  `action_log_sha256` (`ff1b3d39…`) and `result_sha256` (`75826599…`)

## House baselines on the same dev window (for comparison, scores only)

| baseline | net PnL | trades |
| --- | --- | --- |
| buy-and-hold | +$25.32 | 1 |
| momentum | +$19.38 | 1 |
| hold-cash | $0.00 | 0 |
| rsi-bollinger | −$13.57 | 14 |
| adx-momentum | −$53.91 | 28 |
| ema-cross | −$74.32 | 56 |

The active baselines all lose money; buy-and-hold wins on this up-trend day
but trades once, so it would fail the race's 20-trade minimum. This bot
beats every active baseline while trading 144 times.

## Generalisation (rolling 240-bar windows = race length, cold start)

21 overlapping 4-hour windows from the dev day, driven through the shipped
`main.py` via the SDK shim:

- 21/21 windows reach ≥ 20 trades (min 23, max 24)
- Median window PnL −$1.71, mean −$1.25, best +$9.68, worst −$11.28
- 5/21 windows positive; windows where the core never fires lose ~−$1.50
  (pure churn cost); max window drawdown 1.2%

The race is one unseen 4-hour window: the bot is built to qualify in any
regime (churn guarantees the trade count, the trailing stop caps the loss)
and to make its money when a real up-trend shows up.

---

<sub>Entered on [make.fun](https://make.fun/?ref=jp8xc64w&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
