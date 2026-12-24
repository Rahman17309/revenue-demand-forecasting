"""Score every model on the backtest origins (sql/07_model_scores.sql) and apply the decision rule fixed in docs/forecast_plan.md.

Decision rule (24 Dec 2026, before any model was fitted): walk the ladder bar -> ETS -> Prophet. A model replaces the current
choice only if it has a lower backtest WAPE than the bar AND than the current choice, and wins in at least 12 of 16 (revenue)
or 13 of 18 (demand) origins against each of them. Nothing here reads the holdout.

Outputs: data/models/{revenue_model_scores,demand_model_scores,head_to_head}.csv and data/models/selection.json
Run:  python src/score_models.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb
from scipy.stats import binom

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
FEAT, MODELS = DATA / "features", DATA / "models"
SQL_FILE = ROOT / "sql" / "07_model_scores.sql"
LADDER = {"revenue": ["same week last year", "ETS", "Prophet"], "demand": ["last 4 same weekdays", "ETS", "Prophet"]}
WINS_NEEDED = {"revenue": 12, "demand": 13}


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET threads = 1")
    con.execute(f"CREATE VIEW revenue_weekly AS SELECT * FROM read_csv('{(FEAT / 'revenue_weekly.csv').as_posix()}', header = true)")
    con.execute(f"CREATE VIEW backtest_origins AS SELECT * FROM read_csv('{(FEAT / 'backtest_origins.csv').as_posix()}', header = true)")
    con.execute(f"CREATE VIEW demand_asof AS SELECT * FROM '{(FEAT / 'demand_asof.parquet').as_posix()}'")
    con.execute(f"CREATE VIEW revenue_forecasts AS SELECT * FROM read_csv('{(MODELS / 'revenue_forecasts.csv').as_posix()}', header = true)")
    con.execute(f"CREATE VIEW demand_forecasts AS SELECT * FROM '{(MODELS / 'demand_forecasts.parquet').as_posix()}'")
    con.execute(SQL_FILE.read_text())
    return con


def select(con: duckdb.DuckDBPyConnection) -> dict:
    out = {}
    for target, ladder in LADDER.items():
        grain = "" if target == "revenue" else "AND grain = 'day'"
        table = f"{target}_model_scores"
        wape = dict(con.execute(f"SELECT model, wape FROM {table} WHERE slice = 'all' {grain}").fetchall())
        h2h = {(m, a): (w, n) for m, a, w, n in con.execute("SELECT model, against, wins, origins FROM head_to_head WHERE target = ?", [target]).fetchall()}
        bar, chosen, steps = ladder[0], ladder[0], []
        for m in ladder[1:]:
            tests = []
            for against in dict.fromkeys([bar, chosen]):
                w, n = h2h[(m, against)]
                tests.append({"against": against, "wape": wape[m], "wape_against": wape[against], "wins": w, "origins": n,
                              "p_one_sided": float(binom.sf(w - 1, n, .5)), "passed": bool(wape[m] < wape[against] and w >= WINS_NEEDED[target])})
            ok = all(t["passed"] for t in tests)
            steps.append({"model": m, "chosen": ok, "tests": tests})
            if ok:
                chosen = m
        out[target] = {"bar": bar, "chosen": chosen, "wins_needed": WINS_NEEDED[target], "steps": steps}
    return out


def main() -> None:
    con = connect()
    for t in ("revenue_model_scores", "demand_model_scores", "head_to_head"):
        con.execute(f"COPY (SELECT * FROM {t}) TO '{(MODELS / f'{t}.csv').as_posix()}' (HEADER, DELIMITER ',')")
    sel = select(con)
    json.dump(sel, open(MODELS / "selection.json", "w"), indent=2)
    for target, s in sel.items():
        print(f"{target}: bar = {s['bar']}, chosen = {s['chosen']}")
        for st in s["steps"]:
            for t in st["tests"]:
                print(f"  {st['model']} vs {t['against']}: WAPE {t['wape']:.2%} vs {t['wape_against']:.2%}, wins {t['wins']}/{t['origins']} (p = {t['p_one_sided']:.3f}) -> {'pass' if t['passed'] else 'fail'}")


if __name__ == "__main__":
    main()
