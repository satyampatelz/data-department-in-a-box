# Premium presentation layer for the Streamlit app.
# Logic stays in the agents; this file only draws. No emoji, no images:
# hand-made CSS + inline SVG, ledger-green and brass on warm paper.
import html

CSS = """
<style>
#MainMenu, footer, header[data-testid="stHeader"] {visibility: hidden;}
.block-container {max-width: 1080px; padding-top: 1.6rem;}
html, body, [class*="css"] {font-family: Inter, -apple-system, "Segoe UI",
  Roboto, "Helvetica Neue", Arial, sans-serif;
  font-variant-numeric: tabular-nums;}
.stApp {background: #f6f4ee; color: #1c2420;}
h1, h2, h3 {color: #083f30; letter-spacing: -0.01em;}
.stButton > button, .stDownloadButton > button {
  background: #0d5c46; color: #fff; border: 0; border-radius: 13px;
  padding: 0.55rem 1.2rem; font-weight: 600;}
.stButton > button:hover, .stDownloadButton > button:hover {
  background: #083f30; color: #fff;}
[data-testid="stFileUploader"] {background: #fff; border: 1.5px dashed #b8862b;
  border-radius: 16px; padding: 0.6rem;}
[data-testid="stDataFrame"] {border: 1px solid #e3ddcf; border-radius: 12px;}
.dd-topbar {display:flex; justify-content:space-between; align-items:center;
  gap:12px; flex-wrap:wrap; margin-bottom:6px;}
.dd-brand {display:flex; align-items:center; gap:12px;}
.dd-logo {width:44px; height:44px; border-radius:12px;
  background:linear-gradient(135deg,#0d5c46,#083f30); color:#f3d9a4;
  display:flex; align-items:center; justify-content:center;
  font-weight:800; font-size:19px;}
.dd-title {font-size:26px; font-weight:800; color:#083f30; line-height:1.1;}
.dd-sub {font-size:13px; color:#5c665f;}
.dd-pill {background:#e7f2ec; color:#0d5c46; border:1px solid #bcd8cb;
  border-radius:999px; padding:5px 14px; font-weight:700; font-size:13px;}
.dd-hero {background:linear-gradient(135deg,#0d5c46,#083f30); color:#fff;
  border-radius:20px; padding:22px 24px; margin:14px 0;
  box-shadow:0 10px 28px rgba(8,63,48,.22);}
.dd-hero .label {font-size:11px; letter-spacing:.14em; text-transform:uppercase;
  color:#f3d9a4; font-weight:700;}
.dd-kpis {display:grid; grid-template-columns:repeat(3,1fr); gap:16px;
  margin-top:10px;}
.dd-kpi .v {font-size:31px; font-weight:800; line-height:1.1;}
.dd-kpi .k {font-size:12px; color:#cfe5da;}
.dd-agents {display:grid; grid-template-columns:repeat(4,1fr); gap:10px;
  margin:12px 0;}
.dd-agent {background:#fff; border:1px solid #e3ddcf; border-radius:14px;
  padding:12px 14px;}
.dd-agent .n {font-weight:800; color:#083f30;}
.dd-agent .r {font-size:12px; color:#5c665f;}
.dd-agent .done {color:#0d5c46; font-weight:700; font-size:12px;}
.dd-card {background:#fff; border:1px solid #e3ddcf; border-left:4px solid #b8862b;
  border-radius:14px; padding:14px 16px; margin:10px 0; font-size:15px;}
.dd-section {margin:26px 0 4px; font-size:13px; letter-spacing:.12em;
  text-transform:uppercase; color:#b8862b; font-weight:800;}
@media (max-width:560px) {
  .dd-kpis, .dd-agents {grid-template-columns:1fr;}
  .dd-kpi .v {font-size:26px;} .dd-title {font-size:21px;}
}
</style>
"""


def topbar(verified=None):
    pill = ""
    if verified is True:
        pill = '<span class="dd-pill">Verified — every number re-counted</span>'
    elif verified is False:
        pill = '<span class="dd-pill">Not verified — see checks below</span>'
    return f"""
<div class="dd-topbar"><div class="dd-brand">
<div class="dd-logo">DD</div>
<div><div class="dd-title">Data Department in a Box</div>
<div class="dd-sub">Your shop's whole data department — salary ₹0. Your file never leaves your laptop.</div></div></div>{pill}</div>"""


def hero(sales, profit, margin, has_cost=True):
    profit_v = html.escape(str(profit)) if has_cost else "—"
    margin_v = f"{margin:.1f}%" if has_cost else "no cost column"
    return f"""
<div class="dd-hero"><div class="label">Result at a glance</div>
<div class="dd-kpis">
<div class="dd-kpi"><div class="v">{html.escape(str(sales))}</div>
<div class="k">Total sales</div></div>
<div class="dd-kpi"><div class="v">{profit_v}</div>
<div class="k">Total profit</div></div>
<div class="dd-kpi"><div class="v">{margin_v}</div>
<div class="k">Margin</div></div>
</div></div>"""


def agent_strip(done_steps=()):
    agents = [("Safai", "Cleaner — fixes the messy file"),
              ("Hisaab", "Analyst — counts and decides"),
              ("Sawaal", "Checker — re-counts everything"),
              ("Batao", "Reporter — Excel + summary")]
    cards = ""
    for name, role in agents:
        done = '<div class="done">Done</div>' if name in done_steps else ""
        cards += (f'<div class="dd-agent"><div class="n">{name}</div>'
                  f'<div class="r">{role}</div>{done}</div>')
    return f'<div class="dd-agents">{cards}</div>'


def decision_cards(lines):
    return "".join(f'<div class="dd-card">{html.escape(str(line))}</div>'
                   for line in lines)


def section(number, title):
    return f'<div class="dd-section">{number} · {html.escape(title)}</div>'
