"""The execution lab: one static page built from the committed derived data (docs/data)."""

import datetime
import json
import re
from pathlib import Path
from string import Template

from oe import plots

FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'
ICON = (
    "data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 16 16%22%3E"
    "%3Cpath d=%22M1 8h3l1-4 2 8 2-6 1 2h5%22 fill=%22none%22"
    " stroke=%22%232a78d6%22 stroke-width=%221.8%22 stroke-linejoin=%22round%22/%3E"
    "%3C/svg%3E"
)
HERE = Path(__file__).parent
PAGE = Template((HERE / "page.html").read_text(encoding="utf-8"))
IMPACT = Template((HERE / "impact.html").read_text(encoding="utf-8"))
IMPACTJS = (HERE / "impact.js").read_text(encoding="utf-8")
SCHED = Template((HERE / "schedules.html").read_text(encoding="utf-8"))
SCHEDJS = (HERE / "schedules.js").read_text(encoding="utf-8")
ACHTML = Template((HERE / "ac.html").read_text(encoding="utf-8"))
ACJS = (HERE / "ac.js").read_text(encoding="utf-8")
ACUI = (HERE / "ac-ui.js").read_text(encoding="utf-8")
OWHTML = Template((HERE / "ow.html").read_text(encoding="utf-8"))
OWJS = (HERE / "ow.js").read_text(encoding="utf-8")
OWUI = (HERE / "ow-ui.js").read_text(encoding="utf-8")
CHECK = Template((HERE / "check.html").read_text(encoding="utf-8"))
CHECKJS = (HERE / "check.js").read_text(encoding="utf-8")
NSEHTML = Template((HERE / "nse.html").read_text(encoding="utf-8"))
NSEJS = (HERE / "nse.js").read_text(encoding="utf-8")
LIVEHTML = Template((HERE / "live.html").read_text(encoding="utf-8"))
LIVEJS = (HERE / "live.js").read_text(encoding="utf-8")
REPO = "https://github.com/Dhirajdas18/optimal-execution"


def impact_section(d: dict) -> str:
    if "impact" not in d:
        return '<p class="note">The first measurements are being built.</p>'
    m = d["impact"]
    decay = "Fitted decay: " + "; ".join(
        f"{s} {r['decay']['R0']:.2f} bp after 1 s, keeps {r['decay']['Rinf']:.2f} bp, "
        f"fades in about {r['decay']['T']:.0f} s" for s, r in m["stats"].items()) + "."
    data = {"symbols": m["symbols"],
            "stats": {s: {k: r[k] for k in ("taus", "response", "decay", "vol_share", "spread_bp")}
                      for s, r in m["stats"].items()}}
    days = next(iter(m["stats"].values()))["days"]
    return IMPACT.substitute(days=days, decay=decay, data=json.dumps(data), js=IMPACTJS)


def schedules_section(d: dict) -> str:
    if "schedules" not in d:
        return '<p class="note">The schedules are being built.</p>'
    m = d["schedules"]
    symopts = "".join(f'<option value="{x}">{x}</option>' for x in m["symbols"])
    sizeopts = "".join(
        f'<option value="{x}"{" selected" if x == 0.01 else ""}>{x:.1%} of a day</option>'
        for x in m["sizes"])
    orders = sum(r["n"] for r in m["rows"] if r["schedule"] == "once" and r["horizon"] == 600
                 and r["size"] == m["sizes"][0])
    return SCHED.substitute(symopts=symopts, sizeopts=sizeopts, orders=f"{orders:,}",
                            data=json.dumps(m), js=SCHEDJS)


def ac_section(d: dict) -> str:
    return ACHTML.substitute(acjs=ACJS, js=ACUI) + OWHTML.substitute(owjs=OWJS, owui=OWUI)


def check_section(d: dict) -> str:
    if "check" not in d:
        return '<p class="note">The once-only check has not run yet.</p>'
    c = d["check"]
    syms = sorted({k.split("|")[0] for k in c["results"]})
    verdicts = "; ".join(f"{s}: {c['results'][f'{s}|verdict']}" for s in syms)
    symopts = "".join(f'<option value="{x}">{x}</option>' for x in syms)
    risk = ""
    if "riskcheck" in d:
        r = d["riskcheck"]["results"]
        risk = ("Second check, on risk (front-loading against TWAP, 1% over an hour, 30 other "
                "unseen days): " + "; ".join(
                    f"{s} spread of cost {r[s]['sd_pick']:.1f} vs {r[s]['sd_twap']:.1f} bp, "
                    f"{r[s]['verdict']}" for s in syms if s in r) + ".")
    return CHECK.substitute(ran=c["ran"], verdicts=verdicts, symopts=symopts, risk=risk,
                            data=json.dumps(c), js=CHECKJS)


def nse_section(d: dict) -> str:
    if "nse" not in d:
        return '<p class="note">The NSE study has not run yet.</p>'
    n = d["nse"]
    allr = next(r for r in n["timing"] if r["config"] == "all")
    rows = [r for r in n["timing"] if r["config"] != "all"]
    headline = ("Over all fills (most from the 1-day ranker) the open is cheapest: the day's VWAP "
                f"costs "
                f"{allr['vwap_minus_open']:+.1f} ± {allr['vwap_minus_open_se']:.1f} bp more and "
                f"the close {allr['close_minus_open']:+.1f} ± {allr['close_minus_open_se']:.1f} bp "
                "more (± one standard error). The slow configs show no clear difference.")
    cfgopts = "".join(f'<option value="{r["config"]}">{r["config"].split(" (")[0]}</option>'
                      for r in rows)
    nifty = f"Sharpe {n['nifty']['sharpe']:.2f}"
    return NSEHTML.substitute(fills=f"{allr['fills']:,}", headline=headline, cfgopts=cfgopts,
                              nifty=nifty, data=json.dumps(n), js=NSEJS)


def live_section(d: dict) -> str:
    if "rows" not in d.get("live", {}):
        return '<p class="note">The live sessions have not run yet.</p>'
    v = d["live"]
    n = sum(r["n"] for r in v["rows"])
    lo, hi = min(r["miss_ex"] for r in v["rows"]), max(r["miss_ex"] for r in v["rows"])
    headline = ("Offline replay of the recorded stream gives the same cost for every order"
                if v["same"] else "Offline replay differs from the live cost for some orders")
    lo, hi = (f"{x:+.2f}".replace("-", "−") for x in (lo, hi))
    headline += (f". With the market's own move taken out, paper minus predicted cost is between "
                 f"{lo} and {hi} bp across the groups: the spread and best quotes barely "
                 "moved the cost; the rest is the market's move.")
    syms = sorted({r["symbol"] for r in v["rows"]})
    symopts = "".join(f'<option value="{s}">{s}</option>' for s in syms)
    return LIVEHTML.substitute(parents=n, sessions=v["sessions"], headline=headline,
                               symopts=symopts, data=json.dumps(v), js=LIVEJS)


SECTIONS = [
    ("When and how much", "The cost of filling a daily NSE stock model's picks at the open, the "
     "day's VWAP or the close, and the capital it can run before costs eat its edge. Research "
     "only, not investment advice.", nse_section),
    ("Live paper executor", "Paper orders worked on the exchange's live stream and compared "
     "with their plan. Paper only: nothing is sent. Research only, not investment advice.",
     live_section),
    ("Once-only check", "Every schedule on real ticks, and the pick tested once on unseen days. "
     "Research only, not investment advice.", check_section),
    ("Optimal schedules", "Almgren–Chriss and Obizhaeva–Wang, solved exactly in your browser. "
     "Research only, not investment advice.", ac_section),
    ("Simple schedules", "All at once, evenly over time, by volume, or by a share of volume: what "
     "each costs on Binance futures ticks. Research only, not investment advice.",
     schedules_section),
    ("What a large order faces", "How far the price moves when you trade, how fast it comes back, "
     "and when the day's volume arrives, on Binance futures ticks. Research only, not investment "
     "advice.",
     impact_section),
]


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def build_html(d: dict) -> str:
    parts, nav = [], []
    for title, blurb, make in SECTIONS:
        sid = _slug(title)
        nav.append(f'<li><a href="#{sid}">{title}</a></li>')
        parts.append(f'<section id="{sid}">\n<h2>{title}</h2>\n<p>{blurb}</p>\n{make(d)}\n'
                     "</section>")
    dk, s = plots.DARK, plots.SERIES
    return PAGE.substitute(
        updated=datetime.date.today().strftime("%d %b %Y").lstrip("0"),
        icon=ICON, font=FONT, repo=REPO,
        surface=plots.SURFACE, text=plots.TEXT, text2=plots.TEXT_2, grid=plots.GRID,
        accent=s[0], accent2=s[1], green=s[2], violet=s[6], muted=plots.MUTED,
        d_surface=dk[plots.SURFACE], d_text=dk[plots.TEXT], d_text2=dk[plots.TEXT_2],
        d_grid=dk[plots.GRID], d_accent=dk[s[0]], d_accent2=dk[s[1]], d_green=dk[s[2]],
        d_violet=dk[s[6]], d_muted="#6b6a64",
        nav="\n".join(nav), sections="\n".join(parts),
    )
