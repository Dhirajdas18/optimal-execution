"""Every number in the README comes from one of these reports (`oe report <topic>`)."""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from oe import ac, binance, days, execution, impact, ow, plots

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


SIZES = (0.001, 0.01, 0.05)  # share of the median day's traded value
HORIZONS_S = (600, 3600, 14_400)
SCHEDULES = ("once", "twap", "vwap", "pov5", "pov20")
STARTS_PER_DAY = 6
SCHED_SEED = 20261203


def _fit_params(sym: str, used: list, info: dict, flows: dict) -> dict:
    """λ (1 s), decay, book density, volume curve, ADV, σ and half-spread from the days `used`."""
    adv = float(np.median([info[e]["day_notional"] for e in used]))
    f = np.concatenate([flows[e][0] / adv for e in used])
    m = np.concatenate([flows[e][1] for e in used])
    lam = float(np.sum(f * m) / np.sum(f * f))
    taus = np.array(days.TAUS_S, float)
    r = (np.sum([info[e]["resp_sum"] for e in used], 0)
         / np.sum([info[e]["resp_n"] for e in used], 0))
    k1 = taus >= 1
    dec = impact.fit_decay(taus[k1] - 1, r[k1])
    return {"lam": lam, "adv": adv, "g_inf": float(np.clip(dec["Rinf"] / dec["R0"], 0, 1)),
            "T": dec["T"],
            "density": float(np.median([info[e]["depth"]["slope_per_pct"] for e in used])) / 100,
            "curve": np.mean([info[e]["vol_share"] for e in used], 0),
            # root-mean-square of the days' volatilities: the pooled risk across days
            "sigma_s": float(np.sqrt(np.mean([_day_vol_bp(sym, e) ** 2 for e in used])))
            / np.sqrt(86_400),
            "half_spread": float(np.mean([info[e]["mean_spread_bp"] for e in used])) / 2}


def _loo_params(sym: str, dl: list, info: dict) -> dict:
    """Per order day: the parameters from the OTHER days."""
    flows = {d: _kyle_day(sym, d, 1) for d in dl}
    return {d: _fit_params(sym, [e for e in dl if e != d], info, flows) for d in dl}


def frozen_params(sym: str) -> dict:
    """The parameters from all fit-zone days, frozen for the check."""
    sample = binance.sample_days()
    info = {d: days.reduce_day(sym, d) for d in sample}
    dl = [d for d in sample if info[d]]
    return _fit_params(sym, dl, info, {d: _kyle_day(sym, d, 1) for d in dl})


def _children(sched: str, sec, start: int, n: int, q: float, curve) -> np.ndarray:
    if sched == "once":
        return execution.schedule_once(n, q)
    if sched == "twap":
        return execution.schedule_twap(n, q)
    if sched == "vwap":
        t = (sec["t"].to_numpy()[start:start + n] - sec["t"].to_numpy()[0]) // 1000
        return execution.schedule_vwap(t, q, curve)
    mv = (sec["buy_notional"] + sec["sell_notional"]).to_numpy()[start:start + n]
    return execution.schedule_pov(mv, q, 0.05 if sched == "pov5" else 0.20)


def schedule_runs(mults=(1.0,)) -> pd.DataFrame:
    """Every order (symbol, day, start, side) × size × horizon × schedule × λ multiplier."""
    sample = binance.sample_days()
    rng = np.random.default_rng(SCHED_SEED)
    rows = []
    for sym in days.SYMBOLS:
        info = {d: days.reduce_day(sym, d) for d in sample}
        dl = [d for d in sample if info[d]]
        par = _loo_params(sym, dl, info)
        for d in dl:
            sec = days.load_seconds(sym, d).ffill()
            # quotes can start late (2023-05-17: 08:46 UTC); starts only where a mid exists
            first = int(np.argmax(np.isfinite(sec["mid"].to_numpy())))
            starts = rng.integers(first, 86_400 - max(HORIZONS_S), STARTS_PER_DAY)
            sides = rng.choice([-1, 1], STARTS_PER_DAY)
            for st, side in zip(starts, sides, strict=True):
                for size in SIZES:
                    q = size * par[d]["adv"]
                    for h in HORIZONS_S:
                        for sched in SCHEDULES:
                            x = _children(sched, sec, int(st), h, q, par[d]["curve"])
                            for mult in mults:
                                r = execution.run_order(sec, int(side), q, int(st), x,
                                                        {**par[d], "mult": mult})
                                rows.append({"symbol": sym, "day": d.isoformat(),
                                             "start": int(st),
                                             "side": int(side), "size": size, "horizon": h,
                                             "schedule": sched, "mult": mult, **r})
    return pd.DataFrame(rows)


def schedules_report(out: Path) -> dict:
    """Cost of the simple schedules on the fit-zone days, with own impact; λ ×0.5 and ×2 beside."""
    runs = schedule_runs(mults=(0.5, 1.0, 2.0))
    if runs["cost"].isna().any():
        raise ValueError("an order has no cost (missing mid)")
    runs["expected"] = runs["book"] + runs["impact"]  # the market's own move averages zero
    base = runs[runs["mult"] == 1.0]
    g = base.groupby(["symbol", "size", "horizon", "schedule"]).agg(
        cost=("cost", "mean"), sd=("cost", "std"), drift=("drift", "mean"),
        drift_sd=("drift", "std"), expected=("expected", "mean"),
        impact=("impact", "mean"), book=("book", "mean"), filled=("filled", "mean"),
        min_filled=("filled", "min"), n=("cost", "size")).reset_index()
    g["drift_se"] = g["drift_sd"] / np.sqrt(g["n"])
    sens = runs.groupby(["symbol", "size", "horizon", "schedule", "mult"])["expected"].mean()
    pr = {"orders": f"{base.groupby(['symbol', 'day', 'start']).ngroups} parent orders "
                    f"({STARTS_PER_DAY} a day, 16 days, 3 symbols) × {len(SIZES)} sizes × "
                    f"{len(HORIZONS_S)} horizons × {len(SCHEDULES)} schedules"}
    for sym in days.SYMBOLS:
        for size in SIZES:
            parts = []
            for h in HORIZONS_S:
                c = g[(g["symbol"] == sym) & (g["size"] == size) & (g["horizon"] == h)]
                c = c.set_index("schedule")
                parts.append(f"{h // 60} min: " + ", ".join(
                    f"{k} {c.loc[k, 'expected']:.2f} (risk ±{c.loc[k, 'drift_sd']:.1f})"
                    + (f" ({c.loc[k, 'filled']:.0%} filled)" if c.loc[k, "filled"] < 0.999 else "")
                    for k in SCHEDULES))
            pr[f"{sym} {size:.1%} of a day, expected cost (book + own impact) bp, risk = sd of "
               f"the market's move"] = "; ".join(parts)
            c = g[(g["symbol"] == sym) & (g["size"] == size) & (g["schedule"] == "twap")]
            pr[f"{sym} {size:.1%} TWAP market's move in this sample (mean ± SE) bp"] = ", ".join(
                f"{h // 60} min {r['drift']:+.2f} ± {r['drift_se']:.2f}"
                for h, r in zip(c["horizon"], c.to_dict("records"), strict=True))
        c = g[(g["symbol"] == sym) & (g["size"] == 0.01) & (g["horizon"] == 3600)].set_index(
            "schedule")
        pr[f"{sym} 1%/60 min split (book, own impact, drift) bp"] = ", ".join(
            f"{k} {c.loc[k, 'book']:.2f}/{c.loc[k, 'impact']:.2f}/{c.loc[k, 'drift']:+.2f}"
            for k in SCHEDULES)
        pr[f"{sym} 1%/60 min TWAP expected cost with λ ×0.5, ×1, ×2"] = ", ".join(
            f"{sens.loc[(sym, 0.01, 3600, 'twap', m)]:.2f}" for m in (0.5, 1.0, 2.0)) + " bp"
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "schedules.json").write_text(json.dumps(_nulls(
        {"symbols": list(days.SYMBOLS), "sizes": list(SIZES), "horizons": list(HORIZONS_S),
         "schedules": list(SCHEDULES), "rows": g.to_dict("records")})))
    _schedule_charts(out, g)
    return pr


def _schedule_charts(out: Path, g: pd.DataFrame) -> None:
    c = plots.SERIES
    names = {"once": "all at once", "twap": "TWAP", "vwap": "VWAP", "pov5": "POV 5%",
             "pov20": "POV 20%"}
    fig, axes = plt.subplots(1, 3, figsize=(11, 4), sharey=False)
    for ax, sym in zip(axes, days.SYMBOLS, strict=True):
        for i, k in enumerate(SCHEDULES):
            r = g[(g["symbol"] == sym) & (g["size"] == 0.01) & (g["schedule"] == k)
                  & (g["min_filled"] >= 0.95)]  # an unfinished order's cost isn't comparable
            ax.errorbar(r["horizon"] / 60 * (1 + 0.04 * (i - 2)), r["expected"],
                        yerr=r["drift_sd"] / 4, fmt="o-", color=c[i], lw=1.8, ms=5, capsize=0,
                        label=names[k])
        ax.set_xscale("log")
        ax.set_xticks([10, 60, 240], ["10 min", "1 h", "4 h"])
        ax.set_title(sym, loc="left", fontsize=10)
        ax.axhline(0, color=plots.TEXT, lw=0.6)
    axes[0].set_ylabel("expected cost of 1% of a day (bp)")
    axes[1].legend(fontsize=8, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.12),
                   ncol=5)
    fig.suptitle("Expected cost (book + own impact) by schedule and time allowed\n"
                 "bars: a quarter of the market move's spread (risk); POV only where every order "
                 "finished 95%+",
                 x=0.01, ha="left")
    fig.tight_layout()
    plots.save(fig, out, "schedules")


KAPPA_T = (0.0, 0.5, 1.0, 2.0, 4.0, 8.0)


def ac_params(p: dict) -> dict:
    """Almgren–Chriss inputs in bp and USDT from the simulator's parameters (stated mapping):
    permanent γ = λ·g∞/ADV; temporary η = λ·(1 − g∞)/(ADV·(1 − e^(−1/T))), the steady push of a
    constant rate under finding 1's fade; ε the mean half-spread; σ per second; τ = 1 s."""
    fade = 1 - np.exp(-1 / p["T"]) if p["T"] > 0 else 1.0
    return {"gamma": p["lam"] * p["g_inf"] / p["adv"],
            "eta": p["lam"] * (1 - p["g_inf"]) / (p["adv"] * fade),
            "eps": p["half_spread"], "sigma": p["sigma_s"]}


def ac_runs() -> pd.DataFrame:
    """AC schedules over the urgency grid on the same orders as the schedules report."""
    sample = binance.sample_days()
    rng = np.random.default_rng(SCHED_SEED)
    rows = []
    for sym in days.SYMBOLS:
        info = {d: days.reduce_day(sym, d) for d in sample}
        dl = [d for d in sample if info[d]]
        par = _loo_params(sym, dl, info)
        for d in dl:
            sec = days.load_seconds(sym, d).ffill()
            first = int(np.argmax(np.isfinite(sec["mid"].to_numpy())))
            starts = rng.integers(first, 86_400 - max(HORIZONS_S), STARTS_PER_DAY)
            sides = rng.choice([-1, 1], STARTS_PER_DAY)
            a = ac_params(par[d])
            for st, side in zip(starts, sides, strict=True):
                for size in SIZES:
                    q = size * par[d]["adv"]
                    for h in HORIZONS_S:
                        for kt in KAPPA_T:
                            x = ac.trajectory(q, float(h), h, kt / h)
                            child = ac.trades(x)
                            r = execution.run_order(sec, int(side), q, int(st), child, par[d])
                            e = ac.expected_cost(x, 1.0, a["eps"], a["eta"], a["gamma"])
                            v = ac.variance(x, 1.0, a["sigma"])
                            rows.append({"symbol": sym, "size": size, "horizon": h, "kT": kt,
                                         **r, "expected": r["book"] + r["impact"],
                                         "ac_E": e / q, "ac_var": v / q**2})
    out = pd.DataFrame(rows)
    if out["cost"].isna().any():
        raise ValueError("an order has no cost (missing mid)")
    return out


def ac_report(out: Path) -> dict:
    """AC schedules (κT 0 = TWAP … 8) on the 288 orders: simulated expected cost and risk against
    the model's own E/X and √V/X under the stated mapping."""
    runs = ac_runs()
    g = runs.groupby(["symbol", "size", "horizon", "kT"]).agg(
        expected=("expected", "mean"), risk=("drift", "std"), ac_E=("ac_E", "mean"),
        ac_var=("ac_var", "mean"), n=("cost", "size")).reset_index()
    g["ac_risk"] = np.sqrt(g["ac_var"])  # pooled over orders, like the simulated spread
    k1 = ac.kappa(1e-6, 0.95, 2.5e-6, 2.5e-7, 1.0)
    pr = {"paper's Table 1 (1e6 shares, $50, 5 days, N 5)": f"κ {k1:.3f} a day, κT {5 * k1:.2f}",
          "orders": f"{int(g['n'].iloc[0]) * len(days.SYMBOLS)} parent orders, κT in "
                    f"{', '.join(f'{k:g}' for k in KAPPA_T)} (0 = TWAP)"}
    for sym in days.SYMBOLS:
        for h in HORIZONS_S:
            c = g[(g["symbol"] == sym) & (g["size"] == 0.01) & (g["horizon"] == h)]
            key = f"{sym} 1% in {h // 60} min: κT → simulated cost/risk | AC cost/risk (bp)"
            pr[key] = ", ".join(
                f"{r['kT']:g}: {r['expected']:.2f}/{r['risk']:.1f} | "
                f"{r['ac_E']:.2f}/{r['ac_risk']:.1f}" for r in c.to_dict("records"))
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "ac.json").write_text(json.dumps(_nulls({"kT": list(KAPPA_T),
                                                     "rows": g.to_dict("records")})))
    _ac_chart(out, g)
    return pr


def _ac_chart(out: Path, g: pd.DataFrame) -> None:
    c = plots.SERIES
    fig, axes = plt.subplots(1, 3, figsize=(11, 4))
    for ax, sym in zip(axes, days.SYMBOLS, strict=True):
        for i, h in enumerate(HORIZONS_S):
            r = g[(g["symbol"] == sym) & (g["size"] == 0.01) & (g["horizon"] == h)]
            ax.plot(r["risk"], r["expected"], "o-", color=c[i], lw=2, ms=5,
                    label=f"{h // 60} min, simulated")
            ax.plot(r["ac_risk"], r["ac_E"], "--", color=c[i], lw=1.2,
                    label=f"{h // 60} min, model")
        ax.set_title(sym, loc="left", fontsize=10)
        ax.set_xlabel("risk: spread of the market's move (bp)")
    axes[0].set_ylabel("expected cost of 1% of a day (bp)")
    axes[1].legend(fontsize=8, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16),
                   ncol=3)
    fig.suptitle("Almgren–Chriss frontier: more urgency (left on each line) costs more, risks less",
                 x=0.01, ha="left")
    fig.tight_layout()
    plots.save(fig, out, "ac_frontier")


def ow_params(p: dict) -> dict:
    """Obizhaeva–Wang inputs in bp and USDT from the simulator's own-impact model (stated mapping):
    total push per unit 1/q = λ/ADV, permanent λ_ow = g∞/q, resilience ρ = 1/T (finding 1)."""
    q = p["adv"] / p["lam"]
    return {"q": q, "lam": p["g_inf"] / q, "rho": 1 / p["T"]}


def ow_children(q_total: float, n: int, rho: float) -> np.ndarray:
    """OW's schedule in one-second steps: the start block in the first second, the end block in
    the last, the rest evenly in between."""
    b = ow.schedule(q_total, float(n), rho)["x0"]
    x = np.zeros(n)
    x[1:-1] = (q_total - 2 * b) / (n - 2)
    x[0] += b
    x[-1] += b
    return x


def ow_report(out: Path) -> dict:
    """OW on the 288 orders (1% of a day): its own predicted saving over TWAP, and TWAP, AC κT = 8
    and OW run through the simulator (expected cost and risk)."""
    sample = binance.sample_days()
    rng = np.random.default_rng(SCHED_SEED)
    rows = []
    for sym in days.SYMBOLS:
        info = {d: days.reduce_day(sym, d) for d in sample}
        dl = [d for d in sample if info[d]]
        par = _loo_params(sym, dl, info)
        for d in dl:
            sec = days.load_seconds(sym, d).ffill()
            first = int(np.argmax(np.isfinite(sec["mid"].to_numpy())))
            starts = rng.integers(first, 86_400 - max(HORIZONS_S), STARTS_PER_DAY)
            sides = rng.choice([-1, 1], STARTS_PER_DAY)
            w = ow_params(par[d])
            for st, side in zip(starts, sides, strict=True):
                for size in SIZES:
                    q = size * par[d]["adv"]
                    for h in HORIZONS_S:
                        if size != 0.01:
                            continue
                        plans = {"twap": execution.schedule_twap(h, q),
                                 "ac8": ac.trades(ac.trajectory(q, float(h), h, 8 / h)),
                                 "ow": ow_children(q, h, w["rho"])}
                        pred = ow.saving(q, float(h), w["rho"], w["q"], w["lam"])
                        secs = np.arange(h, dtype=float)
                        for name, x in plans.items():
                            r = execution.run_order(sec, int(side), q, int(st), x, par[d])
                            # the same pieces priced in OW's own block book (bp of the order)
                            own_world = ow.cost(x, secs, w["rho"], w["q"], w["lam"]) / q
                            rows.append({"symbol": sym, "horizon": h, "plan": name,
                                         "expected": r["book"] + r["impact"], "drift": r["drift"],
                                         "book": r["book"], "impact": r["impact"],
                                         "ow_saving": pred, "ow_world": own_world,
                                         "rho_T": w["rho"] * h,
                                         "block_share": 1 / (w["rho"] * h + 2)})
    df = pd.DataFrame(rows)
    if df["expected"].isna().any():
        raise ValueError("an order has no cost (missing mid)")
    g = df.groupby(["symbol", "horizon", "plan"]).agg(
        expected=("expected", "mean"), risk=("drift", "std"), book=("book", "mean"),
        impact=("impact", "mean"), ow_saving=("ow_saving", "mean"), rho_T=("rho_T", "median"),
        ow_world=("ow_world", "mean"),
        block=("block_share", "median"), n=("expected", "size")).reset_index()
    pr = {"orders": f"{int(g['n'].iloc[0]) * len(days.SYMBOLS)} parent orders worth 1% of a day"}
    for sym in days.SYMBOLS:
        for h in HORIZONS_S:
            c = g[(g["symbol"] == sym) & (g["horizon"] == h)].set_index("plan")
            tw, o = c.loc["twap"], c.loc["ow"]
            pr[f"{sym} {h // 60} min"] = (
                f"ρT (median of days) {tw['rho_T']:.1f}, OW end blocks {o['block']:.1%} each; OW "
                f"predicts {tw['ow_saving']:.1%} saving over TWAP; in OW's own book TWAP "
                f"{tw['ow_world']:.2f}, AC κT=8 {c.loc['ac8', 'ow_world']:.2f}, OW "
                f"{o['ow_world']:.2f} bp; simulated expected cost TWAP "
                f"{tw['expected']:.2f}, AC κT=8 {c.loc['ac8', 'expected']:.2f}, "
                f"OW {o['expected']:.2f} bp "
                f"(book OW {o['book']:.2f} vs TWAP {tw['book']:.2f}; own push OW "
                f"{o['impact']:.2f} vs TWAP {tw['impact']:.2f}); risk TWAP {tw['risk']:.1f}, "
                f"AC {c.loc['ac8', 'risk']:.1f}, OW {o['risk']:.1f}")
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "ow.json").write_text(json.dumps(_nulls({"rows": g.to_dict("records")})))
    _ow_chart(out, g)
    return pr


def _ow_chart(out: Path, g: pd.DataFrame) -> None:
    c = plots.SERIES
    names = {"twap": "TWAP", "ac8": "Almgren–Chriss κT = 8", "ow": "Obizhaeva–Wang"}
    fig, axes = plt.subplots(1, 3, figsize=(11, 4))
    for ax, sym in zip(axes, days.SYMBOLS, strict=True):
        x = np.arange(len(HORIZONS_S))
        for i, k in enumerate(names):
            r = g[(g["symbol"] == sym) & (g["plan"] == k)].sort_values("horizon")
            ax.bar(x + (i - 1) * 0.26, r["expected"], 0.26, color=c[i], label=names[k])
        ax.set_xticks(x, ["10 min", "1 h", "4 h"])
        ax.set_title(sym, loc="left", fontsize=10)
    axes[0].set_ylabel("expected cost of 1% of a day (bp)")
    axes[1].legend(fontsize=8, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.1),
                   ncol=3)
    fig.suptitle("Expected cost by schedule in the simulator (book + own push)", x=0.01, ha="left")
    fig.tight_layout()
    plots.save(fig, out, "ow")


CANDIDATES = ("vwap", "ac0.5", "ac1", "ac2", "ac4", "ac8", "ow")


def plan_children(name: str, sec, start: int, h: int, q: float, par: dict) -> np.ndarray:
    """Children (value per second) of a named plan: twap, vwap, ac<κT>, ow."""
    if name in ("twap", "vwap"):
        return _children(name, sec, start, h, q, par["curve"])
    if name.startswith("ac"):
        kt = float(name[2:])
        return ac.trades(ac.trajectory(q, float(h), h, kt / h))
    if name == "ow":
        return ow_children(q, h, ow_params(par)["rho"])
    raise ValueError(name)


def fit_plan_runs() -> pd.DataFrame:
    """TWAP and every candidate on the 288 fit-zone orders (leave-one-day-out parameters)."""
    sample = binance.sample_days()
    rng = np.random.default_rng(SCHED_SEED)
    rows = []
    for sym in days.SYMBOLS:
        info = {d: days.reduce_day(sym, d) for d in sample}
        dl = [d for d in sample if info[d]]
        par = _loo_params(sym, dl, info)
        for d in dl:
            sec = days.load_seconds(sym, d).ffill()
            first = int(np.argmax(np.isfinite(sec["mid"].to_numpy())))
            starts = rng.integers(first, 86_400 - max(HORIZONS_S), STARTS_PER_DAY)
            sides = rng.choice([-1, 1], STARTS_PER_DAY)
            for k, (st, side) in enumerate(zip(starts, sides, strict=True)):
                for size in SIZES:
                    q = size * par[d]["adv"]
                    for h in HORIZONS_S:
                        for name in ("twap", *CANDIDATES):
                            x = plan_children(name, sec, int(st), h, q, par[d])
                            r = execution.run_order(sec, int(side), q, int(st), x, par[d])
                            rows.append({"symbol": sym, "day": d.isoformat(), "order": k,
                                         "size": size, "horizon": h, "plan": name, **r})
    out = pd.DataFrame(rows)
    if out["cost"].isna().any():
        raise ValueError("an order has no cost (missing mid)")
    return out


def fitpick_report(out: Path) -> dict:
    """The pre-registered pick per cell: the candidate with the lowest mean shortfall (fit days)."""
    runs = fit_plan_runs()
    g = runs.groupby(["symbol", "size", "horizon", "plan"])["cost"].mean().unstack("plan")
    picks = {}
    pr = {}
    for (sym, size, h), row in g.iterrows():
        best = min(CANDIDATES, key=lambda k, row=row: row[k])
        picks[f"{sym}|{size}|{h}"] = best
        pr[f"{sym} {size:.1%} {h // 60} min"] = (
            f"pick {best} {row[best]:.2f} bp vs TWAP {row['twap']:.2f}; "
            + ", ".join(f"{k} {row[k]:.2f}" for k in CANDIDATES))
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "fitpick.json").write_text(json.dumps(_nulls(
        {"picks": picks, "candidates": list(CANDIDATES),
         "means": {f"{a}|{b}|{c}": {k: float(v) for k, v in r.items()}
                   for (a, b, c), r in g.iterrows()}})))
    return pr


RUNS = Path("runs")
CHECK_SYMBOLS = ("BTCUSDT", "ETHUSDT")
CHECK_STARTS_SEED = 20261205
BOOT_SEED = 20261131
HEADLINE = (0.01, 3600)


def block_bootstrap_p(x, block: int = 5, draws: int = 10_000, seed: int = BOOT_SEED) -> float:
    """One-sided p for mean > 0: share of moving-block resampled means of the centred series that
    reach the observed mean."""
    x = np.asarray(x, float)
    n, rng = len(x), np.random.default_rng(seed)
    c = x - x.mean()
    starts = rng.integers(0, n - block + 1, size=(draws, -(-n // block)))
    idx = (starts[:, :, None] + np.arange(block)).reshape(draws, -1)[:, :n]
    return float((c[idx].mean(axis=1) >= x.mean()).mean())


def check_report(out: Path) -> dict:
    """The once-only check (runs/preregistration.md). Writes runs/check.json; never runs twice."""
    import datetime as _dt

    path = RUNS / "check.json"
    if path.exists():
        saved = json.loads(path.read_text())
        return {"already run": f"{saved['ran']} (runs/check.json); not run again",
                **saved["printed"]}
    picks = json.loads((DOCS / "fitpick.json").read_text())["picks"]
    cdays = binance.check_days()
    rng = np.random.default_rng(CHECK_STARTS_SEED)
    rows = []
    for sym in CHECK_SYMBOLS:
        par = frozen_params(sym)  # from the fit days only
        reduced = days.reduce_all(cdays, symbols=(sym,))
        for d, info in zip(cdays, reduced, strict=True):
            # draws made for every day, so a missing day doesn't shift the others' orders
            u = rng.random(STARTS_PER_DAY)
            sides = rng.choice([-1, 1], STARTS_PER_DAY)
            if info is None:
                continue
            sec = days.load_seconds(sym, d).ffill()
            first = int(np.argmax(np.isfinite(sec["mid"].to_numpy())))
            starts = (first + u * (86_400 - max(HORIZONS_S) - first)).astype(int)
            for k, (st, side) in enumerate(zip(starts, sides, strict=True)):
                for size in SIZES:
                    q = size * par["adv"]
                    for h in HORIZONS_S:
                        pick = picks[f"{sym}|{size}|{h}"]
                        for name in ("twap", pick):
                            x = plan_children(name, sec, int(st), h, q, par)
                            r = execution.run_order(sec, int(side), q, int(st), x, par)
                            rows.append({"symbol": sym, "day": d.isoformat(), "order": k,
                                         "size": size, "horizon": h,
                                         "plan": "twap" if name == "twap" else "pick",
                                         "pick": pick, **r})
    df = pd.DataFrame(rows)
    if df["cost"].isna().any():
        raise ValueError("an order has no cost (missing mid)")
    wide = df.pivot_table(index=["symbol", "day", "order", "size", "horizon"], columns="plan",
                          values="cost").reset_index()
    wide["gain"] = wide["twap"] - wide["pick"]  # + = the pick was cheaper
    printed = {"check days": f"{len(cdays)} ({cdays[0]} to {cdays[-1]}), "
                             f"{df.groupby(['symbol', 'day']).ngroups} symbol-days with quotes"}
    res = {}
    for sym in CHECK_SYMBOLS:
        for size in SIZES:
            for h in HORIZONS_S:
                c = wide[(wide["symbol"] == sym) & (wide["size"] == size) & (wide["horizon"] == h)]
                daily = c.groupby("day")["gain"].mean()
                p = block_bootstrap_p(daily.to_numpy())
                key = f"{sym}|{size}|{h}"
                res[key] = {"pick": picks[key], "twap": float(c["twap"].mean()),
                            "pick_cost": float(c["pick"].mean()), "gain": float(c["gain"].mean()),
                            "gain_se": float(daily.std(ddof=1) / np.sqrt(len(daily))), "p": p,
                            "orders": len(c), "days": len(daily)}
        hs, hh = HEADLINE
        r = res[f"{sym}|{hs}|{hh}"]
        verdict = "PASS" if r["gain"] > 0 and r["p"] < 0.05 else "FAIL"
        res[f"{sym}|verdict"] = verdict
        printed[f"{sym} headline (1% in 60 min)"] = (
            f"{r['pick']} {r['pick_cost']:.2f} bp vs TWAP {r['twap']:.2f}; gain {r['gain']:+.2f} ± "
            f"{r['gain_se']:.2f} bp (daily SE), p {r['p']:.3f} → {verdict}")
        for size in SIZES:
            printed[f"{sym} {size:.1%} (gain over TWAP, bp, p)"] = ", ".join(
                f"{h // 60} min {res[f'{sym}|{size}|{h}']['pick']} "
                f"{res[f'{sym}|{size}|{h}']['gain']:+.2f} (p {res[f'{sym}|{size}|{h}']['p']:.2f})"
                for h in HORIZONS_S)
    ran = _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    RUNS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_nulls({"ran": ran, "results": res, "printed": printed}), indent=1))
    (DOCS / "check.json").write_text(json.dumps(_nulls({"ran": ran, "results": res})))
    return {"ran": ran, **printed}


def checkview_report(out: Path) -> dict:
    """Print and chart the saved once-only check (runs/check.json); never reruns it."""
    saved = json.loads((RUNS / "check.json").read_text())
    res = saved["results"]
    c = plots.SERIES
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, sym in zip(axes, CHECK_SYMBOLS, strict=True):
        x = np.arange(len(HORIZONS_S))
        for i, size in enumerate(SIZES):
            r = [res[f"{sym}|{size}|{h}"] for h in HORIZONS_S]
            ax.bar(x + (i - 1) * 0.26, [v["gain"] for v in r], 0.26,
                   yerr=[v["gain_se"] for v in r], color=c[i], label=f"{size:.1%} of a day",
                   error_kw={"ecolor": plots.TEXT_2, "lw": 1})
        ax.axhline(0, color=plots.TEXT, lw=0.8)
        ax.set_xticks(x, ["10 min", "1 h", "4 h"])
        ax.set_title(f"{sym}: {res[f'{sym}|verdict']}", loc="left", fontsize=10)
    axes[0].set_ylabel("pick cheaper than TWAP (bp, ± 1 SE)")
    axes[0].legend(fontsize=8, frameon=False, loc="upper center", bbox_to_anchor=(1.05, -0.1),
                   ncol=3)
    fig.suptitle("Once-only check, 30 days of January–March 2024: the 2023 picks against TWAP",
                 x=0.01, ha="left")
    fig.tight_layout()
    plots.save(fig, out, "check")
    cells = {f"{sym} {size:.1%} {h // 60} min": (
        f"{res[f'{sym}|{size}|{h}']['pick']} gain {res[f'{sym}|{size}|{h}']['gain']:+.2f} ± "
        f"{res[f'{sym}|{size}|{h}']['gain_se']:.2f} bp, p {res[f'{sym}|{size}|{h}']['p']:.3f}, "
        f"{res[f'{sym}|{size}|{h}']['orders']} orders on {res[f'{sym}|{size}|{h}']['days']} days")
        for sym in CHECK_SYMBOLS for size in SIZES for h in HORIZONS_S}
    out_d = {"ran": saved["ran"], **saved["printed"], **cells}
    rpath = RUNS / "riskcheck.json"
    if rpath.exists():
        risk = json.loads(rpath.read_text())
        out_d |= {f"risk check ({risk['ran']}) {k}": v for k, v in risk["printed"].items()}
    return out_d


RISK_STARTS_SEED = 20261207
RISK_PLAN = "ac8"
RISK_COST_MARGIN = 1.0  # bp: the cost line reported beside (too noisy to decide with 180 orders)


def sd_gap_p(twap, pick, day, block: int = 5, draws: int = 10_000, seed: int = BOOT_SEED) -> float:
    """One-sided p that the pick's spread of costs is not below TWAP's: share of moving-block
    (by day) resamples where sd(TWAP) − sd(pick) ≤ 0."""
    twap, pick, day = (np.asarray(v) for v in (twap, pick, day))
    days = np.unique(day)
    idx = [np.flatnonzero(day == d) for d in days]
    n, rng = len(days), np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(draws, -(-n // block)))
    sel = (starts[:, :, None] + np.arange(block)).reshape(draws, -1)[:, :n]
    gaps = np.empty(draws)
    for i, row in enumerate(sel):
        o = np.concatenate([idx[k] for k in row])
        gaps[i] = twap[o].std(ddof=1) - pick[o].std(ddof=1)
    return float((gaps <= 0).mean())


def riskcheck_report(out: Path) -> dict:
    """The second once-only check (runs/preregistration-risk.md): does front-loading cut risk
    against TWAP? Extra cost reported beside. Writes runs/riskcheck.json; never runs twice."""
    import datetime as _dt

    path = RUNS / "riskcheck.json"
    if path.exists():
        saved = json.loads(path.read_text())
        return {"already run": f"{saved['ran']} (runs/riskcheck.json); not run again",
                **saved["printed"]}
    rdays = binance.risk_days()
    rng = np.random.default_rng(RISK_STARTS_SEED)
    size, h = HEADLINE
    rows = []
    for sym in CHECK_SYMBOLS:
        par = frozen_params(sym)  # from the fit days only
        reduced = days.reduce_all(rdays, symbols=(sym,))
        for d, info in zip(rdays, reduced, strict=True):
            u = rng.random(STARTS_PER_DAY)
            sides = rng.choice([-1, 1], STARTS_PER_DAY)
            if info is None:
                continue
            sec = days.load_seconds(sym, d).ffill()
            first = int(np.argmax(np.isfinite(sec["mid"].to_numpy())))
            starts = (first + u * (86_400 - max(HORIZONS_S) - first)).astype(int)
            q = size * par["adv"]
            for k, (st, side) in enumerate(zip(starts, sides, strict=True)):
                for name in ("twap", RISK_PLAN):
                    x = plan_children(name, sec, int(st), h, q, par)
                    r = execution.run_order(sec, int(side), q, int(st), x, par)
                    rows.append({"symbol": sym, "day": d.isoformat(), "order": k, "plan": name,
                                 **r})
    df = pd.DataFrame(rows)
    if df["cost"].isna().any():
        raise ValueError("an order has no cost (missing mid)")
    printed = {"risk days": f"{len(rdays)} ({rdays[0]} to {rdays[-1]}), "
                            f"{df.groupby(['symbol', 'day']).ngroups} symbol-days with quotes"}
    res = {}
    for sym in CHECK_SYMBOLS:
        w = df[df["symbol"] == sym].pivot_table(index=["day", "order"], columns="plan",
                                                values="cost").reset_index()
        sd_t, sd_p = w["twap"].std(ddof=1), w[RISK_PLAN].std(ddof=1)
        p_risk = sd_gap_p(w["twap"], w[RISK_PLAN], w["day"])
        extra = (w[RISK_PLAN] - w["twap"]).groupby(w["day"]).mean()
        p_cost = block_bootstrap_p((RISK_COST_MARGIN - extra).to_numpy())
        ok = sd_p < sd_t and p_risk < 0.05  # pass or fail on risk; the cost is reported beside
        res[sym] = {"sd_twap": float(sd_t), "sd_pick": float(sd_p), "p_risk": p_risk,
                    "extra_cost": float(extra.mean()),
                    "extra_se": float(extra.std(ddof=1) / np.sqrt(len(extra))), "p_cost": p_cost,
                    "orders": len(w), "days": int(w["day"].nunique()),
                    "verdict": "PASS" if ok else "FAIL"}
        r = res[sym]
        printed[f"{sym} (1% in 60 min, AC κT=8 vs TWAP)"] = (
            f"spread of cost {r['sd_pick']:.2f} vs {r['sd_twap']:.2f} bp (p {r['p_risk']:.3f}); "
            f"→ {r['verdict']}; beside: extra cost {r['extra_cost']:+.2f} ± {r['extra_se']:.2f} bp "
            f"(p {r['p_cost']:.3f} that it is under 1 bp); {r['orders']} orders on "
            f"{r['days']} days")
    ran = _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    path.write_text(json.dumps(_nulls({"ran": ran, "results": res, "printed": printed}), indent=1))
    (DOCS / "riskcheck.json").write_text(json.dumps(_nulls({"ran": ran, "results": res})))
    return {"ran": ran, **printed}


def live_sessions(root: Path | None = None) -> list[Path]:
    root = root or binance.data_dir().parent / "live"
    return sorted(root.glob("*/session.json")) if root.exists() else []


def live_report(out: Path) -> dict:
    """Every saved live paper session: live cost against the offline replay of its recorded stream,
    paper cost against each order's prediction, and the spread of cost by plan. Paper cost uses the
    same frozen book and own-push model as the prediction, so paper − predicted measures only the
    market's move and changes in the spread and best quotes, not real fills."""
    from oe import live

    paths = live_sessions()
    if not paths:
        return {"sessions": "none yet: run `oe live` at a planned slot"}
    rows = []
    for path in paths:
        info = json.loads(path.read_text())
        frames = {s: (pd.read_parquet(path.parent / f"{s}_quotes.parquet"),
                      pd.read_parquet(path.parent / f"{s}_trades.parquet"))
                  for s in info["rows"]}
        rep = live.replay(frames, info)
        for p, r in zip(info["results"], rep, strict=True):
            if p["live"] is None or r is None:
                continue
            rows.append({"session": path.parent.name, "symbol": p["symbol"], "size": p["size"],
                         "plan": p["plan"], "live": p["live"]["cost"], "replay": r["cost"],
                         "predicted": p["predicted"], "drift": p["live"]["drift"],
                         "reason": info["reason"], "late": info["late"]})
    df = pd.DataFrame(rows)
    df["miss"] = df["live"] - df["predicted"]
    df["miss_ex_move"] = df["miss"] - df["drift"]  # without the market move, like the prediction
    same = bool((df["live"] - df["replay"]).abs().max() < 1e-9)
    pr = {"sessions": f"{len(paths)} ({', '.join(p.parent.name for p in paths)}); "
                      f"{len(df)} parents priced; live = replay for every parent: {same} "
                      f"(largest gap {(df['live'] - df['replay']).abs().max():.1e} bp)",
          "endings": "; ".join(
              f"{p.parent.name} {i['reason']}, reconnects {i['reconnects']}, late books "
              f"{i['late']['books']} trades {i['late']['trades']}"
              for p, i in ((p, json.loads(p.read_text())) for p in paths))}
    g = df.groupby(["symbol", "size", "plan"]).agg(
        n=("live", "size"), realised=("live", "mean"), sd=("live", "std"),
        predicted=("predicted", "mean"), miss=("miss", "mean"),
        miss_se=("miss", lambda x: x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1
                 else np.nan),
        miss_ex=("miss_ex_move", "mean")).reset_index()
    def m(x: float, f: str = "+.2f") -> str:
        return f"{x:{f}}".replace("-", "−")

    for r in g.to_dict("records"):
        pr[f"{r['symbol']} {r['size']:.1%} {r['plan']}"] = (
            f"{r['n']} parents: paper cost {m(r['realised'], '.2f')} bp (spread of cost "
            f"{r['sd']:.2f}), predicted {r['predicted']:.2f}, paper − predicted {m(r['miss'])} ± "
            f"{r['miss_se']:.2f} (without the market's move {m(r['miss_ex'])})")
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "live.json").write_text(json.dumps(_nulls({"same": same, "rows": g.to_dict("records"),
                                                       "sessions": len(paths)})))
    _live_chart(out, g)
    return pr


def _live_chart(out: Path, g: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.4))
    x = np.arange(len(g))
    ax.bar(x, g["miss"], 0.6, color=plots.SERIES[0], yerr=g["miss_se"],
           error_kw={"ecolor": plots.TEXT_2, "lw": 1}, label="paper − predicted (± 1 SE)")
    ax.plot(x, g["miss_ex"], "o", color=plots.SERIES[1], ms=8,
            label="the same without the market's move")
    ax.axhline(0, color=plots.TEXT, lw=0.8)
    ax.set_xticks(x, [f"{s[:3]}\n{z:.1%}\n{'TWAP' if p == 'twap' else 'κT 8'}"
                      for s, z, p in zip(g["symbol"], g["size"], g["plan"], strict=True)])
    ax.set_ylabel("paper − predicted cost (bp)")
    h, lab = ax.get_legend_handles_labels()
    ax.legend(h[::-1], lab[::-1], fontsize=9, frameon=False, loc="upper center",
              bbox_to_anchor=(0.5, -0.24), ncol=2)
    ax.set_title("Live paper orders against their prediction, 18 orders per bar", loc="left")
    fig.tight_layout()
    plots.save(fig, out, "live")


CAPITALS = (1e6, 1e7, 1e8, 1e9)  # ₹10 lakh, 1 crore, 10 crore, 100 crore


def _picks() -> pd.DataFrame:
    import os

    if "OE_PICKS" not in os.environ:
        raise SystemExit("set OE_PICKS to the model's walk-forward picks parquet")
    return pd.read_parquet(os.environ["OE_PICKS"])


def nse_report(out: Path) -> dict:
    """When and how much: open vs VWAP vs close for the model's picks, and the capacity curve."""
    import os

    from oe import nse

    p = nse.load_panel()
    picks = _picks()
    picks = picks[picks["trade_date"] <= nse.LAKE_END]
    configs = list(dict.fromkeys(picks["config"]))
    t = nse.timing(nse.fills(picks), p)
    pr = {"fills": f"{len(t):,} buys and sells from {len(configs)} configs, "
                   f"{t['trade_date'].min().date()} to {t['trade_date'].max().date()}"}
    timing_rows = []
    for cfg in [*configs, "all"]:
        x = t if cfg == "all" else t[t["config"] == cfg]
        daily = x.groupby("trade_date")[list(nse.FILLS)].mean()
        row = {"config": cfg, "fills": len(x)}
        for f in nse.FILLS:
            row[f] = float(x[f].mean())
        for f in ("vwap", "close"):
            d = daily[f] - daily["open"]
            row[f"{f}_minus_open"] = float(d.mean())
            row[f"{f}_minus_open_se"] = float(d.std(ddof=1) / np.sqrt(len(d)))
        timing_rows.append(row)
        pr[f"timing {cfg} (bp vs signal close)"] = (
            f"open {row['open']:+.1f}, VWAP {row['vwap']:+.1f}, close {row['close']:+.1f}; VWAP − "
            f"open {row['vwap_minus_open']:+.1f} ± {row['vwap_minus_open_se']:.1f}, close − open "
            f"{row['close_minus_open']:+.1f} ± {row['close_minus_open_se']:.1f} ({len(x):,} fills)")
    start = picks.loc[picks["trade_date"] == picks["trade_date"].min(), "signal_date"].iloc[0]
    nifty = nse.load_nifty(nse._dir(), start, p["date"].max())
    nifty_perf, nifty_price = nse.perf(nifty["total"]), nse.perf(nifty["price"])
    pr["Nifty 50 same period"] = (
        f"with dividends CAGR {nifty_perf['cagr']:+.1%}, Sharpe {nifty_perf['sharpe']:.2f} (the "
        f"bar below); price index alone CAGR {nifty_price['cagr']:+.1%}, Sharpe "
        f"{nifty_price['sharpe']:.2f}")
    cap_rows = []
    for cfg in configs:
        c = picks[picks["config"] == cfg]
        for fill in nse.FILLS:
            for cap in CAPITALS:
                for model in ("max", "impact"):
                    if model == "impact" and fill != "open":
                        continue
                    perf = nse.perf(nse.simulate(c, p, fill, cap, model))
                    cap_rows.append({"config": cfg, "fill": fill, "capital": cap, "model": model,
                                     **perf})
    cap = pd.DataFrame(cap_rows)
    for cfg in configs:  # as the model's own walk-forward: open, max(5 bp, √), ₹10 lakh
        x = cap[(cap["config"] == cfg) & (cap["fill"] == "open") & (cap["model"] == "max")
                & (cap["capital"] == 1e6)].iloc[0]
        pr[f"check {cfg}: open, max(5 bp, square root), ₹10 lakh"] = (
            f"CAGR {x['cagr']:+.1%}, Sharpe {x['sharpe']:.2f}")
    for cfg in configs:
        for fill in nse.FILLS:
            r = cap[(cap["config"] == cfg) & (cap["fill"] == fill) & (cap["model"] == "max")]
            below = r[r["wiped_out"] | (r["sharpe"] < nifty_perf["sharpe"])]
            below_p = r[r["wiped_out"] | (r["sharpe"] < nifty_price["sharpe"])]
            limit_p = (f"₹{below_p['capital'].min() / 1e7:g} cr" if len(below_p)
                       else "none up to ₹100 cr")
            limit = f"₹{below['capital'].min() / 1e7:g} cr" if len(below) else "none up to ₹100 cr"
            pr[f"capacity {cfg} at {fill}"] = (
                ", ".join(f"₹{x['capital'] / 1e7:g} cr " + ("wiped out" if x["wiped_out"]
                                                            else f"Sharpe {x['sharpe']:.2f}")
                          for x in r.to_dict("records"))
                + f"; first below Nifty with dividends: {limit} (price index: {limit_p})")
        imp = cap[(cap["config"] == cfg) & (cap["fill"] == "open") & (cap["model"] == "impact")]
        pr[f"capacity {cfg} at open, square root without the 5 bp floor"] = ", ".join(
            f"₹{x['capital'] / 1e7:g} cr " + ("wiped out" if x["wiped_out"]
                                             else f"Sharpe {x['sharpe']:.2f}")
            for x in imp.to_dict("records"))
    ref = os.environ.get("OE_REF_NAV")
    if ref:  # the model's own walk-forward account values, for the check above
        navs = pd.read_parquet(ref)
        for cfg in configs:
            if cfg in navs:
                own = nse.perf(navs[cfg].dropna())
                pr[f"check {cfg}: the model's own walk-forward"] = (
                    f"CAGR {own['cagr']:+.1%}, Sharpe {own['sharpe']:.2f}")
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "nse.json").write_text(json.dumps(_nulls(
        {"timing": timing_rows, "capacity": cap.to_dict("records"), "nifty": nifty_perf,
         "nifty_price": nifty_price,
         "capitals": list(CAPITALS)})))
    _nse_charts(out, timing_rows, cap, nifty_perf)
    return pr


def _nse_charts(out: Path, timing_rows: list, cap: pd.DataFrame, nifty: dict) -> None:
    c = plots.SERIES
    tr = [r for r in timing_rows if r["config"] != "all"]
    fig, ax = plt.subplots(figsize=(8, 4.4))
    y = np.arange(len(tr))
    for i, f in enumerate(("open", "vwap", "close")):
        ax.barh(y + (i - 1) * 0.26, [r[f] for r in tr], 0.26, color=c[i],
                label={"open": "open", "vwap": "day's VWAP", "close": "close"}[f])
    ax.set_yticks(y, [r["config"].split(" (")[0] for r in tr])
    ax.invert_yaxis()
    ax.axvline(0, color=plots.TEXT, lw=0.8)
    ax.set_xlabel("average fill against the signal day's close (bp, + = worse)")
    ax.legend(fontsize=9, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3)
    ax.set_title("Filling the model's picks the next day: open, VWAP or close", loc="left")
    fig.tight_layout()
    plots.save(fig, out, "nse_timing")

    fig, ax = plt.subplots(figsize=(8, 4.4))
    for i, cfg in enumerate(dict.fromkeys(cap["config"])):
        for fill, ls in (("open", "-"), ("vwap", "--")):
            r = cap[(cap["config"] == cfg) & (cap["fill"] == fill) & (cap["model"] == "max")]
            ax.plot(r["capital"] / 1e7, r["sharpe"], ls, color=c[i % len(c)], lw=2, marker="o",
                    ms=4, label=cfg.split(" (")[0] if fill == "open" else None)
    ax.axhline(nifty["sharpe"], color=plots.TEXT_2, lw=1.2, ls=":",
               label=f"Nifty 50 with dividends (Sharpe {nifty['sharpe']:.2f})")
    ax.set_xscale("log")
    caps = [c / 1e7 for c in CAPITALS]
    ax.set_xticks(caps, [f"{c:g}" for c in caps])
    ax.minorticks_off()
    ax.set_xlabel("capital (₹ crore, log scale); solid: open fills, dashed: day's VWAP fills")
    ax.set_ylabel("after-cost Sharpe")
    ax.legend(fontsize=8, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3)
    ax.set_title("How much capital before costs eat the edge", loc="left")
    fig.tight_layout()
    plots.save(fig, out, "capacity")


REPORTS: dict = {"impact": impact_report, "schedules": schedules_report,
                 "ac": ac_report, "ow": ow_report, "fitpick": fitpick_report,
                 "check": check_report, "checkview": checkview_report,
                 "riskcheck": riskcheck_report, "live": live_report, "nse": nse_report}
