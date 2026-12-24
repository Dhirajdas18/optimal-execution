"""Execution of a parent order over the per-second tables of oe.days, one child decision a second.

Cost of each child, in bp of the arrival mid, signed so that + is a cost:
    drift  = side·(recorded mid at t − arrival mid)          (the market's own move)
    impact = our earlier children's push on the mid   (own impact: prices never reacted to us)
    book   = half-spread + walking a linear book beyond the touch
Own impact of a child of value x at time s on the mid at t > s: λ·(x/ADV)·G(t − s) with
G(τ) = g∞ + (1 − g∞)·e^(−(τ−1)/T) (finding 1's decay, normalised to 1 at 1 s).
"""

import numpy as np
import pandas as pd

BUCKET_S = 1800


def fill_cost(x: float, half_spread_bp: float, top_value: float, density: float) -> float:
    """Average cost (bp) of a market order of value x: the touch for up to `top_value`, then a
    linear book with `density` value per bp. The book is taken as refilled every second (no memory
    of our earlier pieces beyond the own-impact term; ow.py relaxes this). shortcut: density comes
    from cumulative depth from the mid, which includes the touch, so walking is slightly cheap."""
    if x <= 0:
        return 0.0
    if x <= top_value or not (np.isfinite(density) and density > 0):
        return half_spread_bp  # within the touch, or an infinitely deep book (tests)
    rest = x - top_value
    return (top_value * half_spread_bp + rest * (half_spread_bp + rest / (2 * density))) / x


def fill_costs(x: np.ndarray, hs: np.ndarray, top: np.ndarray, density: float) -> np.ndarray:
    """fill_cost for arrays of children (vectorised; same rule)."""
    rest = np.maximum(x - top, 0.0)
    if not (np.isfinite(density) and density > 0):
        rest = np.zeros_like(rest)
        density = 1.0
    with np.errstate(invalid="ignore", divide="ignore"):
        c = np.where(x > 0, hs + rest * rest / (2 * density) / np.where(x > 0, x, 1), 0.0)
    return c


def own_impact(x: np.ndarray, lam: float, adv: float, g_inf: float, T: float) -> np.ndarray:
    """Push (bp) on the mid at each second from the children of earlier seconds only."""
    n = len(x)
    out = np.zeros(n)
    perm, trans = 0.0, 0.0
    decay = np.exp(-1.0 / T) if T > 0 else 0.0
    for t in range(1, n):
        c = lam * x[t - 1] / adv
        perm += g_inf * c
        trans = trans * decay + (1 - g_inf) * c  # at τ = 1 s the transient part is still whole
        out[t] = perm + trans
    return out


def schedule_once(n: int, q: float) -> np.ndarray:
    x = np.zeros(n)
    x[0] = q
    return x


def schedule_twap(n: int, q: float) -> np.ndarray:
    return np.full(n, q / n)


def schedule_vwap(t_of_day_s: np.ndarray, q: float, curve: np.ndarray) -> np.ndarray:
    """Q in proportion to the volume curve (48 half-hour shares from other days), per second."""
    w = np.asarray(curve, float)[(t_of_day_s // BUCKET_S).astype(int)] / BUCKET_S
    return q * w / w.sum()


def schedule_pov(market_value: np.ndarray, q: float, rho: float) -> np.ndarray:
    """ρ of the market's traded value in the previous second (known at the decision), until done."""
    x = np.zeros(len(market_value))
    left = q
    for t in range(1, len(market_value)):
        if left <= 0:
            break
        x[t] = min(rho * market_value[t - 1], left)
        left -= x[t]
    return x


def run_order(sec: pd.DataFrame, side: int, q: float, start: int, x: np.ndarray, p: dict) -> dict:
    """Cost of children `x` (values per second from row `start`) for a parent of value q.
    p: lam (bp per unit of ADV share), adv, g_inf, T, density (value per bp), mult (λ factor)."""
    n = len(x)
    s = sec.iloc[start:start + n]
    mid = s["mid"].to_numpy()
    m0 = mid[0]
    hs = 1e4 * (s["ask"] - s["bid"]).to_numpy() / 2 / mid
    top = (s["ask_qty"] * s["ask"]).to_numpy() if side > 0 else (s["bid_qty"] * s["bid"]).to_numpy()
    imp = own_impact(x, p["lam"] * p.get("mult", 1.0), p["adv"], p["g_inf"], p["T"])
    drift = side * 1e4 * (mid / m0 - 1)
    book = fill_costs(x, hs, top, p["density"])
    done = x.sum()
    w = x / done if done > 0 else x
    return {"cost": float(np.sum(w * (drift + imp + book))), "drift": float(np.sum(w * drift)),
            "impact": float(np.sum(w * imp)), "book": float(np.sum(w * book)),
            "filled": float(done / q), "seconds": int(np.max(np.nonzero(x)[0]) + 1) if done else 0}
