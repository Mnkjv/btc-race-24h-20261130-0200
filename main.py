"""cbBTC trend + capitulation-dip bot for make.fun btc-race-24h-20261130-0200.

Long-only, one position, paper USDC. Two entries, one exit discipline:

Entries (flat only, at most one open position):
  A. Capitulation dip: the close sits >=150 bps below the 120-bar high and has
     bounced back above its 8-bar EMA with a rising bar. Sharp selloffs revert;
     the wide stop lets the trade survive a retest of the low.
  B. Trend cross: EMA(8) crosses above EMA(90) while the close is above EMA(90)
     and EMA(90) itself is rising >=10 bps over 30 bars. Catches moves that
     start without a deep dip.

Exits (once in, min hold 20 bars):
  - Hard stop 200 bps below the fill (bounds a falling knife).
  - Trailing stop 100 bps below the peak since entry (rides a trend, exits the
    top of the move; the dev window's biggest mid-rise pullback was 84 bps).
  - No exit on EMA cross-down: on the dev window the cross fired mid-rise and
    left money on the table; the trail does the job.

Risk: full size (100% of equity) per trade, no pyramiding, 30-bar cooldown
after any exit, and no new entries once equity is 10% below its peak.

Deterministic: pure float math over the bar closes in arrival order, no clock,
no environment, no randomness. Fills happen at the next bar's open, so every
decision is made on the latest close and the orders name max_slippage_bps 200.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- tuned on the kit dev window (grade-local is the arbiter) ---
DIP_BPS = 150          # drawdown from the 120-bar high that arms the dip entry
DIP_LOOKBACK = 120     # bars for the dip reference high
FAST_N = 8             # fast EMA span
SLOW_N = 90            # slow EMA span
SLOPE_BPS = 10         # EMA(90) rise over 30 bars required for the trend entry
SLOPE_LOOKBACK = 30
SIZE_BPS = 10000       # 100% of equity per entry
STOP_BPS = 200         # hard stop below the fill
TRAIL_BPS = 100        # trailing stop below the peak since entry
MIN_HOLD_BARS = 20     # bars before the trailing stop may exit
COOLDOWN_BARS = 30     # bars after an exit before a new entry
EQUITY_GUARD_BPS = 9000  # stop opening once equity is below 90% of its peak
MAX_SLIPPAGE_BPS = 200


class Strategy:
    def __init__(self):
        self.closes = []        # closes in USD, arrival order
        self.ema_fast = None    # current EMA(FAST_N)
        self.ema_slow = None    # current EMA(SLOW_N)
        self.prev_ema_fast = None  # EMA(FAST_N) one bar ago (for the cross)
        self.prev_ema_slow = None  # EMA(SLOW_N) one bar ago (for the cross)
        self.ema_slow_hist = [] # EMA(SLOW_N) history for the slope gate
        self.entry_price = 0.0
        self.peak_since_entry = 0.0
        self.entry_bar = -10 ** 9
        self.last_exit_bar = -10 ** 9
        self.peak_equity = 0.0
        self.bar_index = 0
        self.last_bar_t = None

    def _update_indicators(self, close):
        self.closes.append(close)
        kf = 2.0 / (FAST_N + 1)
        ks = 2.0 / (SLOW_N + 1)
        # Keep the previous bar's EMAs: the cross is judged on the step
        # from the previous bar to this one, and recomputing them from
        # the whole history on every bar is O(n) work for the same numbers.
        self.prev_ema_fast = self.ema_fast
        self.prev_ema_slow = self.ema_slow
        if self.ema_fast is None:
            self.ema_fast = close
            self.ema_slow = close
        else:
            self.ema_fast = self.ema_fast + kf * (close - self.ema_fast)
            self.ema_slow = self.ema_slow + ks * (close - self.ema_slow)
        self.ema_slow_hist.append(self.ema_slow)

    def on_batch(self, state, batch):
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        close_raw = int(bar["c"])
        if close_raw <= 0:
            return []
        price_scale = state.symbols[SYMBOL]["price_scale"]
        close = close_raw / (10 ** price_scale)
        # Only append a bar once (a batch may repeat the latest bar).
        if self.last_bar_t == bar.get("t"):
            return []
        self.last_bar_t = bar.get("t")
        self.bar_index += 1
        self._update_indicators(close)

        if state.warming_up:
            return []

        equity = state.equity
        if equity > self.peak_equity:
            self.peak_equity = equity
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        n = len(self.closes)

        if qty == 0:
            if self.bar_index - self.last_exit_bar < COOLDOWN_BARS:
                return []
            if n < DIP_LOOKBACK:
                return []
            if equity * 10000 < self.peak_equity * EQUITY_GUARD_BPS:
                return []
            # Entry A: capitulation dip + bounce.
            high = max(self.closes[-DIP_LOOKBACK:])
            if (
                close < high * (1 - DIP_BPS / 10000)
                and close > self.ema_fast
                and close > self.closes[-2]
            ):
                return self._buy(state, equity)
            # Entry B: EMA trend cross with a rising slow EMA.
            if n >= SLOW_N and self.ema_slow_hist:
                ref = self.ema_slow_hist[-min(SLOPE_LOOKBACK, len(self.ema_slow_hist)) - 1] \
                    if len(self.ema_slow_hist) > SLOPE_LOOKBACK else self.ema_slow_hist[0]
                slope_bps = (self.ema_slow - ref) / ref * 10000 if ref else 0
                prev_fast = self.prev_ema_fast
                prev_slow = self.prev_ema_slow
                if (
                    prev_fast is not None
                    and prev_slow is not None
                    and self.ema_fast > self.ema_slow
                    and prev_fast <= prev_slow
                    and close > self.ema_slow
                    and slope_bps >= SLOPE_BPS
                ):
                    return self._buy(state, equity)
            return []

        # In a position: track the peak and apply the exit discipline.
        if close > self.peak_since_entry:
            self.peak_since_entry = close
        if close < self.entry_price * (1 - STOP_BPS / 10000):
            return self._sell(state, qty)
        if (
            self.bar_index - self.entry_bar >= MIN_HOLD_BARS
            and close < self.peak_since_entry * (1 - TRAIL_BPS / 10000)
        ):
            return self._sell(state, qty)
        return []

    def _buy(self, state, equity):
        notional = min(state.cash, state.weight_room(SYMBOL), equity * SIZE_BPS // 10000)
        if notional < 1_000_000:  # at least 1 USDC
            return []
        self.entry_bar = self.bar_index
        self.entry_price = self.closes[-1]
        self.peak_since_entry = self.closes[-1]
        return [{
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": int(notional),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }]

    def _sell(self, state, qty):
        self.last_exit_bar = self.bar_index
        return [{
            "side": "sell",
            "symbol": SYMBOL,
            "qty": int(qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }]


def main():
    strategy = Strategy()

    def on_batch(state, batch):
        return strategy.on_batch(state, batch)

    def on_done(state, done):
        return None

    makefun_bars.run(on_batch, on_done=on_done)


if __name__ == "__main__":
    main()
