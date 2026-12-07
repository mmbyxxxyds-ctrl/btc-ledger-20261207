# Strategy: slow-trend riding on ETH / SOL / RAY vs BTC

## The game

The bot starts with 1 BTC of paper money and answers one decision per
15-minute candle line for ETH, SOL and RAY, each quoted in BTC. A buy or sell
is 20–100% of total holdings, fills at the asset's **next** candle open, and
pays a 0.3% fee. The score is

    score = final BTC × (1 − worst drawdown)

so a strategy must do two things at once: grow BTC, and never give much of
it back. A bot that only holds scores exactly 1.0; every trade has to earn
its fee and its drawdown.

## What the data says

On the practice window (2026-12-01 → 2026-12-04, 288 steps) all three alts
rose against BTC (ETH +9.5%, SOL +7.1%, RAY +9.9%), but with 0.31–0.46%
per-step volatility, slightly negative lag-1 autocorrelation for ETH/SOL
(pullbacks reverse quickly), and cross-correlations of 0.49–0.78 — the three
assets mostly move together as one "alt vs BTC" bet, so diversification
across them buys little. The 24-candle (6 h) momentum ranged from −3.4% to
+11.4%: real trends exist, but they arrive with a lot of 15-minute noise.

## The strategy

**Trend filter — EMA(12) vs EMA(96) of closes.** The 96-candle (24 h) EMA
is the trend line. It only turns after a genuine regime change, so
15-minute noise does not whipsaw the bot. The 12-candle (3 h) EMA is the
trigger: the bot is "in trend" while the fast EMA sits above the slow one.

**Entry — momentum confirmation.** When in trend, buy 30% of total holdings
in that asset **only if** its 24-candle momentum is above +1%. The
momentum gate keeps the bot out of flat chop where the EMAs drift across
each other for nothing. One position per asset, no pyramiding; a 4-step
cooldown after an exit before the same asset can be re-entered. Total
exposure is capped at 90% of holdings, so at least 10% stays in BTC.

**Exit — trend break.** Sell the whole position (pct 100) as soon as the
fast EMA drops below the slow EMA. That is the only live exit signal.

**Drawdown guard — the backstop.** The bot tracks its own estimated equity
(BTC balance + positions at latest closes) and its peak. If equity falls
2.5% under the peak, it liquidates every position. This is what protects
the score's (1 − D) factor in a crash: the EMA exit can lag a sharp fall,
the guard cannot.

**What is deliberately off.** A per-position stop (2% under entry), a
trailing stop (1.5% under the position peak) and a momentum exit (24-candle
momentum under −0.3%) are implemented as parameters but disabled by
default. On the practice window they fired on ordinary 15-minute noise and
cost more in fees and missed upside than they saved. The EMA-cross exit
plus the portfolio drawdown guard are the live risk controls.

**Last step.** No new orders on step 287: orders decided on the last step
never fill, and any position left is sold by the harness at its latest
close anyway.

## The bot's own ledger

The harness never tells the bot its balance, so the bot replays its own
fills: a pending order for an asset fills at that asset's next candle open,
which is the open on the next line for that asset. BTC balance, quantities,
entry prices and position peaks are all maintained from those fills (fee
0.3% applied exactly as the rules state). Pending buys for other assets are
counted against affordability, so the bot never issues buys whose combined
spend exceeds its BTC balance.

## Backtest (practice window, official kit grader)

| | |
|---|---|
| Final BTC | 1.058339 |
| Score (final × (1 − drawdown)) | 1.039483 |
| Worst drawdown | 17,816 ppm (1.78%) |
| Trades | 5 (4 buys, 1 sell), 0 rejected |
| Fees paid | 0.007369 BTC |

For reference on the same window: buy-and-hold 30% in each asset scores
1.057 with a 2.24% drawdown, and holding only BTC scores 1.000. The bot
gives up a little of the uptrend to buy protection: on a time-reversed
(downtrend) copy of the window it scores 0.953 where buy-and-hold scores
0.833, and on a detrended (sideways) copy it scores 1.013 where
buy-and-hold scores 0.957. The final window is a different three days, so
the strategy is tuned for the average across those regimes, not for the
practice window alone.

## Determinism

No randomness, no network, no wall clock, no environment reads at run time
(the `BT_PARAM_*` overrides exist only for backtesting and are absent in
the graded run). Two runs over the same candles produce byte-identical
answers, as the grader requires.
