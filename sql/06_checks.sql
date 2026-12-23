-- 06 · Checks that stop the build. The point of the SQL layer is that no backtest forecast can see the future, so most
-- checks compare the date each input came from with the origin of the forecast that used it.

CREATE OR REPLACE TABLE checks AS
WITH p AS (SELECT * FROM params),
c AS (
    SELECT 1 AS check_id, 'Backtest origins match the plan' AS name,
           (SELECT count(*) FILTER (WHERE model = 'revenue') = 16 AND count(*) FILTER (WHERE model = 'demand') = 18 FROM backtest_origins WHERE purpose = 'backtest') AS passed,
           (SELECT format('{} revenue and {} demand origins, every 4 weeks', count(*) FILTER (WHERE model = 'revenue'), count(*) FILTER (WHERE model = 'demand')) FROM backtest_origins WHERE purpose = 'backtest') AS detail
    UNION ALL
    SELECT 2, 'No backtest window reaches the final holdout',
           (SELECT max(test_end) < (SELECT holdout_start FROM p) FROM backtest_origins WHERE purpose = 'backtest'),
           (SELECT format('last backtest day {} < holdout start {}', max(test_end), (SELECT holdout_start FROM p)) FROM backtest_origins WHERE purpose = 'backtest')
    UNION ALL
    SELECT 3, 'Holdout windows stay inside the holdout',
           (SELECT min(origin) >= (SELECT holdout_start FROM p) AND max(test_end) < (SELECT forecast_start FROM p) FROM backtest_origins WHERE purpose = 'holdout'),
           (SELECT format('{} holdout windows from {} to {}', count(*), min(origin), max(test_end)) FROM backtest_origins WHERE purpose = 'holdout')
    UNION ALL
    SELECT 4, 'Revenue table is complete: one row per origin and week ahead',
           (SELECT count(*) = (SELECT sum(horizon_weeks) FROM backtest_origins WHERE model = 'revenue') AND count(*) = count(DISTINCT (origin_id, horizon)) FROM revenue_asof),
           (SELECT format('{} rows', count(*)) FROM revenue_asof)
    UNION ALL
    SELECT 5, 'Revenue level uses 8 complete weeks ending the day before the origin',
           (SELECT bool_and(level_week = origin - 7 AND weeks_in_level = 8) FROM revenue_asof),
           (SELECT format('{} rows checked; level_8w_ly missing in {}', count(*), count(*) FILTER (WHERE level_8w_ly IS NULL)) FROM revenue_asof)
    UNION ALL
    SELECT 6, 'Last-year inputs come from before the origin',
           (SELECT bool_and(ly_week + 6 < origin AND aligned_ly_week + 6 < origin) FROM revenue_asof),
           (SELECT format('latest last-year week used ends {} days before its origin', min(origin - (greatest(ly_week, aligned_ly_week) + 6))) FROM revenue_asof)
    UNION ALL
    SELECT 7, 'No revenue forecast uses an offer agreed on or after its origin',
           (SELECT coalesce(bool_and(offer_latest_known_from < origin), true) FROM revenue_asof),
           (SELECT format('{} offer item-days in the final calendar were hidden from the forecasts that could not have known them',
                   sum(offer_item_days_final - offer_item_days_known)) FROM revenue_asof WHERE purpose = 'backtest')
    UNION ALL
    SELECT 8, 'Weeks inside the 30-day offer lead time see the whole offer calendar',
           (SELECT bool_and(offer_item_days_known = offer_item_days_final) FROM revenue_asof WHERE offer_plan_complete AND purpose = 'backtest'),
           (SELECT format('{} forecast weeks with a complete plan', count(*)) FROM revenue_asof WHERE offer_plan_complete AND purpose = 'backtest')
    UNION ALL
    SELECT 9, 'Planned store-days differ from actual only by unplanned closures',
           (SELECT sum(planned_store_days - store_days) = (SELECT sum(closed_to - closed_from + 1) FROM closures WHERE reason NOT IN ('Annual stock-take', 'Refurbishment'))
            FROM revenue_weekly WHERE is_history),
           (SELECT format('{} store-days lost to strikes, floods and a power failure, in {} weeks', sum(planned_store_days - store_days), count(*) FILTER (WHERE planned_store_days <> store_days))
            FROM revenue_weekly WHERE is_history)
    UNION ALL
    SELECT 10, 'Demand table is complete: every store trading 28+ days x 8 categories x 28 days per origin',
           (SELECT count(*) = count(DISTINCT (origin_id, store_id, category, date)) AND count(*) = (SELECT sum(n) FROM (SELECT count(*) * 8 * 28 AS n FROM backtest_origins o JOIN stores s ON s.open_date <= o.origin - 28 WHERE o.model = 'demand' GROUP BY o.origin_id)) FROM demand_asof),
           (SELECT format('{} rows', count(*)) FROM demand_asof)
    UNION ALL
    SELECT 11, 'Every demand input comes from before the origin',
           (SELECT bool_and(recent_date < origin AND level_date < origin AND coalesce(level_ly_date, DATE '1900-01-01') < origin AND coalesce(ly_date, DATE '1900-01-01') < origin AND coalesce(offer_latest_known_from, DATE '1900-01-01') < origin) FROM demand_asof),
           (SELECT format('{} rows; newest input {} day(s) before its origin', count(*), min(origin - greatest(recent_date, level_date))) FROM demand_asof)
    UNION ALL
    SELECT 12, 'The 28-day demand horizon sees the whole offer calendar',
           (SELECT bool_and(items_on_offer_known = items_on_offer_final) FROM demand_asof WHERE purpose = 'backtest'),
           (SELECT format('{} of {} offer item-days known in advance', sum(items_on_offer_known), sum(items_on_offer_final)) FROM demand_asof WHERE purpose = 'backtest')
    UNION ALL
    SELECT 13, 'Backtest days with no actual are planned or unplanned closures, not gaps',
           (SELECT count(*) FILTER (WHERE d.actual_demand IS NULL AND NOT EXISTS (SELECT 1 FROM closures k WHERE k.store_id = d.store_id AND d.date BETWEEN k.closed_from AND k.closed_to)) = 0 FROM demand_asof d WHERE purpose IN ('backtest', 'holdout')),
           (SELECT format('{} store-category-days without an actual, all on closure days', count(*) FILTER (WHERE actual_demand IS NULL)) FROM demand_asof WHERE purpose IN ('backtest', 'holdout'))
)
SELECT * FROM c;
