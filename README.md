# Revenue and Demand Forecasting for a Grocery Chain

Tamarind Lane, a fictional 12-store grocery chain in Hyderabad, Bengaluru and Vijayawada, plans cash and stock by copying last year.
That fails when Diwali moves by three weeks, and when last year's "sales" were really the size of the delivery. This project builds two
forecasts, tests them the way they would be used, and shows how far each can be trusted.

> **Status: in progress, day 1 of 7 (21 to 27 Dec 2026).** Done: data, cleaning, validation and forecast design. No model has been
> fitted yet. Next: exploratory analysis.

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

## Method
- **Data:** a seeded generator (`src/generate_data.py`) writes 11 raw extracts and an answer key. Synthetic data was a choice: true
  demand behind an empty shelf is never recorded in real life, so a real dataset could not show whether the repair works.
- **Cleaning:** `src/clean.py`, DuckDB SQL, 24 logged rules, 12 checks that stop the build. Repairs use earlier days only, so they are
  safe in a backtest.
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
./run_all.sh        # about 20 seconds
```

## Repository
```
src/         generate_data.py, clean.py, build_notebooks.py, run_notebooks.py
notebooks/   01_data_quality.ipynb (executed)
docs/        data_dictionary.md, forecast_plan.md
data/mart/   tables the models use (raw and row-level data are regenerated)
images/      charts
LEARNING.md  what I did each day, concepts, interview Q&A
```
