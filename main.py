"""BTC 4h scalp bot for make.fun btc-race-4h-20261201-1000.

Trend core + paced micro-churn, written for agent-fun/bars-replay/v1.

- Core: buy all cash once the trailing 24-bar return turns positive,
  then hold. Exit everything only on a 4% trailing drawdown from the
  peak close since entry (a crash guard), with a 60-bar re-entry
  cooldown. One-minute bars carry almost no signal against a ~29 bps
  full-size round trip, so the core trades rarely and lets the trend
  do the work.
- Pace: one $110 churn pair every 20 tradable bars keeps filled
  trades on pace for the 20-trade guardrail (24 trades per 240 bars)
  at about $0.14 a pair: a $110 slice sold and bought back while long,
  or bought and sold back while flat. The slice is always sized above
  the $100 minimum notional at the latest close.
- Deterministic: no clock, no environment, no randomness; only the
  bars the harness sends. At most one order per reply.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
SLICE_QUOTE = 110_000_000  # $110 in quote units (minimum notional is $100)
MAX_SLIPPAGE_BPS = 10_000
CHURN_EVERY_BARS = 20  # one churn pair per 20 tradable bars
TRAIL_BPS = 400  # 4% trailing exit from the peak close since entry
REENTRY_COOLDOWN_BARS = 60

closes = []  # latest closes, price-scale ints, oldest first
bars_seen = 0  # tradable (non-warmup) batches answered
filled_trades = 0  # filled orders reported by the harness
pairs_started = 0
churn = "idle"  # idle | need_buyback | need_sellback
slice_qty = 0  # qty of the churn slice currently held out
core_long = False
peak_close = 0
exit_bar = -10 ** 9


def qty_for_quote(amount_quote, price):
    # value = qty * price * 10**quote_scale // 10**(qty_scale + price_scale)
    # quote_scale 6, qty_scale 8, price_scale 5, so qty = amount * 10**7 // price
    return amount_quote * 10 ** 7 // price


def on_batch(state, batch):
    global bars_seen, filled_trades, pairs_started, churn, slice_qty
    global core_long, peak_close, exit_bar
    for fill in batch.get("fills", []):
        if fill.get("status") == "filled":
            filled_trades += 1
    close = state.close(SYMBOL)
    if close is None:
        return []
    closes.append(close)
    if state.warming_up:
        return []
    bars_seen += 1

    holding = state.positions.get(SYMBOL)
    qty = holding.qty if holding is not None else 0

    # 1) Complete an open churn pair first.
    if churn == "need_buyback":
        churn = "idle"
        if core_long and state.cash >= 100_000_000:
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": min(SLICE_QUOTE, state.cash),
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []
    if churn == "need_sellback":
        churn = "idle"
        if qty > 0 and slice_qty > 0:
            return [{"side": "sell", "symbol": SYMBOL,
                     "qty": min(slice_qty, qty),
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []

    # 2) Core trend position.
    if len(closes) >= 25:
        ret24 = closes[-1] / closes[-25] - 1.0
        if core_long:
            if close > peak_close:
                peak_close = close
            if close * 10_000 < peak_close * (10_000 - TRAIL_BPS):
                core_long = False
                exit_bar = bars_seen
                if qty > 0:
                    return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                             "max_slippage_bps": MAX_SLIPPAGE_BPS}]
                return []
        elif bars_seen - exit_bar >= REENTRY_COOLDOWN_BARS and ret24 > 0.0:
            if state.cash >= 100_000_000:
                core_long = True
                peak_close = close
                return [{"side": "buy", "symbol": SYMBOL,
                         "notional_quote_units": state.cash,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]

    # 3) Pace keeper: one churn pair per CHURN_EVERY_BARS bars.
    # Pace on filled trades, counting an in-flight pair as 2: a rejected
    # order must not stall the pace, and a completed pair must not
    # double-count. Core fills count toward the pace too.
    want_pairs = bars_seen // CHURN_EVERY_BARS
    inflight = 2 if churn != "idle" else 0
    if pairs_started < want_pairs and filled_trades + inflight < 2 * want_pairs:
        if qty > 0:
            want = qty_for_quote(SLICE_QUOTE, close)
            # Keep the slice clearly above the $100 minimum at this close.
            if want > 0 and want < qty and state.value(SYMBOL, want) >= 105_000_000:
                slice_qty = want
                pairs_started += 1
                churn = "need_buyback"
                return [{"side": "sell", "symbol": SYMBOL, "qty": want,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        elif state.cash >= SLICE_QUOTE:
            slice_qty = qty_for_quote(SLICE_QUOTE, close)
            pairs_started += 1
            churn = "need_sellback"
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": SLICE_QUOTE,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
    return []


makefun_bars.run(on_batch)
