"""Build the planning dashboard: dashboard/tamarind_planning_cockpit.html, one self-contained file.

Nothing is refitted. sql/08_dashboard.sql reads the published forecasts and marts; this script sizes the calibrated ranges
the same way notebook 04 does (quantiles of the 208 backtest log errors), runs the tie-out checks below, and only then writes
the page. If any check fails, no page is written and the script exits non-zero.

Checks (written to dashboard/checks.json):
  - the model names and backtest scores re-computed here match data/models/selection.json and revenue_model_scores.csv
  - the holdout numbers in the README (4.9% WAPE, 7.3% for the bar, calibrated 80% range held in 11 of 13 weeks) come back
  - the live window is 13 weeks from 30 Nov 2026 with no actuals, and 84 planned store-days a week
  - weekly history ties to the company mart, and store shares tie to the weekly revenue for the same 13 weeks
  - store demand: 12 stores x 8 categories x 28 days, and per-pair backtest WAPE recombines to the published 11.4% / 14.4%
  - the payload has no missing or non-finite numbers

Run:  python src/dashboard.py
"""
from __future__ import annotations

import base64
import json
import math
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FEAT, MART, MODELS = ROOT / "data/features", ROOT / "data/mart", ROOT / "data/models"
DASH, VENDOR = ROOT / "dashboard", ROOT / "dashboard/vendor"
OUT = DASH / "tamarind_planning_cockpit.html"
ORIGIN = "2026-11-30"
QS = {"q025": .025, "q10": .10, "q25": .25, "q75": .75, "q90": .90, "q975": .975}


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET threads = 1")
    con.execute(f"CREATE VIEW revenue_weekly AS SELECT * FROM read_csv('{(FEAT / 'revenue_weekly.csv').as_posix()}', header = true)")
    con.execute(f"CREATE VIEW revenue_forecasts AS SELECT * FROM read_csv('{(MODELS / 'revenue_forecasts.csv').as_posix()}', header = true)")
    con.execute(f"CREATE VIEW demand_forecasts AS SELECT * FROM '{(MODELS / 'demand_forecasts.parquet').as_posix()}'")
    con.execute(f"CREATE VIEW store_category_daily AS SELECT * FROM '{(MART / 'store_category_daily.parquet').as_posix()}'")
    con.execute(f"CREATE VIEW weekly_company AS SELECT * FROM read_csv('{(MART / 'weekly_company.csv').as_posix()}', header = true)")
    con.execute((ROOT / "sql/08_dashboard.sql").read_text())
    return con


def quantiles(x: np.ndarray) -> dict:
    return {k: float(np.quantile(x, q)) for k, q in QS.items()}


def wape(f, a) -> float:
    return float(np.abs(np.asarray(f) - np.asarray(a)).sum() / np.asarray(a).sum())


def main() -> None:
    con = connect()
    df = lambda s: con.sql(s).df()
    sel = json.loads((MODELS / "selection.json").read_text())
    scores = pd.read_csv(MODELS / "revenue_model_scores.csv")

    weeks = df("SELECT * FROM dash_weeks")
    rev = df("SELECT * FROM dash_rev")
    org = df("SELECT * FROM dash_origin_scores")
    stores = df("SELECT * FROM dash_store_share")
    pairs = df("SELECT * FROM dash_demand_pair")
    dlive = df("SELECT * FROM dash_demand_live")
    dhist = df("SELECT * FROM dash_demand_hist")
    for d in (weeks, rev, dlive, dhist):
        for c in ("week_start", "origin", "date"):
            if c in d:
                d[c] = pd.to_datetime(d[c]).dt.strftime("%Y-%m-%d")
    org["origin"] = pd.to_datetime(org.origin).dt.strftime("%Y-%m-%d")

    bt, ho, live = rev[rev.purpose == "backtest"], rev[rev.purpose == "holdout"], rev[rev.purpose == "live"]

    # ---- calibrated ranges: notebook 04's method (quantiles of the 208 backtest log errors), split by festival week as an option
    cal = {"all": quantiles(bt.log_err), "fest": quantiles(bt.log_err[bt.festival_week]), "other": quantiles(bt.log_err[~bt.festival_week])}
    tot = org[org.purpose == "backtest"].total_log_err.to_numpy()
    cal["total"] = quantiles(tot)

    def coverage(d: pd.DataFrame, split: bool) -> int:
        n = 0
        for _, r in d.iterrows():
            q = cal["fest" if r.festival_week else "other"] if split else cal["all"]
            n += r.forecast * math.exp(q["q10"]) <= r.actual <= r.forecast * math.exp(q["q90"])
        return int(n)

    checks: list[dict] = []

    def check(name: str, ok, detail="") -> None:
        checks.append({"check": name, "passed": bool(ok), "detail": str(detail)})
        print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))

    r_sel, d_sel = sel["revenue"], sel["demand"]
    ets_test = next(s for s in r_sel["steps"] if s["model"] == "ETS")["tests"][0]
    pro_test = next(s for s in d_sel["steps"] if s["model"] == "Prophet")["tests"][0]
    check("selection names match the models this page shows", r_sel["chosen"] == "ETS" and r_sel["bar"] == "same week last year"
          and d_sel["chosen"] == "Prophet" and d_sel["bar"] == "last 4 same weekdays", f"{r_sel['chosen']} / {d_sel['chosen']}")
    check("backtest ETS and bar WAPE match selection.json", abs(wape(bt.forecast, bt.actual) - ets_test["wape"]) < 1e-12
          and abs(wape(bt.bar_forecast, bt.actual) - ets_test["wape_against"]) < 1e-12,
          f"{wape(bt.forecast, bt.actual):.4%} vs {wape(bt.bar_forecast, bt.actual):.4%}")
    obt = org[org.purpose == "backtest"]
    check("ETS beats the bar in 15 of 16 origins, as published", int(obt.model_wins.sum()) == ets_test["wins"] == 15 and len(obt) == 16
          and int(obt.backtest_wins_so_far.iloc[-1]) == 15, f"{int(obt.model_wins.sum())} of {len(obt)}")
    pub = scores[(scores.model == "ETS") & (scores.slice == "origin")].set_index("slice_value").wape
    gap = max(abs(pub[str(i)] - w) for i, w in zip(obt.origin_id, obt.wape))
    check("per-origin WAPE ties to revenue_model_scores.csv", gap < 1e-12, f"max gap {gap:.1e}")
    check("208 backtest weeks, 26 of them festival weeks", len(bt) == 208 and int(bt.festival_week.sum()) == 26, f"{len(bt)} / {int(bt.festival_week.sum())}")
    lo, hi = math.exp(cal["all"]["q10"]) - 1, math.exp(cal["all"]["q90"]) - 1
    check("calibrated 80% range is forecast -7.6% to +6.5% (notebook 04)", round(lo, 3) == -.076 and round(hi, 3) == .065, f"{lo:+.2%} to {hi:+.2%}")
    hw, hbw = wape(ho.forecast, ho.actual), wape(ho.bar_forecast, ho.actual)
    cov_pooled, cov_split = coverage(ho, False), coverage(ho, True)
    check("holdout: ETS 4.9%, bar 7.3%, calibrated 80% range held in 11 of 13 weeks", len(ho) == 13 and round(hw, 3) == .049
          and round(hbw, 3) == .073 and cov_pooled == 11, f"{hw:.2%} / {hbw:.2%} / {cov_pooled} of 13")
    check("live window: 13 weeks from 30 Nov 2026, no actuals, 84 planned store-days a week",
          len(live) == 13 and live.week_start.iloc[0] == ORIGIN and live.actual.isna().all()
          and (weeks.set_index("week_start").loc[live.week_start, "planned_store_days"] == 84).all())
    mart_total = con.execute("SELECT sum(net_sales) FROM weekly_company").fetchall()[0][0]
    check("weekly history ties to the company mart", abs(weeks.net_sales.sum() - mart_total) < 1, f"Rs {weeks.net_sales.sum():,.0f}")
    h13 = weeks[(weeks.week_start >= "2026-08-31") & (weeks.week_start <= "2026-11-23")].net_sales.sum()
    check("store shares sum to 1 and tie to the last 13 weeks of revenue", abs(stores.share.sum() - 1) < 1e-12
          and abs(stores.net_sales.sum() - h13) < 1, f"Rs {stores.net_sales.sum():,.0f} vs Rs {h13:,.0f}")
    check("store demand: 12 stores x 8 categories x 28 days", len(dlive) == 2688 and len(pairs) == 96 and dlive.groupby(["store_id", "category"]).size().eq(28).all())
    pw, pbw = pairs.abs_err.sum() / pairs.bt_actual.sum(), pairs.bar_abs_err.sum() / pairs.bt_actual.sum()
    check("per-pair demand WAPE recombines to the published Prophet and bar WAPE", abs(pw - pro_test["wape"]) < 1e-9
          and abs(pbw - pro_test["wape_against"]) < 1e-9, f"{pw:.4%} vs {pbw:.4%}")
    check("demand history: 56 days for every pair", dhist.groupby(["store_id", "category"]).size().eq(56).all() and len(dhist) == 96 * 56)

    # ---- payload
    r = lambda x, n=0: round(float(x), n) if n else int(round(float(x)))
    payload = {
        "origin": ORIGIN,
        "weeks": [{"w": w.week_start, "s": None if pd.isna(w.net_sales) else r(w.net_sales), "fest": w.festival if isinstance(w.festival, str) else None,
                   "fw": bool(w.festival_week), "hold": bool(w.in_holdout)} for w in weeks.itertuples()],
        "live": [{"w": x.week_start, "f": r(x.forecast), "bar": r(x.bar_forecast), "fest": x.festival if isinstance(x.festival, str) else None,
                  "fw": bool(x.festival_week)} for x in live.itertuples()],
        "origins": [{"id": int(o.origin_id), "purpose": o.purpose, "origin": o.origin, "wape": r(o.wape, 6), "barWape": r(o.bar_wape, 6),
                     "win": bool(o.model_wins), "totErr": r(o.total_log_err, 6),
                     "rows": [{"w": x.week_start, "f": r(x.forecast), "bar": r(x.bar_forecast), "a": r(x.actual), "fest": x.festival if isinstance(x.festival, str) else None}
                              for x in rev[rev.origin_id == o.origin_id].itertuples()]} for o in org.itertuples()],
        "cal": cal,  # full precision: the page's ranges must tie to the build
        "errs": {"all": sorted(round(float(e), 6) for e in bt.log_err), "fest": sorted(round(float(e), 6) for e in bt.log_err[bt.festival_week]),
                 "other": sorted(round(float(e), 6) for e in bt.log_err[~bt.festival_week])},
        "stores": [{"id": s.store_id, "share": round(float(s.share), 6), "perDay": r(s.sales_per_day)} for s in stores.itertuples()],
        "scores": {"btWape": round(ets_test["wape"], 6), "btBarWape": round(ets_test["wape_against"], 6), "wins": ets_test["wins"], "origins": ets_test["origins"],
                   "hoWape": round(hw, 6), "hoBarWape": round(hbw, 6), "hoCover": cov_pooled, "hoCoverSplit": cov_split,
                   "dWape": round(pro_test["wape"], 6), "dBarWape": round(pro_test["wape_against"], 6), "dWins": pro_test["wins"], "dOrigins": pro_test["origins"]},
        "pairs": [{"s": p.store_id, "c": p.category, "n": r(p.next28), "b": r(p.bar_next28), "l": r(p.last28), "w": round(float(p.bt_wape), 4),
                   "bw": round(float(p.bt_bar_wape), 4)} for p in pairs.itertuples()],
        "dlive": {f"{s}|{c}": {"f": [round(float(v), 1) for v in g.forecast], "b": [round(float(v), 1) for v in g.bar_forecast]}
                  for (s, c), g in dlive.groupby(["store_id", "category"], sort=True)},
        "dhist": {f"{s}|{c}": [None if pd.isna(v) else round(float(v), 1) for v in g.demand_units] for (s, c), g in dhist.groupby(["store_id", "category"], sort=True)},
        "dhistStart": dhist.date.min(),
    }

    def finite(o) -> bool:
        if isinstance(o, dict):
            return all(finite(v) for v in o.values())
        if isinstance(o, list):
            return all(finite(v) for v in o)
        return not isinstance(o, float) or math.isfinite(o)
    nulls_ok = all(w["s"] is not None for w in payload["weeks"] if w["w"] < ORIGIN) and all(v is not None for h in payload["dhist"].values() for v in h)
    check("payload: every number finite, no gaps in history", finite(payload) and nulls_ok)

    # headline numbers (also recomputed in the page; the browser check compares them)
    plan = live.forecast.sum()
    head = {"plan_13w": plan, "plan_lo80": plan * math.exp(cal["total"]["q10"]), "plan_hi80": plan * math.exp(cal["total"]["q90"]),
            "bar_13w": live.bar_forecast.sum(), "units_28d": pairs.next28.sum(), "units_bar_28d": pairs.bar_next28.sum(),
            "holdout_cover_split": cov_split}
    print("\nheadline:", json.dumps({k: round(float(v), 2) for k, v in head.items()}))
    print("total log-error quantiles (16 origins):", {k: f"{math.exp(v) - 1:+.2%}" for k, v in cal["total"].items()})
    print("festival-week 80% range:", f"{math.exp(cal['fest']['q10']) - 1:+.1%} to {math.exp(cal['fest']['q90']) - 1:+.1%}",
          "| other weeks:", f"{math.exp(cal['other']['q10']) - 1:+.1%} to {math.exp(cal['other']['q90']) - 1:+.1%}")
    print(f"holdout calibrated 80% coverage: pooled {cov_pooled} of 13, festival split {cov_split} of 13")

    failed = [c for c in checks if not c["passed"]]
    payload["nChecks"] = len(checks)
    DASH.mkdir(exist_ok=True)
    (DASH / "checks.json").write_text(json.dumps({"passed": len(checks) - len(failed), "total": len(checks), "checks": checks,
                                                  "headline": {k: round(float(v), 2) for k, v in head.items()}}, indent=2) + "\n")
    if failed:
        print(f"\n{len(failed)} check(s) failed; page not written", file=sys.stderr)
        sys.exit(1)

    b64 = lambda p: base64.b64encode(p.read_bytes()).decode()
    fonts = "".join(
        f"@font-face{{font-family:'{fam}';font-style:normal;font-display:swap;font-weight:{w};src:url(data:font/woff2;base64,{b64(VENDOR / 'fonts' / f'{stem}-latin-{w}-normal.woff2')}) format('woff2')}}"
        for fam, stem, ws in [("Space Grotesk", "space-grotesk", (400, 500, 700)), ("Inter Tight", "inter-tight", (400, 500, 600))] for w in ws)
    html = (DASH / "template.html").read_text()
    html = (html.replace("/*__FONTS__*/", fonts)
                .replace("/*__ECHARTS__*/", (VENDOR / "echarts-6.1.0.common.min.js").read_text())
                .replace("/*__DATA__*/null", json.dumps(payload, separators=(",", ":"))))
    OUT.write_text(html)
    print(f"\n{len(checks)}/{len(checks)} checks passed; wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
