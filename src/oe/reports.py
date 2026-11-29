"""Every number in the README comes from one of these reports (`oe report <topic>`)."""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from oe import binance, days, impact, plots

DOCS = Path("docs/data")
WINDOWS_S = (1, 10, 60, 300, 3600)


def _nulls(x):
    """NaN/inf -> None so the json is valid."""
    if isinstance(x, dict):
        return {k: _nulls(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_nulls(v) for v in x]
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x


def _kyle_day(sym: str, day, w_s: int, notional: float) -> tuple[np.ndarray, np.ndarray]:
    s = days.load_seconds(sym, day)
    start = days.day_start(day)
    flow = (s["buy_notional"] - s["sell_notional"]).to_numpy()
    return impact.kyle_windows(s["t"].to_numpy(), s["mid"].to_numpy(), s["t"].to_numpy(), flow,
                               notional, w_s * 1000, start, start + impact.DAY_MS)


def _r2(f, dm, lam):
    return float(1 - np.sum((dm - lam * f) ** 2) / np.sum((dm - dm.mean()) ** 2))


def impact_report(out: Path) -> dict:
    """Kyle's λ by window, the response after the largest aggressor orders and its decay, intraday
    volume and spread profiles, book depth; each fitted on 3 day-blocks and scored on the 4th."""
    sample = binance.sample_days()
    rows = days.reduce_all(sample)
    have = {(r["symbol"], r["day"]): r for r in rows if r}
    pr = {"sample": f"{len(sample)} days ({sample[0]} to {sample[-1]}), {len(have)} of "
                    f"{len(rows)} symbol-days read"}
    res = {}
    for sym in days.SYMBOLS:
        dl = [d for d in sample if (sym, d.isoformat()) in have]
        info = {d: have[(sym, d.isoformat())] for d in dl}
        blocks = impact.day_blocks(dl, 4)
        kyle = {}
        for w in WINDOWS_S:
            per = {d: _kyle_day(sym, d, w, info[d]["day_notional"]) for d in dl}
            f = np.concatenate([per[d][0] for d in dl])
            dm = np.concatenate([per[d][1] for d in dl])
            fit = impact.fit_kyle(f, dm)
            oos = []
            for fd, td in blocks:
                ff = np.concatenate([per[d][0] for d in fd])
                fm = np.concatenate([per[d][1] for d in fd])
                tf = np.concatenate([per[d][0] for d in td])
                tm = np.concatenate([per[d][1] for d in td])
                oos.append(_r2(tf, tm, impact.fit_kyle(ff, fm)["lambda"]))
            kyle[w] = {**fit, "bp_per_1pct": fit["lambda"] * 0.01, "r2_heldout": oos}
        # response after the largest orders, pooled as sums / counts
        def resp(dd, info=info):
            s = np.sum([info[d]["resp_sum"] for d in dd], axis=0)
            n = np.sum([info[d]["resp_n"] for d in dd], axis=0)
            return s / n
        taus = np.array(days.TAUS_S, float)
        r_all = resp(dl)
        dec = impact.fit_decay(taus, r_all)
        dec_err, base_err = [], []
        for fd, td in blocks:
            p = impact.fit_decay(taus, resp(fd))
            pred = p["Rinf"] + (p["R0"] - p["Rinf"]) * np.exp(-taus / p["T"])
            dec_err.append(float(np.mean(np.abs(resp(td) - pred))))
            base_err.append(float(np.mean(np.abs(resp(td) - resp(fd).mean()))))
        vol = np.array([info[d]["vol_share"] for d in dl])
        spr = np.array([info[d]["spread_bp"] for d in dl])
        prof_corr = [float(np.corrcoef(vol[[dl.index(d) for d in td]].mean(0),
                                       vol[[dl.index(d) for d in fd]].mean(0))[0, 1])
                     for fd, td in blocks]
        prof_err = [float(np.mean(np.abs(vol[[dl.index(d) for d in td]].mean(0)
                                         / vol[[dl.index(d) for d in fd]].mean(0) - 1)))
                    for fd, td in blocks]
        dep = [info[d]["depth"] for d in dl]
        notional = np.array([info[d]["day_notional"] for d in dl])
        res[sym] = {
            "days": len(dl), "day_notional_median": float(np.median(notional)),
            "big_min_notional_median": float(np.median([info[d]["big_min_notional"] for d in dl])),
            "kyle": {str(k): v for k, v in kyle.items()}, "taus": taus.tolist(),
            "response": r_all.tolist(), "decay": dec, "decay_err": dec_err,
            "decay_base_err": base_err, "vol_share": vol.mean(0).tolist(),
            "spread_bp": np.nanmean(spr, 0).tolist(), "profile_corr": prof_corr,
            "profile_err": prof_err,
            "depth_1pct": float(np.median([x["notional_1pct"] for x in dep])),
            "depth_slope": float(np.median([x["slope_per_pct"] for x in dep])),
            "mean_spread_bp": float(np.mean([info[d]["mean_spread_bp"] for d in dl]))}
        r = res[sym]
        k60, k3600 = kyle[60], kyle[3600]
        pr[f"{sym} λ (bp per 1% of the day's notional)"] = ", ".join(
            f"{w}s {kyle[w]['bp_per_1pct']:.2f} (R² in {kyle[w]['r2']:.2f}, held out "
            f"{np.mean(kyle[w]['r2_heldout']):.2f})" for w in WINDOWS_S)
        pr[f"{sym} concave fit (60 s, 3600 s)"] = (f"β {k60['beta']:.2f}, {k3600['beta']:.2f}")
        pr[f"{sym} response after the largest 1% of orders (bp)"] = (
            ", ".join(f"{int(t)}s {v:+.2f}" for t, v in zip(taus, r_all, strict=True))
            + f"; orders ≥ {r['big_min_notional_median']:,.0f} USDT (median day)")
        pr[f"{sym} decay fit"] = (
            f"R0 {dec['R0']:.2f} bp, permanent {dec['Rinf']:.2f} bp, time {dec['T']:.1f} s; "
            f"held-out miss {np.mean(dec_err):.2f} bp vs flat guess {np.mean(base_err):.2f} bp")
        busiest = int(np.argmax(r["vol_share"]))
        pr[f"{sym} intraday volume"] = (
            f"busiest 30 min {busiest // 2:02d}:{30 * (busiest % 2):02d} UTC "
            f"({max(r['vol_share']):.1%} of the day), quietest {min(r['vol_share']):.1%}; held-out "
            f"profile corr {np.mean(prof_corr):.2f}, typical bucket miss {np.mean(prof_err):.0%}")
        pr[f"{sym} depth"] = (
            f"{r['depth_1pct'] / 1e6:,.1f}M USDT within 1% of the mid (median snapshot), "
            f"{r['depth_1pct'] / r['day_notional_median']:.1%} of a median day's traded notional; "
            f"mean quoted spread {r['mean_spread_bp']:.2f} bp")
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "impact.json").write_text(json.dumps(_nulls({"symbols": list(res), "stats": res,
                                                         "windows": list(WINDOWS_S)})))
    _impact_charts(out, res)
    return pr


def _impact_charts(out: Path, res: dict) -> None:
    c = plots.SERIES
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for i, (sym, r) in enumerate(res.items()):
        taus = np.array(r["taus"])
        ax.plot(taus, r["response"], "o", color=c[i], ms=5)
        d = r["decay"]
        grid = np.linspace(0, taus.max(), 300)
        fit = d["Rinf"] + (d["R0"] - d["Rinf"]) * np.exp(-grid / d["T"])
        ax.plot(grid, fit, color=c[i], lw=2)
        plots.label_line_end(ax, grid[-1], float(fit[-1]), sym, c[i])
    ax.axhline(0, color=plots.TEXT, lw=0.8)
    ax.set_xlabel("seconds after the order")
    ax.set_ylabel("mid move in the order's direction (bp)")
    ax.set_title("After the largest 1% of orders, the price comes partly back", loc="left")
    fig.tight_layout()
    plots.save(fig, out, "response")

    fig, ax = plt.subplots(figsize=(8, 4.2))
    for i, (sym, r) in enumerate(res.items()):
        x = np.arange(48) / 2
        ax.plot(x, 100 * np.array(r["vol_share"]), color=c[i], lw=2, label=sym)
    ax.set_xticks(range(0, 25, 3), [f"{h:02d}:00" for h in range(0, 25, 3)])
    ax.set_xlabel("time of day (UTC)")
    ax.set_ylabel("share of the day's volume per 30 min (%)")
    ax.legend(fontsize=9, frameon=False)
    ax.set_title("When the day's volume comes", loc="left")
    fig.tight_layout()
    plots.save(fig, out, "profile")


REPORTS: dict = {"impact": impact_report}
