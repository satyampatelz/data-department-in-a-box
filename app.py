# Data Department in a Box: Safai cleans, Hisaab counts.
import os
import tempfile

import pandas as pd
import streamlit as st

from agents.analyst import HisaabAgent, inr
from agents.checker import SawaalAgent
from agents.cleaner import SafaiAgent
from agents.reporter import BataoAgent
from ml.anomaly import detect_anomalies
from ml.basket import basket_analysis
from ml.break_even import break_even
from ml.forecast import HONESTY_LINE, forecast_sales, forecast_top_products
from pipeline import result_summary, run_all
from utils.file_reader import read_file
from ui import CSS, agent_strip, decision_cards, hero, section, topbar
from utils.schema import map_columns

def _theme(fig):
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color="#1c2420"),
                      colorway=["#0d5c46", "#2e8564", "#7fb298", "#b8862b"])
    return fig


st.set_page_config(page_title="Data Department in a Box", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(CSS, unsafe_allow_html=True)
_verified = None
if "check_result" in st.session_state:
    _verified = bool(st.session_state["check_result"].get("verified"))
st.markdown(topbar(_verified), unsafe_allow_html=True)
st.write("Upload a messy sales file (CSV or Excel). The team cleans it, "
         "counts it, checks its own numbers, and tells you what to do "
         "next — in rupees.")
st.markdown(agent_strip(), unsafe_allow_html=True)

# Upload a file. CSV, Excel and TSV all work.
uploaded = st.file_uploader("Choose a sales file", type=["csv", "xlsx", "xls", "tsv", "txt"])

if uploaded is not None:
    # Save the upload so the reader can open it.
    suffix = os.path.splitext(uploaded.name)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded.getbuffer())
        path = tmp.name
    # Save the raw file path. The Checker reads the raw file again, fresh.
    st.session_state["raw_path"] = path
    try:
        data = read_file(path)
    except ValueError as e:
        st.error(str(e))
        st.stop()
    st.write(f"Main sheet: **{data['main_sheet']}** "
             f"({len(data['main'])} rows, sheets: {', '.join(data['sheets'])})")

    # The Stock sheet, if the file has one. Needed for dead stock and reorder.
    stock = None
    for name, sheet in data["sheets"].items():
        if "stock" in name.lower():
            stock = sheet

    # Pass 1: profile first, before changing anything.
    agent = SafaiAgent()
    column_map, maybe, unknown = map_columns(list(data["main"].columns))
    profile = agent.profile(data["main"], column_map)
    st.subheader("Health report (before cleaning)")
    st.write(f"Rows: **{profile['rows']}**")
    st.write("Columns found:", {c: r for c, r in profile["mapped"].items()})
    if profile["unknown_columns"]:
        st.write("Unknown columns (kept as-is, not used in totals):",
                 profile["unknown_columns"])
    st.write("Missing values per column:", profile["missing"])
    if maybe:
        st.write("Not sure about these columns, please confirm:", maybe)

    # One click: Clean -> Hisaab -> Sawaal -> ML -> Report, sab ek baar me.
    # Har step ka result session me save hota hai, neeche wahi dikhta hai.
    if st.button("Run everything", type="primary"):
        all_result = run_all(path)
        if all_result["status"] != "ok":
            st.error(all_result["message"])
        else:
            st.session_state["clean_result"] = all_result["clean_result"]
            st.session_state["stock_sheet"] = stock
            st.session_state["analysis"] = all_result["analysis"]
            st.session_state["check_result"] = all_result["check_result"]
            st.session_state["ml_result"] = all_result["ml_result"]
            st.session_state["report"] = all_result["report"]
            for message in all_result["messages"]:
                st.write(message)
            st.success("Done — cleaning, analysis, checks, forecast and report are below.")

    # Result — ek nazar me: faisle + Verified stamp + downloads, upar hi.
    # (Neeche poora detail bhi hai, ye sirf upar ka short box hai.)
    if all(k in st.session_state for k in
           ("analysis", "check_result", "report")):
        glance = result_summary(st.session_state["analysis"],
                                st.session_state["check_result"],
                                st.session_state["report"])
        st.markdown(section("01", "What to do next"), unsafe_allow_html=True)
        _a = st.session_state["analysis"]
        st.markdown(hero(glance["grand_total"], glance["total_profit"],
                         glance["margin_pct"],
                         has_cost=_a.get("has_cost", True)),
                    unsafe_allow_html=True)
        st.markdown(decision_cards(glance["decision_lines"]),
                    unsafe_allow_html=True)
        if glance["verified"]:
            st.success(f"{glance['stamp']} — Sawaal Agent ne sab "
                       "numbers dobara gine.")
        else:
            st.error("Not verified — Sawaal Agent ko kuchh gadbad mili.")
        st.download_button("Download Excel report",
                           st.session_state["report"]["workbook_bytes"],
                           file_name="dukaan_report.xlsx",
                           mime="application/vnd.openxmlformats-officedocument."
                                "spreadsheetml.sheet")
        st.download_button(
            "Download Hindi summary",
            st.session_state["report"]["summary_hindi"].encode("utf-8"),
            file_name="summary_hindi.txt", mime="text/plain")
        st.download_button(
            "Download one-page HTML report",
            st.session_state["report"].get("html_report", "").encode("utf-8"),
            file_name="report.html", mime="text/html")
        st.download_button(
            "Download English summary",
            st.session_state["report"]["summary_english"].encode("utf-8"),
            file_name="summary_english.txt", mime="text/plain")

    # Pass 2: clean the file. Saved, so the page does not forget it.
    if st.button("Clean only"):
        result = agent.clean(data["main"], column_map)
        st.session_state["clean_result"] = result
        st.session_state["stock_sheet"] = stock
        st.session_state.pop("analysis", None)
        st.session_state.pop("check_result", None)
        st.session_state.pop("report", None)
        st.session_state.pop("ml_result", None)

    if "clean_result" in st.session_state:
        result = st.session_state["clean_result"]
        clean = result["cleaned"]
        st.subheader("Cleaned data")
        st.write(f"Rows in: **{result['profile']['rows_in']}** → "
                 f"rows out: **{result['profile']['rows_out']}**")
        st.write(f"Duplicates removed: **{result['profile']['duplicates_removed']}**")
        st.write(f"Missing amount excluded: "
                 f"**{result['profile']['missing_amount_excluded']}**")
        st.write(f"Ambiguous dates flagged: **{result['profile']['ambiguous_dates']}**")
        if result["file_total"] is not None:
            st.warning(f"The file's own Total row says ₹{result['file_total']:,.0f}. "
                       "The Checker will verify this later.")
        st.dataframe(clean.head(20))
        st.subheader("Audit log — every change, written down")
        audit_df = pd.DataFrame(result["audit"])
        st.dataframe(audit_df)
        # Download the cleaned file and the audit log.
        st.download_button("Download cleaned CSV",
                           clean.to_csv(index=False).encode("utf-8"),
                           file_name="cleaned_sales.csv", mime="text/csv")
        st.download_button("Download audit log CSV",
                           audit_df.to_csv(index=False).encode("utf-8"),
                           file_name="audit_log.csv", mime="text/csv")

        # Hisaab Agent: count the cleaned data.
        if st.button("Analyse only"):
            analysis = HisaabAgent().analyse(
                clean, st.session_state.get("stock_sheet"))
            st.session_state["analysis"] = analysis

        if "analysis" in st.session_state:
            a = st.session_state["analysis"]
            st.subheader("Analysis — Hisaab Agent")
            st.write(f"Grand total: **{inr(a['grand_total'])}**")
            st.write(f"Total profit: **{inr(a['total_profit'])}** "
                     f"(margin **{a['margin_pct']:.1f}%**)")
            # Cross-checks: the parts must add up to the whole.
            checks = a["checks"]
            st.write("Checks — city sums: "
                     f"{'pass' if checks['city_sum_ok'] else 'FAIL'}, "
                     f"product sums: "
                     f"{'pass' if checks['product_sum_ok'] else 'FAIL'}, "
                     f"monthly sums: "
                     f"{'pass' if checks['monthly_sum_ok'] else 'FAIL'}")

            # Decision lines first: what to do, in rupees.
            st.subheader("What to do next — 3 decisions")
            for line in a["decision_lines"]:
                st.write(f"- {line}")

            # Charts, each with one Hindi line under it.
            st.subheader("Charts")
            st.plotly_chart(_theme(a["charts"]["monthly"]))
            st.write(a.get("captions_en", a["captions"])["monthly"])
            st.plotly_chart(_theme(a["charts"]["by_city"]))
            st.write(a.get("captions_en", a["captions"])["by_city"])
            st.plotly_chart(_theme(a["charts"]["top_products"]))
            st.write(a.get("captions_en", a["captions"])["top_products"])

            # ABC: which products give the profit.
            st.subheader("ABC — which products earn the profit")
            for group in a["abc_groups"]:
                st.write(f"Group {group['group']}: {group['products']} products, "
                         f"{inr(group['profit'])} profit "
                         f"({group['profit_share']:.1f}%)")
            st.dataframe(a["abc_table"])

            # Margin by city and by product.
            st.subheader("Margin by city and product")
            st.dataframe(a["margin_by_city"])
            st.dataframe(a["margin_by_product"])

            # Dead stock and sell-through.
            st.subheader("Dead stock — money stuck in unsold stock")
            st.write(f"Total stuck: **{inr(a['dead_stock_rupees'])}**")
            if a["dead_stock"] is not None and len(a["dead_stock"]):
                st.dataframe(a["dead_stock"])
            else:
                st.write("Koi dead stock nahi hai.")
            st.write("Sell-through (sabse kam bikne wale pehle):")
            st.dataframe(a["sell_through"].head(10))

            # Segmentation: fast, slow, dead.
            st.subheader("Segmentation — fast, slow or dead")
            st.write(f"K-Means agrees with the rules on "
                     f"{a['kmeans_agreement'] * 100:.0f}% of products. "
                     "The rules are the truth, K-Means is only a label.")
            st.dataframe(a["segmentation"][["product", "units", "bills",
                                            "weeks_sold", "rule", "kmeans_label"]])

            # Reorder list.
            st.subheader("Reorder — what to order now")
            st.write(f"Lead time: **{a['lead_time_days']} days**. "
                     f"Selling days in the file: **{a['selling_days']}**.")
            urgent = a["reorder"][a["reorder"]["status"] == "order now"]
            st.write(f"Order now: **{len(urgent)}** items.")
            st.dataframe(a["reorder"][["product", "city", "stock_qty",
                                       "daily_rate", "days_left",
                                       "reorder_point", "status", "order_qty"]])

            # Sawaal Agent: count everything again, independently.
            if st.button("Verify only"):
                check = SawaalAgent().verify(
                    a, st.session_state["clean_result"],
                    st.session_state["raw_path"])
                st.session_state["check_result"] = check

            if "check_result" in st.session_state:
                c = st.session_state["check_result"]
                st.subheader("Checker — Sawaal Agent")
                for item in c["checks"]:
                    mark = "PASS" if item["passed"] else "FAIL"
                    st.write(f"[{mark}] {item['name']}: {item['detail']}")
                st.subheader("Findings — what was caught")
                for finding in c["findings"]:
                    st.warning(finding)
                if c["failure_notes"]:
                    st.subheader("Failure notes — what is wrong")
                    for note in c["failure_notes"]:
                        st.write(f"- {note}")
                if c["verified"]:
                    st.success(f"{c['stamp']} — all checks passed. "
                               "The numbers are right.")
                else:
                    st.error(c.get("plain_failure",
                                   "Not verified — send back to Hisaab."))

            # Batao Agent: write the Excel report and the Hindi + English summary.
            no_llm = st.checkbox(
                "No-LLM mode — templates only, fully offline",
                value=False,
                help="Tick this to skip Gemini completely. The summary is "
                     "written from fixed templates, no internet needed.")
            if st.button("Build report only"):
                ml = st.session_state.get("ml_result", {})
                report = BataoAgent(use_llm=not no_llm).report(
                    st.session_state["clean_result"], a,
                    st.session_state.get("check_result"),
                    ml.get("forecast"), ml.get("top_products"),
                    ml.get("pairs"))
                st.session_state["report"] = report

            if "report" in st.session_state:
                r = st.session_state["report"]
                st.subheader("Report — Batao Agent")
                if r["used_llm"]:
                    st.write("Summary written with Gemini (free tier). "
                             "Numbers come from the code, never from the LLM.")
                else:
                    st.write("Summary written from templates (no LLM). "
                             "Numbers come from the code.")
                st.subheader("Hindi summary")
                st.text(r["summary_hindi"])
                st.subheader("English summary")
                st.text(r["summary_english"])
                st.download_button(
                    "Download Excel report",
                    r["workbook_bytes"],
                    file_name="dukaan_report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument."
                         "spreadsheetml.sheet")
                st.download_button(
                    "Download Hindi summary",
                    r["summary_hindi"].encode("utf-8"),
                    file_name="summary_hindi.txt", mime="text/plain")
                st.download_button(
                    "Download English summary",
                    r["summary_english"].encode("utf-8"),
                    file_name="summary_english.txt", mime="text/plain")

            # ML: forecast, anomalies, basket, product forecasts.
            if st.button("Run forecast, anomalies and basket"):
                forecast = forecast_sales(clean)
                top_products = forecast_top_products(clean, a)
                anomalies = detect_anomalies(
                    clean, st.session_state.get("stock_sheet"))
                pairs = basket_analysis(clean)
                st.session_state["ml_result"] = {
                    "forecast": forecast, "top_products": top_products,
                    "anomalies": anomalies, "pairs": pairs}
                if "report" in st.session_state:
                    st.write("ML ho gaya. Report dobara banao — "
                             "Forecast sheet aa jayegi.")

            if "ml_result" in st.session_state:
                ml = st.session_state["ml_result"]
                f = ml["forecast"]
                st.subheader("Forecast — next month, with its error bar")
                if f["status"] != "ok":
                    st.write(f["reason"])
                else:
                    st.write(f"**{f['month_label']}**: best guess "
                             f"**{inr(f['monthly_total'])}**, likely range "
                             f"**{inr(f['monthly_low'])}–{inr(f['monthly_high'])}**")
                    st.write(f"Method: **{f['method']}**. Baseline MAPE "
                             f"**{f['baseline_mape']:.1f}%**, model MAPE "
                             f"**{f['mape']:.1f}%** — last "
                             f"{f['holdout_days']} days "
                             f"({f['holdout_from']} to {f['holdout_to']}), "
                             f"off by about {inr(f['mae'])} per day.")
                    # All three methods, side by side. The winner is picked
                    # by holdout MAPE, never by training score.
                    if f.get("all_scores"):
                        st.write("Holdout MAPE — sab methods, ek saath:")
                        for method, score in f["all_scores"].items():
                            mark = " ← winner" if method == f["method"] else ""
                            st.write(f"- {method}: MAPE "
                                     f"{score['mape']:.1f}%, MAE "
                                     f"{inr(score['mae'])} per day{mark}")
                    for note in f["notes"]:
                        st.write(f"- {note}")
                    st.write(HONESTY_LINE)
                    # Chart: last 30 days of real sales, then the forecast
                    # with its band. A forecast without a band is a lie.
                    import plotly.graph_objects as go
                    dated = clean[clean["date"].notna()].copy()
                    dated["day"] = pd.to_datetime(dated["date"]).dt.date
                    hist = dated.groupby("day")["amount"].sum().tail(30)
                    hist = hist.reset_index()
                    hist.columns = ["date", "actual"]
                    days = f["forecast_days"]
                    fig = go.Figure()
                    fig.add_trace(go.Scatter(
                        x=hist["date"], y=hist["actual"], mode="lines",
                        name="Real sales (last 30 days)"))
                    fig.add_trace(go.Scatter(
                        x=days["date"], y=days["high"], mode="lines",
                        line=dict(width=0), showlegend=False))
                    fig.add_trace(go.Scatter(
                        x=days["date"], y=days["low"], mode="lines",
                        line=dict(width=0), fill="tonexty",
                        fillcolor="rgba(0,128,0,0.2)",
                        name="Likely range"))
                    fig.add_trace(go.Scatter(
                        x=days["date"], y=days["predicted"], mode="lines",
                        name="Forecast"))
                    fig.update_layout(title="Next month forecast with range",
                                      xaxis_title="Date",
                                      yaxis_title="Sales (₹)")
                    st.plotly_chart(fig)

                # Anomalies: what looked wrong, why, and what to do.
                st.subheader("Anomalies — what looked wrong, and why")
                anomalies = ml["anomalies"]
                st.write(f"{len(anomalies)} anomalies found.")
                if anomalies:
                    rows = []
                    for item in anomalies:
                        what = ("whole shop" if item["level"] == "day"
                                else f"{item['product']} ({item['city']})")
                        rows.append({"Date": str(item["date"].date()),
                                     "What": what,
                                     "Cause": item["cause"],
                                     "Action": item["action"]})
                    st.dataframe(pd.DataFrame(rows))

                # Basket: which products sell together.
                st.subheader("Bought together — basket pairs")
                pairs = ml["pairs"]
                if not pairs:
                    st.write("Koi pair 10+ bills me nahi mila — "
                             "koi pattern nahi hai.")
                else:
                    for pair in pairs:
                        st.write(f"- **{pair['a']} + {pair['b']}**: "
                                 f"{pair['bills']} bills, "
                                 f"confidence {pair['confidence_pct']:.0f}% "
                                 f"({pair['bills']} of {pair['a_bills']} "
                                 f"{pair['a']} bills), combined sales "
                                 f"{inr(pair['combined_sales'])}.")
                        st.write(f"  {pair['decision']}")

                # Product forecasts: how much to order next month, in units.
                st.subheader("Product forecast — how much to order")
                top = ml["top_products"]
                rows = []
                short = []
                for item in top:
                    if item.get("city") == "Unknown":
                        continue  # city missing in the file, not a real city
                    if item["status"] == "ok":
                        rows.append({
                            "Product": item["product"], "City": item["city"],
                            "Order (units)": item["order_qty"],
                            "Range low": item["order_low"],
                            "Range high": item["order_high"],
                            "Holdout MAPE": (f"{item['mape']:.0f}%"
                                             if item.get("mape") is not None
                                             else "")})
                    else:
                        short.append(f"{item['product']} ({item['city']})")
                if rows:
                    st.dataframe(pd.DataFrame(rows))
                if short:
                    st.write("Not enough data for these products: "
                             + ", ".join(short))

                # Break-even: report bechoge to kitni report bechni hai.
                # Khud chalane wale ka kharcha Rs 0 hai, to uska break-even 0.
                st.subheader("Break-even — reports needed to cover costs")
                be = break_even()
                if be["status"] == "ok":
                    st.write(be["line"])
                    st.write(f"10 reports par profit: "
                             f"**{inr(be['table'][1]['profit'])}**.")
                else:
                    st.write(be["reason"])
