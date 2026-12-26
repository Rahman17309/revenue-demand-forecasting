# Revenue and Demand Forecasting for a Grocery Chain

Tamarind Lane, a fictional 12-store grocery chain in Hyderabad, Bengaluru and Vijayawada, plans cash and stock by copying last year.
That fails when Diwali moves by three weeks, and when last year's "sales" were really the size of the delivery. This project builds two
forecasts, tests them the way they would be used, and shows how far each can be trusted.

> **Status: in progress, day 6 of 7 (21 to 27 Dec 2026).** Done: data, cleaning, validation, forecast design, exploratory analysis,
> the SQL layer, the models (seasonal naive vs ETS vs Prophet, holdout scored once), the planning dashboard and the rupee impact with
> recommendations. Next: final write-up and a fresh-clone check.
>
> **[Open the planning dashboard](https://rahman17309.github.io/work/forecast-cockpit-dashboard.html)** (one self-contained file,
> also in [`dashboard/`](dashboard/tamarind_planning_cockpit.html)) · **[Recommendations report](reports/recommendations.md)** ·
> **[Case study](https://rahman17309.github.io/work/revenue-demand-forecasting.html)**

## The business questions
1. **Finance:** what will net sales be over the next 13 weeks, and what range should the cash plan survive?
2. **Supply:** how many units of each category will each store need over the next 28 days?
3. **Leadership:** is a model worth it, or does a simple rule (same week last year) do as well?

## What the data said on day 1

| Finding | Number |
|---|---|
| Adding up the raw POS file overstates revenue | Rs 278.50 cr against Rs 225.05 cr in the tills (**+23.7%**), mostly from one store that sent paise for four weeks |
| After cleaning, every store-day ties to the till | 13,363 of 13,363 |
| Missing till rows that really mean "nobody bought it" | **27%** of 13,181 |
| Sales understate what customers wanted | by **1.3%** overall, 2.3% on offer days, 2.6% in the week before Diwali |
| Same measure after repairing stock-outs | 0.01% overall |
| Offers agreed for the 13 forecast weeks | none yet for 5 of the 13 weeks |

![Only 27% of missing rows are zero demand](images/01_missing_rows.png)

**A missing row is not a zero.** The POS writes nothing when the shop is shut, the shelf is empty, the file is lost or nobody buys. The
pipeline builds every store x item x open day and gives each cell a status, so each case gets its own treatment.

![Sales understate demand](images/01_demand_bias.png)

**Sales are not demand.** When a shelf empties at 17:00, evening shoppers leave no record. The repair divides sales by the share of a
normal day's trade done by that hour. It is scored against the generator's answer key, which the pipeline never reads.

![Diwali moves](images/01_diwali_moves.png)

**Last year is a poor guide in festival season.** Even after scaling to today's level, copying last year misses the 2026 Diwali week by
31% and forecasts a peak three weeks early that never comes.

## What the exploratory analysis found (day 2)
Notebook 02 reads only data before 31 Aug 2026, so nothing in it is learned from the final holdout. Where the generator knows the
true effect, the estimate is scored against it.

| Finding | Number | What the models do about it |
|---|---|---|
| Growth in the last 52 weeks | +18.8%, of which **11.5 pts from new stores** and 4.7 pts like-for-like | revenue is modelled per store-day, then multiplied by planned store-days |
| Like-for-like growth | peaked at +12.7%, **+8.0%** at the holdout start | damped trend or a changepoint |
| S06 after a competitor opened | **-11.5%** on a year earlier | flagged as a level shift, not a trend |
| A fixed yearly shape (what "same week last year" assumes) | **72%** of its squared error falls in the 31% of weeks in Mar-Apr and Oct-Nov | festivals as days-to-festival features |
| Diwali week lift by category | from +5% (Fruits & Vegetables) to **+67%** (Snacks & Sweets), build-up 10 days ahead | festival x category effects |
| Payday week (days 1 to 7) | Staples **+24%**, Home Care +21%, Personal Care +19%, fresh food about +1% | payday term in the demand model |
| Week after an offer | storable goods **-9.6%**, perishables +1.8% (pantry loading) | "offer just ended" term |
| Price elasticity from offer depth | error **0.44** fitted one category at a time, **0.13** with a shared display effect | offer effects pooled across categories |
| New-store ramp | about **15 weeks** to reach 90% of full trade | store age as an input |
| Error of the naive forecast | 17.5% at store-category-day, 9.9% at store-category-week, 6.5% for company revenue | demand accuracy reported by day and by week |

![New stores carry the growth](images/02_growth.png)

![A fixed yearly shape cannot follow moving festivals](images/02_stl.png)

![Festival lift by category](images/02_festival_heatmap.png)

![Offers: pooled elasticity and pantry loading](images/02_offers.png)

**The method lesson.** Discounts only run from 10% to 25%, so with four discount depths per category the elasticity and the display
effect trade off against each other. Fitted alone, Staples came out at 0.74 against a true 1.6. Sharing one display effect across the
eight categories fixed most of that. The payday estimates also sit slightly under the truth, because the generator lifts days 8 to 10
as well; a payday flag set too narrowly pushes part of the effect into the baseline.

## The SQL layer: what each forecast was allowed to know (day 3)
Six DuckDB SQL files in [`sql/`](sql) turn the marts into one row per backtest forecast, with every input as it stood on the Monday the
forecast was made. `ASOF JOIN` picks the latest history strictly before each origin; 13 checks in `06_checks.sql` stop the build if any
input is dated on or after its origin. Notebook [`03_sql_features.ipynb`](notebooks/03_sql_features.ipynb) walks through it. Only the
backtest windows are scored; the holdout is left alone.

| Finding | Number |
|---|---|
| Backtest windows | 16 revenue (13 weeks), 18 demand (4 weeks), all ending by 23 Aug 2026, before the holdout |
| Offer days a final-calendar backtest would have leaked | **2,798 of 5,981 (47%)**; from week 10 ahead no offer is agreed on any origin |
| Revenue, same week last year (the plan's bar) | **5.7% WAPE**, 10.0% in festival weeks, 5.1% in other weeks |
| Spread of that WAPE between origins | 2.6 points (sd), from 2.7% to 9.6% |
| Same, but aligned to last year's Diwali | 5.4% (8.4% in festival weeks); better in 4 origins, worse in 1, sign test p = 0.19 |
| Demand by store-category-day: same day last year x level | 17.1% WAPE |
| Demand: mean of the last 4 same weekdays | **14.4%** by day, 9.6% by week; better in 17 of 18 origins and in all 8 categories by day |
| Both demand baselines in the fortnight before a festival | bias -5.5% and -4.3% (they under-forecast) |

![Every backtest window ends before the holdout](images/03_backtest_windows.png)

![Offer calendar known by weeks ahead](images/03_offer_visibility.png)

**Writing the plan as SQL found a bug in it.** "104 to 172 weeks of history", counted from the start of repaired demand, would have put
the last demand windows inside the holdout. The SQL counts from the first day of data, and the check proves the gap.

![Revenue baselines](images/03_revenue_baselines.png)

![Demand baselines](images/03_demand_baselines.png)

**The demand bar moves.** For a 28-day horizon the last four same weekdays carry more signal than one day a year ago, which brings last
year's noise and festivals that have since moved. Thursday's demand models have to beat 14.4%, not 17.1%. Revenue keeps the seasonal
naive, and a model has to beat it in at least 12 of the 16 origins (one-sided sign test, p = 0.038), not only on average.

## The models: what beat the spreadsheet (day 4)
`src/fit_models.py` fits ETS and Prophet on every origin, backtest, holdout and live (36 revenue fits, 1,960 store-category demand fits), using only the
point-in-time inputs from day 3. `sql/07_model_scores.sql` scores them, and `src/score_models.py` applies the decision rule, which was
committed to the [forecast plan](docs/forecast_plan.md) before the first model was fitted. Notebook
[`04_models.ipynb`](notebooks/04_models.ipynb) walks through it.

| | Bar | ETS | Prophet | Chosen |
|---|---|---|---|---|
| **Revenue**, 16 origins x 13 weeks, WAPE | 5.75% (same week last year) | **4.82%**, better in 15 of 16 | 4.79%, better in 12 of 16 | **ETS**: Prophet tied it 8-8 |
| Revenue, festival weeks | 10.0% | 8.2% | 6.7% | |
| **Demand**, 18 origins x 28 days, WAPE by store-category-day | 14.4% (last 4 same weekdays) | 15.1%, better in 6 of 18 | **11.4%**, better in 18 of 18 | **Prophet** |
| Demand, by store-category-week | 9.6% | 11.4% | 7.1% | |
| Demand bias, fortnight before a festival | -5.5% | -4.4% | -0.4% | |

![Revenue models by origin and by weeks ahead](images/04_revenue_models.png)

**Revenue: the simpler model wins.** ETS and Prophet both beat last year's copy by about 0.9 points, but against each other they
split the origins 8-8, and the mean gap (0.05 points) is tiny next to its spread (sd 2.0 points). Prophet's worst origin is the one
with exactly two years of history (9.0% against 3.3% for ETS); from 120 weeks on it is ahead on average. That is a reason to re-test
it as history grows, not to pick it on the subset where it looks good.

**Demand: the inputs win.** For store demand, Prophet's festivals, payday and offer inputs pay off in every origin and every
category, most in Snacks & Sweets (15.9% to 11.7%) and Staples (16.3% to 12.5%). ETS, without them, is a noisier version of the
4-weekday mean.

![Demand models by category](images/04_demand_models.png)

**The model's own range is too narrow.** ETS's 80% range held in 65% of backtest weeks (Prophet's in 57%): a festival the model cannot
see lands outside it. The range Finance gets is sized from the 208 backtest errors instead: forecast -7.6% to +6.5% for 80%.

![ETS range in the 2025 Diwali season](images/04_revenue_range.png)

**The holdout, scored once** (31 Aug to 29 Nov 2026, after the choice was printed):

| | Bar | Chosen model |
|---|---|---|
| Revenue, 13 weeks, WAPE | 7.3% | **4.9%** (ETS); calibrated 80% range held in 11 of 13 weeks |
| Demand, 3 windows x 28 days, WAPE by day | 15.3% | **11.1%** (Prophet), better in all 3 windows (11.2% vs 18.8% in the one into Diwali) |

![Holdout](images/04_holdout.png)

One week carries most of the revenue error: the Diwali build-up week of 2 Nov 2026, where ETS was 25.7% low, above its 95% range.
It is 57% of the 13-week absolute error; without it the WAPE is 2.3%. ETS has no festival input, so the forecast Finance gets flags
that week by hand. A festival-adjusted ETS is the obvious next model, but the holdout has now been seen, so it would have to be
chosen on the backtest alone.

## The planning dashboard (day 5)
One page for the people who use the forecast: Finance's 13-week number and range, and each store's 28 days of units.
`sql/08_dashboard.sql` reads the day-4 forecasts (nothing is refitted), `src/dashboard.py` sizes the ranges as notebook 04 did and
runs **14 tie-out checks** before it writes the page, and `src/screenshot_dashboard.py` opens it in headless Chromium and uses it
(**11 browser checks**). Notebook [`05_dashboard.ipynb`](notebooks/05_dashboard.ipynb) walks through both.

![Planning cockpit](images/05_cockpit.png)

| What the page says | Number |
|---|---|
| Revenue plan, 13 weeks from 30 Nov 2026 (ETS) | **Rs 19.40 cr** |
| 80% range for the 13-week total (from the 16 backtest quarters) | Rs 18.38 cr to Rs 20.03 cr (-5.3% to +3.3%) |
| Same weeks last year, scaled | Rs 20.22 cr: the plan is 4.1% lower, and lower in all 13 weeks |
| Weekly 80% range (from the 208 backtest weeks) | forecast -7.6% to +6.5% |
| Store demand, next 28 days (Prophet) | **494,787 units**, 5.9% under the last 28 days (525,883) |
| Snacks & Sweets / Beverages | **-17.8%** / -13.0%; Personal Care +5.6%, Bakery +4.4% |
| Store-category pairs where Prophet beat the 4-weekday rule on the backtest | 84 of 96 |

**How it works.** Planners can change things the model does not know about, and the range moves with them: a like-for-like
override, closing a store for some weeks (it loses its 13.8% to 4.5% share of recent sales), the range level (50 / 80 / 95%), and a
weekly cash floor that turns each week's forecast into a chance of falling below it, read off the backtest errors. A scrubber
replays all 17 forecast dates (16 backtest, then the holdout) with the actual, ETS and last year's copy, so a planner can see where the
model was trusted and where it missed. Store demand is a 12 x 8 heat map of next-28-days against last-28-days; a cell opens that
store's category.

![Backtest scrubber](images/05_scrubber.png)

**An option that looked smarter and did worse.** ETS misses in festival weeks, so sizing those weeks from their own 26 backtest errors
looks like the fix. Their 80% range is skewed (-0.8% to +32.7%), because ETS was mostly low in festival weeks; on the holdout it
missed two festival weeks where ETS was slightly high (Ganesh Chaturthi +0.8%, Dussehra +2.5%) and held in **9 of 13** weeks
against **11 of 13** for the pooled range. The page shows the option with that result and keeps the range fixed in the plan.

**Store demand: the last four weeks contained Diwali.** The 4-weekday rule is the last 28 days again (2 to 29 Nov). Prophet knows the
festival has passed, and cuts Snacks & Sweets by 17.8% and Beverages by 13.0%.

![Store demand](images/05_store_demand.png)

**Design.** A dark "planning cockpit": Space Grotesk and Inter Tight, ECharts 6, fonts and library inlined (1.0 MB, no external
requests), labels on the lines rather than legends, and a week strip under the chart so every number is readable without hovering.
It works at 390 px with no sideways scroll.

## What the forecasts are worth in rupees (day 6)
`sql/09_impact.sql` reads the published forecasts (nothing is refitted) and `src/impact.py` turns forecast errors into stock and cash,
after **15 tie-out checks** against the day-4 scores, the day-5 dashboard and the company mart. What is measured (spare stock, fill
rates, quarter errors) is kept apart from what is assumed (margin, write-off, carrying cost, cost of funds). Notebook
[`06_impact.ipynb`](notebooks/06_impact.ipynb) walks through it, and the [recommendations report](reports/recommendations.md) turns it
into five actions.

**Store replenishment.** Each method orders its forecast times a buffer, one per category, sized on the 18 backtest windows to serve
97% of demand. A better forecast then shows up as less spare stock for the same service.

| At 97% fill | Spare stock, backtest | Holdout fill rate (buffers unchanged) | Holdout spare stock | Holdout cost, 84 days |
|---|---:|---:|---:|---:|
| **Prophet** | **10.1%** | **97.0%** | 9.9% | **Rs 32.6 lakh** |
| Last 4 same weekdays | 16.4% | 95.4% | 14.6% | Rs 47.4 lakh |
| Copy last year | 21.2% | 94.5% | 19.6% | Rs 61.2 lakh |

![Fill rate against spare stock](images/06_tradeoff.png)

| Lever (Rs lakh) | Low | Base | High |
|---|---:|---:|---:|
| Stores order from Prophet instead of the 4-weekday rule, a year | 14.9 | **35.9** | 66.2 |
| Stores order from Prophet instead of copying last year, a year | 40.5 | **82.2** | 137.5 |
| Cash buffer sized on ETS instead of copying last year, a year | -4.6 | **-1.9** | 4.8 |
| Extra stock the 4-weekday rule would buy, 30 Nov to 27 Dec 2026, at cost | 70.5 | **75.2** | 79.9 |

Low and high combine the measured interval (1,000 resamples of the 18 backtest origins, buffers re-sized in each) with the least and
most favourable assumptions. At base assumptions the measured 95% interval for the first lever is Rs 26.4 to 44.5 lakh; the assumption
box alone spans Rs 20.2 to 53.4 lakh, so the write-off share matters more than the measurement.

![Where the saving is](images/06_spare_stock_cost.png)

**99.5% of the saving is in perishables.** Dairy & Eggs (Rs 15.7 lakh), Fruits & Vegetables (Rs 12.6 lakh) and Bakery (Rs 7.5 lakh); the
five storable categories add Rs 0.2 lakh between them, because spare rice is carried for a few days rather than thrown away. The saving
grows with the service level: Rs 23.5 lakh at 95% fill, Rs 70.8 lakh at 99%.

**The result that went the other way: the cash buffer.** ETS wins on weeks, but on 13-week totals it is close to a copy of last year
(2.9% against 3.1% average miss over 16 quarters; on the holdout quarter the copy was closer, +1.1% against +3.8%). Its 1-in-10 buffer is
Rs 1.02 cr against Rs 0.83 cr, and resampling the quarters puts the gap anywhere from -Rs 58 lakh to +Rs 40 lakh. The model does not earn
a smaller cash buffer; what it gives Finance is the weekly timing and a plan Rs 82.5 lakh lower for the quarter.

![Quarter errors](images/06_cash_buffer.png)

**Diwali.** ETS missed the week holding most of the build-up by about a quarter in both Diwalis it has seen (-25.3% in Oct 2025,
-25.7% in Nov 2026, Rs 55.0 lakh). The copy aligned to last year's Diwali halved the 2025 miss but overshot the Diwali week by 20.4%,
so the week gets a review flag, not a new model, until there are two Diwalis in the backtest.

**Right now.** The last 28 days contained Diwali, and the rule repeats them: ordered by the rule, the stores would buy Rs 75.2 lakh more
stock at cost in the next four weeks than Prophet's plan, Rs 47.3 lakh of it in Snacks & Sweets (forecast 21.6% above Prophet) and
Rs 9.8 lakh perishable. This is an exposure that assumes Prophet is right, not a measured saving.

![The live 28 days](images/06_live_orders.png)

## Method
- **Data:** a seeded generator (`src/generate_data.py`) writes 11 raw extracts and an answer key. Synthetic data was a choice: true
  demand behind an empty shelf is never recorded in real life, so a real dataset could not show whether the repair works.
- **Cleaning:** `src/clean.py`, DuckDB SQL, 24 logged rules, 12 checks that stop the build. Repairs use earlier days only, so they are
  safe in a backtest.
- **Exploratory analysis:** `notebooks/02_eda.ipynb` (cells in `src/nb02_cells.py`): growth split with window functions in DuckDB,
  trend plus fixed-season decomposition, one regression per category with store x quarter effects and date-clustered errors, a
  festival event study, offer lift and elasticity, new-store ramp, and the naive-forecast error at four levels of detail.
- **SQL layer:** `sql/01` to `sql/06`, run by `src/build_features.py`: backtest origins from a spec with `generate_series` and
  `LATERAL`, weekly and daily panels with window functions, point-in-time inputs with `ASOF JOIN`, offers filtered by `known_from`,
  baseline scores with `GROUPING SETS`, and checks as a SQL table. Outputs in `data/features/` ([data dictionary](docs/data_dictionary.md)).
- **Models:** `src/fit_models.py`: ETS (statsmodels, damped trend, 52-week or 7-day season, on logs) and Prophet (yearly shape,
  festivals, payday, offers) for every origin, in parallel. `sql/07_model_scores.sql`: WAPE, bias, error against the bar, range
  coverage and pinball loss with `GROUPING SETS`, ranks within each origin, and head-to-head wins. `src/score_models.py`: the
  decision rule as code (`data/models/selection.json`).
- **Dashboard:** `sql/08_dashboard.sql` (model vs bar per origin with a running count of wins and `rank()`, store shares with
  `sum() OVER ()`, store demand next vs last 28 days), `src/dashboard.py` (14 checks, then one HTML file with ECharts and fonts
  inlined), `src/screenshot_dashboard.py` (Playwright: numbers against the build, every control, 390 px, screenshots).
- **Impact:** `sql/09_impact.sql` (category prices and a year of demand with `sum() OVER ()`, 13-week totals per forecast date, Diwali
  weeks, live orders), `src/impact.py` (buffers sized by root-finding to a 97% fill rate per method and category, spare stock valued with
  named assumptions, a 1,000-draw bootstrap over origins with buffers re-sized in each draw, 15 checks), `reports/recommendations.md`.
- **Forecast design:** [docs/forecast_plan.md](docs/forecast_plan.md), written before any model: seasonal naive, ETS and Prophet, rolling
  backtests, a 13-week holdout, and a table of what a planner would have known on each forecast date.

## Limits
- The data is synthetic. Findings about the method carry over; the rupee figures describe a fictional company.
- The impact treats each store-category-day on its own (no lead times, pack sizes or carry-over), values lost sales at margin only, and
  rests on an assumed write-off share that the stores do not log today.
- The generator empties shelves along the same hourly pattern the repair assumes, so the 0.01% shows the arithmetic works. A real shop
  would do worse.
- Lost files: the rupee total is exact, but the split by item is an estimate (27.7% WAPE across those 2,343 cells).
- Before 1 Jul 2023 empty shelves were not logged, so demand models start on 3 Jul 2023.
- Demand is scored on the point forecast only; its ranges are not yet checked, so the dashboard shows no demand range.
- The 13-week total range comes from 16 quarters, so its edges are rough. The store-closure scenario assumes the store's recent
  share holds and no trade moves to the other stores.
- Prophet warns when it fits a yearly shape on under two years of history: the first revenue origin (104 weeks) and the early demand
  origins. Those fits are kept, since dropping them after seeing their scores would bias the comparison. 192 of the 1,960 demand
  fits (new stores) had under a year of history and get no yearly shape.

## Run it
```bash
pip install -r requirements.txt
./run_all.sh        # 7 min 39 s on 2 cores, most of it the 1,960 Prophet demand fits
```
The dashboard steps alone (`python src/dashboard.py && python src/screenshot_dashboard.py`) take about 10 seconds, and the impact step
(`python src/impact.py`) about 26 seconds, most of it the 1,000 bootstrap draws; the browser check needs
Chromium for Playwright (`python -m playwright install chromium`).

## Repository
```
src/         generate_data.py, clean.py, build_features.py, fit_models.py, score_models.py, dashboard.py, screenshot_dashboard.py,
             impact.py, build_notebooks.py, nb02-06_cells.py, run_notebooks.py
sql/         01_backtest_origins … 06_checks, 07_model_scores, 08_dashboard, 09_impact (DuckDB)
notebooks/   01_data_quality.ipynb, 02_eda.ipynb, 03_sql_features.ipynb, 04_models.ipynb, 05_dashboard.ipynb, 06_impact.ipynb (executed)
reports/     recommendations.md
dashboard/   tamarind_planning_cockpit.html (built), template.html, checks.json, browser_check.json, vendor/ (ECharts, fonts)
docs/        data_dictionary.md, forecast_plan.md
data/mart/   cleaned tables (raw and row-level data are regenerated)
data/features/  point-in-time feature tables, baseline scores, checks
data/models/    forecasts for every origin and model, scores, head-to-head, the model choice
data/impact/    buffers, replenishment at three fill rates, value by category, cash buffer, Diwali weeks, live exposure, levers, checks
images/      charts
LEARNING.md  what I did each day, concepts, interview Q&A
```
