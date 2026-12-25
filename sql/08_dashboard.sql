-- 08 · Tables behind the planning dashboard (src/dashboard.py). Read-only over the published outputs: nothing is refitted.
-- Inputs: revenue_weekly, revenue_forecasts, demand_forecasts, store_category_daily.
-- The revenue model is ETS and the bar is "same week last year"; demand is Prophet against "last 4 same weekdays"
-- (data/models/selection.json). src/dashboard.py checks that these names match the selection before the page is written.

-- Every week: history, holdout and the 13 live weeks, with the festival flag used in the scores (sql/07).
CREATE OR REPLACE TABLE dash_weeks AS
SELECT week_start,
       net_sales,
       planned_store_days,
       is_history,
       in_holdout,
       coalesce(festivals, CASE WHEN diwali_week_offset = -1 THEN 'Diwali build-up' END) AS festival,
       festivals IS NOT NULL OR coalesce(diwali_week_offset IN (-1, 0), false)          AS festival_week
FROM revenue_weekly
ORDER BY week_start;

-- One row per origin x week for the chosen model and the bar, side by side, with the log error the range is sized from.
CREATE OR REPLACE TABLE dash_rev AS
WITH m AS (
    SELECT purpose, origin_id, origin, horizon, week_start, forecast, actual
    FROM revenue_forecasts WHERE model = 'ETS'
), b AS (
    SELECT purpose, origin_id, horizon, forecast AS bar_forecast
    FROM revenue_forecasts WHERE model = 'same week last year'
)
SELECT m.*, b.bar_forecast, w.festival, w.festival_week,
       ln(m.actual / m.forecast) AS log_err
FROM m
JOIN b USING (purpose, origin_id, horizon)
JOIN dash_weeks w USING (week_start)
ORDER BY origin_id, horizon;

-- Per forecast date: WAPE of the model and the bar, the 13-week total error, and a running count of wins (window functions).
CREATE OR REPLACE TABLE dash_origin_scores AS
WITH s AS (
    SELECT purpose, origin_id, origin,
           count(*)                                              AS weeks,
           sum(abs(forecast - actual)) / sum(actual)             AS wape,
           sum(abs(bar_forecast - actual)) / sum(actual)         AS bar_wape,
           ln(sum(actual) / sum(forecast))                       AS total_log_err,
           sum(actual)                                           AS actual_total,
           sum(forecast)                                         AS forecast_total
    FROM dash_rev
    WHERE purpose IN ('backtest', 'holdout')
    GROUP BY ALL
)
SELECT *,
       wape < bar_wape                                                                  AS model_wins,
       sum(CAST(wape < bar_wape AS INT)) FILTER (WHERE purpose = 'backtest')
           OVER (ORDER BY origin_id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)   AS backtest_wins_so_far,
       rank() OVER (PARTITION BY purpose ORDER BY wape)                                  AS wape_rank
FROM s
ORDER BY origin_id;

-- Each store's share of the last 13 trading weeks (the holdout), for the "close a store" scenario.
CREATE OR REPLACE TABLE dash_store_share AS
WITH last13 AS (
    SELECT store_id, sum(net_sales) AS net_sales, count(DISTINCT date) AS days_trading
    FROM store_category_daily
    WHERE date BETWEEN DATE '2026-08-31' AND DATE '2026-11-29'
    GROUP BY store_id
)
SELECT store_id, net_sales, days_trading,
       net_sales / sum(net_sales) OVER ()                    AS share,
       net_sales / days_trading                               AS sales_per_day,
       rank() OVER (ORDER BY net_sales DESC)                  AS size_rank
FROM last13
ORDER BY store_id;

-- Store demand: the live 28-day forecast from the chosen model and the bar.
CREATE OR REPLACE TABLE dash_demand_live AS
SELECT p.store_id, p.category, p.date, p.horizon_day,
       p.forecast       AS forecast,
       b.forecast       AS bar_forecast
FROM demand_forecasts p
JOIN demand_forecasts b
  ON b.model = 'last 4 same weekdays' AND b.purpose = p.purpose AND b.origin_id = p.origin_id
 AND b.store_id = p.store_id AND b.category = p.category AND b.date = p.date
WHERE p.model = 'Prophet' AND p.purpose = 'live'
ORDER BY p.store_id, p.category, p.date;

-- The 56 days of repaired demand before the live origin (30 Nov 2026), for context on the chart.
CREATE OR REPLACE TABLE dash_demand_hist AS
SELECT store_id, category, date, demand_units
FROM store_category_daily
WHERE date BETWEEN DATE '2026-10-05' AND DATE '2026-11-29'
ORDER BY store_id, category, date;

-- Per store x category: backtest accuracy of both, the live 28-day totals, and the last 28 days of demand.
CREATE OR REPLACE TABLE dash_demand_pair AS
WITH bt AS (
    SELECT store_id, category, model,
           sum(abs(forecast - actual_demand)) AS abs_err, sum(actual_demand) AS actual
    FROM demand_forecasts
    WHERE purpose = 'backtest' AND actual_demand IS NOT NULL AND model IN ('Prophet', 'last 4 same weekdays')
    GROUP BY ALL
), btp AS (
    SELECT store_id, category,
           max(abs_err) FILTER (WHERE model = 'Prophet')              AS abs_err,
           max(abs_err) FILTER (WHERE model = 'last 4 same weekdays') AS bar_abs_err,
           max(actual)  FILTER (WHERE model = 'Prophet')              AS bt_actual
    FROM bt GROUP BY ALL
), live AS (
    SELECT store_id, category, sum(forecast) AS next28, sum(bar_forecast) AS bar_next28
    FROM dash_demand_live GROUP BY ALL
), recent AS (
    SELECT store_id, category, sum(demand_units) AS last28
    FROM store_category_daily
    WHERE date BETWEEN DATE '2026-11-02' AND DATE '2026-11-29'
    GROUP BY ALL
)
SELECT live.store_id, live.category,
       live.next28, live.bar_next28, recent.last28,
       live.next28 / recent.last28 - 1         AS change_vs_last28,
       btp.abs_err, btp.bar_abs_err, btp.bt_actual,
       btp.abs_err / btp.bt_actual             AS bt_wape,
       btp.bar_abs_err / btp.bt_actual         AS bt_bar_wape
FROM live
JOIN recent USING (store_id, category)
LEFT JOIN btp USING (store_id, category)
ORDER BY store_id, category;
