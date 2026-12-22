# Revenue and Demand Forecasting for a Grocery Chain

Tamarind Lane, a fictional 12-store grocery chain in Hyderabad, Bengaluru and Vijayawada, plans cash and stock by copying last year.
That fails when Diwali moves by three weeks, and when last year's "sales" were really the size of the delivery. This project builds two
forecasts, tests them the way they would be used, and shows how far each can be trusted.

> **Status: in progress, day 2 of 7 (21 to 27 Dec 2026).** Done: data, cleaning, validation, forecast design and exploratory analysis.
> No forecasting model has been fitted yet. Next: SQL deep-dive (feature tables and backtest splits in DuckDB).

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

## Method
- **Data:** a seeded generator (`src/generate_data.py`) writes 11 raw extracts and an answer key. Synthetic data was a choice: true
  demand behind an empty shelf is never recorded in real life, so a real dataset could not show whether the repair works.
- **Cleaning:** `src/clean.py`, DuckDB SQL, 24 logged rules, 12 checks that stop the build. Repairs use earlier days only, so they are
  safe in a backtest.
- **Exploratory analysis:** `notebooks/02_eda.ipynb` (cells in `src/nb02_cells.py`): growth split with window functions in DuckDB,
  trend plus fixed-season decomposition, one regression per category with store x quarter effects and date-clustered errors, a
  festival event study, offer lift and elasticity, new-store ramp, and the naive-forecast error at four levels of detail.
- **Forecast design:** [docs/forecast_plan.md](docs/forecast_plan.md), written before any model: seasonal naive, ETS and Prophet, rolling
  backtests, a 13-week holdout, and a table of what a planner would have known on each forecast date.

## Limits
- The data is synthetic. Findings about the method carry over; the rupee figures describe a fictional company.
- The generator empties shelves along the same hourly pattern the repair assumes, so the 0.01% shows the arithmetic works. A real shop
  would do worse.
- Lost files: the rupee total is exact, but the split by item is an estimate (27.7% WAPE across those 2,343 cells).
- Before 1 Jul 2023 empty shelves were not logged, so demand models start on 3 Jul 2023.

## Run it
```bash
pip install -r requirements.txt
./run_all.sh        # about a minute
```

## Repository
```
src/         generate_data.py, clean.py, build_notebooks.py, nb02_cells.py, run_notebooks.py
notebooks/   01_data_quality.ipynb, 02_eda.ipynb (executed)
docs/        data_dictionary.md, forecast_plan.md
data/mart/   tables the models use (raw and row-level data are regenerated)
images/      charts
LEARNING.md  what I did each day, concepts, interview Q&A
```
