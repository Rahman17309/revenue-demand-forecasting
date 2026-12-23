-- 05 · How good are the spreadsheet baselines? (backtest origins only; the holdout is not scored until a model is chosen)
-- WAPE = sum |forecast - actual| / sum actual; bias = sum forecast / sum actual - 1.
-- Each table is long: one row per baseline x slice x slice value, so a chart or the README can pick any cut.

CREATE OR REPLACE TABLE naive_scores_revenue AS
WITH b AS (
    SELECT *, festivals IS NOT NULL OR coalesce(diwali_week_offset IN (-1, 0), false) AS festival_week
    FROM revenue_asof WHERE purpose = 'backtest'
),
long AS (
    SELECT origin_id, horizon, festival_week, 'same week last year' AS baseline, naive_forecast AS fc, actual_net_sales AS y FROM b
    UNION ALL
    SELECT origin_id, horizon, festival_week, 'Diwali-aligned last year', aligned_naive_forecast, actual_net_sales FROM b
)
SELECT baseline,
       CASE WHEN GROUPING(horizon) = 0 THEN 'weeks ahead' WHEN GROUPING(festival_week) = 0 THEN 'festival week'
            WHEN GROUPING(origin_id) = 0 THEN 'origin' ELSE 'all' END                       AS slice,
       coalesce(CAST(horizon AS VARCHAR), CAST(festival_week AS VARCHAR), CAST(origin_id AS VARCHAR), 'all') AS slice_value,
       count(*)                          AS weeks,
       sum(abs(fc - y)) / sum(y)         AS wape,
       sum(fc) / sum(y) - 1              AS bias,
       max(abs(fc / y - 1))              AS worst_week_error
FROM long
GROUP BY GROUPING SETS ((baseline), (baseline, horizon), (baseline, festival_week), (baseline, origin_id))
ORDER BY baseline DESC, slice, try_cast(slice_value AS INT) NULLS FIRST, slice_value;

CREATE OR REPLACE TABLE naive_scores_demand AS
WITH b AS (
    SELECT *, next_festival IS NOT NULL AS festival_fortnight
    FROM demand_asof WHERE purpose = 'backtest' AND actual_demand IS NOT NULL
),
long_day AS (
    SELECT 'day' AS grain, origin_id, store_id, category, horizon_week, festival_fortnight, 'same day last year x level' AS baseline, naive_forecast AS fc, actual_demand AS y FROM b
    UNION ALL
    SELECT 'day', origin_id, store_id, category, horizon_week, festival_fortnight, 'last 4 same weekdays', recent_weekday_forecast, actual_demand FROM b
),
long_week AS (
    -- weekly buckets: only store-category-weeks with all 7 days traded, so a closure does not look like a forecast miss
    SELECT 'week' AS grain, origin_id, store_id, category, horizon_week, bool_or(festival_fortnight) AS festival_fortnight, baseline, sum(fc) AS fc, sum(y) AS y
    FROM long_day GROUP BY ALL HAVING count(*) = 7
),
long AS (SELECT * FROM long_day UNION ALL SELECT * FROM long_week)
SELECT grain, baseline,
       CASE WHEN GROUPING(horizon_week) = 0 THEN 'weeks ahead' WHEN GROUPING(category) = 0 THEN 'category'
            WHEN GROUPING(festival_fortnight) = 0 THEN 'within 14 days of a festival' WHEN GROUPING(origin_id) = 0 THEN 'origin' ELSE 'all' END AS slice,
       coalesce(CAST(horizon_week AS VARCHAR), category, CAST(festival_fortnight AS VARCHAR), CAST(origin_id AS VARCHAR), 'all') AS slice_value,
       count(*)                  AS rows_scored,
       sum(abs(fc - y)) / sum(y) AS wape,
       sum(fc) / sum(y) - 1      AS bias
FROM long
GROUP BY GROUPING SETS ((grain, baseline), (grain, baseline, horizon_week), (grain, baseline, category), (grain, baseline, festival_fortnight), (grain, baseline, origin_id))
ORDER BY grain, baseline DESC, slice, try_cast(slice_value AS INT) NULLS FIRST, slice_value;

CREATE OR REPLACE TABLE offer_visibility AS
-- how much of the offer calendar a planner could see, by weeks ahead: the size of the leak if the final calendar were used
SELECT horizon AS weeks_ahead,
       count(*)                                              AS forecast_weeks,
       sum(offer_item_days_final)                            AS offer_item_days_final,
       sum(offer_item_days_known)                            AS offer_item_days_known,
       sum(offer_item_days_known) / sum(offer_item_days_final) AS share_known,
       avg(CAST(offer_plan_complete AS INT))                 AS share_weeks_plan_complete
FROM revenue_asof WHERE purpose = 'backtest'
GROUP BY 1 ORDER BY 1;
