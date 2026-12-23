-- 03 · Revenue inputs as of each origin (one row per origin x week ahead)
-- A backtest is only honest if each forecast sees what a planner saw that Monday morning. Every input below carries the date
-- it came from, and sql/06_checks.sql fails the build if any of those dates is on or after the origin.
--   level      the last 8 complete weeks before the origin, picked with an ASOF JOIN
--   last year  the same week 52 weeks earlier, and the week at the same distance from last year's Diwali
--   offers     only offers agreed before the origin; weeks the offer calendar does not yet cover get the usual level
--   calendar   festivals, payday days and planned store-days are known in advance and used as they are

CREATE OR REPLACE TABLE revenue_level AS
WITH roll AS (
    SELECT week_start,
           avg(sales_per_store_day) OVER w8 AS level_8w,
           count(*) OVER w8                 AS weeks_in_level
    FROM revenue_weekly
    WHERE is_history
    WINDOW w8 AS (ORDER BY week_start ROWS BETWEEN 7 PRECEDING AND CURRENT ROW)
)
SELECT *, lag(level_8w, 52) OVER (ORDER BY week_start) AS level_8w_ly
FROM roll;

CREATE OR REPLACE TABLE revenue_asof AS
WITH o AS (
    SELECT * FROM backtest_origins WHERE model = 'revenue'
),
h AS (
    SELECT o.purpose, o.origin_id, o.origin, k.horizon, o.origin + 7 * (k.horizon - 1) AS week_start
    FROM o CROSS JOIN LATERAL (SELECT CAST(unnest(generate_series(1, o.horizon_weeks)) AS INT) AS horizon) k
),
snap AS (
    -- the latest week that starts before the origin; it ends the day before, so it is complete
    SELECT o.origin_id, l.week_start AS level_week, l.level_8w, l.level_8w_ly, l.weeks_in_level
    FROM o ASOF JOIN revenue_level l ON o.origin > l.week_start
),
offers AS (
    SELECT h.origin_id, h.horizon,
           coalesce(sum(p.items_on_offer) FILTER (WHERE p.known_from < h.origin), 0) AS offer_item_days_known,
           coalesce(sum(p.items_on_offer), 0)                                        AS offer_item_days_final,
           max(p.known_from) FILTER (WHERE p.known_from < h.origin)                 AS offer_latest_known_from
    FROM h LEFT JOIN promo_plan p ON p.date BETWEEN h.week_start AND h.week_start + 6
    GROUP BY 1, 2
),
usual AS (
    -- offer item-days in an average week of the year before the origin (all of it already happened, so all of it is known)
    SELECT o.origin_id, sum(p.items_on_offer) / 52.0 AS usual_offer_item_days
    FROM o JOIN promo_plan p ON p.date BETWEEN o.origin - 364 AND o.origin - 1
    GROUP BY 1
),
aligned AS (
    -- last year's week at the same distance from Diwali (only for the 9 weeks around it)
    SELECT h.origin_id, h.horizon, arg_min(r.week_start, abs(r.week_start - (h.week_start - 364))) AS aligned_week
    FROM h
    JOIN revenue_weekly t ON t.week_start = h.week_start AND t.diwali_week_offset IS NOT NULL
    JOIN revenue_weekly r ON r.diwali_week_offset = t.diwali_week_offset
                         AND r.week_start BETWEEN h.week_start - 364 - 35 AND h.week_start - 364 + 35
    GROUP BY 1, 2
)
SELECT h.purpose, h.origin_id, h.origin, h.horizon, h.week_start,
       -- known-ahead calendar
       t.planned_store_days, t.payday_days, t.festivals, t.diwali_week_offset, t.spring_festivals_in_week,
       -- level as of the origin
       s.level_week, s.weeks_in_level, s.level_8w, s.level_8w_ly, s.level_8w / s.level_8w_ly AS level_ratio,
       -- last year
       ly.week_start                                    AS ly_week,
       ly.sales_per_store_day                           AS ly_sales_per_store_day,
       coalesce(a.aligned_week, ly.week_start)          AS aligned_ly_week,
       coalesce(al.sales_per_store_day, ly.sales_per_store_day) AS aligned_ly_sales_per_store_day,
       -- offers
       f.offer_item_days_known, f.offer_item_days_final, f.offer_latest_known_from, u.usual_offer_item_days,
       h.week_start + 6 < h.origin + 30                 AS offer_plan_complete,   -- offers are agreed at least 30 days ahead
       CASE WHEN h.week_start + 6 < h.origin + 30 THEN f.offer_item_days_known
            ELSE greatest(f.offer_item_days_known, u.usual_offer_item_days) END AS offer_input,
       -- two baselines a spreadsheet could produce
       ly.sales_per_store_day * s.level_8w / s.level_8w_ly * t.planned_store_days AS naive_forecast,
       coalesce(al.sales_per_store_day, ly.sales_per_store_day) * s.level_8w / s.level_8w_ly * t.planned_store_days AS aligned_naive_forecast,
       -- actuals (empty for the live forecast)
       t.net_sales                                      AS actual_net_sales,
       t.store_days                                     AS actual_store_days,
       t.sales_per_store_day                            AS actual_sales_per_store_day
FROM h
JOIN revenue_weekly t USING (week_start)
JOIN snap s USING (origin_id)
JOIN revenue_weekly ly ON ly.week_start = h.week_start - 364
LEFT JOIN aligned a USING (origin_id, horizon)
LEFT JOIN revenue_weekly al ON al.week_start = a.aligned_week
JOIN offers f USING (origin_id, horizon)
JOIN usual u USING (origin_id)
ORDER BY h.origin_id, h.horizon;
