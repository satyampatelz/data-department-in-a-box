# One-page premium HTML report. Standalone file, no internet needed.
# Every number comes from the analysis dict — nothing is invented here.
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.analyst import inr
from ui import CSS, agent_strip, decision_cards, hero, section, topbar


def _bars(rows, label_key, value_key):
    if not rows:
        return ""
    top = max(float(r[value_key]) for r in rows) or 1
    out = ""
    for r in rows:
        pct = 100 * float(r[value_key]) / top
        out += (f'<div style="margin:8px 0"><div style="display:flex;'
                f'justify-content:space-between;font-size:14px">'
                f'<span>{html.escape(str(r[label_key]))}</span>'
                f'<b>{inr(r[value_key])}</b></div>'
                f'<div style="background:#e9e4d6;border-radius:8px;height:12px">'
                f'<div style="width:{pct:.0f}%;height:12px;border-radius:8px;'
                f'background:linear-gradient(90deg,#0d5c46,#2e8564)"></div>'
                f'</div></div>')
    return out


def build_html_report(analysis, check_report=None, forecast=None, pairs=None):
    ins = analysis.get("insights") or {}
    verified = None
    if check_report is not None:
        verified = bool(check_report.get("verified"))
    monthly = []
    if analysis.get("monthly_totals") is not None:
        monthly = [{"month": str(r["month"]), "sales": float(r["sales"])}
                   for _, r in analysis["monthly_totals"].iterrows()
                   if float(r["sales"]) > 0][-6:]
    checks_html = ""
    if check_report:
        items = "".join(
            f'<div style="padding:7px 0;border-bottom:1px solid #eee5d2;'
            f'font-size:14px"><b style="color:#0d5c46">'
            f'{"PASS" if c["passed"] else "FAIL"}</b> '
            f'{html.escape(c["name"])} — {html.escape(c["detail"])}</div>'
            for c in check_report["checks"])
        checks_html = (section("04", "Proof — Sawaal Agent re-counted it")
                       + f'<div class="dd-card">{items}</div>')
    forecast_html = ""
    if forecast and forecast.get("status") == "ok":
        forecast_html = (
            section("03", "Forecast — next month, with its error bar")
            + f'<div class="dd-card"><b>{html.escape(forecast["month_label"])}'
              f': {inr(forecast["monthly_total"])}</b>, likely range '
              f'{inr(forecast["monthly_low"])}–{inr(forecast["monthly_high"])}. '
              f'Method {html.escape(str(forecast["method"]))}, holdout MAPE '
              f'{forecast["mape"]:.1f}%. A forecast is a guess with an '
              f'error bar, not a guarantee.</div>')
    pairs_html = ""
    if pairs:
        lines = "".join(f'<div class="dd-card">{html.escape(p.get("decision_en", p["decision"]))}</div>'
                        for p in pairs)
        pairs_html = section("03", "Bought together") + lines
    body = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Data Department in a Box — Report</title>{CSS}
<style>body{{background:#f6f4ee;margin:0;padding:20px}}
.wrap{{max-width:900px;margin:0 auto}}</style></head><body><div class="wrap">
{topbar(verified)}
{hero(inr(analysis["grand_total"]), inr(analysis["total_profit"]),
      analysis["margin_pct"], has_cost=analysis.get("has_cost", True))}
{agent_strip(("Safai", "Hisaab", "Sawaal", "Batao"))}
{section("01", "What to do next")}
{decision_cards(analysis["decision_lines"])}
{section("02", "Sales by month")}
<div class="dd-card">{_bars(monthly, "month", "sales")}</div>
{section("02", "Top products by sales")}
<div class="dd-card">{_bars(ins.get("product_ranking", [])[:8], "product", "sales")}</div>
{forecast_html}{pairs_html}{checks_html}
<p style="color:#5c665f;font-size:13px">The final decision is yours — this
is advice, not a guarantee. Your file never leaves your laptop.</p>
</div></body></html>"""
    return body
