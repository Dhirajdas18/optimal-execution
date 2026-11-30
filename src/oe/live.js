(() => {
  const D = JSON.parse(document.getElementById("oe-live").textContent);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => matchMedia("(max-width: 600px)").matches;
  const sym = document.getElementById("lv-sym");
  const name = (r) => (100 * r.size).toFixed(1) + "%<br>" + (r.plan === "twap" ? "TWAP" : "κT 8");
  function draw() {
    const rows = D.rows.filter((r) => r.symbol === sym.value);
    const x = rows.map(name);
    Plotly.react("c-live", [
      { type: "bar", name: "Realised − predicted", x, y: rows.map((r) => r.miss), marker: { color: css("--accent") },
        error_y: { type: "data", array: rows.map((r) => r.miss_se), color: css("--text-2") },
        customdata: rows.map((r) => [r.n, r.realised, r.predicted]),
        hovertemplate: "%{y:+.2f} bp (%{customdata[0]} orders; realised %{customdata[1]:.2f}, predicted %{customdata[2]:.2f})<extra></extra>" },
      { type: "scatter", mode: "markers", name: "Without the market's move", x, y: rows.map((r) => r.miss_ex),
        marker: { color: css("--green"), size: 10 }, hovertemplate: "%{y:+.2f} bp<extra>without the move</extra>" },
    ], { margin: { l: 56, r: 16, t: 8, b: narrow() ? 110 : 64 },
      paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"), font: { color: css("--text-2"), size: 12 },
      xaxis: { title: "Order size and schedule", gridcolor: css("--grid"), tickangle: 0 },
      yaxis: { title: "Realised − predicted (bp)", gridcolor: css("--grid"), zeroline: true },
      legend: { orientation: "h", y: narrow() ? -0.4 : -0.28, yanchor: "top" } }, { displaylogo: false, responsive: true });
  }
  sym.addEventListener("change", draw);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  draw();
})();
