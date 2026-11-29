(() => {
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => matchMedia("(max-width: 600px)").matches;
  const base = (x, y, extra = {}) => Object.assign({ margin: { l: 56, r: 16, t: 8, b: narrow() ? 120 : 72 },
    paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"), font: { color: css("--text-2"), size: 12 },
    xaxis: Object.assign({ gridcolor: css("--grid"), automargin: true }, x),
    yaxis: Object.assign({ gridcolor: css("--grid"), automargin: true }, y),
    legend: { orientation: "h", y: narrow() ? -0.45 : -0.3, yanchor: "top" } }, extra);
  const cfg = { displaylogo: false, responsive: true };
  const ids = ["X", "T", "N", "sigma", "eta", "gamma", "eps", "lam"];
  const el = Object.fromEntries(ids.map((k) => [k, document.getElementById("ac-" + k)]));
  const out = document.getElementById("ac-out");
  const fmt = (v) => (Math.abs(v) >= 1e4 ? v.toExponential(3) : v.toFixed(3));
  function read() {
    const p = Object.fromEntries(ids.map((k) => [k, parseFloat(el[k].value)]));
    p.N = Math.round(p.N);
    return p;
  }
  function draw() {
    const p = read();
    if (!AC.validParams(p)) { out.textContent = "Check the inputs: positive numbers, 1 to 200 steps, and η above γ·T/(2N)."; return; }
    const tau = p.T / p.N, k = AC.kappa(p.lam, p.sigma, p.eta, p.gamma, tau);
    const x = AC.trajectory(p.X, p.T, p.N, k), lin = AC.trajectory(p.X, p.T, p.N, 0);
    const t = x.map((_, j) => (p.T * j) / p.N);
    const E = AC.expectedCost(x, tau, p.eps, p.eta, p.gamma), V = AC.variance(x, tau, p.sigma);
    out.textContent = `Urgency κ = ${k.toFixed(3)} per unit of time (κT = ${(k * p.T).toFixed(2)}); expected cost `
      + `${fmt(E)}, risk (standard deviation) ${fmt(Math.sqrt(V))}.`;
    Plotly.react("c-ac-traj", [
      { type: "scatter", mode: "lines+markers", name: "optimal", x: t, y: x.map((v) => (100 * v) / p.X),
        line: { color: css("--accent"), width: 2 }, hovertemplate: "t %{x:.2f}: %{y:.1f}% left<extra></extra>" },
      { type: "scatter", mode: "lines", name: "evenly (TWAP)", x: t, y: lin.map((v) => (100 * v) / p.X),
        line: { color: css("--muted"), dash: "dash" }, hoverinfo: "skip" }],
      base({ title: "Time" }, { title: "Still to sell (%)", range: [0, 102] }), cfg);
    const lams = Array.from({ length: 60 }, (_, i) => 10 ** (Math.log10(p.lam) - 4 + (8 * i) / 59));
    const pts = lams.map((l) => { const kk = AC.kappa(l, p.sigma, p.eta, p.gamma, tau);
      const xx = AC.trajectory(p.X, p.T, p.N, kk);
      return [Math.sqrt(AC.variance(xx, tau, p.sigma)), AC.expectedCost(xx, tau, p.eps, p.eta, p.gamma)]; });
    Plotly.react("c-ac-front", [
      { type: "scatter", mode: "lines", name: "every λ", x: pts.map((q) => q[0]), y: pts.map((q) => q[1]),
        line: { color: css("--accent-2"), width: 2 }, hovertemplate: "risk %{x:.3s}, cost %{y:.3s}<extra></extra>" },
      { type: "scatter", mode: "markers", name: "your λ", x: [Math.sqrt(V)], y: [E],
        marker: { color: css("--accent"), size: 11 }, hoverinfo: "skip" }],
      base({ title: "Risk (standard deviation)" }, { title: "Expected cost" }), cfg);
  }
  ids.forEach((k) => el[k].addEventListener("input", draw));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  draw();
})();
