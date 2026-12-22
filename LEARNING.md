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
