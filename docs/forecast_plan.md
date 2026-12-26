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
- 22 Dec 2026, after the exploratory analysis (`notebooks/02_eda.ipynb`, data before 31 Aug 2026 only):
  - **Revenue target becomes sales per store-day**, multiplied back by the store-days in the opening and closure plan. New stores gave
    11.5 of the 18.8 points of growth in the last 52 weeks; a model on the total would extrapolate openings as trend.
  - **Trend must be damped or allowed to bend after mid-2025.** Like-for-like growth peaked at +12.7% and was +8.0% at the holdout start.
  - **Festivals enter as days-to-festival features, by category**, in every model that can take them. A fixed yearly shape leaves 72% of
    its squared error in March-April and October-November (31% of weeks), where Ugadi, Eid, Dussehra and Diwali move. ETS has no way to
    take them, so its festival-week error is reported separately.
  - **Demand model adds a payday-week term and an "offer ended in the last 7 days" term** (storable goods dip 9.6% after an offer).
  - **Offer effects are estimated pooled across categories** (a shared display effect): elasticity error 0.13 against 0.44 fitted one
    category at a time.
  - **Demand accuracy is reported by store-category-week as well as by day.** The naive WAPE is 17.5% by day and 9.9% by week.
- 23 Dec 2026, after the SQL layer (`sql/`, `notebooks/03_sql_features.ipynb`, backtest origins only):
  - **History weeks are counted from 3 Apr 2023 for both models.** Counted from 3 Jul 2023, the last demand windows would have run
    into the holdout. Demand models therefore train on 91 to 159 weeks of repaired demand.
  - **Stores enter the demand backtest after 28 days of trading.** S11 opened 3 days before one origin and is left out of it.
  - **Offers in the revenue forecast:** agreed offers only; weeks 10 to 13 have none agreed on any origin and get the usual weekly
    level. A backtest on the final calendar would have used 2,798 of 5,981 offer item-days (47%) that did not exist yet.
  - **The demand bar to beat is the mean of the last 4 same weekdays** (14.4% WAPE by day), not the seasonal naive (17.1%). It wins in
    17 of 18 origins. Revenue keeps the seasonal naive (5.7% WAPE).
  - **Decision rule made exact:** a revenue model must beat the bar on WAPE and in at least 12 of 16 origins (one-sided sign test,
    p = 0.038). The WAPE of the seasonal naive varies by 2.6 points (sd) between origins.

- 24 Dec 2026, before the first model is fitted (written and committed before any model score exists):
  - **Model specifications, fixed now.** All models work on logs (log sales per store-day; log(1 + units) for demand), so effects
    are multiplicative, and forecasts are turned back with exp, which gives the median.
    - ETS: additive error, damped additive trend, additive season (52 weeks for revenue, 7 days for demand). No outside inputs.
    - Prophet, revenue: yearly shape (6 Fourier terms), and as inputs payday days, offer item-days (`offer_input`), the Diwali
      week and the weeks either side, Ugadi or Eid in the week, Dussehra in the week, any other festival in the week.
    - Prophet, demand (one model per store x category): weekly shape, yearly shape (6 terms) once a series has a year of
      history, festivals as holidays (Diwali from 10 days before, the others from 3 days before, to the day after), payday week,
      offer items, offer depth and "an offer ended in the last 7 days".
  - **Ranges.** ETS ranges come from the model; Prophet's from 1,000 simulated paths. Revenue ranges are scored (80% and 95%
    coverage, pinball loss). Demand is scored on the point forecast only.
  - **Decision rule, demand:** a model must beat the last-4-weekdays bar on WAPE by store-category-day and in at least 13 of 18
    origins (one-sided sign test, p = 0.048).
  - **Ladder:** naive, then ETS, then Prophet. A model is only chosen over a simpler one that passed if it also beats that one in
    12 of 16 (revenue) or 13 of 18 (demand) origins. If nothing passes, the baseline stays.
  - **Holdout:** scored once, for the chosen model and the bar only, after the choice is printed.
- 24 Dec 2026, after the backtest (`notebooks/04_models.ipynb`):
  - **Revenue: ETS.** 4.82% WAPE against 5.75% for the bar, better in 15 of 16 origins. Prophet passed the bar (4.79%, 12 of 16)
    but tied ETS 8-8, so the simpler model stays.
  - **Demand: Prophet.** 11.4% WAPE by day against 14.4%, better in 18 of 18 origins. ETS failed (15.1%, 6 of 18).
  - **Ranges are calibrated from backtest errors**, not taken from the model: ETS's own 80% range held in 65% of backtest weeks.
    The calibrated range is the forecast x exp of the 10th and 90th percentile of the 208 backtest log errors (2.5th and 97.5th
    for 95%).
  - **The holdout has been used.** Any model added after today (for example ETS with a festival adjustment) is chosen on the
    backtest alone, and its holdout score is reported as optimistic.
- 26 Dec 2026, rupee impact (`notebooks/06_impact.ipynb`, nothing refitted):
  - **Forecasts are compared at a matched service level**, not on WAPE: each method's buffers are sized on the backtest to serve 97%
    of demand, then applied unchanged to the holdout.
  - **Revenue methods are compared on the buffer the 13-week total needs**, sized from the 16 backtest quarters. ETS does not earn a
    smaller one; the plan keeps ETS for the weekly profile and makes no cash-saving claim.
  - **No festival-adjusted revenue model yet.** The backtest has one Diwali; the build-up week gets a review flag instead.
