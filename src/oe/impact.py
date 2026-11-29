"""What a large order faces: price impact per unit of order flow (Kyle's λ), the price response
after large aggressor orders and its decay, intraday volume and spread profiles, and book depth.

Conventions: times in ms; moves in bp of the earlier mid; signed notional + for buyer-initiated.
"""

import numpy as np
import pandas as pd

DAY_MS = 86_400_000


def _mid_at(mid_ts: np.ndarray, mid: np.ndarray, t: np.ndarray, strict: bool = False) -> np.ndarray:
    """The last mid stamped at or before t (strictly before when `strict`); NaN if none."""
    i = np.searchsorted(mid_ts, t, side="left" if strict else "right") - 1
    out = np.where(i >= 0, mid[np.clip(i, 0, None)], np.nan)
    return out


def kyle_windows(mid_ts, mid, trade_ts, signed_notional, day_notional: float, w_ms: int,
                 start: int, end: int) -> tuple[np.ndarray, np.ndarray]:
    """Windows [start + k·w, start + (k+1)·w) tiling the day: signed flow as a share of the day's
    notional, and the mid move (bp) from the window's start to its end."""
    edges = np.arange(start, end + 1, w_ms)
    k = np.searchsorted(edges, trade_ts, side="right") - 1
    ok = (k >= 0) & (k < len(edges) - 1)
    f = np.bincount(k[ok], weights=np.asarray(signed_notional, float)[ok],
                    minlength=len(edges) - 1) / day_notional
    m = _mid_at(np.asarray(mid_ts), np.asarray(mid, float), edges)
    dm = 1e4 * (m[1:] / m[:-1] - 1)
    good = np.isfinite(dm)
    return f[good], dm[good]


def fit_kyle(f: np.ndarray, dm: np.ndarray, bins: int = 20) -> dict:
    """Linear λ (least squares through 0) and the concave form dm = λc·sign(f)·|f|^β fitted on
    the mean signed move in quantile bins of |f|."""
    f, dm = np.asarray(f, float), np.asarray(dm, float)
    lam = float(np.sum(f * dm) / np.sum(f * f))
    a, s = np.abs(f), np.sign(f) * dm
    q = pd.qcut(a, bins, labels=False, duplicates="drop")
    g = pd.DataFrame({"a": a, "s": s, "q": q}).groupby("q").mean()
    g = g[(g["a"] > 0) & (g["s"] > 0)]
    beta, lam_c = np.nan, np.nan
    if len(g) > 2:
        beta, c = np.polyfit(np.log(g["a"]), np.log(g["s"]), 1)
        lam_c = float(np.exp(c))
    resid = dm - lam * f
    r2 = float(1 - np.sum(resid**2) / np.sum((dm - dm.mean()) ** 2))
    return {"lambda": lam, "beta": float(beta), "lambda_c": lam_c, "r2": r2, "n": int(f.size)}


def response_sums(orders: pd.DataFrame, quotes: pd.DataFrame, taus_s, end: int | None = None
                  ) -> tuple[np.ndarray, np.ndarray]:
    """Sum and count of sign·(mid(t+τ) − mid(t⁻)) in bp over `orders`, per τ. mid(t⁻): the last mid
    stamped strictly before the order; mid(t+τ): the last at or before t+τ, missing when t+τ is past
    `end` (the day's end), so late orders don't read a stale quote."""
    qt, qm = np.asarray(quotes["ts"]), np.asarray(quotes["mid"], float)
    t, s = orders["ts"].to_numpy(), orders["sign"].to_numpy(float)
    before = _mid_at(qt, qm, t, strict=True)
    sums, counts = [], []
    for tau in taus_s:
        at = t + int(tau * 1000)
        after = _mid_at(qt, qm, at)
        if end is not None:
            after = np.where(at < end, after, np.nan)
        x = s * 1e4 * (after / before - 1)
        sums.append(float(np.nansum(x)))
        counts.append(int(np.isfinite(x).sum()))
    return np.array(sums), np.array(counts)


def response(orders: pd.DataFrame, quotes: pd.DataFrame, taus_s, top: float = 0.01) -> np.ndarray:
    """Mean move per τ (response_sums) over the orders in the top `top` share of notional."""
    o = orders[orders["notional"] >= orders["notional"].quantile(1 - top)] if top < 1 else orders
    s, n = response_sums(o, quotes, taus_s)
    return s / n


def fit_decay(taus, r) -> dict:
    """R(τ) = R∞ + (R0 − R∞)·e^(−τ/T): T on a log grid, R∞ and R0 − R∞ by least squares."""
    taus, r = np.asarray(taus, float), np.asarray(r, float)
    best = None
    for T in np.geomspace(0.1, 3600, 2000):
        X = np.column_stack([np.ones_like(taus), np.exp(-taus / T)])
        coef, *_ = np.linalg.lstsq(X, r, rcond=None)
        sse = float(np.sum((X @ coef - r) ** 2))
        if best is None or sse < best[0]:
            best = (sse, T, coef)
    _, T, (rinf, amp) = best
    return {"R0": float(rinf + amp), "Rinf": float(rinf), "T": float(T)}


def profiles(quote_ts, spread_bp, trade_ts, notional, day_start: int,
             bucket_ms: int = 1_800_000) -> pd.DataFrame:
    """Per UTC bucket: share of the day's traded notional and the time-weighted quoted spread."""
    n = DAY_MS // bucket_ms
    edges = np.arange(n + 1) * bucket_ms
    # running integral of the spread over time, evaluated at the bucket edges: quote k lasts until
    # quote k+1 (the last until midnight); two arrays of the quote count, no merge with the edges
    s = np.clip(np.asarray(quote_ts) - day_start, 0, DAY_MS).astype(float)
    sp = np.asarray(spread_bp, float)
    ok = np.isfinite(sp)  # a quote with a missing spread counts as uncovered time (as before)
    sp = np.where(ok, sp, 0.0)
    j = np.searchsorted(s, edges, side="right") - 1  # last quote at or before each edge
    jj = np.clip(j, 0, None)

    def integral(v):  # ∫ v over time, evaluated at the edges (v constant until the next quote)
        cum = np.diff(s, append=float(DAY_MS))
        cum *= v
        np.cumsum(cum, out=cum)
        before = np.where(jj > 0, cum[np.clip(jj - 1, 0, None)], 0.0)
        return np.where(j >= 0, before + v[jj] * (edges - s[jj]), 0.0)

    x = np.diff(integral(sp))
    w = np.diff(integral(ok.astype(float)))  # time covered by quotes with a spread
    tb = (np.asarray(trade_ts) - day_start) // bucket_ms
    tok = (tb >= 0) & (tb < n)
    v = np.bincount(tb[tok], weights=np.asarray(notional, float)[tok], minlength=n)
    return pd.DataFrame({"bucket": np.arange(n), "vol_share": v / v.sum(),
                         "spread_bp": np.where(w > 0, x / np.where(w > 0, w, 1), np.nan)})


def depth(book: pd.DataFrame) -> dict:
    """Median over snapshots of the notional within ±1% (mean of the two sides), and the slope of
    notional against the band (1..5%, through 0), both sides averaged."""
    b = book.assign(k=book["pct"].abs()).groupby(["ts", "k"])["notional"].mean().unstack("k")
    one = float(b[1].median())
    ks = np.array(b.columns, float)
    slope = (b.to_numpy() @ ks) / np.sum(ks * ks)
    return {"notional_1pct": one, "slope_per_pct": float(np.median(slope)), "snapshots": len(b)}


def day_blocks(days: list, k: int = 4) -> list[tuple[list, list]]:
    """k contiguous blocks of days; each block is scored with the fit on the other k−1."""
    blocks = [list(x) for x in np.array_split(np.array(days, dtype=object), k)]
    return [(sum((blocks[j] for j in range(k) if j != i), []), blocks[i]) for i in range(k)]
