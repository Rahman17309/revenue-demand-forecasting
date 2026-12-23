-- 04 · Demand inputs as of each origin (one row per origin x store x category x day ahead)
-- Same rule as the revenue table: every input is stamped with the date it came from, and nothing may come from the origin or later.
--   recent      mean of the last 4 same weekdays before the origin (ASOF JOIN on store, category and weekday)
--   level       28-day demand before the origin against the same 28 days a year earlier (two ASOF JOINs)
--   last year   the same weekday 364 days earlier
--   offers      the chain-wide offer calendar as agreed before the origin, plus "an offer ended in the last 7 days"
-- Rows exist for stores that had traded at least 28 days by the origin. Before that there is not one of each weekday to start from,
-- and the opening budget is the better guide (S11 opened 3 days before origin 4 and is left out of that origin).

CREATE OR REPLACE TABLE demand_daily AS
SELECT store_id, category, date, isodow(date) AS weekday, demand_units, net_sales,
       avg(demand_units) OVER (PARTITION BY store_id, category, isodow(date) ORDER BY date ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS weekday_mean_4,
       sum(demand_units) OVER d28 AS demand_28d,
       count(*) OVER d28          AS days_in_28d
FROM store_category_daily
WHERE date >= (SELECT demand_start FROM params)
WINDOW d28 AS (PARTITION BY store_id, category ORDER BY date RANGE BETWEEN INTERVAL 27 DAYS PRECEDING AND CURRENT ROW);

CREATE OR REPLACE TABLE demand_asof AS
WITH o AS (
    SELECT * FROM backtest_origins WHERE model = 'demand'
),
pairs AS (
    SELECT o.purpose, o.origin_id, o.origin, o.test_end, s.store_id, s.open_date, k.category
    FROM o
    JOIN stores s ON s.open_date <= o.origin - 28      -- a store in its first 4 weeks is planned from the opening budget, not from history
    CROSS JOIN (SELECT DISTINCT category FROM store_category_daily) k
),
lvl AS (
    SELECT p.origin_id, p.store_id, p.category, a.date AS level_date, a.demand_28d, a.days_in_28d
    FROM pairs p ASOF JOIN demand_daily a ON p.store_id = a.store_id AND p.category = a.category AND p.origin > a.date
),
lvl_ly AS (
    SELECT p.origin_id, p.store_id, p.category, b.date AS level_ly_date, b.demand_28d AS demand_28d_ly, b.days_in_28d AS days_in_28d_ly
    FROM pairs p ASOF JOIN demand_daily b ON p.store_id = b.store_id AND p.category = b.category AND p.origin - 364 > b.date
),
grid AS (
    SELECT p.*, c.date, CAST(c.date - p.origin + 1 AS INT) AS horizon_day, CAST((c.date - p.origin) // 7 + 1 AS INT) AS horizon_week,
           c.weekday, c.first_week_of_month AS payday_week, c.next_festival, c.days_to_festival,
           CAST((c.date - p.open_date) // 7 AS INT) AS store_age_weeks
    FROM pairs p JOIN calendar c ON c.date BETWEEN p.origin AND p.test_end
),
recent AS (
    SELECT g.origin_id, g.store_id, g.category, g.date, w.date AS recent_date, w.weekday_mean_4
    FROM grid g ASOF JOIN demand_daily w
      ON g.store_id = w.store_id AND g.category = w.category AND g.weekday = w.weekday AND g.origin > w.date
),
offers AS (
    SELECT g.origin_id, g.store_id, g.category, g.date,
           coalesce(max(p.items_on_offer) FILTER (WHERE p.date = g.date AND p.known_from < g.origin), 0) AS items_on_offer_known,
           coalesce(max(p.items_on_offer) FILTER (WHERE p.date = g.date), 0)                            AS items_on_offer_final,
           coalesce(max(p.avg_discount_on_offer) FILTER (WHERE p.date = g.date AND p.known_from < g.origin), 0) AS discount_known,
           bool_or(p.date < g.date AND p.known_from < g.origin)                                       AS offer_in_last_7d,
           max(p.known_from) FILTER (WHERE p.known_from < g.origin)                                   AS offer_latest_known_from
    FROM grid g LEFT JOIN promo_plan p ON p.category = g.category AND p.date BETWEEN g.date - 7 AND g.date
    GROUP BY ALL
),
planned_closure AS (
    SELECT * FROM closures WHERE reason IN ('Annual stock-take', 'Refurbishment')
)
SELECT g.purpose, g.origin_id, g.origin, g.store_id, g.category, g.date, g.horizon_day, g.horizon_week,
       -- known ahead
       g.weekday, g.payday_week, g.next_festival, g.days_to_festival, g.store_age_weeks,
       NOT EXISTS (SELECT 1 FROM planned_closure k WHERE k.store_id = g.store_id AND g.date BETWEEN k.closed_from AND k.closed_to) AS planned_open,
       f.items_on_offer_known, f.items_on_offer_final, f.discount_known, f.offer_latest_known_from,
       coalesce(f.offer_in_last_7d, false) AND f.items_on_offer_known = 0 AS offer_ended_last_7d,
       -- history as of the origin
       r.recent_date, r.weekday_mean_4,
       l.level_date, l.demand_28d, l.days_in_28d, y.level_ly_date, y.demand_28d_ly, y.days_in_28d_ly,
       CASE WHEN l.days_in_28d >= 24 AND y.days_in_28d_ly >= 24 AND y.demand_28d_ly > 0
            THEN least(greatest((l.demand_28d / l.days_in_28d) / (y.demand_28d_ly / y.days_in_28d_ly), 0.5), 2.0) END AS level_ratio,
       ly.date AS ly_date, ly.demand_units AS ly_demand,
       -- baselines
       r.weekday_mean_4 AS recent_weekday_forecast,
       coalesce(ly.demand_units * CASE WHEN l.days_in_28d >= 24 AND y.days_in_28d_ly >= 24 AND y.demand_28d_ly > 0
            THEN least(greatest((l.demand_28d / l.days_in_28d) / (y.demand_28d_ly / y.days_in_28d_ly), 0.5), 2.0) END, r.weekday_mean_4) AS naive_forecast,
       CASE WHEN ly.demand_units IS NOT NULL AND y.days_in_28d_ly >= 24 AND l.days_in_28d >= 24 AND y.demand_28d_ly > 0 THEN 'same day last year x level' ELSE 'last 4 same weekdays' END AS naive_method,
       -- actuals (empty for the live forecast and on days the store was shut)
       a.demand_units AS actual_demand, a.net_sales AS actual_net_sales
FROM grid g
JOIN recent r USING (origin_id, store_id, category, date)
JOIN offers f USING (origin_id, store_id, category, date)
JOIN lvl l USING (origin_id, store_id, category)
LEFT JOIN lvl_ly y USING (origin_id, store_id, category)
LEFT JOIN demand_daily ly ON ly.store_id = g.store_id AND ly.category = g.category AND ly.date = g.date - 364
LEFT JOIN demand_daily a ON a.store_id = g.store_id AND a.category = g.category AND a.date = g.date
ORDER BY g.origin_id, g.store_id, g.category, g.date;
