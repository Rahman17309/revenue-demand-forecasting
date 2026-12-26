-- 09 · Inputs for the rupee impact (src/impact.py). Read-only over the published forecasts and marts: nothing is refitted.
-- Inputs: store_category_daily, demand_forecasts, revenue_forecasts, revenue_weekly.
-- Money is valued at the selling price seen in the data; margins, write-off and carrying rates are assumptions applied in Python.

-- Price per unit and a year of retail demand by category: the 52 weeks to 29 Nov 2026 (the last full year before the live plan).
-- Trade (caterer) units are excluded from the demand base; the price is net sales over all units sold, so trade orders,
-- which pay the same list price, do not move it.
CREATE OR REPLACE TABLE imp_category AS
WITH y AS (
    SELECT category,
           sum(net_sales)                                  AS net_sales,
           sum(retail_units + trade_units)                 AS units_sold,
           sum(retail_units)                               AS retail_units,
           sum(demand_units)                               AS demand_units
    FROM store_category_daily
    WHERE date BETWEEN DATE '2025-12-01' AND DATE '2026-11-29'
    GROUP BY category
)
SELECT category,
       category IN ('Fruits & Vegetables', 'Dairy & Eggs', 'Bakery')  AS perishable,
       net_sales / units_sold                                         AS price,
       net_sales,
       retail_units,
       demand_units                                                   AS demand_units_year,
       demand_units * net_sales / units_sold                          AS demand_value_year,
       net_sales / sum(net_sales) OVER ()                             AS sales_share
FROM y
ORDER BY category;

-- Every scored demand forecast with its price. Rows with no actual (closed days, the live window) are dropped here;
-- the live window has its own table below.
CREATE OR REPLACE TABLE imp_demand AS
SELECT d.purpose, d.origin_id, d.origin, d.store_id, d.category, d.date, d.model,
       d.forecast, d.actual_demand, c.price, c.perishable
FROM demand_forecasts d
JOIN imp_category c USING (category)
WHERE d.actual_demand IS NOT NULL;

-- The same forecasts without any buffer: WAPE, bias and the split of error into short and over, per method and purpose.
-- These must reproduce the day-4 scores (11.4% / 14.4% backtest, 11.1% / 15.3% holdout).
CREATE OR REPLACE TABLE imp_demand_raw AS
SELECT purpose, model,
       count(*)                                                        AS rows,
       sum(actual_demand)                                              AS demand,
       sum(abs(forecast - actual_demand)) / sum(actual_demand)         AS wape,
       sum(forecast) / sum(actual_demand) - 1                          AS bias,
       sum(greatest(actual_demand - forecast, 0)) / sum(actual_demand) AS short_share,
       sum(greatest(forecast - actual_demand, 0)) / sum(actual_demand) AS over_share
FROM imp_demand
GROUP BY ALL
ORDER BY purpose, model;

-- Revenue: one row per forecast date x method with the 13-week totals and the log error of the total.
-- The quarter is what Finance's cash buffer has to survive, so the buffer is sized on totals, not weeks.
CREATE OR REPLACE TABLE imp_rev_quarters AS
SELECT purpose, origin_id, origin, model,
       count(*)                       AS weeks,
       sum(forecast)                  AS forecast_total,
       sum(actual)                    AS actual_total,
       ln(sum(actual) / sum(forecast)) AS total_log_err,
       sum(abs(forecast - actual)) / sum(actual) AS wape
FROM revenue_forecasts
WHERE purpose IN ('backtest', 'holdout')
GROUP BY ALL
HAVING count(*) = 13
ORDER BY model, origin_id;

-- The live plan per method (13 weeks from 30 Nov 2026).
CREATE OR REPLACE TABLE imp_rev_live AS
SELECT model, sum(forecast) AS plan_total, count(*) AS weeks
FROM revenue_forecasts
WHERE purpose = 'live'
GROUP BY model
ORDER BY model;

-- Diwali build-up and Diwali weeks (offset -1 and 0): ETS against a copy of last year aligned to last year's Diwali.
-- Backtest rows only feed the recommendation; the holdout row is shown and labelled as already seen.
CREATE OR REPLACE TABLE imp_diwali AS
WITH f AS (
    SELECT r.purpose, r.origin_id, r.horizon, r.week_start, r.model, r.forecast, r.actual, w.diwali_week_offset
    FROM revenue_forecasts r
    JOIN revenue_weekly w USING (week_start)
    WHERE w.diwali_week_offset IN (-1, 0) AND r.purpose IN ('backtest', 'holdout')
)
SELECT purpose, week_start, diwali_week_offset, model,
       count(*)                                   AS forecasts,
       min(horizon)                               AS min_weeks_ahead,
       max(horizon)                               AS max_weeks_ahead,
       avg(actual)                                AS actual,
       sum(forecast) / sum(actual) - 1            AS bias,
       sum(abs(forecast - actual)) / sum(actual)  AS wape
FROM f
GROUP BY ALL
ORDER BY week_start, model;

-- The live 28 days (30 Nov to 27 Dec 2026) by category: what each method would order before any buffer,
-- next to the last 28 trading days of repaired demand (2 to 29 Nov 2026).
CREATE OR REPLACE TABLE imp_live_demand AS
WITH f AS (
    SELECT category, model, sum(forecast) AS units
    FROM demand_forecasts
    WHERE purpose = 'live'
    GROUP BY ALL
), last28 AS (
    SELECT category, sum(demand_units) AS last28_units
    FROM store_category_daily
    WHERE date BETWEEN DATE '2026-11-02' AND DATE '2026-11-29'
    GROUP BY category
)
SELECT f.category, c.perishable, c.price, f.model, f.units, l.last28_units,
       f.units / l.last28_units - 1 AS vs_last28
FROM f
JOIN last28 l USING (category)
JOIN imp_category c USING (category)
ORDER BY f.category, f.model;
