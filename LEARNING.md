# Learning log: Revenue and Demand Forecasting

What I built each day, the concepts behind it, and the interview questions it prepares me for.

## Day 1 (Mon 21 Dec 2026): problem, data, cleaning and forecast design

### What I did
- Split "forecast the business" into two forecasts, because finance (company revenue, 13 weeks) and supply (store-category units,
  28 days) make different decisions and pay for different mistakes.
- Built a seeded generator for a 12-store grocery chain: 855,030 POS rows, a till control total, a stock-out log, offers, closures and
  festivals, plus an answer key for true demand.
- Wrote the cleaning pipeline: 24 logged rules, 12 checks, all 13,363 store-days tied to the till.
- Repaired demand hidden by empty shelves and scored the repair against the answer key.
- Wrote the backtest rules before fitting anything.

### Key concepts
- **Censored demand.** Sales = min(demand, stock). On a sold-out day you only know demand was at least what you sold. Training on sales
  creates a loop: forecast low, order low, sell out, record low sales, forecast low again.
- **Unconstraining by hour.** If 60 units sold before the shelf emptied, and shops normally do 75% of the day's trade by that hour,
  demand was about 60 / 0.75 = 80. When the shelf empties very early the divisor is tiny and the result is noisy, so below 30% I use
  the same weekday over the previous 8 weeks.
- **The easy fix is biased.** Dropping sold-out days looks safe, but shelves empty on busy days, so dropping them removes the busiest
  days from training.
- **Missing is not zero.** Closed, empty shelf, lost file and no buyers all look the same in a feed that only records sales. A full
  store x item x day spine is what makes them visible.
- **Control totals find missing data.** The POS cannot tell you a file is missing. The till report can.
- **Ratio tests find unit errors.** Price per unit divided by list price should be near 1. A value near 100 is paise; near 0.001 is
  grams. The rule needs no store or date list, so it catches the next case too.
- **Moving festivals.** Diwali moved from 20 Oct (2025) to 8 Nov (2026). Any method that repeats the calendar puts the peak in the wrong
  week, so festivals must be inputs based on days to the festival.
- **Leakage in inputs, not only in targets.** Offers are agreed 30 to 59 days ahead. A backtest that uses the final offer calendar 13
  weeks out knows things no planner knew. Each offer carries a `known_from` date for this reason.

### Interview Q&A

**Q: What is the first thing you check before building a demand forecast?**
A: Whether the target is demand at all. Sales are capped by stock. Here sales understated true demand by 1.3% overall, but by 2.6% in the
week before Diwali, which is when under-ordering costs most. An average can look harmless while the error sits in the worst week.

**Q: How do you estimate demand on a day the item sold out?**
A: I find what time it sold out and what share of a normal day's trade is done by then, and divide. If it sold out too early for that to
be stable, I use recent same-weekday history. On the days repaired by the hour, sales were 15.0% below true demand and the repaired
figure was within 0.1% in total. That is on synthetic data whose hourly pattern matches my assumption, so I would expect worse live and
would check it on days with no stock-out by hiding the afternoon and predicting it.

**Q: Why not use a plain train/test split?**
A: One split tests one season. If the test weeks hold Diwali, the result says little about March. A rolling origin repeats the forecast
from many dates, so I get an average error, its spread, and how error grows with horizon. A random split is worse: it trains on the
future.

**Q: Why WAPE and not MAPE?**
A: MAPE divides by each actual, so near-zero days explode it, and it favours forecasts that are too low. WAPE divides total error by
total actual, so it reads as "units wrong per 100 sold". I report bias next to it, because WAPE does not show direction.

**Q: Why start with a seasonal naive?**
A: It is free, everyone understands it, and many complex models fail to beat it. If Prophet only wins by less than the difference between
backtest windows, I cannot justify maintaining it.

**Q: What is data leakage in a forecast with promotions?**
A: Using a promotion before it was agreed. For a 13-week forecast, today's plan has no offers yet for 5 of the 13 weeks. So
the backtest may use only the offers known on each forecast date.

**Q: Why synthetic data?**
A: To test the stock-out repair I need the true demand behind an empty shelf, which no shop records. The cost is that the size of
effects comes from my assumptions, so I claim the method works, not that the rupee figures describe a real company.

## Day 2 (Tue 22 Dec 2026): exploratory analysis

### What I did
- Fenced off the final 13 weeks before looking at anything, so no model choice can be tuned on the holdout.
- Split growth into like-for-like stores, the refitted store, the store with a new competitor, and new stores, using rolling 13-week
  sums and `lag(..., 52)` window functions in DuckDB.
- Decomposed weekly sales per store-day into trend, one fixed yearly shape and a remainder, and measured where the remainder sits.
- Ran one regression per category (weekday, payday week, offers, festival weeks, store x quarter effects) with standard errors
  clustered by date, and scored the payday estimates against the generator.
- Built a festival event study, measured offer lift, elasticity and the week-after dip, a new-store ramp curve and a "noise ladder"
  of naive-forecast error by level of detail.
- Turned every finding into a change in the forecast plan.

### Key concepts
- **Holdout discipline applies to EDA too.** Looking at the test period while choosing features is leakage, even with no model fitted.
- **Like-for-like (same-store) growth.** Only stores trading in both periods, with no refit or one-off shock. Total growth of +18.8%
  was mostly new stores (11.5 pts); like-for-like was +8.0% at the end of training.
- **Model the rate, not the total.** Revenue per store-day times planned store-days keeps openings out of the trend.
- **A fixed yearly season averages moving events.** It spreads Diwali over the weeks it fell in across years, so it is wrong every
  year. 72% of its squared error sat in the 31% of weeks when festivals move.
- **Fixed effects.** Store x quarter dummies absorb trend, openings and shocks, so the weekday and payday terms are measured within the
  same store and quarter.
- **Clustered standard errors.** All stores share a day's weather and news, so 12 store-rows from one date are not 12 independent
  observations. Clustering by date widens the intervals honestly.
- **Event study.** Line up every occurrence of an event on "days from the event" and compare with a baseline taken well before it.
- **Identification and pooling.** With only four discount depths, slope (elasticity) and intercept (display effect) trade off. Sharing
  the intercept across categories cut the elasticity error from 0.44 to 0.13.
- **Pantry loading.** Promotions on storable goods borrow from the following week (-9.6%), so gross lift overstates incremental sales.
- **Aggregation reduces noise.** The same naive method has 17.5% WAPE at store-category-day and 6.5% for company revenue per week.

### Interview Q&A

**Q: Total sales grew 19%. Is the business doing well?**
A: I would split it first. Here 11.5 of the 18.8 points came from stores opened in the last three years, like-for-like stores added
4.7 points, and one store fell 11.5% after a competitor opened. Like-for-like growth slowed from a peak of 12.7% to 8%. That is a
healthy but slowing core, and the headline mostly reflects openings.

**Q: Why not just let the model learn yearly seasonality?**
A: Because the biggest events move. A yearly seasonal term learns the average of the years, so the Diwali peak lands partly in the
wrong week every year. I measured it: 72% of a fixed yearly shape's squared error was in March-April and October-November, the months
where Ugadi, Eid, Dussehra and Diwali move. Days-to-festival features follow the real dates.

**Q: How did you measure the payday effect?**
A: A log-demand regression per category with weekday, offers, festival weeks and store x quarter fixed effects, errors clustered by
date. Staples came out at +24% (95% interval 22.8% to 25.3%) and fresh categories at about 1%. The generator's true value was 28%
for Staples; my flag covered days 1 to 7 while the true effect runs at reduced strength to day 10, so the estimate is biased down. The
lesson is that a mis-specified event window leaks part of the effect into the baseline.

**Q: Your elasticity estimates were poor at first. What happened?**
A: Each category had only four discount depths, from 10% to 25%. The fit has to find both the display effect (being on offer at all)
and the slope, and over such a narrow range they trade off, so Staples came out at 0.74 against a true 1.6. I pooled the display
effect across categories, which gave 32 points for the intercept, and the average error fell from 0.44 to 0.13. In practice I would
also vary depth more deliberately, because no estimator can fix data that has little variation.

**Q: What is pantry loading and why does a forecaster care?**
A: Shoppers stock up on storable goods during an offer and buy less afterwards. Here storable categories ran 9.6% below normal in the
week after an offer while perishables did not dip. A model without an "offer just ended" term over-forecasts that week, and an ROI
calculation that ignores it overstates what the offer earned.

**Q: Why report demand accuracy at several levels?**
A: The supply forecast is used per store, category and day, the noisiest level: a naive forecast already misses by 17.5% there against
6.5% for the weekly company total. Reporting both stops a reader comparing a store-day error with a company-week error and concluding
one model is worse.

## Day 3 (Wed 23 Dec 2026): SQL deep-dive

### What I did
- Wrote the backtest plan as SQL: a small spec table expanded into 16 revenue and 18 demand origins with `generate_series` in a
  `LATERAL` join, plus holdout and live origins so the models can use one table for everything.
- Built a weekly revenue panel (sales per store-day, planned store-days, payday days, weeks from Diwali) and a daily demand panel with
  rolling windows (last 4 same weekdays, 28-day sums).
- Built point-in-time feature tables: one row per forecast, every input as it stood on the origin, picked with `ASOF JOIN`.
- Filtered offers by the date they were agreed, and measured how much a careless backtest would leak.
- Scored two spreadsheet baselines for each forecast with `GROUPING SETS`, overall and by horizon, festival, category and origin.
- Wrote 13 checks as a SQL table; the build exports nothing if one fails.

### Key concepts
- **Origin.** The moment a forecast is made. Everything a backtest forecast uses must be dated before it; the test is "could a planner
  have had this number on that Monday morning?"
- **Point-in-time (as-of) join.** For each origin, take the latest row strictly before it. DuckDB's `ASOF JOIN ... ON o.origin >
  l.week_start` does this in one line; without it you write a correlated subquery or a `max(date) < origin` self-join.
- **Leakage through inputs.** The target was fine; the danger was the offer calendar. 47% of the offer days in the final calendar had
  not been agreed on the origin of the forecast that would use them.
- **Planned vs unplanned.** Store openings and stock-takes are known ahead; floods are not. Only the first kind may enter the forecast,
  so the 10 store-days lost to floods, strikes and a power failure stay as honest error.
- **Seasonal naive vs recent mean.** Same week last year carries the season; the last 4 weeks carry the level. For a 13-week company
  forecast the season matters more; for a 28-day store forecast the level does, and one day a year ago adds its own noise.
- **Noise between backtest windows.** WAPE of the same method ran from 2.7% to 9.6% across origins. A difference smaller than that
  spread is not evidence, so the decision rule uses a sign test across origins as well as the average.
- **GROUPING SETS.** One aggregation that returns several group-bys at once (overall, by horizon, by festival week, by origin);
  `GROUPING()` tells you which set a row belongs to.
- **Checks as data.** A `checks` table of (id, name, passed, detail) is easy to print, export to JSON and fail on, and it documents
  what was verified.

### Interview Q&A

**Q: How do you stop leakage in a time-series backtest?**
A: I build one row per forecast with every input as it stood on the origin, and I check it. Here each row stores the date its level,
last-year value and offer information came from, and 13 SQL checks fail the build if any of those dates is on or after the origin. The
biggest leak was not the target but the promotions calendar: a backtest using the final calendar would have known 2,798 of 5,981 offer
days (47%) that were not yet agreed.

**Q: What does an ASOF join do and when would you use it?**
A: It joins each row to the most recent row on the other side that satisfies an inequality, usually "latest before this time". I used it
to attach the level as of each forecast date, and the last 4 same-weekday mean as of each origin per store, category and weekday. Other
uses: the exchange rate in force at a transaction, the price list valid on an order date, a customer's tier when they bought.

**Q: How did you decide what baseline a model must beat?**
A: I scored two simple baselines on the same backtest windows. For revenue the seasonal naive stayed the bar at 5.7% WAPE. For store
demand the mean of the last 4 same weekdays beat the seasonal naive, 14.4% against 17.1%, in 17 of 18 origins, so it became the bar.
Choosing a weak baseline makes any model look good.

**Q: Your Diwali-aligned baseline improved WAPE from 5.7% to 5.4%. Is it better?**
A: Not proven. It only changes forecasts in the weeks around Diwali, so it differs from the plain version in 5 of 16 origins: better in
4, worse in 1, sign test p = 0.19. In festival weeks it is clearly closer (8.4% against 10.0%), which tells me festival alignment is
worth having in the model, but the overall gain is smaller than the 2.6-point spread between origins.

**Q: Why count planned store-days instead of actual store-days?**
A: Because the forecast is made before the week happens. Openings and stock-takes are in the plan; a flood is not. Using actual
store-days would give the backtest knowledge of closures nobody could have predicted and make it look better than it will be live.

**Q: What would you put in a SQL test suite for a feature pipeline?**
A: Row counts against what the grain implies, uniqueness of the key, every input dated before its origin, no test window touching the
holdout, and reconciliation to a known total (here planned minus actual store-days equals the unplanned closures, 10 days). I keep the
checks as a table so they can be printed, exported and used to stop the build.

## Day 4 (Thu 24 Dec 2026): models and validation

### What I did
- Wrote the model specifications and the decision rule into the forecast plan and committed them before fitting anything.
- Fitted ETS and Prophet on every origin (backtest, holdout and live): 36 revenue fits (13 weeks ahead) and 1,960 store-category demand fits (28 days ahead),
  in parallel, with inputs read only from the point-in-time tables.
- Scored all models in DuckDB SQL (`sql/07_model_scores.sql`): WAPE, bias, error relative to the bar, range coverage and pinball
  loss with `GROUPING SETS`, plus a head-to-head table of origins won and lost.
- Applied the rule in code: ETS for revenue (4.82% vs 5.75%, 15 of 16 origins), Prophet for demand (11.4% vs 14.4%, 18 of 18).
- Found the model ranges too narrow (ETS 80% range held in 65% of weeks) and sized the range from backtest errors instead.
- Scored the holdout once: ETS 4.9% vs 7.3% for revenue, Prophet 11.1% vs 15.3% for demand.

### Key concepts
- **Pre-registration.** Writing the model settings and the winning rule down before seeing scores stops the results from choosing
  the rules. Without it, it is too easy to find a reason to drop Prophet's bad first origin, or to report only the festival weeks.
- **Rolling-origin backtest.** Refit at each origin on everything before it, forecast the next horizon, repeat. It tests the
  process you will run every month, and gives one score per origin, so you can see how much scores move between windows.
- **Sign test across origins.** Count the origins where model A beats model B; under "no difference" that count is binomial
  with p = 0.5. It ignores the size of each win, so one lucky origin cannot carry the result. 12 of 16 is p = 0.038.
- **Parsimony rule.** When two models tie, keep the simpler: fewer things to break, easier to explain. ETS and Prophet tied 8-8.
- **ETS.** Exponential smoothing with error, trend and season terms; "damped" bends the trend flat over the horizon. It has no
  outside inputs, so it cannot know Diwali moved or that this week has payday in it.
- **Prophet.** A regression on trend, Fourier terms for the yearly shape, holiday windows and extra inputs. Good when known-ahead
  inputs drive the series; it needs enough history to separate the yearly shape from festivals.
- **Interval coverage.** The share of actuals inside the stated range. A model's own range assumes the model is right; backtest
  errors include the model being wrong. Split-conformal: take the quantiles of past forecast errors and put them around the new forecast.
- **Pinball (quantile) loss.** Scores a quantile forecast: misses above the 90th percentile cost 0.9 per unit, misses below it 0.1.
  Averaging it over several quantiles scores the whole range, not just its centre.
- **Spending the holdout.** Once you have looked at the holdout, it is no longer a clean test for anything you change because of it.

### Interview Q&A

**Q: How did you choose between ETS and Prophet for revenue?**
A: On a rule I committed before fitting: beat the seasonal naive on WAPE and in at least 12 of 16 origins, and beat any simpler model
that passed the same way. Both beat the naive (ETS in 15 of 16, Prophet in 12). Against each other they split 8-8 and the mean gap was
0.05 points with a 2.0-point spread, so the simpler ETS won. I'd re-test Prophet as history grows: it was ahead from 120 weeks on.

**Q: Prophet scored badly on the first origin. Why not drop that origin?**
A: Because I would only be dropping it after seeing it hurt Prophet. The origin is a real situation: a model fitted on exactly two years.
Prophet even warns that its yearly shape is under-identified there. The honest statement is "Prophet needs more than two years of
weekly data here", not a better average.

**Q: Why did Prophet win so clearly for store demand but not for company revenue?**
A: At store-category-day level, festivals, payday and offers move demand a lot and are known in advance, and the 28-day horizon sees
the whole offer calendar. Prophet uses all of that; the bar and ETS cannot. It won in all 18 origins and all 8 categories, most in
Snacks & Sweets and Staples. At company level, errors average out and weeks 10 to 13 have no agreed offers, so the inputs add less.

**Q: Your ETS model gave an 80% interval. How do you know if it is right?**
A: I counted: across 208 backtest weeks, 65% of actuals fell inside it. That is too narrow, because the model's range assumes the model
is correct. I replaced it with a range built from the backtest errors (the 10th and 90th percentiles of log error), then tested that on
the holdout: it held in 11 of 13 weeks.

**Q: What was the biggest miss on the holdout, and what would you do about it?**
A: The Diwali build-up week of 2 Nov 2026: ETS was 25.7% low, above its 95% range, and that one week was 57% of the 13-week error.
ETS has no festival input. In production I'd flag festival weeks for a planner override now, and test an ETS with a festival
adjustment on the backtest only, since the holdout has been seen and would flatter it.

**Q: What is WAPE and why use it instead of MAPE?**
A: Total absolute error divided by total actual. It weights each period by its size, so small stores and near-zero days cannot dominate,
and it reads as "percent of volume we got wrong". MAPE explodes on small actuals. I report bias next to it, because errors that cancel
in WAPE terms can still be a steady overshoot.

**Q: How do you keep 2,000 model fits reproducible?**
A: Fixed seeds for Prophet's fit and its simulated paths, single-threaded DuckDB, sorted outputs, and a rerun that must produce the
same files. The fits run in parallel per origin, but each origin's result does not depend on the others, so the order does not matter.

## Day 5 (Fri 25 Dec 2026): the planning dashboard

### What I did
- Wrote `sql/08_dashboard.sql`: one table per thing the page shows, read from the day-4 forecasts, with window functions for the
  running count of origins won, ranks and store shares.
- Built the page in `src/dashboard.py` from a template: 14 tie-out checks first (scores against `selection.json`, the holdout
  numbers in the README, history against the company mart, store shares against weekly revenue, demand WAPE recombined from 96
  pairs), and the HTML is only written if all pass.
- Designed a new look for this project: a dark planning cockpit with the 13-week fan chart as the hero, Space Grotesk and Inter Tight,
  ECharts 6, everything inlined into one 1.0 MB file.
- Added scenario controls (like-for-like override, store closure, range level, festival spread, cash floor), a backtest scrubber over
  all 17 forecast dates, and a store x category heat map for the 28-day demand.
- Wrote a Playwright check that compares the page's numbers with the build, drives every control and fails on JS errors or sideways
  scroll at 390 px (11 of 11 pass). It caught range edges that did not tie to the build, because the quantiles had been rounded
  to 6 decimals in the payload. Looking at the screenshots caught line labels that never drew (ECharts skips labels on a line with
  no symbol).
- Tested a festival-week range on the holdout: 9 of 13 weeks inside against 11 for the pooled range, so it stays off.

### Key concepts
- **Range of a total vs sum of ranges.** Weekly errors partly cancel over 13 weeks, so the quarter's range is narrower than 13 weekly
  ranges added up (-5.3% to +3.3% against -7.6% to +6.5% a week). Size it from errors on totals, here the 16 backtest quarters.
- **Probability of a threshold from empirical errors.** P(week below floor) = share of past log errors e with forecast x exp(e)
  below the floor. No distribution is assumed; it is only as good as the 208 errors behind it.
- **Scenario vs forecast.** A scenario is a planner's override on top of the model, shown as such. The model is not refitted, and
  the range is scaled with the override rather than recomputed, which assumes the override does not change how wrong the model is.
- **Conditional calibration.** A range can be right on average and wrong for a subgroup. Splitting by subgroup only helps if the
  subgroup is alike: "festival weeks" mixes Diwali (ETS far too low) with Ganesh Chaturthi (ETS slightly high).
- **Build-as-test.** The page is an output of the pipeline, so it gets checks like any other output: numbers tie to their source
  before writing, and a browser test checks what a user sees after.
- **In-sample flattery.** For backtest windows, the calibrated range was sized from errors that include that window, so its
  coverage there is optimistic. The holdout is the fair test; the page says so.

### Interview Q&A
**Q: Finance wants one number and a range for the quarter. How did you build the range?**
A: From backtest errors on 13-week totals, not by adding weekly ranges. Over 16 backtest quarters the total's log error ran from -5.3%
to +3.3% (10th to 90th percentile), so the plan is Rs 19.40 cr with an 80% range of Rs 18.38 to 20.03 cr. I'd tell them the edges
come from 16 quarters and are rough, and that the range assumes no festival as big as Diwali falls in the window.

**Q: You added a "festival weeks get their own spread" option. Why is it off by default?**
A: Because it did worse. The 26 festival-week errors are skewed upward, so the range for those weeks was -0.8% to +32.7%. On the
holdout that missed Ganesh Chaturthi and Dussehra, where ETS was a little high, and held in 9 of 13 weeks against 11 for the
pooled range. The option was added after the holdout had been seen, so the holdout can reject it but not pick it.

**Q: How do you make sure a dashboard shows the same numbers as the analysis?**
A: Two layers. Before writing the page, the build recomputes the published scores and checks them against the saved results; if any
differ, no page. After, a headless browser reads the numbers the page itself computes with no scenario set and compares them with
the build's headline. That second check caught a rounding I had introduced in the data payload.

**Q: Why would the store-demand forecast be 5.9% below the last four weeks?**
A: The last four weeks (2 to 29 Nov) contained Diwali. A "last 4 same weekdays" rule repeats them; Prophet has the festival calendar
and knows it is over, so it cuts Snacks & Sweets by 17.8% and Beverages by 13.0%. Prophet beat the rule on the backtest in 84 of 96
store-category pairs, so I trust the cut, and I'd still check the biggest cuts with the store managers.

**Q: What does the cash-floor slider actually compute?**
A: For each week, the share of the 208 backtest log errors that would put the actual below the floor, given that week's forecast.
It is an empirical probability with no distribution assumed. At a Rs 135 L floor, the weeks of 7 and 14 Dec, 18 Jan and 8 and 15 Feb
are above a 1-in-10 chance.

**Q: What would you change if this went to real planners?**
A: Feed it from the scheduled pipeline rather than a static build, add demand ranges once they are backtested, let a planner save a
named scenario, and record every override next to the actual so we can score the planners against the model.

## Day 6 (Sat 26 Dec 2026): rupee impact and recommendations

### What I did
- Wrote `sql/09_impact.sql`: category prices and a year of demand (tied to the company mart, Rs 75.12 cr), every scored demand
  forecast with its price, 13-week totals per forecast date for each revenue method, the live plans, Diwali weeks and the live orders.
- Wrote `src/impact.py`. For each demand method and category it finds, by root-finding, the order multiplier that serves exactly 97%
  of backtest demand, then measures the spare stock that buys. The same buffers go unchanged onto the holdout. Spare perishables are
  partly written off and spare storables are carried; margin, write-off, carrying cost and cost of funds are named assumptions with
  low / base / high values.
- Put a measured interval on the saving by resampling the 18 backtest origins 1,000 times and re-sizing the buffers in every draw,
  and reported it separately from the assumption range. 15 tie-out checks run before anything is written.
- Sized Finance's cash buffer from the 16 backtest quarters of each revenue method, and found the model does not earn a smaller one.
- Built notebook 06 with five charts and wrote `reports/recommendations.md` (five actions with owners), plus the portfolio case study.

### Key concepts
- **Compare forecasts at a matched service level.** WAPE does not cost anything. Fix what the business promises (97% of customers
  served) and ask how much stock each forecast needs to keep it. Here: 10.1% spare stock for Prophet, 16.4% for the 4-weekday rule,
  21.2% for a copy of last year.
- **Safety stock is the price of forecast error.** The buffer is sized from the error distribution, so a narrower error buys the same
  service with less stock. The trade-off curve (fill rate against spare stock) moves as a whole; there is no service level where the
  worse forecast is cheaper.
- **Fit on the backtest, test on the holdout.** Backtest fill rates are exactly 97% by construction, so they prove nothing. The holdout,
  with the buffers unchanged, does: Prophet 97.0%, the rule 95.4%.
- **Measured vs assumed uncertainty.** The bootstrap over origins says how sure we are about the spare stock (Rs 26.4 to 44.5 lakh at
  base). The assumption box says how much the rupees depend on things we did not measure (Rs 20.2 to 53.4 lakh). Mixing them hides
  which one to work on; here it is the write-off share, which a pilot can measure.
- **Resample whole windows, and refit what was fitted.** Errors inside one backtest window are correlated, so the unit of the bootstrap
  is the origin, and the buffers are re-sized inside each draw because they were sized on the data.
- **Accuracy at one grain is not accuracy at another.** ETS beats a copy of last year on weeks, but weekly errors cancel over a
  quarter and the two are close on 13-week totals, which is what the cash buffer depends on.
- **Exposure vs saving.** "The old rule would buy Rs 75 lakh more stock this month" assumes the model is right. It is a reason to
  review orders, not money banked.

### Interview Q&A
**Q: Leadership asks what the forecast is worth. How do you answer in rupees, not WAPE?**
A: I put it into the decision it feeds. Stores order the forecast plus a buffer, so I sized each method's buffers to serve the same 97%
of demand on the backtest and measured the stock nobody wanted: 10.1% of demand for Prophet against 16.4% for the best simple rule.
Valued at 20% margin with half of spare perishables thrown away, that is Rs 35.9 lakh a year, and Rs 82.2 lakh against what the chain
does today, copying last year. I give the assumption range next to it (Rs 20 to 53 lakh) and say which assumption drives it.

**Q: Why not just compare the cost of the point forecasts?**
A: Because nobody orders the point forecast. A method that is biased low looks cheap on spare stock and expensive on lost sales, and
the comparison then depends on how you price a lost sale. Matching the fill rate removes that choice: every method delivers the
same service and the only difference is the stock it needs.

**Q: How did you get an interval on the saving?**
A: By resampling the 18 backtest windows with replacement, 1,000 times, and re-sizing the buffers in every draw, since they were fitted
on the same data. That gives Rs 26.4 to 44.5 lakh at base assumptions. I kept that separate from the assumptions, because the two
answer different questions: one is "is the forecast really better", the other is "what is a spare loaf worth".

**Q: Your saving is almost all perishables. Is that suspicious?**
A: It is what the cost structure says. A spare loaf is thrown away; a spare packet of rice sits on the shelf for a few days at a 20%
yearly carrying cost. So 99.5% of the Rs 35.9 lakh is Dairy, Fruits & Vegetables and Bakery, and the rollout should start there. The
storables still gain service, but in rupees they do not justify the change on their own.

**Q: Did the revenue forecast save Finance money?**
A: No, and I said so. On weeks ETS is clearly better, but on 13-week totals its average miss is 2.9% against 3.1% for a copy of last year, and its
worst quarters are slightly worse, so the 1-in-10 buffer is Rs 1.02 cr against Rs 0.83 cr. With 16 quarters the gap could be anywhere
from -Rs 58 lakh to +Rs 40 lakh. I recommended ETS for the weekly cash profile and an unchanged buffer, and no cash saving in the case.

**Q: What would you do before rolling this out?**
A: A matched-store pilot: six stores on the new orders, six on the rule, eight weeks, with waste and stock-outs logged. The write-off
share is the assumption that moves the answer most, and the stores do not record it today. A pilot turns it into a measurement.

**Q: What is the risk in the "Rs 75 lakh more stock this month" number?**
A: It assumes Prophet's December forecast is right. The rule repeats the last 28 days, which contained Diwali, and Prophet has the
festival calendar; Prophet beat the rule in 84 of 96 store-category pairs on the backtest, so I trust the direction. I would still have
store managers check the largest cuts, and I call it an exposure, not a saving.
