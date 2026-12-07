#!/usr/bin/env python3
"""BTC Ledger bot: trend-following on ETH / SOL / RAY quoted in BTC.

Protocol (agent-fun/btc-ledger/v1): one JSON candle line per asset per 15-minute
step on stdin, exactly one JSON decision line back on stdout before the next
line arrives.  A buy/sell fills at the asset's NEXT candle open with a 0.3%
fee, so every signal must predict the next candle from closes seen so far.

Strategy (see STRATEGY.md for the full write-up):
  * Per asset, track EMA(12) vs EMA(96) of closes plus 24-candle momentum.
    The slow 96-candle (24 h) EMA is the trend line: it only turns after a
    real regime change, so 15-minute noise does not whipsaw the bot.
  * Buy 30% of total holdings when the fast EMA is above the slow EMA and
    24-candle momentum clears +1% (one position per asset, no pyramiding).
  * Sell the whole position when the fast EMA drops below the slow EMA.
  * Portfolio drawdown guard: if estimated equity falls 2.5% under its peak,
    liquidate every position.  Per-position stop / trailing stop and a
    momentum exit exist as parameters but are disabled by default: on the
    practice window and on reversed / detrended / shuffled variants of it
    they fired on noise and cost more than they saved.
  * No trade on the last step (orders decided there never fill).

The bot keeps its own ledger (BTC balance, quantities, pending orders) by
replaying its fills: a pending order for an asset fills at that asset's next
candle open, which is exactly the open on the next line for that asset.
Everything is deterministic: no randomness, no network, no wall clock.
Standard library only.
"""

import json
import os
import sys

# ---------------------------------------------------------------- parameters
# Tunable through BT_PARAM_<NAME> so the practice window can be backtested
# without editing the file; the defaults below are the shipped strategy.
def _param(name, default, cast):
    raw = os.environ.get("BT_PARAM_" + name)
    if raw is None:
        return default
    try:
        return cast(raw)
    except (TypeError, ValueError):
        return default


FAST_SPAN = _param("FAST", 12, int)        # fast EMA span, in candles
SLOW_SPAN = _param("SLOW", 96, int)        # slow EMA span, in candles
MOM_N = _param("MOM_N", 24, int)           # momentum lookback, in candles
MOM_BUY = _param("MOM_BUY", 0.01, float)   # min 24-candle return to enter
MOM_SELL = _param("MOM_SELL", -1.0, float)  # 24-candle return that exits (<= -1: off)
BUY_PCT = _param("BUY_PCT", 30, int)       # percent of holdings per entry
STOP_PCT = _param("STOP_PCT", 1.0, float)    # stop below entry price (1.0: off)
TRAIL_PCT = _param("TRAIL_PCT", 1.0, float)  # trailing stop below peak (1.0: off)
DD_GUARD = _param("DD_GUARD", 0.025, float)    # equity drawdown that liquidates
COOLDOWN = _param("COOLDOWN", 4, int)      # steps to wait after an exit
MAX_EXPOSURE = _param("MAX_EXPOSURE", 0.90, float)  # max invested fraction
WARMUP = _param("WARMUP", 0, int)           # min closes before trading (0 = SLOW_SPAN)
LAST_STEP = _param("LAST_STEP", 287, int)   # no new orders on/after this step

PBTC = 10 ** 12            # pBTC per BTC; prices are pBTC per whole unit
FEE_NUM = 9970             # keep 99.7% after the 0.3% fee
STEP_MS = 15 * 60 * 1000
ASSETS = ("ETH", "SOL", "RAY")


def after_fee(x):
    """What remains of x after the 0.3% fee (float mirror of the integer rule)."""
    return x * FEE_NUM / 10000.0


class AssetState:
    """Per-asset price history, signal state and position bookkeeping."""

    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "entry",
                 "peak", "pending", "cool_until")

    def __init__(self):
        self.closes = []          # closes in pBTC, oldest first
        self.ema_fast = None      # float EMA of closes
        self.ema_slow = None
        self.qty = 0.0            # units held, counted in 1e-12 units
        self.entry = 0.0          # fill price (pBTC) of the current position
        self.peak = 0.0           # highest close since entry
        self.pending = None       # ("buy", spend_pbtc) | ("sell", qty) | None
        self.cool_until = -1      # step index before which re-entry is barred

    def update_ema(self, close):
        if self.ema_fast is None:
            self.ema_fast = float(close)
            self.ema_slow = float(close)
            return
        a_fast = 2.0 / (FAST_SPAN + 1)
        a_slow = 2.0 / (SLOW_SPAN + 1)
        self.ema_fast += a_fast * (close - self.ema_fast)
        self.ema_slow += a_slow * (close - self.ema_slow)

    def momentum(self):
        """Return over the last MOM_N candles, or None while warming up."""
        if len(self.closes) <= MOM_N:
            return None
        old = self.closes[-MOM_N - 1]
        return self.closes[-1] / old - 1.0

    def trend_up(self):
        return (self.ema_fast is not None
                and self.ema_fast > self.ema_slow)

    def warmed_up(self):
        need = WARMUP if WARMUP > 0 else SLOW_SPAN
        return len(self.closes) > need


class Bot:
    def __init__(self):
        self.assets = {a: AssetState() for a in ASSETS}
        self.latest = {a: 0.0 for a in ASSETS}   # latest close per asset
        self.btc = float(PBTC)                   # BTC balance, pBTC
        self.t0 = None                           # close time of the first step
        self.step = 0
        self.equity_peak = float(PBTC)

    # -- ledger ----------------------------------------------------------
    def apply_fill(self, asset, candle):
        """A pending order for this asset filled at this candle's open."""
        st = self.assets[asset]
        if st.pending is None:
            return
        side, amount = st.pending
        open_px = float(candle["open"])
        if side == "buy":
            self.btc -= amount
            st.qty += after_fee(amount) * PBTC / open_px
            st.entry = open_px
            st.peak = open_px
        else:
            qty = min(amount, st.qty)
            self.btc += after_fee(qty * open_px / PBTC)
            st.qty -= qty
            if st.qty <= 0.0:
                st.qty = 0.0
                st.entry = 0.0
                st.peak = 0.0
        st.pending = None

    def equity(self):
        e = self.btc
        for a, st in self.assets.items():
            if st.qty > 0.0:
                e += st.qty * self.latest[a] / PBTC
        return e

    def pending_buy_spend(self):
        return sum(st.pending[1] for st in self.assets.values()
                   if st.pending is not None and st.pending[0] == "buy")

    def invested_fraction(self):
        e = self.equity()
        if e <= 0.0:
            return 0.0
        invested = sum(st.qty * self.latest[a] / PBTC
                       for a, st in self.assets.items() if st.qty > 0.0)
        return invested / e

    # -- decisions -------------------------------------------------------
    def decide(self, asset, candle):
        st = self.assets[asset]
        close = float(candle["close"])
        self.latest[asset] = close
        st.closes.append(int(candle["close"]))
        st.update_ema(int(candle["close"]))
        # Track the position's peak off the candle high, not just the close:
        # a trailing stop must trigger on the worst intra-candle excursion,
        # and the harness sends the high as information for exactly this.
        if st.qty > 0.0:
            high = float(candle["high"])
            if high > st.peak:
                st.peak = high

        if self.step >= LAST_STEP:
            return {"action": "hold"}

        # Portfolio drawdown guard, read off estimated equity.
        e = self.equity()
        if e > self.equity_peak:
            self.equity_peak = e
        guard_tripped = e < self.equity_peak * (1.0 - DD_GUARD)

        # By the time decide() runs, apply_fill() has already settled this
        # asset's pending order at this candle's open, so pending is None
        # here; a pending order for another asset is still waiting on that
        # asset's own next line, and the affordability check below accounts
        # for its spend through pending_buy_spend().
        if st.qty > 0.0:
            # --- exit checks, strongest first ---
            if guard_tripped:
                return self._sell(st, 100)
            if not st.trend_up():
                return self._sell(st, 100)
            mom = st.momentum()
            if mom is not None and mom < MOM_SELL:
                return self._sell(st, 100)
            if close < st.entry * (1.0 - STOP_PCT):
                return self._sell(st, 100)
            if close < st.peak * (1.0 - TRAIL_PCT):
                return self._sell(st, 100)
            return {"action": "hold"}

        # --- entry checks ---
        if not st.warmed_up():
            return {"action": "hold"}
        if self.step < st.cool_until:
            return {"action": "hold"}
        if not st.trend_up():
            return {"action": "hold"}
        mom = st.momentum()
        if mom is None or mom < MOM_BUY:
            return {"action": "hold"}
        if guard_tripped:
            return {"action": "hold"}
        if self.invested_fraction() >= MAX_EXPOSURE:
            return {"action": "hold"}
        spend = self.equity() * BUY_PCT / 100.0
        if spend > self.btc - self.pending_buy_spend():
            return {"action": "hold"}
        st.pending = ("buy", spend)
        return {"action": "buy", "pct": BUY_PCT}

    def _sell(self, st, pct):
        qty = st.qty
        st.pending = ("sell", qty)
        st.cool_until = self.step + COOLDOWN
        return {"action": "sell", "pct": pct}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            candle = json.loads(line)
            asset = candle["asset"]
            if asset not in bot.assets:
                raise ValueError("unknown asset")
            t = int(candle["t"])
        except (ValueError, KeyError, TypeError):
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        if bot.t0 is None:
            bot.t0 = t
        bot.step = (t - bot.t0) // STEP_MS
        bot.apply_fill(asset, candle)
        decision = bot.decide(asset, candle)
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
