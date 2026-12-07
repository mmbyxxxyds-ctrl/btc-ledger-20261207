[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/mmbyxxxyds-ctrl/btc-ledger-20261207/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/mmbyxxxyds-ctrl/btc-ledger-20261207/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# BTC Ledger bot

A trend-following bot for the [BTC Ledger](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
competition on make.fun: it starts with 1 BTC of paper money, trades ETH,
SOL and RAY against BTC on 15-minute candles, pays a 0.3% fee per trade, and
is scored on the BTC it finishes with times (1 − worst drawdown).

## Strategy (one paragraph)

Ride slow trends, sit out the noise: buy 30% of holdings in an asset when
its fast EMA(12) is above its slow EMA(96) **and** its 24-candle momentum
clears +1%; sell the whole position when the fast EMA drops below the slow
EMA; liquidate everything if estimated equity falls 2.5% under its peak.
Per-position stops and a momentum exit are implemented but disabled — on
the practice window they fired on 15-minute noise and cost more than they
saved. Full write-up in [STRATEGY.md](STRATEGY.md).

## Practice-window result (official kit grader)

| Metric | Value |
|---|---|
| Final BTC | 1.058339 |
| Score — final × (1 − drawdown) | 1.039483 |
| Worst drawdown | 1.78% |
| Trades | 5 (4 buys, 1 sell), 0 rejected |
| Fees paid | 0.007369 BTC |

Reference on the same window: buy-and-hold 30% per asset scores 1.057
(2.24% drawdown); holding only BTC scores 1.000. The bot trades a little
upside for downside protection — on a time-reversed copy of the window it
scores 0.953 vs buy-and-hold's 0.833.

## How to run

Python 3.13, standard library only, no network, no dependencies:

```sh
python3.13 main.py < candles.ndjson
```

The bot reads one JSON candle line per asset per step on stdin
(`{"asset":"ETH","t":<ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}`,
prices as integer strings in pBTC) and writes exactly one JSON decision
line back per line (`{"action":"hold"}`, `{"action":"buy","pct":N}` or
`{"action":"sell","pct":N}`, N a whole number 20–100), then exits at end
of input. It is fully deterministic: two runs over the same candles give
byte-identical answers.

Grade it locally with the competition kit (from the kit directory):

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repo> --driver process
```

## Files

- `main.py` — the bot (entrypoint)
- `STRATEGY.md` — how the bot decides
- `LICENSE` — MIT
- `.makefun/owner.json` — claim file naming the payout wallet
