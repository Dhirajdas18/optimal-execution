(() => {
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => matchMedia("(max-width: 600px)").matches;
  const el = (k) => document.getElementById("ow-" + k), out = el("out");
  function draw() {
    const X = 100000, q = 5000, rho = parseFloat(el("rho").value), T = parseFloat(el("T").value);
    const lam = parseFloat(el("lq").value) / q, p = { X, T, rho, q, lam };
    if (!OW.validParams(p)) { out.textContent = "Check the inputs: positive ρ and T, permanent share from 0 to 1."; return; }
    const s = OW.schedule(X, T, rho), sv = OW.saving(X, T, rho, q, lam);
    out.textContent = `Blocks of ${Math.round(s.x0).toLocaleString()} units at each end (${(100 * s.x0 / X).toFixed(1)}% each); `
      + `saving over even buying ${(100 * sv).toFixed(2)}%.`;
    const t = [0, 0, T, T], left = [100, 100 * (1 - s.x0 / X), 100 * (s.xT / X), 0];
    Plotly.react("c-ow", [
      { type: "scatter", mode: "lines", name: "Obizhaeva–Wang", x: t, y: left, line: { color: css("--accent"), width: 2 } },
      { type: "scatter", mode: "lines", name: "evenly", x: [0, T], y: [100, 0], line: { color: css("--muted"), dash: "dash" } }],
      { margin: { l: 56, r: 16, t: 8, b: narrow() ? 120 : 72 }, paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"),
        font: { color: css("--text-2"), size: 12 }, xaxis: { title: "Time", gridcolor: css("--grid") },
        yaxis: { title: "Still to buy (%)", gridcolor: css("--grid"), range: [0, 102] },
        legend: { orientation: "h", y: narrow() ? -0.45 : -0.3, yanchor: "top" } }, { displaylogo: false, responsive: true });
  }
  ["rho", "T", "lq"].forEach((k) => el(k).addEventListener("input", draw));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  draw();
})();
