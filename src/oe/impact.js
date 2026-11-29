(() => {
  const D = JSON.parse(document.getElementById("oe-impact").textContent);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => matchMedia("(max-width: 600px)").matches;
  const base = (x, y, extra = {}) => Object.assign({ margin: { l: 56, r: 16, t: 8, b: narrow() ? 120 : 72 },
    paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"), font: { color: css("--text-2"), size: 12 },
    xaxis: Object.assign({ gridcolor: css("--grid"), automargin: true }, x),
    yaxis: Object.assign({ gridcolor: css("--grid"), automargin: true }, y),
    legend: { orientation: "h", y: narrow() ? -0.45 : -0.3, yanchor: "top" } }, extra);
  const cfg = { displaylogo: false, responsive: true };
  const col = () => [css("--accent"), css("--accent-2"), css("--green")];
  const metric = document.getElementById("pr-metric");
  function response() {
    const traces = [];
    D.symbols.forEach((s, i) => {
      const r = D.stats[s], d = r.decay, c = col()[i];
      const grid = Array.from({ length: 150 }, (_, k) => 1 + k * 2);  // the fit starts at 1 s
      traces.push({ type: "scatter", mode: "markers", name: s, x: r.taus, y: r.response, legendgroup: s,
        marker: { color: c, size: 8 }, hovertemplate: "%{x} s: %{y:+.2f} bp<extra>" + s + "</extra>" });
      traces.push({ type: "scatter", mode: "lines", name: s + " fit", x: grid, legendgroup: s, showlegend: false,
        y: grid.map((t) => d.Rinf + (d.R0 - d.Rinf) * Math.exp(-(t - 1) / d.T)), line: { color: c, width: 2 },
        hoverinfo: "skip" });
    });
    Plotly.react("c-response", traces, base({ title: "Seconds after the order" },
      { title: "Move with the order (bp)", zeroline: true }), cfg);
  }
  function profile() {
    const k = metric.value, x = Array.from({ length: 48 }, (_, i) => i / 2);
    Plotly.react("c-profile", D.symbols.map((s, i) => ({ type: "scatter", mode: "lines", name: s, x,
      y: D.stats[s][k].map((v) => (k === "vol_share" ? 100 * v : v)), line: { color: col()[i], width: 2 },
      hovertemplate: "%{x:.1f} h UTC: %{y:.2f}" + (k === "vol_share" ? "%" : " bp") + "<extra>" + s + "</extra>" })),
      base({ title: "Hour of the day (UTC)", dtick: 3 },
        { title: k === "vol_share" ? "Share of the day's volume (%)" : "Quoted spread (bp)", rangemode: "tozero" }), cfg);
  }
  function draw() { response(); profile(); }
  metric.addEventListener("change", profile);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  draw();
})();
