"""Run the SQL layer (sql/*.sql, in order) in DuckDB: backtest origins, point-in-time feature tables, seasonal-naive baselines.

Every input in a feature row is stamped with the date it was known, and sql/06_checks.sql proves that nothing used in a
backtest forecast was known after its origin. The build stops if a check fails.

Outputs: data/features/*.parquet|csv (committed, small) and data/features/checks.json
Run:  python src/build_features.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
CLEAN, MART, OUT = DATA / "clean", DATA / "mart", DATA / "features"
SQL = ROOT / "sql"

# table -> file written; big panels as parquet, small tables as csv so they read in a diff
EXPORTS = {
    "backtest_origins": "csv", "revenue_weekly": "csv", "revenue_asof": "csv", "demand_asof": "parquet",
    "naive_scores_revenue": "csv", "naive_scores_demand": "csv", "offer_visibility": "csv",
}


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET threads = 1")      # deterministic row order and float sums
    for name in ("stores", "closures"):
        con.execute(f"CREATE VIEW {name} AS SELECT * FROM '{(CLEAN / f'{name}.parquet').as_posix()}'")
    con.execute(f"CREATE VIEW store_category_daily AS SELECT * FROM '{(MART / 'store_category_daily.parquet').as_posix()}'")
    for name in ("calendar", "promo_plan", "weekly_company"):
        con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_csv('{(MART / f'{name}.csv').as_posix()}', header = true)")
    return con


def main() -> None:
    con = connect()
    for f in sorted(SQL.glob("0[1-6]_*.sql")):
        con.execute(f.read_text())
        print("ran", f.name)

    checks = con.sql("SELECT * FROM checks ORDER BY check_id").fetchall()
    for cid, name, passed, detail in checks:
        print(f"  [{'PASS' if passed else 'FAIL'}] {cid} {name}: {detail}")
    OUT.mkdir(parents=True, exist_ok=True)
    n_pass = sum(c[2] for c in checks)
    json.dump({"passed": n_pass, "total": len(checks), "checks": [{"id": c[0], "check": c[1], "passed": bool(c[2]), "detail": c[3]} for c in checks]},
              open(OUT / "checks.json", "w"), indent=2)
    if n_pass < len(checks):
        sys.exit(f"{len(checks) - n_pass} feature checks failed: nothing exported")

    for table, fmt in EXPORTS.items():
        path = OUT / f"{table}.{fmt}"
        if fmt == "csv":
            con.execute(f"COPY (SELECT * FROM {table}) TO '{path.as_posix()}' (HEADER, DELIMITER ',')")
        else:
            con.execute(f"COPY (SELECT * FROM {table}) TO '{path.as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
    print(f"{n_pass}/{len(checks)} checks passed; wrote {len(EXPORTS)} tables to {OUT.relative_to(ROOT) if OUT.is_relative_to(ROOT) else OUT}")


if __name__ == "__main__":
    main()
