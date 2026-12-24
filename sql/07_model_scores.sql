-- 07 · Model scores on the backtest origins (the holdout is scored separately, once, after the choice; see notebook 04)
-- Inputs: revenue_forecasts and demand_forecasts (src/fit_models.py), plus the feature tables for festival flags.
-- WAPE = sum |forecast - actual| / sum actual        bias = sum forecast / sum actual - 1
-- rel_mae = sum |error of the model| / sum |error of the bar| on the same rows (below 1 = better than the bar; the plan's MASE)
-- Coverage and pinball loss only exist for models with ranges (ETS, Prophet). Pinball is averaged over the 2.5, 10, 90 and
-- 97.5% quantiles and divided by the mean actual, so it reads like a WAPE for the whole range.

CREATE OR REPLACE TABLE rev_bt AS
SELECT f.*, w.festivals IS NOT NULL OR coalesce(w.diwali_week_offset IN (-1, 0), false) AS festival_week,
       abs(f.forecast - f.actual) AS abs_err,
       abs(bar.forecast - f.actual) AS bar_abs_err
FROM revenue_forecasts f
JOIN revenue_weekly w USING (week_start)
JOIN revenue_forecasts bar ON bar.model = 'same week last year' AND bar.purpose = f.purpose AND bar.origin_id = f.origin_id AND bar.horizon = f.horizon
WHERE f.purpose = 'backtest';

CREATE OR REPLACE MACRO pinball(y, q, tau) AS CASE WHEN y >= q THEN tau * (y - q) ELSE (1 - tau) * (q - y) END;

CREATE OR REPLACE TABLE revenue_model_scores AS
SELECT model,
       CASE WHEN GROUPING(horizon) = 0 THEN 'weeks ahead' WHEN GROUPING(festival_week) = 0 THEN 'festival week'
            WHEN GROUPING(origin_id) = 0 THEN 'origin' ELSE 'all' END AS slice,
       coalesce(CAST(horizon AS VARCHAR), CAST(festival_week AS VARCHAR), CAST(origin_id AS VARCHAR), 'all') AS slice_value,
       count(*)                                     AS weeks,
       sum(abs_err) / sum(actual)                   AS wape,
       sum(forecast) / sum(actual) - 1              AS bias,
       sum(abs_err) / sum(bar_abs_err)              AS rel_mae,
       avg(CAST(actual BETWEEN lo80 AND hi80 AS INT)) AS coverage_80,
       avg(CAST(actual BETWEEN lo95 AND hi95 AS INT)) AS coverage_95,
       avg((hi80 - lo80) / forecast)                AS width_80,
       avg((pinball(actual, lo95, .025) + pinball(actual, lo80, .1) + pinball(actual, hi80, .9) + pinball(actual, hi95, .975)) / 4) / avg(actual) AS pinball
FROM rev_bt
GROUP BY GROUPING SETS ((model), (model, horizon), (model, festival_week), (model, origin_id))
ORDER BY model, slice, try_cast(slice_value AS INT) NULLS FIRST, slice_value;

-- demand: attach the festival flag and the bar's error to every forecast row; days without an actual (closures) are not scored
CREATE OR REPLACE TABLE dem_bt AS
SELECT f.*, a.next_festival IS NOT NULL AS festival_fortnight,
       abs(f.forecast - f.actual_demand) AS abs_err, abs(a.recent_weekday_forecast - f.actual_demand) AS bar_abs_err
FROM demand_forecasts f
JOIN demand_asof a USING (purpose, origin_id, store_id, category, date)
WHERE f.purpose = 'backtest' AND f.actual_demand IS NOT NULL;

CREATE OR REPLACE TABLE demand_model_scores AS
WITH week AS (
    -- store-category-weeks with all 7 days traded, as in sql/05
    SELECT 'week' AS grain, model, origin_id, store_id, category, horizon_week, bool_or(festival_fortnight) AS festival_fortnight,
           sum(forecast) AS forecast, sum(actual_demand) AS y, abs(sum(forecast) - sum(actual_demand)) AS abs_err, NULL::DOUBLE AS bar_abs_err
    FROM dem_bt GROUP BY ALL HAVING count(*) = 7
),
week_bar AS (
    SELECT w.* REPLACE (abs(b.forecast - w.y) AS bar_abs_err)
    FROM week w JOIN week b ON b.model = 'last 4 same weekdays' AND (b.origin_id, b.store_id, b.category, b.horizon_week) = (w.origin_id, w.store_id, w.category, w.horizon_week)
),
long AS (
    SELECT 'day' AS grain, model, origin_id, store_id, category, horizon_week, festival_fortnight, forecast, actual_demand AS y, abs_err, bar_abs_err FROM dem_bt
    UNION ALL
    SELECT * FROM week_bar
)
SELECT grain, model,
       CASE WHEN GROUPING(horizon_week) = 0 THEN 'weeks ahead' WHEN GROUPING(category) = 0 THEN 'category'
            WHEN GROUPING(festival_fortnight) = 0 THEN 'within 14 days of a festival' WHEN GROUPING(origin_id) = 0 THEN 'origin' ELSE 'all' END AS slice,
       coalesce(CAST(horizon_week AS VARCHAR), category, CAST(festival_fortnight AS VARCHAR), CAST(origin_id AS VARCHAR), 'all') AS slice_value,
       count(*)                         AS rows_scored,
       sum(abs_err) / sum(y)            AS wape,
       sum(forecast) / sum(y) - 1       AS bias,
       sum(abs_err) / sum(bar_abs_err)  AS rel_mae
FROM long
GROUP BY GROUPING SETS ((grain, model), (grain, model, horizon_week), (grain, model, category), (grain, model, festival_fortnight), (grain, model, origin_id))
ORDER BY grain, model, slice, try_cast(slice_value AS INT) NULLS FIRST, slice_value;

-- head to head: for every pair of models, in how many origins does the first have the lower WAPE?
-- (window function: each model's rank inside its origin, kept for the charts)
CREATE OR REPLACE TABLE origin_wape AS
SELECT 'revenue' AS target, model, CAST(slice_value AS INT) AS origin_id, wape,
       rank() OVER (PARTITION BY slice_value ORDER BY wape) AS rank_in_origin
FROM revenue_model_scores WHERE slice = 'origin'
UNION ALL
SELECT 'demand', model, CAST(slice_value AS INT), wape,
       rank() OVER (PARTITION BY slice_value ORDER BY wape)
FROM demand_model_scores WHERE slice = 'origin' AND grain = 'day';

CREATE OR REPLACE TABLE head_to_head AS
SELECT a.target, a.model AS model, b.model AS against,
       count(*)                                         AS origins,
       count(*) FILTER (WHERE a.wape < b.wape - 1e-12)  AS wins,
       count(*) FILTER (WHERE a.wape > b.wape + 1e-12)  AS losses,
       avg(a.wape - b.wape)                             AS mean_wape_gap,
       stddev_samp(a.wape - b.wape)                     AS sd_wape_gap
FROM origin_wape a JOIN origin_wape b ON a.target = b.target AND a.origin_id = b.origin_id AND a.model <> b.model
GROUP BY ALL
ORDER BY a.target DESC, a.model, b.model;
