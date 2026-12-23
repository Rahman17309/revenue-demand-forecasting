-- 01 · Backtest origins
-- One row per backtest forecast: the Monday it is made (origin), the data it may learn from and the weeks it is scored on.
-- History weeks are counted from the first day of data (3 Apr 2023) for both models, which is the only reading of the plan's
-- "104 to 164" and "104 to 172" weeks that keeps every test window clear of the final holdout. Demand models start on
-- 3 Jul 2023 (stock-out log live), so they see 13 fewer weeks of repaired demand than the week count says.

CREATE OR REPLACE TABLE params AS
SELECT DATE '2023-04-03' AS data_start,      -- first Monday of data
       DATE '2023-07-03' AS demand_start,    -- first Monday with repaired demand
       DATE '2026-08-31' AS holdout_start,   -- final 13 weeks: touched once, after the model is chosen
       DATE '2026-11-30' AS forecast_start;  -- the live forecast

CREATE OR REPLACE TABLE backtest_origins AS
WITH spec AS (
    -- backtest: rolling origins every 4 weeks; holdout: the final 13 weeks, scored once; live: the forecast Finance and Supply will use
    SELECT * FROM (VALUES ('revenue', 'backtest', 104, 164, 13), ('demand', 'backtest', 104, 172, 4),
                          ('revenue', 'holdout', 178, 178, 13), ('demand', 'holdout', 178, 186, 4),
                          ('revenue', 'live', 191, 191, 13),    ('demand', 'live', 191, 191, 4)) AS t(model, purpose, first_week, last_week, horizon_weeks)
),
grid AS (
    SELECT s.model, s.purpose, s.horizon_weeks, g.w AS weeks_since_start
    FROM spec s
    CROSS JOIN LATERAL (SELECT CAST(unnest(generate_series(s.first_week, s.last_week, 4)) AS INT) AS w) g
)
SELECT g.model,
       g.purpose,
       CAST(row_number() OVER (PARTITION BY g.model ORDER BY g.weeks_since_start) AS INT) AS origin_id,
       p.data_start + 7 * g.weeks_since_start                                   AS origin,      -- first forecast day
       CASE g.model WHEN 'revenue' THEN p.data_start ELSE p.demand_start END    AS train_start,
       p.data_start + 7 * g.weeks_since_start - 1                               AS train_end,   -- last day the model may see
       p.data_start + 7 * (g.weeks_since_start + g.horizon_weeks) - 1           AS test_end,
       g.horizon_weeks,
       g.weeks_since_start,
       CAST((p.data_start + 7 * g.weeks_since_start - CASE g.model WHEN 'revenue' THEN p.data_start ELSE p.demand_start END) / 7 AS INT) AS training_weeks
FROM grid g CROSS JOIN params p
ORDER BY g.model DESC, origin;
