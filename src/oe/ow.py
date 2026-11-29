"""Obizhaeva & Wang (2013), "Optimal trading strategy and supply/demand dynamics": a block-shaped
book of depth q; each unit bought moves the price λ for good and κ = 1/q − λ for a while, and that
temporary part decays at the book's resilience ρ. Costs here are net of the arrival price (the
paper's J̃), in price units × quantity.
"""

import numpy as np


def schedule(X: float, T: float, rho: float) -> dict:
    """The optimal strategy (Prop. 2/3): a block X/(ρT+2) at the start and at the end, and a
    constant rate ρX/(ρT+2) in between."""
    b = X / (rho * T + 2)
    return {"x0": b, "rate": rho * X / (rho * T + 2), "xT": b}


def cost_optimal(X: float, T: float, rho: float, q: float, lam: float) -> float:
    """J̃0 = (λ/2)X² + κX²/(ρT+2)."""
    kappa = 1 / q - lam
    return 0.5 * lam * X**2 + kappa * X**2 / (rho * T + 2)


def cost_even(X: float, T: float, rho: float, q: float, lam: float) -> float:
    """Even trading over T: J̃CM = (λ/2)X² + κ(ρT − 1 + e^(−ρT))/(ρT)²·X²."""
    kappa = 1 / q - lam
    rt = rho * T
    # (ρT − 1 + e^(−ρT))/(ρT)² cancels badly for small ρT: use its series there
    f = 0.5 - rt / 6 + rt**2 / 24 - rt**3 / 120 if rt < 1e-3 else (rt - 1 + np.exp(-rt)) / rt**2
    return 0.5 * lam * X**2 + kappa * f * X**2


def saving(X: float, T: float, rho: float, q: float, lam: float) -> float:
    """Relative saving of the optimal strategy over even trading, (J̃CM − J̃0)/J̃CM (Table 2)."""
    cm = cost_even(X, T, rho, q, lam)
    return (cm - cost_optimal(X, T, rho, q, lam)) / cm


def cost(trades, times, rho: float, q: float, lam: float) -> float:
    """Net cost of buying `trades` at `times` in the paper's book, simulated directly: before each
    trade the deviation D has decayed by e^(−ρΔt); a trade of x pays λ·(bought so far) + D plus
    x/(2q) on average across the book it eats, then adds λx for good and κx to D."""
    kappa = 1 / q - lam
    sold = d = total = 0.0
    prev = None
    for x, t in zip(np.asarray(trades, float), np.asarray(times, float), strict=True):
        if prev is not None:
            d *= np.exp(-rho * (t - prev))
        total += x * (lam * sold + d + x / (2 * q))
        sold += x
        d += kappa * x
        prev = t
    return float(total)
