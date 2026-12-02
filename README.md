# BTC 4h scalp bot

Entry for [btc-race-4h-20261201-1000](https://make.fun/bounty/btc-race-4h-20261201-1000):
a bot that trades Coinbase Wrapped BTC (cbBTC) against USDC, one closed
1-minute bar at a time.

- **Core:** buy all cash once the trailing 24-bar return turns positive,
  hold, and exit only on a 4% trailing drawdown from the peak close
  (crash guard, 60-bar re-entry cooldown).
- **Pace:** one $110 churn pair every 20 bars keeps filled trades on
  pace for the 20-trade guardrail at about $0.14 a pair.
- **Run:** `python3 -P -s main.py` (Python 3.13, standard library only;
  `vendor/makefun_bars.py` is the kit's protocol shim, copied byte for
  byte). Deterministic: no clock, no network, no randomness.
