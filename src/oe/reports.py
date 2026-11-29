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


def _kyle_day(sym: str, day, w_s: int) -> tuple[np.ndarray, np.ndarray]:
    """Net flow (USDT) and mid move (bp) per window. The per-second table has no mid at midnight,
    so the windows stop at the last second with a mid (23:59:59)."""
    s = days.load_seconds(sym, day)
    start = days.day_start(day)
    flow = (s["buy_notional"] - s["sell_notional"]).to_numpy()
    return impact.kyle_windows(s["t"].to_numpy(), s["mid"].to_numpy(), s["t"].to_numpy(), flow,
                               1.0, w_s * 1000, start, start + impact.DAY_MS - 1000)


def _day_vol_bp(sym: str, day) -> float:
    """The day's volatility (bp per day) from 1 s mid returns (the same day: a measurement, not a
    forecast). On a wide-spread contract the bid-ask bounce of the mid inflates it a little."""
    m = days.load_seconds(sym, day)["mid"].to_numpy()
    return float(np.nanstd(np.diff(np.log(m))) * np.sqrt(86_400) * 1e4)


def _r2(f, dm, lam):
    return float(1 - np.sum((dm - lam * f) ** 2) / np.sum((dm - dm.mean()) ** 2))


def impact_report(out: Path) -> dict:
    """Kyle's λ by window, the response after the largest aggressor orders and its decay, intraday
    volume and spread profiles, book depth. Printed fits use all days; every held-out score fits on
    3 day-blocks and scores the 4th."""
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
        vol = {d: _day_vol_bp(sym, d) for d in dl}
        notional = {d: info[d]["day_notional"] for d in dl}

        def adv(dd, notional=notional):
            return float(np.median([notional[d] for d in dd]))

        kyle = {}
        for w in WINDOWS_S:
            per = {d: _kyle_day(sym, d, w) for d in dl}
            out_w = {}
            # flow as a share of the median day's value over the FIT days (no same-day total);
            # raw: dm = λ·F; scaled: dm = k·σ_day·F (σ the same day's, in bp per day)
            for name, scale in (("raw", lambda d: 1.0), ("scaled", vol.__getitem__)):
                def stack(dd, n, scale=scale, per=per):
                    return (np.concatenate([per[d][0] * scale(d) / n for d in dd]),
                            np.concatenate([per[d][1] for d in dd]))
                fit = impact.fit_kyle(*stack(dl, adv(dl)))
                oos = []
                for fd, td in blocks:
                    lam = impact.fit_kyle(*stack(fd, adv(fd)))["lambda"]
                    oos.append(_r2(*stack(td, adv(fd)), lam))
                out_w[name] = {**fit, "r2_heldout": oos}
            out_w["raw"]["bp_per_1pct"] = out_w["raw"]["lambda"] * 0.01
            kyle[w] = out_w
        lam60 = []
        for d in dl:
            per_f, per_m = _kyle_day(sym, d, 60)
            per_f = per_f / adv(dl)
            lam60.append(np.sum(per_f * per_m) / np.sum(per_f * per_f))
        lam60 = np.array(lam60)
        vols = np.array([vol[d] for d in dl])
        # response after the largest orders, pooled as sums / counts
        def resp(dd, info=info):
            s = np.sum([info[d]["resp_sum"] for d in dd], axis=0)
            n = np.sum([info[d]["resp_n"] for d in dd], axis=0)
            return s / n
        taus = np.array(days.TAUS_S, float)
        r_all = resp(dl)
        # the move at τ=0 is mostly quotes stamped a few ms later; the decay is fitted from 1 s
        k1 = taus >= 1
        dec = impact.fit_decay(taus[k1] - 1, r_all[k1])
        dec_err, base_err = [], []
        for fd, td in blocks:
            p = impact.fit_decay(taus[k1] - 1, resp(fd)[k1])
            pred = p["Rinf"] + (p["R0"] - p["Rinf"]) * np.exp(-(taus[k1] - 1) / p["T"])
            dec_err.append(float(np.mean(np.abs(resp(td)[k1] - pred))))
            base_err.append(float(np.mean(np.abs(resp(td)[k1] - resp(fd)[k1].mean()))))
        share = np.array([info[d]["vol_share"] for d in dl])
        spr = np.array([info[d]["spread_bp"] for d in dl])
        prof_corr = [float(np.corrcoef(share[[dl.index(d) for d in td]].mean(0),
                                       share[[dl.index(d) for d in fd]].mean(0))[0, 1])
                     for fd, td in blocks]
        prof_err = [float(np.mean(np.abs(share[[dl.index(d) for d in td]].mean(0)
                                         / share[[dl.index(d) for d in fd]].mean(0) - 1)))
                    for fd, td in blocks]
        dep = [info[d]["depth"] for d in dl]
        day_value = np.array([info[d]["day_notional"] for d in dl])
        res[sym] = {
            "days": len(dl), "day_notional_median": float(np.median(day_value)),
            "big_min_notional_median": float(np.median([info[d]["big_min_notional"] for d in dl])),
            "kyle": {str(k): v for k, v in kyle.items()}, "taus": taus.tolist(),
            "lam60_vol_corr": float(np.corrcoef(lam60, vols)[0, 1]),
            "lam60_cv": float(lam60.std() / lam60.mean()),
            "lam60_scaled_cv": float((lam60 / vols).std() / (lam60 / vols).mean()),
            "vol_bp_median": float(np.median(vols)),
            "response": r_all.tolist(), "decay": dec, "decay_err": dec_err,
            "decay_base_err": base_err, "vol_share": share.mean(0).tolist(),
            "spread_bp": np.nanmean(spr, 0).tolist(), "profile_corr": prof_corr,
            "profile_err": prof_err,
            "depth_1pct": float(np.median([x["notional_1pct"] for x in dep])),
            "depth_slope": float(np.median([x["slope_per_pct"] for x in dep])),
            "mean_spread_bp": float(np.mean([info[d]["mean_spread_bp"] for d in dl]))}
        r = res[sym]
        k60, k3600 = kyle[60]["scaled"], kyle[3600]["scaled"]

        def fmt(x, digits):
            v = x["lambda"] * (0.01 if digits == 2 else 1)
            return (f"{v:.{digits}f} (R² in {x['r2']:.2f}, held-out blocks "
                    f"{min(x['r2_heldout']):.2f} to {max(x['r2_heldout']):.2f})")

        pr[f"{sym} λ raw (bp per 1% of a median day's value)"] = ", ".join(
            f"{w}s {fmt(kyle[w]['raw'], 2)}" for w in WINDOWS_S)
        pr[f"{sym} volatility-scaled k (move = k·σ_day·share)"] = ", ".join(
            f"{w}s {fmt(kyle[w]['scaled'], 3)}" for w in WINDOWS_S)
        pr[f"{sym} per-day λ (60 s)"] = (
            f"corr with the day's volatility {r['lam60_vol_corr']:.2f}; spread across days "
            f"(sd/mean) {r['lam60_cv']:.2f} raw, {r['lam60_scaled_cv']:.2f} after dividing by "
            f"volatility; median daily volatility {r['vol_bp_median']:.0f} bp")
        pr[f"{sym} concave fit, scaled (60 s, 3600 s)"] = (
            f"β {k60['beta']:.2f}, {k3600['beta']:.2f}")
        pr[f"{sym} response after the largest 1% of orders (bp)"] = (
            ", ".join(f"{int(t)}s {v:+.2f}" for t, v in zip(taus, r_all, strict=True))
            + f"; orders ≥ {r['big_min_notional_median']:,.0f} USDT (median day)")
        pr[f"{sym} decay fit from 1 s"] = (
            f"at 1 s {dec['R0']:.2f} bp, permanent {dec['Rinf']:.2f} bp, time {dec['T']:.1f} s; "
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
        k1 = taus >= 1
        r1 = np.array(r["response"])[k1]
        ax.plot(taus[k1], 100 * r1 / r1[0], "o-", color=c[i], ms=5, lw=2, label=sym)
    ax.set_ylim(0, 110)
    ax.legend(fontsize=9, frameon=False, loc="lower left")
    ax.set_xlabel("seconds after the order")
    ax.set_ylabel("share of the 1-second move still there (%)")
    ax.set_title("After the largest 1% of orders, how much of the move stays", loc="left")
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
