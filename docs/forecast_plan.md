# Forecast design, written before any model is fitted

Fixing the rules first stops the results from choosing the rules. Changes made later in the week are recorded at the bottom.

## Two forecasts for two decisions

| | Revenue | Demand |
|---|---|---|
| Who uses it | Finance: cash plan and quarterly budget | Supply: weekly replenishment |
| Target | company net sales (ex-GST), Rs | `demand_units`: retail units customers wanted, trade orders excluded |
| Grain | week (Monday to Sunday) | store x category x day |
| Horizon | 13 weeks (30 Nov 2026 to 28 Feb 2027) | 28 days |
| Training data | 191 weeks from 3 Apr 2023 | from 3 Jul 2023, after the stock-out log went live |
| A miss costs | a cash plan that is wrong in either direction | too low: lost sales; too high: waste on short-life food |

## Models
1. **Seasonal naive**: same week last year, scaled to the recent level. This is the bar to beat.
2. **ETS**: level, trend and seasonality, no outside information.
3. **Prophet**: trend changes, yearly shape, festival windows, offers and number of stores trading.

A more complex model has to beat the simpler one by more than the noise between backtest windows. If not, the simpler one wins.

## Backtest
- **Rolling origin, expanding window.** At least 104 weeks of training, a new origin every 4 weeks. Revenue: 16 origins (104 to 164
  weeks of history, 13 weeks ahead). Demand: 18 origins (104 to 172 weeks of history, 4 weeks ahead).
- **Final holdout:** the last 13 weeks (31 Aug to 29 Nov 2026, Diwali included) are used once, after the model is chosen.
  Notebook 01 already shows actual sales and a last-year copy for most of these weeks, so I have seen the Diwali peak. No model
  setting may be based on it.
- Results reported by horizon (weeks 1 to 13), and separately for festival weeks.

## Metrics
- **WAPE** (total absolute error / total actual) to rank models. MAPE is avoided: small stores and near-zero days would dominate it.
- **Bias** (total forecast / total actual - 1), because a steady 3% overshoot costs more than noise that cancels out.
- **MASE** against the seasonal naive, to compare categories of different size.
- **Coverage** of the 80% and 95% ranges, plus pinball loss. An 80% range that catches 60% of weeks is wrong, however narrow.

## What was known on the forecast date
A backtest is only honest if each forecast sees what a planner would have seen that day.

| Input | Known ahead? | Rule in the backtest |
|---|---|---|
| Festival dates | yes (moon-sighted ones move by a day) | use freely |
| Weekday, month, payday week | yes | use freely |
| Offers | only once agreed, 30 to 59 days ahead | use an offer only if `known_from` <= origin; later weeks get the usual offer level |
| Cancelled offers | the file does not say when they were cancelled | excluded from history, which slightly flatters the backtest |
| New stores, refurbishment | planned openings yes, sudden closures no | use opening dates; never use a flood or power failure |
| Stock-outs | no | never a model input |
| Repaired demand values | built only from earlier days | safe. The hourly trading pattern is one fixed profile, treated as known |

## Change log
- 21 Dec 2026: first version.
