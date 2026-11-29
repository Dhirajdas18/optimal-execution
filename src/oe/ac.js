// Almgren-Chriss (2000) in the browser: the same formulas as oe/ac.py, checked against Python in CI
// (tests/test_ac_js.py). No inputs leave the page.
const AC = (() => {
  const etaT = (eta, gamma, tau) => eta - 0.5 * gamma * tau;
  function kappa(lam, sigma, eta, gamma, tau) {
    const et = etaT(eta, gamma, tau);
    if (!(et > 0)) return NaN;
    return Math.acosh(1 + 0.5 * (lam * sigma * sigma / et) * tau * tau) / tau;
  }
  function trajectory(X, T, N, k) {
    const out = [];
    for (let j = 0; j <= N; j++) {
      const t = (T * j) / N;
      // sinh ratio written with exponentials so a large κT doesn't overflow
      out.push(k * T < 1e-8 ? X * (1 - t / T)
        : (X * Math.exp(-k * t) * -Math.expm1(-2 * k * (T - t))) / -Math.expm1(-2 * k * T));
    }
    return out;
  }
  const trades = (x) => x.slice(1).map((v, i) => x[i] - v);
  function expectedCost(x, tau, eps, eta, gamma) {
    const n = trades(x);
    return 0.5 * gamma * x[0] * x[0] + eps * n.reduce((a, b) => a + Math.abs(b), 0)
      + (etaT(eta, gamma, tau) / tau) * n.reduce((a, b) => a + b * b, 0);
  }
  const variance = (x, tau, sigma) => sigma * sigma * tau * x.slice(1).reduce((a, b) => a + b * b, 0);
  // Inputs the lab accepts: positive finite numbers, 1 to 200 steps, and η̃ = η − γτ/2 > 0.
  function validParams(p) {
    const pos = ["X", "T", "sigma", "eta", "lam"].every((k) => Number.isFinite(p[k]) && p[k] > 0);
    const nonneg = ["eps", "gamma"].every((k) => Number.isFinite(p[k]) && p[k] >= 0);
    return pos && nonneg && Number.isInteger(p.N) && p.N >= 1 && p.N <= 200
      && etaT(p.eta, p.gamma, p.T / p.N) > 0;
  }
  return { kappa, trajectory, trades, expectedCost, variance, validParams };
})();
if (typeof module !== "undefined") module.exports = AC;
