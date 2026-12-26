#!/usr/bin/env bash
# Rebuild everything from scratch (seed 2026).
set -euo pipefail
cd "$(dirname "$0")"
python src/generate_data.py      # data/raw + answer key in data/truth
python src/clean.py              # data/clean + data/mart; stops if a validation check fails
python src/build_features.py     # sql/01-06: backtest origins, point-in-time features, baselines; stops if a leakage check fails
python src/fit_models.py         # ETS and Prophet on every origin (about 10 minutes: ~2,000 Prophet demand fits)
python src/score_models.py       # sql/07: scores, head-to-head, decision rule -> data/models/selection.json
python src/dashboard.py           # sql/08: planning dashboard, written only if 14 tie-out checks pass
python src/screenshot_dashboard.py # headless Chromium: numbers match the build, every control works, 390 px, screenshots
python src/impact.py               # sql/09: rupee impact (replenishment at a matched fill rate, cash buffer, live exposure); 15 tie-outs
python src/build_notebooks.py
python src/run_notebooks.py
