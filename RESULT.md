# Result — one page

Demo file: `data/demo_shop_sales.xlsx` (fictional kirana shop, 479 rows).

| Number | Value |
| --- | --- |
| Clean rows | 458 (12 duplicates removed, 8 rows without amount) |
| Total sales | ₹2,51,824 (Patna ₹1,44,312 — 57%) |
| Total profit | ₹37,138 (margin 14.7%) |
| Top products | 10 products give 81% of profit (₹29,903) |
| Average bill | ₹859 (293 bills) |
| Trend | November sales 10% below October |
| Price change caught | Mustard Oil 1l ₹180 → ₹198 (+10%, 12+13 rows) |
| Dead stock | ₹8,681 (Besan 1kg Muzaffarpur, Matchbox Gaya) |
| Reorder | Sugar 1kg Patna — order 18 now, or lose ₹26/day |
| File's own Total row | ₹8,45,000 — wrong; real total ₹2,51,824 |
| Checker | 10/10 checks pass — Verified |
| Forecast (Dec 2026) | ₹55,419, likely ₹44,344–₹66,495 (ARIMA, holdout MAPE 49.5%) |
| Anomalies | 12, each with cause and action |
| Basket | Rice 1kg + Atta 10kg (11 bills, 40%); Biscuits 200g + Sugar 1kg (11 bills, 44%) |
| Tests | 99/99 passing |
| Full pipeline time | about 31 seconds on the demo file |

Decisions the owner gets, in rupees: protect the 10 profit products,
clear ₹8,681 of dead stock at a discount, order Sugar in Patna now.

Honest limits: the forecast error is large (49.5% MAPE) because the
demo history is only four months; product forecasts for sparse
products carry 75–100% MAPE and say so. Profit needs a cost column —
without one, no profit is guessed.
