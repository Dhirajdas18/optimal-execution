// Obizhaeva-Wang (2013) in the browser: the same formulas as oe/ow.py, checked against Python in CI.
const OW = (() => {
  const schedule = (X, T, rho) => ({ x0: X / (rho * T + 2), rate: (rho * X) / (rho * T + 2), xT: X / (rho * T + 2) });
  const costOptimal = (X, T, rho, q, lam) => 0.5 * lam * X * X + ((1 / q - lam) * X * X) / (rho * T + 2);
  function costEven(X, T, rho, q, lam) {
    const rt = rho * T;
    // (ρT − 1 + e^(−ρT))/(ρT)² cancels badly for small ρT: use its series there
    const f = rt < 1e-3 ? 0.5 - rt / 6 + (rt * rt) / 24 - (rt * rt * rt) / 120 : (rt - 1 + Math.exp(-rt)) / (rt * rt);
    return 0.5 * lam * X * X + (1 / q - lam) * f * X * X;
  }
  const saving = (X, T, rho, q, lam) => { const cm = costEven(X, T, rho, q, lam); return (cm - costOptimal(X, T, rho, q, lam)) / cm; };
  // Inputs the lab accepts: positive X, T, ρ, q, and 0 ≤ λ ≤ 1/q.
  const validParams = (p) => ["X", "T", "rho", "q"].every((k) => Number.isFinite(p[k]) && p[k] > 0)
    && Number.isFinite(p.lam) && p.lam >= 0 && p.lam <= 1 / p.q;
  return { schedule, costOptimal, costEven, saving, validParams };
})();
if (typeof module !== "undefined") module.exports = OW;
