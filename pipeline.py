# One-click run: Clean -> Hisaab -> Sawaal -> ML -> Report.
# Sab kuch ek baar me. Koi step fail ho to saaf Hindi me batata hai,
# crash nahi karta. Streamlit app ka "Sab kuch karo" button bhi yahi chalata hai.
import os
import sys

# Let this file run on its own: python pipeline.py ...
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agents.analyst import HisaabAgent, inr
from agents.checker import SawaalAgent
from agents.cleaner import SafaiAgent
from agents.reporter import BataoAgent
from ml.anomaly import detect_anomalies
from ml.basket import basket_analysis
from ml.forecast import forecast_sales, forecast_top_products
from utils.file_reader import read_file

# Hisaab ke liye ye columns chahiye. Inme se ek bhi na ho to aage
# badhne ka matlab nahi — guess karke total nahi banate.
NEEDED_COLUMNS = ["amount", "product", "city", "date"]
COLUMN_HINDI = {"amount": "rakam (amount)", "product": "product ka naam",
                "city": "city", "date": "date"}
# Forecast ke liye kam se kam itne din ka data chahiye.
MIN_FORECAST_DAYS = 30


def _error(message):
    # Ek hi shape har error ke liye: status + saaf Hindi message.
    return {"status": "error", "message": message}


def run_all(path, use_llm=True):
    # Poora department ek baar me chalao. Returns a dict with every step's
    # result, ya status "error" + Hindi message agar file hi kaam ki nahi.
    try:
        data = read_file(path)
    except ValueError as error:
        return _error(str(error))
    main = data["main"]
    if len(main) == 0:
        return _error("File khali hai — ek bhi row nahi mili. "
                      "Sales wali rows daal kar dobara try karo.")
    stock = None
    for name, sheet in data["sheets"].items():
        if "stock" in name.lower():
            stock = sheet

    # Step 1: Safai — clean karo.
    clean_result = SafaiAgent().clean(main)
    clean = clean_result["cleaned"]
    if len(clean) == 0:
        return _error("Safai ke baad ek bhi row nahi bachi — saari rows me "
                      "rakam hi nahi thi. File me rakam wala column check karo.")
    missing = [c for c in NEEDED_COLUMNS if c not in clean.columns]
    if missing:
        names = ", ".join(COLUMN_HINDI[c] for c in missing)
        return _error(f"File me ye column nahi mila: {names}. "
                      "Column ka naam check karo — 'date', 'product', 'city' "
                      "aur rakam wala column hona chahiye. Bina inke hisaab "
                      "nahi ban sakta, isliye aage nahi badha.")

    # Step 2: Hisaab — cleaned data ko gino.
    analysis = HisaabAgent().analyse(clean, stock)

    # Step 3: Sawaal — Checker dobara gine, independent.
    check = SawaalAgent().verify(analysis, clean_result, path)

    # Step 4: ML — forecast, anomalies, basket, product forecast.
    # History chhoti ho to forecast mana kar deta hai, baaki ML chalta hai.
    forecast = forecast_sales(clean)
    ml_notes = []
    if forecast.get("status") != "ok":
        n_days = forecast.get("series_info", {}).get("n_days", 0)
        if n_days and n_days < MIN_FORECAST_DAYS:
            ml_notes.append(f"Sirf {n_days} din ka data hai — forecast ke "
                            "liye kam se kam 30 din chahiye, isliye agle "
                            "mahine ka andaza nahi bana.")
        else:
            ml_notes.append("Forecast nahi bana: "
                            + forecast.get("reason", ""))
    top_products = forecast_top_products(clean, analysis)
    anomalies = detect_anomalies(clean, stock)
    pairs = basket_analysis(clean)
    ml_result = {"forecast": forecast, "top_products": top_products,
                 "anomalies": anomalies, "pairs": pairs, "notes": ml_notes}

    # Step 5: Batao — Excel report + Hindi/English summary.
    report = BataoAgent(use_llm=use_llm).report(
        clean_result, analysis, check,
        forecast, top_products, pairs)

    steps = ["Safai", "Hisaab", "Sawaal", "ML", "Report"]
    return {"status": "ok", "steps": steps, "messages": ml_notes,
            "clean_result": clean_result, "analysis": analysis,
            "check_result": check, "ml_result": ml_result,
            "report": report}


def result_summary(analysis, check_result, report=None):
    # "Result — ek nazar me": grand total, profit, 3 faisle, Verified
    # stamp. One small dict, so the app shows it at the top and the
    # tests can check it without running Streamlit.
    verified = bool(check_result and check_result.get("verified"))
    return {"grand_total": inr(analysis["grand_total"]),
            "total_profit": inr(analysis["total_profit"]),
            "margin_pct": round(analysis["margin_pct"], 1),
            "decision_lines": list(analysis["decision_lines"]),
            "verified": verified,
            "stamp": check_result.get("stamp") if check_result else None,
            "has_report": report is not None}


def save_anomalies_csv(anomalies, folder):
    # Anomalies ki list ko CSV me likho: date, kya, wajah, kya karna hai.
    # Koi anomaly na ho to file nahi banti, None milta hai.
    if not anomalies:
        return None
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "anomalies.csv")
    rows = []
    for item in anomalies:
        what = ("whole shop" if item["level"] == "day"
                else f"{item['product']} ({item['city']})")
        rows.append({"Date": str(item["date"].date()), "What": what,
                     "Cause": item["cause"], "Action": item["action"]})
    import pandas as pd

    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def save_report_files(report, folder):
    # Report ki 3 files ek folder me likho. Folder na ho to bana do.
    # Returns the 3 paths, so the caller can print them.
    os.makedirs(folder, exist_ok=True)
    paths = {}
    paths["workbook"] = os.path.join(folder, "report.xlsx")
    with open(paths["workbook"], "wb") as f:
        f.write(report["workbook_bytes"])
    paths["hindi"] = os.path.join(folder, "summary_hindi.txt")
    with open(paths["hindi"], "w", encoding="utf-8") as f:
        f.write(report["summary_hindi"])
    paths["html"] = os.path.join(folder, "report.html")
    with open(paths["html"], "w", encoding="utf-8") as f:
        f.write(report.get("html_report", ""))
    paths["english"] = os.path.join(folder, "summary_english.txt")
    with open(paths["english"], "w", encoding="utf-8") as f:
        f.write(report["summary_english"])
    return paths


USAGE = """Usage: python pipeline.py <sales-file> [--no-llm] [--output <folder>]

  --no-llm           Templates only, fully offline. No Gemini key,
                     no internet. Numbers are the same either way.
  --output <folder>  Save report.xlsx and the summaries in <folder>
                     instead of this folder.
  -h, --help         Show this help."""


def parse_args(argv):
    # Command line ko padho: file ka naam, --no-llm, --output folder.
    # Galat option ho to saaf message do, guess mat karo.
    path = None
    use_llm = True
    out_folder = "."
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--no-llm":
            use_llm = False
        elif arg == "--output":
            i += 1
            if i >= len(argv):
                raise ValueError("--output ke baad folder ka naam chahiye.")
            out_folder = argv[i]
        elif arg.startswith("-"):
            raise ValueError(f"Ye option samajh nahi aaya: {arg}")
        elif path is None:
            path = arg
        else:
            raise ValueError(f"Ek hi file do, do nahi: {path} aur {arg}")
        i += 1
    if path is None:
        raise ValueError("Sales file ka naam chahiye.")
    return {"path": path, "use_llm": use_llm, "output": out_folder}


# Run the whole pipeline on a file from the command line.
# Writes report.xlsx, summary_hindi.txt and summary_english.txt.
if __name__ == "__main__":
    if "-h" in sys.argv or "--help" in sys.argv:
        print(USAGE)
        sys.exit(0)
    try:
        args = parse_args(sys.argv[1:])
    except ValueError as error:
        print(error)
        print(USAGE)
        sys.exit(2)
    path = args["path"]
    out_folder = args["output"]
    result = run_all(path, use_llm=args["use_llm"])
    if result["status"] != "ok":
        print(result["message"])
        sys.exit(1)
    for step in result["steps"]:
        print(f"{step} ho gaya.")
    for message in result["messages"]:
        print(f"Note: {message}")
    check = result["check_result"]
    print("Checker:", "Verified" if check["verified"] else "NOT verified")
    forecast = result["ml_result"]["forecast"]
    if forecast.get("status") == "ok":
        from agents.analyst import inr

        print(f"Method: {forecast['method']} "
              f"(baseline MAPE {forecast['baseline_mape']:.1f}%, "
              f"model MAPE {forecast['model_mape']:.1f}%)")
        for method, score in forecast.get("all_scores", {}).items():
            print(f"  {method}: MAPE {score['mape']:.1f}%, "
                  f"MAE {inr(score['mae'])} per day")
        print(f"{forecast['month_label']}: best guess "
              f"{inr(forecast['monthly_total'])}, likely range "
              f"{inr(forecast['monthly_low'])}–{inr(forecast['monthly_high'])}")
    paths = save_report_files(result["report"], out_folder)
    for label, p in paths.items():
        print(f"{label}: {p}")
    anomalies_path = save_anomalies_csv(result["ml_result"]["anomalies"],
                                        out_folder)
    if anomalies_path:
        print(f"anomalies: {anomalies_path} "
              f"({len(result['ml_result']['anomalies'])} rows)")
