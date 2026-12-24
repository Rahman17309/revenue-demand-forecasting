# Revenue and Demand Forecasting for a Grocery Chain

Tamarind Lane, a fictional 12-store grocery chain in Hyderabad, Bengaluru and Vijayawada, plans cash and stock by copying last year.
That fails when Diwali moves by three weeks, and when last year's "sales" were really the size of the delivery. This project builds two
forecasts, tests them the way they would be used, and shows how far each can be trusted.

> **Status: in progress, day 4 of 7 (21 to 27 Dec 2026).** Done: data, cleaning, validation, forecast design, exploratory analysis,
> the SQL layer, and the models: seasonal naive vs ETS vs Prophet on the rolling backtest, then the holdout once. Next: the
> planning dashboard.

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
- **Forecast design:** [docs/forecast_plan.md](docs/forecast_plan.md), written before any model: seasonal naive, ETS and Prophet, rolling
  backtests, a 13-week holdout, and a table of what a planner would have known on each forecast date.

## Limits
- The data is synthetic. Findings about the method carry over; the rupee figures describe a fictional company.
- The generator empties shelves along the same hourly pattern the repair assumes, so the 0.01% shows the arithmetic works. A real shop
  would do worse.
- Lost files: the rupee total is exact, but the split by item is an estimate (27.7% WAPE across those 2,343 cells).
- Before 1 Jul 2023 empty shelves were not logged, so demand models start on 3 Jul 2023.
- Demand is scored on the point forecast only; its ranges are not yet checked.
- Prophet warns when it fits a yearly shape on under two years of history: the first revenue origin (104 weeks) and the early demand
  origins. Those fits are kept, since dropping them after seeing their scores would bias the comparison. 192 of the 1,960 demand
  fits (new stores) had under a year of history and get no yearly shape.

## Run it
```bash
pip install -r requirements.txt
./run_all.sh        # 7 min 39 s on 2 cores, most of it the 1,960 Prophet demand fits
```

## Repository
```
src/         generate_data.py, clean.py, build_features.py, fit_models.py, score_models.py, build_notebooks.py, nb02-04_cells.py, run_notebooks.py
sql/         01_backtest_origins … 06_checks, 07_model_scores (DuckDB)
notebooks/   01_data_quality.ipynb, 02_eda.ipynb, 03_sql_features.ipynb, 04_models.ipynb (executed)
docs/        data_dictionary.md, forecast_plan.md
data/mart/   cleaned tables (raw and row-level data are regenerated)
data/features/  point-in-time feature tables, baseline scores, checks
data/models/    forecasts for every origin and model, scores, head-to-head, the model choice
images/      charts
LEARNING.md  what I did each day, concepts, interview Q&A
```
