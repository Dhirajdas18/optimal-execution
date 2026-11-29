"""Almgren & Chriss (2000), "Optimal Execution of Portfolio Transactions": the mean-variance optimal
schedule for selling X over T in N steps of τ, with linear permanent impact γ and temporary impact
ε·sgn(n) + (η/τ)·n. Equation numbers refer to the December 2000 working paper.
"""

import numpy as np


def kappa(lam: float, sigma: float, eta: float, gamma: float, tau: float) -> float:
    """κ from cosh(κτ) − 1 = κ̃²τ²/2 with κ̃² = λσ²/η̃ and η̃ = η − γτ/2 (the equation before
    eq. 17; eq. 19 is its τ → 0 limit)."""
    eta_t = eta - 0.5 * gamma * tau
    if eta_t <= 0:
        raise ValueError("η̃ = η − γτ/2 must be positive")
    kt2 = lam * sigma**2 / eta_t
    return float(np.arccosh(1 + 0.5 * kt2 * tau**2) / tau)


def trajectory(X: float, T: float, N: int, k: float) -> np.ndarray:
    """Holdings x_j = X·sinh κ(T − t_j)/sinh κT at t_j = jτ, j = 0..N (eq. 17); κ → 0 is linear.
    Written as e^(−κt)(1 − e^(−2κ(T−t)))/(1 − e^(−2κT)) so a large κT doesn't overflow."""
    t = np.linspace(0, T, N + 1)
    if k * T < 1e-8:
        return X * (1 - t / T)
    return X * np.exp(-k * t) * -np.expm1(-2 * k * (T - t)) / -np.expm1(-2 * k * T)


def trades(x: np.ndarray) -> np.ndarray:
    """n_j = x_{j−1} − x_j, the amount traded in step j."""
    return -np.diff(np.asarray(x, float))


def expected_cost(x: np.ndarray, tau: float, eps: float, eta: float, gamma: float) -> float:
    """E = ½γX² + εΣ|n| + (η̃/τ)Σn² (eq. 8)."""
    n = trades(x)
    eta_t = eta - 0.5 * gamma * tau
    return float(0.5 * gamma * x[0] ** 2 + eps * np.abs(n).sum() + eta_t / tau * np.sum(n**2))


def variance(x: np.ndarray, tau: float, sigma: float) -> float:
    """V = σ²Σ τ x_k² over the holdings after each step, k = 1..N (eq. 5)."""
    return float(sigma**2 * tau * np.sum(np.asarray(x, float)[1:] ** 2))


def closed_form(X: float, T: float, N: int, k: float, sigma: float, eps: float, eta: float,
                gamma: float) -> tuple[float, float]:
    """E(X) and V(X) of the optimal schedule (eq. 20)."""
    tau = T / N
    eta_t = eta - 0.5 * gamma * tau
    s = np.sinh
    e = (0.5 * gamma * X**2 + eps * X + eta_t * X**2 * np.tanh(0.5 * k * tau)
         * (tau * s(2 * k * T) + 2 * T * s(k * tau)) / (2 * tau**2 * s(k * T) ** 2))
    v = (0.5 * sigma**2 * X**2 * (tau * s(k * T) * np.cosh(k * (T - tau)) - T * s(k * tau))
         / (s(k * T) ** 2 * s(k * tau)))
    return float(e), float(v)


def frontier(X: float, T: float, N: int, sigma: float, eps: float, eta: float, gamma: float,
             lams) -> list[dict]:
    """The efficient frontier: E and V of the optimal schedule for each risk aversion λ."""
    tau = T / N
    out = []
    for lam in lams:
        k = kappa(lam, sigma, eta, gamma, tau)
        x = trajectory(X, T, N, k)
        out.append({"lam": float(lam), "kappa": k, "E": expected_cost(x, tau, eps, eta, gamma),
                    "V": variance(x, tau, sigma)})
    return out


def lam_for_kappa(k: float, sigma: float, eta: float, gamma: float, tau: float) -> float:
    """The risk aversion that gives urgency κ (inverse of `kappa`)."""
    eta_t = eta - 0.5 * gamma * tau
    return float((np.cosh(k * tau) - 1) * 2 / tau**2 * eta_t / sigma**2)
