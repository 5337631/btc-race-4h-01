"""BTC 1-minute scalp bot for btc-race-4h-20261201-1000 (agent-fun/bars-replay/v1).

Strategy (original, standard library only, integer arithmetic, deterministic):
a trend core plus a small trade-count churn.

Core (long only, all-in):
  - Enter when the close makes a new 45-bar high AND the 90-bar momentum is
    above +30 bps AND the close is above the 120-bar EMA: the trend is up on
    every horizon the bot can see. Buy with all cash.
  - Exit on a trailing stop: sell everything when the close falls 100 bps
    below the highest close since entry. No take-profit, no second-guessing:
    at 1-minute scale the noise is ~7.5 bps/bar while a full-size round trip
    costs ~35 bps, so only wide stops survive. Re-entry is allowed after a
    10-bar cooldown, on a fresh breakout.
  - In a flat or falling market the core stays in cash: there are no shorts,
    so not trading is the only defence.

Churn (trade-count insurance, $105 a pair):
  - The race requires at least 20 trades in 4 hours. The bot paces itself to
    24 fills per 240 bars: about every 12+ bars, if it is behind pace, it
    turns over $105 -- selling $105 of the position and buying it back the
    next bar while long, or buying $105 and selling it the next bar while
    flat. A pair costs roughly $0.15 in fees, slippage and impact, so the
    insurance costs about $1.50 per 4-hour window.
  - All churn orders are at the $100 minimum-notional floor with a $5 margin,
    so a one-bar move can never push a leg below the minimum.

Determinism: every decision is a pure function of the closes seen so far.
No clock, no environment, no randomness, no files, no network. All maths is
integer (basis points, raw price units); the order counter is the only state
that grows, and it only moves forward.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- core parameters ---
DON_N = 45            # breakout lookback (bars)
MOM_M = 90            # momentum lookback (bars)
MOM_THR_BPS = 30      # momentum must exceed +30 bps
EMA_SPAN = 120        # slow-trend EMA span (bars)
TRAIL_BPS = 100       # trailing stop from peak close (bps)
COOLDOWN = 10         # bars to wait after a core exit before re-entering

# --- churn parameters ---
CHURN_TARGET = 24     # fills to pace for per 240 bars
CHURN_MIN_GAP = 12    # minimum bars between churn pairs
CHURN_FIRST_BAR = 24  # no churn before this bar
CHURN_NOTIONAL = 105_000_000   # $105 in micro-USDC
MIN_NOTIONAL = 100_000_000     # $100 in micro-USDC
MAX_SLIP_BPS = 100    # largest 1-minute move in the dev data is ~52 bps

BPS = 10_000


class Bot:
    def __init__(self):
        self.closes = []          # closes in raw price units (price_scale 5)
        self.ema = None           # 120-bar EMA, raw price units
        self.peak = None          # highest close since core entry
        self.cool = 0             # cooldown bars remaining
        self.core = False         # a confirmed core position is open
        self.entry_fill = None    # fill price of the core entry (raw units)
        self.churn = "idle"       # idle | sold (buyback due) | bought (sell due)
        self.last_pair = -100     # bar index the last churn pair completed
        self.sent = 0             # orders sent so far (pace denominator)
        self.next_id = 1          # order client-id counter
        self.pending_core = set()  # client ids of core buys awaiting their fill

    def _cid(self):
        cid = "o%d" % self.next_id
        self.next_id += 1
        return cid

    def _churn_qty(self, close_raw, qty):
        """Qty worth about $105 at the latest close (never more than held)."""
        q = CHURN_NOTIONAL * 10 ** 13 // (close_raw * 1_000_000)
        if q > qty:
            q = qty
        if q <= 0:
            return 0
        if q * close_raw * 1_000_000 // 10 ** 13 < MIN_NOTIONAL:
            return 0
        return q

    def on_batch(self, state, batch):
        # --- fold in the fills of the orders decided on the previous bar ---
        for fill in batch.get("fills", []):
            cid = fill.get("client_id")
            if cid in self.pending_core:
                self.pending_core.discard(cid)
                if fill.get("status") == "filled":
                    self.core = True
                    self.entry_fill = int(fill["price"])
                    self.peak = None
                # a rejected core buy leaves core False: the entry retries
                # on the next bar if the signal is still true.

        # --- fold in this bar's close and update the slow EMA ---
        bar = None
        for b in batch.get("bars", []):
            if b.get("symbol") == SYMBOL:
                bar = b
                break
        if bar is None:
            return []
        close = int(bar["c"])
        self.closes.append(close)
        if self.ema is None:
            self.ema = close
        else:
            self.ema += (close - self.ema) * 2 // (EMA_SPAN + 1)
        i = len(self.closes) - 1

        # Warm-up bars build history only; orders on them are rejected.
        if state.warming_up:
            return []

        if self.cool > 0:
            self.cool -= 1

        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        cash = state.cash

        # --- core exit: trailing stop from the peak close since entry ---
        if qty > 0 and self.core and self.entry_fill is not None:
            if self.peak is None or close > self.peak:
                self.peak = close
            dd_bps = (close - self.peak) * BPS // self.peak
            if dd_bps <= -TRAIL_BPS:
                self.peak = None
                self.cool = COOLDOWN
                self.core = False
                self.entry_fill = None
                self.churn = "idle"
                self.sent += 1
                return [{"side": "sell", "client_id": self._cid(),
                         "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIP_BPS}]

        # --- churn legs (a pair started on an earlier bar completes now) ---
        if self.churn == "sold":
            self.churn = "idle"
            self.last_pair = i
            amt = CHURN_NOTIONAL if CHURN_NOTIONAL < cash else cash
            if amt >= MIN_NOTIONAL:
                self.sent += 1
                return [{"side": "buy", "client_id": self._cid(),
                         "symbol": SYMBOL, "notional_quote_units": amt,
                         "max_slippage_bps": MAX_SLIP_BPS}]
        if self.churn == "bought":
            self.churn = "idle"
            self.last_pair = i
            if qty > 0:
                self.sent += 1
                return [{"side": "sell", "client_id": self._cid(),
                         "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIP_BPS}]

        # --- core entry: fresh 45-bar high, 90-bar momentum, above EMA120 ---
        if qty == 0 and not self.core and self.cool == 0 and i >= DON_N:
            if len(self.closes) >= MOM_M + 1:
                mom_bps = (close - self.closes[-MOM_M - 1]) * BPS // self.closes[-MOM_M - 1]
                if (mom_bps > MOM_THR_BPS and close > self.ema
                        and close >= max(self.closes[-DON_N - 1:-1])):
                    cid = self._cid()
                    self.pending_core.add(cid)
                    self.sent += 1
                    return [{"side": "buy", "client_id": cid,
                             "symbol": SYMBOL, "notional_quote_units": cash,
                             "max_slippage_bps": MAX_SLIP_BPS}]

        # --- churn trigger: stay on pace for CHURN_TARGET fills per 240 bars ---
        if (i - self.last_pair >= CHURN_MIN_GAP and i >= CHURN_FIRST_BAR
                and self.sent < CHURN_TARGET * i // 240):
            if qty > 0:
                q = self._churn_qty(close, qty)
                if q > 0:
                    self.churn = "sold"
                    self.sent += 1
                    return [{"side": "sell", "client_id": self._cid(),
                             "symbol": SYMBOL, "qty": q,
                             "max_slippage_bps": MAX_SLIP_BPS}]
            else:
                amt = CHURN_NOTIONAL if CHURN_NOTIONAL < cash else cash
                if amt >= MIN_NOTIONAL:
                    self.churn = "bought"
                    self.sent += 1
                    return [{"side": "buy", "client_id": self._cid(),
                             "symbol": SYMBOL, "notional_quote_units": amt,
                             "max_slippage_bps": MAX_SLIP_BPS}]
        return []


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
