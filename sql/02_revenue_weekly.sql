-- 02 · Weekly revenue panel: the target and every input a planner knows in advance
-- Target (from the day 2 change log): net sales per store-day. The forecast is multiplied back by the store-days in the plan,
-- so new stores add revenue without being mistaken for trend.
-- "Planned" store-days count stores already open (or with a fixed opening date) minus closures announced in advance
-- (annual stock-take, refurbishment). Floods, strikes and power failures are not knowable, so they stay as forecast error.

CREATE OR REPLACE TABLE festival_days AS
SELECT trim(f.name) AS festival, c.date
FROM calendar c, unnest(string_split(c.festival, '+')) AS f(name)
WHERE c.festival IS NOT NULL;

CREATE OR REPLACE TABLE revenue_weekly AS
WITH planned_closure AS (
    SELECT * FROM closures WHERE reason IN ('Annual stock-take', 'Refurbishment')
),
plan_days AS (
    SELECT c.week_start, count(*) AS planned_store_days
    FROM calendar c
    JOIN stores s ON s.open_date <= c.date
    ANTI JOIN planned_closure k ON k.store_id = s.store_id AND c.date BETWEEN k.closed_from AND k.closed_to
    GROUP BY 1
),
week_cal AS (
    SELECT week_start,
           bool_and(is_history)                         AS is_history,
           count(*) FILTER (WHERE first_week_of_month)  AS payday_days,       -- days 1 to 7 of a month inside this week
           string_agg(DISTINCT festival, ' + ' ORDER BY festival) AS festivals
    FROM calendar GROUP BY 1
),
diwali AS (
    -- weeks from the nearest Diwali week: 0 = Diwali week, -1 = the week before (the build-up), +1 = the week after
    SELECT w.week_start, CAST(arg_min((w.week_start - dw.week_start) // 7, abs(w.week_start - dw.week_start)) AS INT) AS diwali_week_offset
    FROM week_cal w
    JOIN (SELECT c.week_start FROM festival_days d JOIN calendar c USING (date) WHERE d.festival = 'Diwali') dw
      ON abs(w.week_start - dw.week_start) <= 28
    GROUP BY 1
),
spring AS (
    -- Ugadi and Eid al-Fitr move by up to three weeks a year and drive the March-April error found on day 2
    SELECT w.week_start, count(DISTINCT d.festival) AS spring_festivals_in_week
    FROM week_cal w JOIN festival_days d ON d.festival IN ('Ugadi', 'Eid al-Fitr') AND d.date BETWEEN w.week_start AND w.week_start + 6
    GROUP BY 1
)
SELECT w.week_start,
       w.is_history,
       w.week_start >= (SELECT holdout_start FROM params) AND w.is_history AS in_holdout,
       r.net_sales,
       r.store_days,
       p.planned_store_days,
       r.net_sales / r.store_days                         AS sales_per_store_day,
       w.payday_days,
       w.festivals,
       d.diwali_week_offset,
       coalesce(s.spring_festivals_in_week, 0)            AS spring_festivals_in_week
FROM week_cal w
JOIN plan_days p USING (week_start)
LEFT JOIN weekly_company r USING (week_start)
LEFT JOIN diwali d USING (week_start)
LEFT JOIN spring s USING (week_start)
ORDER BY 1;
