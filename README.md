# Data Department in a Box — Safai + Hisaab + Sawaal + Batao Agents + ML

![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Tests 99/99 passing](https://img.shields.io/badge/tests-99%2F99_passing-brightgreen)
![Cost ₹0](https://img.shields.io/badge/cost-%E2%82%B90-brightgreen)
![No LLM needed](https://img.shields.io/badge/LLM-optional-lightgrey)

![Report preview](docs-report.png)

*The one-page report on the demo file. Every number below is from that
file, re-counted by the Checker.*

## Demo video

The demo video (in Sat's own voice) is not recorded yet — the link goes
here as soon as he records it. The written demo script is in
`demo-script.md`.

A team of 4 agents acts as a small Hindi-speaking shop's whole data
department, salary ₹0. The owner drops a messy sales file, the team cleans
it, analyses it, checks its own work, and delivers a clean Excel file, a
dashboard, and a one-page Hindi summary ending in one decision in rupees.
The ML piece adds next month's forecast, anomaly alerts, and which
products sell together.

**This folder is the 4 agents (Safai, Hisaab, Sawaal, Batao) plus the ML
piece: forecasting, anomaly detection, market basket, product-level
forecast.**

## What the Safai Agent does

1. **Profile first.** It reads the file and shows a health report — rows,
   columns, missing values, unknown columns — BEFORE changing anything.
2. **Clean.** It maps messy column names (Hindi, English, typos), parses
   every date and rupee amount, merges city and product spellings, removes
   exact duplicate bills, and puts missing cities in an "Unknown" bucket.
3. **Audit log.** Every single change is one row in the audit log: what,
   where, old → new, why, confidence, rows affected. Nothing is changed
   silently.

## What the Hisaab Agent does

It only reads the CLEANED data from Safai, never the raw file.

1. **Totals.** Grand total, city totals, product totals, monthly totals.
   Exact arithmetic — it cross-checks that city, product and monthly sums
   all add up to the grand total.
2. **ABC analysis.** Products ranked by PROFIT, not sales. A = top 80% of
   profit, B = next 15%, C = the rest. Every percentage sits next to its
   raw count (bills, units).
3. **Margin.** Total profit = sales − cost, margin % = profit ÷ sales,
   broken down by product and by city. Profit is counted only on rows
   where quantity and cost are known, and the report says what share of
   sales that covers. Trend, average bill and loss-making products are
   reported by name.
4. **Dead stock + sell-through.** Stock that never sold, per product and
   city, in rupees. Sell-through = sold ÷ (sold + stock).
5. **Segmentation.** Fast / slow / dead by simple rules (weeks sold).
   K-Means on sales, profit and bills is only a label — the rules are the
   truth. On the demo file it agrees with the rules on 96% of products.
6. **Reorder list.** Daily sales rate × 3 days lead time = reorder point.
   Days of stock left per product and city. "Order now" if stock finishes
   within the lead time.
7. **Returns, rankings, price changes.** Negative rows are returns:
   gross sales, returns in rupees and return rate are reported
   separately (net sales already include them). City and product
   rankings carry their share of sales. A product whose weighted
   average price moved 5% or more between the two halves of the period
   is named with before/after price and row counts (demo file: Mustard
   Oil 1l ₹180 → ₹198, +10%, on 12+13 rows). Without a cost column,
   profit is never guessed — the report says so and still gives the
   one honest sales decision.
8. **Decision lines.** Max 3 lines, each ending in a rupee value, in
   simple words. On the demo file: 10 A-products give 81% of the profit
   (₹29,903); ₹8,681 is stuck in dead stock; Sugar in Patna is out of
   stock — order 18 now, or lose ₹26 a day.

## What the Sawaal Agent does

It never trusts the Analyst's numbers. It reads the RAW file again,
applies ONLY the audit log's decisions to it, and recomputes everything
independently. It is deterministic — rules only, no ML, no guessing.

1. **Totals recomputed from raw.** Grand total, city, product and monthly
   totals, compared with the Analyst's numbers. Tolerance is ₹1 or 0.1%,
   whichever is larger — rounding only, never a real difference.
2. **Cross-checks.** City sums, product sums and monthly sums must each
   add up to the grand total. If any of them disagrees, the work is sent back.
3. **Row-count equation.** Cleaned rows = raw rows − duplicates removed −
   invalid rows removed. On the demo file: 479 − 12 − 8 − 1 = 458.
4. **Sample rows.** 10 random cleaned rows are traced back to the raw
   file, one by one, using the audit log.
5. **Amount vs qty × price.** Every row where both exist is recomputed.
   Rows that disagree by more than 1% are listed.
6. **The file's own Total row.** If the file has one, it is compared with
   the recomputed total. On the demo file the Checker catches it live:
   the file says ₹8,45,000, the real total is ₹2,51,824 — a difference of
   ₹5,93,176. This is the demo moment.
7. **The ABC claim, re-checked.** The A-group profit share is recomputed
   from scratch and compared with the Analyst's claim. Total profit and
   margin are recomputed the same way.
8. **Headline insights, re-checked.** Returns, gross sales, bill
   count and average bill are recomputed from raw and compared — the
   tenth check.
9. **The Checker loop.** On a mismatch, the Checker writes a failure note
   with the EXACT mismatch ("Your grand total is ₹2,52,824. My
   recomputation says ₹2,51,824. Difference: ₹1,000."). The Analyst fixes
   it and the Checker re-runs. Maximum 2 rounds of send-back. If it still
   fails, the report says so plainly instead of pretending everything is
   fine. When all checks pass, the Checker stamps **"Verified ✓"**.

## What the Batao Agent does

It only writes words and Excel — it never computes a number with the LLM,
and it never invents a number. All numbers come from the code.

1. **Excel workbook, 4 sheets.** Clean Data (the cleaned rows, filters
   on, plus two live-formula helper columns: Month and Profit). Dashboard
   (headline numbers as LIVE Excel formulas — `=SUM(...)`,
   `=SUMIF(...)` — never hard-coded totals, so the totals update if the
   owner changes a value; city, month and top-10 product tables; 3 charts
   as images, each with a one-line Hindi caption; monthly cells turn red
   automatically if sales dropped more than 20% from the month before).
   Audit Log (every cleaning decision, one row each). Forecast (next
   month's prediction + range + holdout MAPE/MAE + product order
   quantities — filled in only when the ML step ran; otherwise it says
   "Forecast not run yet").
2. **One-page summary, in Hindi AND in English.** Both are written from
   fixed templates first, with every number filled in by code. Both end
   with the same max 3 decision lines, then "Aakhri faisla aapka hai — ye
   ek salah hai, guarantee nahi." / "The final decision is yours — this
   is advice, not a guarantee." Both carry the privacy line: "Aapki file
   aapke laptop se bahar nahi jati." / "Your file never leaves your laptop."
3. **LLM wording, only as an upgrade.** If a `GEMINI_API_KEY` environment
   variable is set, Google Gemini (free tier, model `gemini-2.5-flash`,
   temperature 0.2) rewords the summaries more fluently. The LLM only
   writes words — after it answers, the code checks that every rupee
   amount, every percentage and both closing lines are still there,
   word for word. If anything changed, the template version is used
   instead. If there is no key, no internet, or the API call fails, the
   templates are used and everything still works — the demo never fails
   because an API failed. A **no-LLM mode** toggle (templates only, fully
   offline) is in the app and on the command line (`--no-llm`). No API
   key is ever written in the code.

## What the ML piece does

The honest rule, in every forecast output: **"A forecast is a guess
with an error bar. Any score without a time-based holdout is a lie."**

Results on the demo file, at a glance:

| Result | Demo file |
| --- | --- |
| December 2026 forecast | ₹55,419, likely range ₹44,344–₹66,495 (ARIMA — won the holdout, see below) |
| Forecast error (holdout 17–30 Nov 2026) | MAPE 49.5% (baseline 87.7%, LightGBM 62.1%), MAE ₹1,257/day |
| ARIMA(1,1,1) (`ml/arima_baseline.py`) | Now INSIDE the real forecast (`ml/forecast.py`): seasonal-naive, naive+trend, ARIMA and LightGBM all run on the same holdout, and the winner is picked by holdout MAPE. On the demo file ARIMA wins (49.5% vs LightGBM 62.1%, baseline 87.7%), so the December forecast uses ARIMA: ₹55,419, range ₹44,344–₹66,495. The old standalone run (`python ml/arima_baseline.py`, which does not fix the one-off ₹45,000 bulk-bill day first) scored 54.5% / ₹62,239 — same model, different (less cleaned) input. LightGBM itself did NOT get better (still 62.1%); the forecast improved only because the winner changed. |
| ETS (`ml/forecast.py`) | 5th candidate from 60+ days of history (it used to need 180+ days, so it never ran on the demo file). On the demo file: holdout MAPE 55.4%, MAE ₹1,284/day — beats LightGBM (62.1%) but loses to ARIMA (49.5%), so it does NOT win and the forecast still uses ARIMA. |
| Anomalies found | 12 — Sugar 1kg stock-out, ₹45,000 bulk bill (20 Sep), Durga Puja jump (22 Oct) |
| Basket pairs (10+ bills) | Rice 1kg + Atta 10kg — 11 bills, 40%; Biscuits 200g + Sugar 1kg — 11 bills, 44% |
| Product forecasts | 11 of 20 top products (e.g. Wheat Flour 5kg Patna — order 13 units, range 9–17, MAPE 27%) |
| Price experiment #1 (`ml/price_experiment.py`) | Mustard Oil 1L +10% (₹180 → ₹198) from 1 Oct: units/day 0.59 → 0.58 (−1%), revenue/day ₹106 → ₹115 (+8%). Cooking Oil 1L (no price change) units/day rose 32% in the same weeks, so the price rise may have held mustard oil back. Festival days (18) left out. Demo data is small, so this is a hint, not proof. |
| Price experiment #2 — placebo (`ml/price_experiment.py`) | Sugar 1kg, price NEVER changed (₹45 → ₹45 from 1 Oct), yet units/day fell 43% (1.23 → 0.70) while control Rice 1kg rose 56% — so the fall is NOT a price effect, and the line says so. (This also fixed a bug: the old line blamed "the price rise" for every product, even one whose price never changed.) |
| Break-even (`ml/break_even.py`) | Selling the report at ₹99 each with ₹500/month fixed cost: 6 reports a month (6 shops, one report each) cover the costs; 10 reports make ₹490 a month. The shop owner running it themselves pays ₹0, so their break-even is 0. Demo prices — put your real price and costs in. |

1. **Forecasting (`ml/forecast.py`).** The method is picked by how much
   history the file has: under 3 monthly points — no forecast, only the
   average and the words "History is too short for a forecast."; 30–60
   days — seasonal-naive + linear trend + ARIMA(1,1,1); 60–180 days —
   LightGBM (lag 1/7/14 days, rolling 7/28-day means, day of week,
   weekend, month, festival flag, price-change flag) + ARIMA + ETS, against
   the seasonal-naive baseline; 180+ days — same five candidates.
   Every candidate is scored on the same holdout and the winner is
   picked by holdout MAPE — never by training score, never by habit.
   All five scores are shown in the app, the report and the Forecast
   sheet, next to the winner. The holdout is always the most recent 14
   days (time-based split only, never random). The seasonal-naive
   baseline is always shown next to the model — if nothing beats it,
   the baseline is used and the output says so. The score is MAPE and
   MAE in rupees on the holdout, never a training score. The forecast
   is a RANGE (best guess + likely range from p10–p90 of the holdout
   residuals), never a single number. One-off bulk-bill days (one bill
   over 50% of the day and over 5× a normal day) are replaced with the
   normal weekday value before training, and the note says so. On the
   demo file: ARIMA wins the holdout (MAPE 49.5%, MAE ₹1,257/day;
   ETS 55.4%, LightGBM 62.1%, baseline 87.7%), holdout 17–30 Nov 2026; December
   2026 best guess ₹55,419, likely range ₹44,344–₹66,495. The forecast
   improved from the old ₹53,725 / 62.1% only because the winner
   changed to ARIMA — LightGBM itself did not get better.
2. **Anomaly detection (`ml/anomaly.py`).** Primary: seasonal expected
   value + z-score per (product, city, weekday). A day is flagged ONLY if
   BOTH |z| > 2.5 AND the rupee impact is big (over ₹5,000 for one
   product; over ₹5,000 or over 20% of the expected day for the whole
   shop) — small wiggles are never flagged. Secondary: Isolation Forest,
   only if the file has 90+ days, second opinion only, never the main
   alarm. Before alerting, a cause check runs in this order: stock-out?
   (Stock sheet says 0) → festival? → one big bill? → missing data? →
   no clear reason, said plainly. Every anomaly comes with a probable
   cause and an action: "Order stock" / "Watch" / "Ignore — festival" /
   "Ignore — one big bill". On the demo file it finds 12 anomalies:
   the Sugar 1kg Patna stock-out ("Stock finished — Order stock"), the
   ₹45,000 bulk bill on 20 Sep ("one big bill, not a trend"), a real
   Durga Puja jump on 22 Oct ("festival, ignore"), and honest "watch it"
   items. The Diwali mustard-oil 3x jump is NOT in the demo file (the
   generator left it to chance) — the festival cause is tested on
   synthetic data instead.
3. **Market basket (`ml/basket.py`).** Apriori on bills: "customers who
   buy X also buy Y", support + confidence shown WITH raw counts. Only
   pairs in 10+ bills count. On the demo file: Rice 1kg + Atta 10kg —
   11 bills, 40% confidence; Biscuits 200g + Sugar 1kg — 11 bills, 44%
   confidence. Decision: keep them together, run a combo offer.
4. **Product-level forecast.** The same forecast module, run per top-5
   product per city, in units: "Order X units for next month (range
   low–high). Last 2 weeks the forecast was Y% wrong." Too little
   history means "not enough data for this product", never a guess.
   On the demo file: 11 of 20 top products get a forecast (e.g. Wheat
   Flour 5kg Patna — order 13 units, range 9–17, MAPE 27%); the rest
   have under 3 months of history. Product MAPEs are high (75–100% for
   sparse products) — the range next to each number says so honestly.

Not built: LSTM (rejected, never). ARIMA and the price experiment are
built — see `ml/arima_baseline.py`, `ml/price_experiment.py` and the table above.

## The golden rule

**Never silently invent data.** A missing number stays missing — it is
excluded from totals and counted, never filled with 0 or an average.
A guessed value is marked as a guess. Anything the agent cannot
understand is flagged, not guessed.

## How to run

```bash
git clone https://github.com/satyampatelz/data-department-in-a-box.git
cd data-department-in-a-box
pip install -r requirements.txt
streamlit run app.py
```

Then upload a sales file (CSV or Excel). One click does everything:
**"Sab kuch karo"** runs Clean → Hisaab → Sawaal → ML → Report in
order, and every step stays on the screen. The separate buttons still
work if you want one step at a time. Or run the same pipeline from the
command line (no browser needed):

```bash
# Full run on the demo file, offline (no Gemini key needed)
python pipeline.py data/demo_shop_sales.xlsx --no-llm
# Same run, but save report.xlsx + summaries in my-report/ folder
python pipeline.py data/demo_shop_sales.xlsx --no-llm --output my-report
# Show all options (--no-llm, --output) without running anything
python pipeline.py --help
```

### No-LLM mode

`--no-llm` (or the "No-LLM mode" checkbox in the app) means templates
only, fully offline: no Gemini key, no internet, nothing leaves the
laptop. The summaries are written from the fixed Hindi/English
templates, and every number is the same as in LLM mode — the LLM only
ever rewords, it never computes. Without `--no-llm`, Gemini wording is
used only if a `GEMINI_API_KEY` is set; if there is no key, or the call
fails, the templates are used anyway, so the run never breaks.

It writes `report.xlsx`, `summary_hindi.txt` and
`summary_english.txt` in the folder (or in `--output` folder if given),
plus `anomalies.csv` (one row per anomaly: date, what, cause, action). If the file is empty, or a needed
column (date, product, city, amount) is missing, or there is under 30
days of history, it says so in plain Hindi instead of crashing — the
rest still runs where it can. Or run the agents one by one:

```bash
python agents/cleaner.py data/demo_shop_sales.xlsx
python agents/analyst.py data/demo_shop_sales.xlsx
python agents/checker.py data/demo_shop_sales.xlsx
python agents/reporter.py data/demo_shop_sales.xlsx
python ml/forecast.py data/demo_shop_sales.xlsx
python ml/anomaly.py data/demo_shop_sales.xlsx
python ml/basket.py data/demo_shop_sales.xlsx
```

The reporter writes `report.xlsx`, `summary_hindi.txt` and
`summary_english.txt`. For the LLM wording, set a free Gemini key first:

```bash
export GEMINI_API_KEY=your_key_from_aistudio.google.com
```

Run the tests:

```bash
python tests/test_cleaner.py
python tests/test_analyst.py
python tests/test_checker.py
python tests/test_reporter.py
python tests/test_ml.py
python tests/test_pipeline.py
python tests/test_file_reader.py
python tests/test_robustness.py
```

## Demo data

`data/demo_shop_sales.xlsx` is a **fictional** kirana shop file, made to
look real. ~480 rows, 1 Aug – 30 Nov 2026, Patna / Gaya / Muzaffarpur,
25 products. It has 11 planted messes (12 duplicate bills, city spellings
in 6 forms, mixed date and amount formats, product variants, missing
values, a wrong Total row, a stock-out, a Diwali jump, one ₹45,000 bulk
bill) plus a Cost Price column, multi-item bills, a Time column and one
planted price rise. `data/make_demo_data.py` rebuilds it.
`data/demo_ground_truth.json` lists the exact planted counts.

## Project layout

```
app.py                  # Streamlit UI: premium English layout, upload, run everything, downloads
ui.py                   # Presentation layer: ledger-green/brass CSS, hero KPI card, agent strip
agents/html_report.py   # One-page standalone HTML report (phone-friendly, no internet)
pipeline.py             # One-click run: Clean -> Hisaab -> Sawaal -> ML -> Report, with plain Hindi messages for bad files
requirements.txt        # Python libraries to install first: pip install -r requirements.txt
agents/cleaner.py       # Safai Agent (two passes: Profile, then Clean)
agents/analyst.py       # Hisaab Agent (totals, ABC, margin, dead stock, reorder)
agents/checker.py       # Sawaal Agent (independent recomputation, Checker loop)
agents/reporter.py      # Batao Agent (Excel workbook + Hindi/English summary, Gemini optional)
ml/forecast.py          # Forecast: method by data size, honest holdout, range
ml/anomaly.py           # Anomalies: z-score + cause check + Isolation Forest second opinion
ml/basket.py            # Market basket: Apriori pairs with counts
ml/arima_baseline.py    # ARIMA(1,1,1) baseline: forecast + holdout score + baseline comparison
ml/price_experiment.py  # Price experiment: before/after a price change, festival days out, control product
ml/break_even.py        # Break-even: how many reports a month cover the fixed cost
ml/__init__.py          # Lets the app and tests import the ml package
utils/festivals.py      # Indian festival dates 2025–2027 (Diwali, Holi, Eid, Chhath, Durga Puja)
utils/file_reader.py    # CSV / Excel / TSV, encoding detection, all sheets,
                        # duplicate columns dropped (first one kept)
utils/schema.py         # Column mapping: Hindi + English + typos, fuzzy match
utils/parse_dates.py    # Dates: all formats, Excel serials, Hindi months, DD/MM
utils/parse_numbers.py  # Rupees: ₹, Rs, Rs. with dot, Indian commas, lakh/k, negatives
utils/audit.py          # Audit log: write and read
data/                   # Demo file + generator
tests/test_cleaner.py   # Tests: duplicates, merges, flags, audit log
tests/test_analyst.py   # Tests: totals, ABC, margin, dead stock, reorder
tests/test_checker.py   # Tests: Total row caught, tampered numbers fail, loop, Verified
tests/test_reporter.py  # Tests: 4 sheets, live formulas, both summaries, LLM fallback
tests/test_ml.py         # Tests: holdout + rupee scores, baseline rule, short history,
                        # stock-out caught, Diwali = festival, bulk bill noted,
                        # basket pairs with counts, forecast is a range, Forecast sheet,
                        # ARIMA baseline, price experiment (demo + synthetic numbers),
                        # break-even (synthetic + demo prices),
                        # ARIMA inside the real forecast (winner by holdout MAPE),
                        # Forecast sheet lists all methods
tests/test_pipeline.py   # Tests: one-click demo end-to-end, missing amount/date/product
                        # column, empty file, short history — all give plain Hindi
                        # messages, never a crash; --output folder, anomalies.csv
tests/test_file_reader.py # Tests: duplicate columns (CSV + Excel) keep the
                        # first one only, normal files unaffected, missing/empty
                        # files say so plainly, text-file delimiter detected
```

An empty or blank-lines-only sales file — or a blank Excel sheet — gives a plain Hindi message ("File khali hai") instead of a crash.

Each test file also runs on its own, for example `python3 tests/test_pipeline.py`.

## Cost

₹0/month. Everything runs on your own laptop. No account, no cloud
upload — your file never leaves your machine.
