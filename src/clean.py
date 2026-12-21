"""Raw extracts -> validated daily demand and revenue tables, as DuckDB SQL.

The hard part is not typos. A missing POS row can mean four different things: the shop was closed, nobody bought the
item, the shelf was empty, or the file never arrived. Each needs a different treatment before a model sees it, so the
pipeline builds the full store x item x open-day spine and gives every cell a status.

Every rule is logged with the rows it touches (data/clean/dq_log.csv); removed rows go to quarantine.parquet; the build
stops if a validation check fails. This script never reads data/truth/. Every repaired value uses only days before the
day being repaired, so the table is safe to use in a rolling backtest.

Outputs: data/clean/*.parquet (row level, not committed), data/mart/*.csv|parquet (committed), dq_log.csv, validation.json
Run:  python src/clean.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
RAW, CLEAN, MART = DATA / "raw", DATA / "clean", DATA / "mart"
START, END, FUTURE_END = "2023-04-03", "2026-11-29", "2027-02-28"
LOG_START = "2023-07-01"             # stock-out log goes live; before this an empty shelf cannot be told from no demand
MIN_SHARE = 0.30                     # below this share of a normal day's trade, sales / share is too noisy: use history
WEEKS_BACK = 8                       # same weekday, previous 8 weeks
Z_TOL = 1.00                         # POS vs till Z-report, Rs per store-day

LOG, CHECKS = [], []


def q(con, sql):
    return con.execute(sql).fetchone()[0]


def log(rule, table, what, rows, action):
    LOG.append({"rule_id": rule, "table": table, "rule": what, "rows": int(rows), "action": action})
    print(f"  {rule:<4} {table:<15} {rows:>8,}  {action:<12} {what}")


def check(name, ok, detail):
    CHECKS.append({"check": name, "passed": bool(ok), "detail": detail})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def main() -> int:
    CLEAN.mkdir(parents=True, exist_ok=True); MART.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(); con.execute("SET threads = 1")
    for f in sorted(RAW.glob("*.csv")):
        con.execute(f"CREATE TABLE raw_{f.stem} AS SELECT row_number() OVER () AS _row, * FROM read_csv('{f.as_posix()}', header = true, all_varchar = true)")
    con.execute("CREATE TABLE quarantine (source_table VARCHAR, source_key VARCHAR, rule_id VARCHAR, detail VARCHAR)")

    # ------------------------------------------------------------------ reference tables
    print("reference tables")
    con.execute("""CREATE TABLE stores AS SELECT store_id, store_name, city, format, CAST(sqft AS INT) AS sqft, CAST(open_date AS DATE) AS open_date FROM raw_stores""")
    con.execute("""CREATE TABLE closures AS SELECT store_id, CAST(closed_from AS DATE) AS closed_from, CAST(closed_to AS DATE) AS closed_to, reason FROM raw_store_closures""")
    con.execute("""CREATE TABLE cat_map AS WITH k AS (SELECT trim(category) AS raw, replace(lower(trim(category)), 'and', '&') AS cat_key FROM raw_products)
                   SELECT cat_key, mode(raw) AS category FROM k GROUP BY 1""")
    con.execute("""CREATE TABLE products AS SELECT p.sku, coalesce(nullif(p.replaces_sku, ''), p.sku) AS item_id, p.item_name, m.category, p.perishable = '1' AS perishable
                   FROM raw_products p JOIN cat_map m ON m.cat_key = replace(lower(trim(p.category)), 'and', '&')""")
    log("M1", "products", "category spelling standardised ('AND' / '&', capitals)", q(con, "SELECT count(*) FROM raw_products r JOIN products p USING (sku) WHERE r.category <> p.category"), "fixed")
    log("M2", "products", "relaunched pack linked to the item it replaces, so history continues under one item_id", q(con, "SELECT count(*) FROM products WHERE sku <> item_id"), "linked")
    con.execute("""CREATE TABLE items AS SELECT item_id, category, perishable, item_name FROM products WHERE sku = item_id""")
    con.execute(f"""CREATE TABLE prices AS WITH d AS (SELECT item_id, CAST(effective_from AS DATE) AS f, CAST(net_price AS DOUBLE) AS net_price FROM raw_price_list JOIN products USING (sku)
                      QUALIFY row_number() OVER (PARTITION BY item_id, f ORDER BY sku) = 1)
                   SELECT item_id, f AS valid_from, coalesce(lead(f) OVER (PARTITION BY item_id ORDER BY f) - 1, DATE '9999-12-31') AS valid_to, net_price FROM d""")

    log("F1", "festivals", "tentative moon-sighting date superseded by a confirmed one", q(con, "SELECT count(*) FROM raw_festivals WHERE status = 'TENTATIVE'"), "dropped")
    con.execute("CREATE TABLE festivals AS SELECT festival, CAST(festival_date AS DATE) AS festival_date FROM raw_festivals WHERE status = 'CONFIRMED'")

    # promotions
    n = q(con, "SELECT count(*) - (SELECT count(*) FROM (SELECT DISTINCT promo_id, sku, start_date, end_date, discount_pct FROM raw_promotions)) FROM raw_promotions")
    log("R1", "promotions", "same offer line entered twice", n, "dropped")
    con.execute("""CREATE TABLE promo_all AS SELECT DISTINCT promo_id, p.item_id, least(CAST(start_date AS DATE), CAST(end_date AS DATE)) AS start_date,
                     greatest(CAST(start_date AS DATE), CAST(end_date AS DATE)) AS end_date,
                     CASE WHEN CAST(discount_pct AS DOUBLE) < 1 THEN CAST(discount_pct AS DOUBLE) ELSE CAST(discount_pct AS DOUBLE) / 100 END AS discount,
                     status, CAST(created_on AS DATE) AS known_from FROM raw_promotions JOIN products p USING (sku)""")
    D = "(SELECT DISTINCT promo_id, sku, start_date, end_date, discount_pct FROM raw_promotions)"
    log("R2", "promotions", "start and end dates typed the wrong way round", q(con, f"SELECT count(*) FROM {D} WHERE start_date > end_date"), "fixed")
    log("R3", "promotions", "discount typed as a fraction (0.2) instead of a percentage (20)", q(con, f"SELECT count(*) FROM {D} WHERE CAST(discount_pct AS DOUBLE) < 1"), "fixed")
    log("R4", "promotions", "cancelled offers still in the file: never applied", q(con, "SELECT count(*) FROM promo_all WHERE status = 'CANCELLED'"), "excluded")
    con.execute("CREATE TABLE promotions AS SELECT * FROM promo_all WHERE status <> 'CANCELLED'")
    con.execute(f"""CREATE TABLE promo_day AS SELECT item_id, CAST(d AS DATE) AS date, max(discount) AS discount, min(known_from) AS known_from
                   FROM promotions, unnest(generate_series(start_date, end_date, INTERVAL 1 DAY)) t(d) GROUP BY ALL""")

    # ------------------------------------------------------------------ POS feed
    print("POS feed")
    con.execute("""CREATE TABLE stg AS SELECT _row, 'S' || lpad(regexp_extract(store_code, '([0-9]+)$', 1), 2, '0') AS store_id, store_code, upper(trim(sku)) AS sku, sku AS sku_raw,
                     CASE WHEN business_date LIKE '%/%' THEN CAST(strptime(business_date, '%d/%m/%Y') AS DATE) ELSE CAST(business_date AS DATE) END AS date,
                     business_date LIKE '%/%' AS dmy, CAST(units AS DOUBLE) AS units, CAST(net_sales AS DOUBLE) AS net_sales, CAST(loaded_at AS TIMESTAMP) AS loaded_at FROM raw_pos_daily_sales""")
    log("P1", "pos", "store code written three ways (S03, s03, STR-03)", q(con, "SELECT count(*) FROM stg WHERE store_code <> store_id"), "fixed")
    log("P2", "pos", "item code in lower case or with a trailing space", q(con, "SELECT count(*) FROM stg WHERE sku_raw <> sku"), "fixed")
    log("P3", "pos", "DD/MM/YYYY dates from the old tills in S03 and S07", q(con, "SELECT count(*) FROM stg WHERE dmy"), "parsed")
    n = q(con, "SELECT count(*) FROM stg WHERE sku NOT IN (SELECT sku FROM products)")
    con.execute("INSERT INTO quarantine SELECT 'pos', store_id || '|' || sku || '|' || date, 'P4', NULL FROM stg WHERE sku NOT IN (SELECT sku FROM products)")
    log("P4", "pos", "till test items (TEST001, ZZ-DUMMY)", n, "quarantined")
    con.execute("""CREATE TABLE ranked AS SELECT s.*, p.item_id, row_number() OVER w AS rn, first_value(units) OVER w AS final_units
                   FROM stg s JOIN products p USING (sku) WINDOW w AS (PARTITION BY store_id, sku, date ORDER BY loaded_at DESC, _row DESC)""")
    a, b = q(con, "SELECT count(*) FROM ranked WHERE rn > 1 AND units = final_units"), q(con, "SELECT count(*) FROM ranked WHERE rn > 1 AND units <> final_units")
    con.execute("INSERT INTO quarantine SELECT 'pos', store_id || '|' || sku || '|' || date, CASE WHEN units = final_units THEN 'P5' ELSE 'P6' END, 'units ' || units || ' -> ' || final_units FROM ranked WHERE rn > 1")
    log("P5", "pos", "store-day file loaded twice: kept the latest load", a, "quarantined")
    log("P6", "pos", "first version of a line corrected later: kept the correction", b, "quarantined")
    con.execute("""CREATE TABLE pos AS WITH j AS (
                     SELECT r.store_id, r.item_id, r.date, r.units, r.net_sales, pr.net_price * (1 - coalesce(d.discount, 0)) AS shelf, r.net_sales / r.units / pr.net_price AS ratio
                     FROM ranked r JOIN prices pr ON pr.item_id = r.item_id AND r.date BETWEEN pr.valid_from AND pr.valid_to LEFT JOIN promo_day d ON d.item_id = r.item_id AND d.date = r.date WHERE rn = 1)
                   SELECT store_id, item_id, date, CASE WHEN ratio < .01 THEN units / 1000 ELSE units END AS units, CASE WHEN ratio > 50 THEN net_sales / 100 ELSE net_sales END AS net_sales, shelf, ratio FROM j""")
    log("P7", "pos", "loose produce sent in grams instead of kg (price per unit 1/1000 of the shelf price)", q(con, "SELECT count(*) FROM pos WHERE ratio < .01"), "fixed")
    log("P8", "pos", "sales sent in paise instead of rupees (price per unit 100x the shelf price)", q(con, "SELECT count(*) FROM pos WHERE ratio > 50"), "fixed")

    # ------------------------------------------------------------------ stock-out log: share of a normal day's trade before the shelf went empty
    print("stock-outs, trade orders, control totals")
    n = q(con, "SELECT count(*) - (SELECT count(*) FROM (SELECT DISTINCT store_id, sku, empty_from FROM raw_stockout_log)) FROM raw_stockout_log")
    log("K1", "stockout_log", "same stock-out logged twice", n, "dropped")
    log("K2", "stockout_log", "refill time never entered: treated as refilled before opening next day", q(con, "SELECT count(DISTINCT (store_id, sku, empty_from)) FROM raw_stockout_log WHERE refilled_at IS NULL OR refilled_at = ''"), "assumed")
    con.execute("""CREATE TABLE hour_cdf AS WITH h AS (SELECT day_type, CAST(hour AS INT) AS hour, sum(CAST(bills AS INT)) AS bills FROM raw_hourly_bills GROUP BY ALL)
                   SELECT day_type, hour, bills / sum(bills) OVER (PARTITION BY day_type) AS share,
                          coalesce(sum(bills) OVER (PARTITION BY day_type ORDER BY hour ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) / sum(bills) OVER (PARTITION BY day_type) AS before FROM h""")
    con.execute("""CREATE TABLE stockouts AS WITH s AS (SELECT DISTINCT l.store_id, p.item_id, CAST(empty_from AS TIMESTAMP) AS empty_from FROM raw_stockout_log l JOIN products p USING (sku))
                   SELECT store_id, item_id, CAST(empty_from AS DATE) AS date, min(empty_from) AS empty_from,
                          arg_min(c.before + c.share * minute(empty_from) / 60.0, empty_from) AS day_share
                   FROM s JOIN hour_cdf c ON c.hour = least(hour(empty_from), 21) AND c.day_type = CASE WHEN isodow(empty_from) >= 6 THEN 'weekend' ELSE 'weekday' END GROUP BY ALL""")
    con.execute("""CREATE TABLE trade AS SELECT store_id, item_id, CAST(invoice_date AS DATE) AS date, sum(CAST(units AS DOUBLE)) AS trade_units FROM raw_trade_orders JOIN products USING (sku) GROUP BY ALL""")
    con.execute("CREATE TABLE z AS SELECT store_id, CAST(business_date AS DATE) AS date, CAST(z_net_sales AS DOUBLE) AS z_net FROM raw_till_z_report")

    # ------------------------------------------------------------------ the full spine: every store x item x open day gets a row and a status
    con.execute(f"""CREATE TABLE open_day AS SELECT s.store_id, CAST(d AS DATE) AS date FROM stores s, unnest(generate_series(DATE '{START}', DATE '{END}', INTERVAL 1 DAY)) t(d)
                    WHERE CAST(d AS DATE) >= s.open_date AND NOT EXISTS (SELECT 1 FROM closures c WHERE c.store_id = s.store_id AND CAST(d AS DATE) BETWEEN c.closed_from AND c.closed_to)""")
    con.execute("""CREATE TABLE day_gap AS SELECT o.store_id, o.date, z.z_net, coalesce(sum(p.net_sales), 0) AS pos_net, z.z_net - coalesce(sum(p.net_sales), 0) AS gap
                   FROM open_day o LEFT JOIN z USING (store_id, date) LEFT JOIN pos p USING (store_id, date) GROUP BY o.store_id, o.date, z.z_net""")
    con.execute(f"""CREATE TABLE spine AS
        SELECT o.store_id, i.item_id, i.category, o.date, pr.net_price, coalesce(d.discount, 0) AS discount, p.units, p.net_sales, coalesce(t.trade_units, 0) AS trade_units, k.day_share,
               CASE WHEN p.units IS NULL AND abs(g.gap) > {Z_TOL} AND coalesce(k.day_share, 1) > 0 THEN 'missing_upload'
                    WHEN k.day_share = 0 THEN 'empty_all_day' WHEN k.day_share IS NOT NULL THEN 'sold_out_early'
                    WHEN p.units IS NULL THEN 'no_sale' ELSE 'normal' END AS status
        FROM open_day o CROSS JOIN items i JOIN prices pr ON pr.item_id = i.item_id AND o.date BETWEEN pr.valid_from AND pr.valid_to
        LEFT JOIN pos p ON p.store_id = o.store_id AND p.item_id = i.item_id AND p.date = o.date LEFT JOIN promo_day d ON d.item_id = i.item_id AND d.date = o.date
        LEFT JOIN trade t ON t.store_id = o.store_id AND t.item_id = i.item_id AND t.date = o.date LEFT JOIN stockouts k ON k.store_id = o.store_id AND k.item_id = i.item_id AND k.date = o.date
        JOIN day_gap g ON g.store_id = o.store_id AND g.date = o.date""")
    # what this item normally does on this weekday, from past days only
    con.execute(f"""CREATE TABLE hist AS SELECT store_id, item_id, date, avg(CASE WHEN status IN ('normal', 'no_sale') AND discount = 0 THEN coalesce(units, 0) - trade_units END) OVER w AS usual_units,
                      avg(CASE WHEN status IN ('normal', 'no_sale') THEN coalesce(units, 0) - trade_units END) OVER w AS usual_any FROM spine
                    WINDOW w AS (PARTITION BY store_id, item_id, isodow(date) ORDER BY date RANGE BETWEEN INTERVAL {7 * WEEKS_BACK} DAY PRECEDING AND INTERVAL 7 DAY PRECEDING)""")
    con.execute(f"""CREATE TABLE fact AS WITH a AS (
            SELECT s.*, coalesce(h.usual_units, h.usual_any) AS usual, g.gap, s.net_price * (1 - s.discount) AS shelf,
                   CASE WHEN status = 'missing_upload' THEN coalesce(h.usual_units, h.usual_any, 0) * s.net_price * (1 - s.discount) END AS w,
                   CASE WHEN status = 'missing_upload' THEN s.trade_units * s.net_price * (1 - s.discount) ELSE 0 END AS trade_missing
            FROM spine s JOIN hist h USING (store_id, item_id, date) JOIN day_gap g USING (store_id, date)),
        b AS (SELECT *, (gap - sum(trade_missing) OVER d) * w / nullif(sum(w) OVER d, 0) AS alloc_net FROM a WINDOW d AS (PARTITION BY store_id, date))
        SELECT store_id, item_id, category, date, status, net_price, discount, trade_units,
               CASE status WHEN 'missing_upload' THEN alloc_net / shelf ELSE coalesce(units, 0) - trade_units END AS retail_units,
               CASE status WHEN 'missing_upload' THEN alloc_net + trade_missing ELSE coalesce(net_sales, 0) END AS net_sales, day_share, usual,
               CASE WHEN status = 'missing_upload' THEN alloc_net / shelf
                    WHEN status IN ('sold_out_early') AND day_share >= {MIN_SHARE} THEN (coalesce(units, 0) - trade_units) / day_share
                    WHEN status IN ('sold_out_early', 'empty_all_day') THEN greatest(coalesce(usual, 0), coalesce(units, 0) - trade_units)
                    ELSE coalesce(units, 0) - trade_units END AS demand_units,
               CASE WHEN status = 'missing_upload' THEN 'till_total' WHEN status = 'sold_out_early' AND day_share >= {MIN_SHARE} THEN 'scaled_by_hour'
                    WHEN status IN ('sold_out_early', 'empty_all_day') THEN 'past_weekdays' ELSE 'observed' END AS demand_method,
               date >= DATE '{LOG_START}' AS stockouts_known
        FROM b""")
    st = dict(con.execute("SELECT status, count(*) FROM fact GROUP BY 1").fetchall())
    con.execute(f"CREATE TABLE bad_days AS SELECT store_id, date, pos_net = 0 AS whole FROM day_gap WHERE abs(gap) > {Z_TOL}")
    log("Z1", "pos vs till", "store-days with no POS file: total taken from the till, items by past mix", q(con, "SELECT count(*) FROM bad_days WHERE whole"), "rebuilt")
    log("Z2", "pos vs till", "store-days with a truncated POS file: only the missing items rebuilt", q(con, "SELECT count(*) FROM bad_days WHERE NOT whole"), "rebuilt")
    log("D1", "fact", "store-item-days rebuilt under Z1 and Z2", st["missing_upload"], "estimated")
    log("D2", "fact", "sold out during the day: demand = sales / share of a normal day traded before the shelf emptied", q(con, "SELECT count(*) FROM fact WHERE demand_method = 'scaled_by_hour'"), "estimated")
    log("D3", "fact", f"empty all day, or before {MIN_SHARE:.0%} of trade: demand = same weekday, previous {WEEKS_BACK} weeks", q(con, "SELECT count(*) FROM fact WHERE demand_method = 'past_weekdays'"), "estimated")
    log("D4", "fact", "genuine zero: shop open, item on the shelf, nobody bought it", st["no_sale"], "kept as 0")
    log("T1", "trade_orders", "caterers' bulk orders taken out of retail demand (kept in revenue)", q(con, "SELECT count(*) FROM fact WHERE trade_units > 0"), "separated")

    # ------------------------------------------------------------------ marts
    con.execute(f"""CREATE TABLE calendar AS WITH d AS (SELECT CAST(d AS DATE) AS date FROM unnest(generate_series(DATE '{START}', DATE '{FUTURE_END}', INTERVAL 1 DAY)) t(d))
        SELECT d.date, CAST(date_trunc('week', d.date) AS DATE) AS week_start, d.date <= DATE '{END}' AS is_history, isodow(d.date) AS weekday,
               CASE WHEN month(d.date) >= 4 THEN year(d.date) + 1 ELSE year(d.date) END AS fin_year, day(d.date) <= 7 AS first_week_of_month,
               (SELECT string_agg(festival, ' + ' ORDER BY festival) FROM festivals f WHERE f.festival_date = d.date) AS festival,
               (SELECT arg_min(festival, festival_date) FROM festivals f WHERE f.festival_date BETWEEN d.date AND d.date + 14) AS next_festival,
               (SELECT min(festival_date) - d.date FROM festivals f WHERE f.festival_date BETWEEN d.date AND d.date + 14) AS days_to_festival,
               (SELECT count(*) FROM stores s WHERE s.open_date <= d.date AND NOT EXISTS (SELECT 1 FROM closures c WHERE c.store_id = s.store_id AND d.date BETWEEN c.closed_from AND c.closed_to)) AS stores_open
        FROM d ORDER BY 1""")
    con.execute("""CREATE TABLE store_category_daily AS SELECT store_id, category, date, round(sum(net_sales), 2) AS net_sales, round(sum(retail_units), 2) AS retail_units, round(sum(demand_units), 2) AS demand_units,
                      sum(trade_units) AS trade_units, count(*) FILTER (WHERE status IN ('sold_out_early', 'empty_all_day')) AS items_out_of_stock, count(*) FILTER (WHERE discount > 0) AS items_on_offer,
                      round(avg(discount), 4) AS avg_discount, bool_or(status = 'missing_upload') AS has_rebuilt_items, bool_and(stockouts_known) AS stockouts_known FROM fact GROUP BY ALL ORDER BY ALL""")
    con.execute("""CREATE TABLE weekly_company AS SELECT c.week_start, round(sum(f.net_sales), 2) AS net_sales, round(sum(f.retail_units), 1) AS retail_units, round(sum(f.demand_units), 1) AS demand_units,
                      round(sum(f.trade_units * f.net_price * (1 - f.discount)), 2) AS trade_sales, count(DISTINCT f.store_id) AS stores_trading, count(DISTINCT (f.store_id, f.date)) AS store_days,
                      string_agg(DISTINCT c.festival, ' + ' ORDER BY c.festival) AS festivals FROM fact f JOIN calendar c USING (date) GROUP BY 1 ORDER BY 1""")
    con.execute("""CREATE TABLE promo_plan AS SELECT d.date, i.category, count(*) AS items_on_offer, round(avg(d.discount), 4) AS avg_discount_on_offer, max(d.known_from) AS known_from
                   FROM promo_day d JOIN items i USING (item_id) GROUP BY ALL ORDER BY ALL""")

    # ------------------------------------------------------------------ validation
    print("validation")
    check("POS rows are conserved", q(con, "SELECT count(*) FROM raw_pos_daily_sales") == q(con, "SELECT count(*) FROM pos") + q(con, "SELECT count(*) FROM quarantine WHERE source_table = 'pos'"),
          f"{q(con, 'SELECT count(*) FROM raw_pos_daily_sales'):,} raw = {q(con, 'SELECT count(*) FROM pos'):,} clean + {q(con, 'SELECT count(*) FROM quarantine'):,} quarantined")
    check("One row per store, item and day", q(con, "SELECT count(*) - count(DISTINCT (store_id, item_id, date)) FROM pos") == 0, f"{q(con, 'SELECT count(*) FROM pos'):,} rows, no duplicate keys")
    check("Every clean POS row falls on an open store-day", (n := q(con, "SELECT count(*) FROM pos p ANTI JOIN open_day o USING (store_id, date)")) == 0, f"{n} rows on closed days")
    n = q(con, "SELECT count(*) FROM pos WHERE abs(net_sales - units * shelf) > 0.011")
    check("Sales = units x list price x (1 - offer) on every line", n == 0, f"{n} lines differ by more than 1 paisa (this also proves the repaired offer calendar)")
    n = q(con, f"SELECT count(*) FROM (SELECT f.store_id, f.date, sum(f.net_sales) AS s, any_value(z.z_net) AS z FROM fact f JOIN z USING (store_id, date) GROUP BY ALL) WHERE abs(s - z) > {Z_TOL}")
    a, b = con.execute("SELECT (SELECT sum(net_sales) FROM fact), (SELECT sum(z_net) FROM z)").fetchone()
    check("Every store-day ties to the till Z-report", n == 0, f"{q(con, 'SELECT count(*) FROM z'):,} store-days; Rs {a:,.2f} vs Rs {b:,.2f}")
    check("Till report covers exactly the open store-days", q(con, "SELECT count(*) FROM open_day o FULL JOIN z USING (store_id, date) WHERE o.date IS NULL OR z.z_net IS NULL") == 0, f"{q(con, 'SELECT count(*) FROM open_day'):,} open store-days")
    check("The spine is complete", q(con, "SELECT count(*) FROM fact") == q(con, "SELECT count(*) FROM open_day") * 64, f"{q(con, 'SELECT count(*) FROM fact'):,} = open store-days x 64 items")
    n = q(con, "SELECT count(*) FROM fact WHERE retail_units IS NULL OR demand_units IS NULL OR retail_units < 0 OR demand_units < retail_units - 1e-6")
    check("Demand is never missing and never below sales", n == 0, f"{n} violations")
    n = q(con, "SELECT count(*) FROM trade t ANTI JOIN pos p USING (store_id, item_id, date) ANTI JOIN bad_days b USING (store_id, date)")
    check("Every trade order is found in the POS", n == 0, f"{q(con, 'SELECT count(*) FROM trade')} orders, {n} unmatched")
    n = q(con, "SELECT count(*) FROM (SELECT week_start, count(*) c FROM calendar GROUP BY 1) WHERE c <> 7")
    check("Calendar has whole Monday-Sunday weeks only", n == 0, f"{q(con, 'SELECT count(DISTINCT week_start) FROM calendar WHERE is_history')} history weeks + {q(con, 'SELECT count(DISTINCT week_start) FROM calendar WHERE NOT is_history')} forecast weeks")
    a, b = con.execute("SELECT (SELECT sum(net_sales) FROM weekly_company), (SELECT sum(net_sales) FROM store_category_daily)").fetchone()
    c = q(con, "SELECT sum(net_sales) FROM fact")
    check("Marts tie to the fact table", abs(a - c) < 10 and abs(b - c) < 500, f"weekly Rs {a - c:+.2f}, store-category-day Rs {b - c:+.2f}")
    n = q(con, f"SELECT count(*) FROM promo_day WHERE known_from > DATE '{END}'")
    check("No offer in the plan was agreed after the data cut", n == 0, f"{n} offer-days; last planned offer-day {q(con, 'SELECT max(date) FROM promo_day')}")

    for t in ["fact", "pos", "stockouts", "promo_day", "quarantine", "stores", "closures", "items", "prices", "day_gap"]:
        con.execute(f"COPY (SELECT * FROM {t} ORDER BY ALL) TO '{(CLEAN / t).as_posix()}.parquet' (FORMAT parquet)")
    con.execute(f"COPY store_category_daily TO '{(MART / 'store_category_daily.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
    for t in ["weekly_company", "calendar", "promo_plan"]:
        con.execute(f"COPY {t} TO '{(MART / t).as_posix()}.csv' (HEADER)")
    pd.DataFrame(LOG).to_csv(CLEAN / "dq_log.csv", index=False)
    ok = sum(c["passed"] for c in CHECKS)
    json.dump({"passed": ok, "total": len(CHECKS), "checks": CHECKS}, open(CLEAN / "validation.json", "w"), indent=1)
    print(f"{ok}/{len(CHECKS)} checks passed, {len(LOG)} rules logged; statuses {st}")
    return 0 if ok == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
