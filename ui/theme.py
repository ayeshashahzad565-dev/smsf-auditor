"""Dark dashboard styling and small HTML components."""
from __future__ import annotations

from html import escape

# Status palette (fixed; always paired with an icon and a label, never colour alone).
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d", "neutral": "#6b6b70"}
SERIES_BLUE = "#338ced"
OUTCOME = {
    "exception": ("Exception", STATUS["critical"], "✕"),
    "insufficient_evidence": ("Insufficient evidence", STATUS["warning"], "!"),
    "no_exception": ("No exception identified", STATUS["good"], "✓"),
    "not_applicable": ("Not applicable", STATUS["neutral"], "–"),
    "not_tested": ("Not tested by automation", STATUS["neutral"], "?"),
}
SEVERITY = {"high": ("High", STATUS["critical"], "▲"), "medium": ("Medium", STATUS["serious"], "◆"),
            "low": ("Low", STATUS["warning"], "●")}
RISK_BG = {"High": "#f2665e", "Elevated": "#f18a59", "Moderate": "#fbb315", "Low": "#2fbf4a"}

CSS = """
<style>
:root { --card:#161618; --card-2:#1d1d20; --line:#26262a; --muted:#9c9c9c; --text:#efefef; }
.stApp { background:#0a0a0b; }
header[data-testid="stHeader"] { background:transparent; height:2.6rem; }
.block-container, [data-testid="stMainBlockContainer"] { padding-top:3.6rem !important; max-width:1500px; }
section[data-testid="stSidebar"] { background:#111113; border-right:1px solid var(--line); }
section[data-testid="stSidebar"] .stRadio > div { gap:4px; }
section[data-testid="stSidebar"] .stRadio label { padding:9px 12px; border-radius:14px; width:100%; }
section[data-testid="stSidebar"] .stRadio label:hover { background:#1b1b1e; }
section[data-testid="stSidebar"] .stRadio label:has(input:checked) { background:#1f1f23; box-shadow: inset 3px 0 0 #338ced; }
.brand { font-weight:800; font-size:1.55rem; letter-spacing:.04em; margin:0 0 .2rem 0; }
.brand span { color:#338ced; }
.brand-sub { color:var(--muted); font-size:.78rem; margin-bottom:1rem; }
h1.page { font-size:2.05rem; font-weight:700; margin:0; line-height:1.15; }
.page-sub { color:var(--muted); margin:.15rem 0 1rem 0; font-size:.95rem; }
.card { background:var(--card); border:1px solid var(--line); border-radius:22px; padding:20px 22px; height:100%; }
.kpi { position:relative; min-height:150px; }
.kpi .label { font-size:.98rem; color:#d9d9d9; }
.kpi .value { font-size:2.5rem; font-weight:700; margin:.55rem 0 .25rem 0; line-height:1; }
.kpi .foot { color:var(--muted); font-size:.85rem; }
.kpi .icon { position:absolute; right:18px; top:16px; width:40px; height:40px; border-radius:50%;
             display:flex; align-items:center; justify-content:center; font-size:1.05rem; font-weight:700; color:#0a0a0b; }
.kpi.hero { color:#1a0f0e; border:none; }
.kpi.hero .label, .kpi.hero .foot { color:#2a1412; }
.kpi.hero .icon { background:#1a0f0e; color:#f2665e; }
.mini { display:flex; align-items:center; gap:16px; min-height:96px; }
.mini .ring { width:52px; height:52px; border-radius:50%; border:3px solid #3a3a40; display:flex;
              align-items:center; justify-content:center; font-size:1.2rem; color:#cfcfcf; flex-shrink:0; }
.mini .label { color:var(--muted); font-size:.85rem; }
.mini .value { font-size:1.8rem; font-weight:700; line-height:1.1; }
.panel-title { font-size:1.15rem; font-weight:600; margin-bottom:0; }
.panel-sub { color:var(--muted); font-size:.85rem; margin-bottom:.8rem; }
.row-item { display:flex; align-items:center; gap:12px; padding:10px 0; border-bottom:1px solid var(--line); }
.row-item:last-child { border-bottom:none; }
.row-item .dot { width:30px; height:30px; border-radius:50%; display:flex; align-items:center; justify-content:center;
                 font-size:.8rem; font-weight:700; color:#0a0a0b; flex-shrink:0; }
.row-item .name { flex:1; }
.row-item .num { font-weight:600; }
.chip { display:inline-flex; align-items:center; gap:6px; padding:2px 10px; border-radius:999px; font-size:.78rem;
        border:1px solid; white-space:nowrap; }
.pill-total { background:#13253f; color:#7fb5f5; padding:3px 12px; border-radius:999px; font-size:.8rem; }
.notice { background:#1d1710; border:1px solid #5a4318; color:#f3d9a4; border-radius:14px; padding:10px 14px;
          font-size:.85rem; margin:.4rem 0 1rem 0; }
.ai-box { background:#121a26; border:1px solid #23395a; border-radius:12px; padding:10px 14px; font-size:.9rem; }
.cite { background:#18181b; border-left:3px solid #338ced; padding:8px 12px; margin:6px 0; border-radius:6px; font-size:.85rem; }
.status-dot { display:inline-block; width:10px; height:10px; border-radius:50%; background:#338ced; margin-left:6px; }
div[data-testid="stExpander"] { border:1px solid var(--line); border-radius:16px; background:var(--card); }
.stButton > button, .stDownloadButton > button { border-radius:999px; }
</style>
"""


def chip(label: str, color: str, icon: str = "") -> str:
    return (f'<span class="chip" style="color:{color};border-color:{color}55;background:{color}14">'
            f'{escape(icon)} {escape(label)}</span>')


def outcome_chip(outcome: str) -> str:
    label, color, icon = OUTCOME.get(outcome, (outcome, STATUS["neutral"], ""))
    return chip(label, color, icon)


def severity_chip(sev: str) -> str:
    label, color, icon = SEVERITY.get(sev, (sev, STATUS["neutral"], ""))
    return chip(label, color, icon)


def kpi(label: str, value: str, foot: str, icon: str, icon_bg: str, hero_bg: str | None = None,
        value_color: str | None = None) -> str:
    cls = "card kpi hero" if hero_bg else "card kpi"
    style = f' style="background:{hero_bg}"' if hero_bg else ""
    vstyle = f' style="color:{value_color}"' if value_color else ""
    ibg = "" if hero_bg else f' style="background:{icon_bg}"'
    return (f'<div class="{cls}"{style}><div class="icon"{ibg}>{escape(icon)}</div>'
            f'<div class="label">{escape(label)}</div><div class="value"{vstyle}>{escape(value)}</div>'
            f'<div class="foot">{escape(foot)}</div></div>')


def mini(label: str, value: str, icon: str) -> str:
    return (f'<div class="card mini"><div class="ring">{escape(icon)}</div>'
            f'<div><div class="label">{escape(label)}</div><div class="value">{escape(value)}</div></div></div>')


def row_item(name: str, num: str, color: str, icon: str, extra: str = "") -> str:
    return (f'<div class="row-item"><div class="dot" style="background:{color}">{escape(icon)}</div>'
            f'<div class="name">{escape(name)}</div>{extra}<div class="num">{escape(num)}</div></div>')
