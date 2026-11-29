(() => {
  const D = JSON.parse(document.getElementById("oe-schedules").textContent);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => matchMedia("(max-width: 600px)").matches;
  const base = (x, y, extra = {}) => Object.assign({ margin: { l: 56, r: 16, t: 8, b: narrow() ? 120 : 72 },
    paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"), font: { color: css("--text-2"), size: 12 },
    xaxis: Object.assign({ gridcolor: css("--grid"), automargin: true }, x),
    yaxis: Object.assign({ gridcolor: css("--grid"), automargin: true }, y),
    legend: { orientation: "h", y: narrow() ? -0.45 : -0.3, yanchor: "top" } }, extra);
  const cfg = { displaylogo: false, responsive: true };
  const names = { once: "all at once", twap: "TWAP", vwap: "VWAP", pov5: "POV 5%", pov20: "POV 20%" };
  const col = () => [css("--accent"), css("--accent-2"), css("--green"), css("--violet"), css("--muted")];
  const sym = document.getElementById("sc-sym"), size = document.getElementById("sc-size"),
    what = document.getElementById("sc-what");
  const rows = (k) => D.rows.filter((r) => r.symbol === sym.value && r.size === +size.value && r.schedule === k);
  const hl = (h) => (h < 3600 ? h / 60 + " min" : h / 3600 + " h");
  function draw() {
    const w = what.value;
    if (w === "split") {
      const parts = [["book", "spread and book"], ["impact", "own impact"], ["drift", "market move"]];
      const r1 = D.schedules.map((k) => rows(k).find((r) => r.horizon === 3600));
      Plotly.react("c-schedules", parts.map(([p, n], i) => ({ type: "bar", orientation: "h", name: n,
        y: D.schedules.map((k, j) => names[k] + (r1[j].filled < 0.95 ? ` (${Math.round(100 * r1[j].filled)}% done)` : "")),
        x: r1.map((r) => r[p]), marker: { color: col()[i] },
        hovertemplate: "%{y}: %{x:+.2f} bp<extra>" + n + "</extra>" })),
        base({ title: "bp of the order (1 hour)", zeroline: true }, { autorange: "reversed", automargin: true },
          { barmode: "relative" }), cfg);
      return;
    }
    Plotly.react("c-schedules", D.schedules.map((k, i) => ({ type: "scatter", mode: "lines+markers", name: names[k],
      x: rows(k).map((r) => hl(r.horizon)), y: rows(k).map((r) => (r.min_filled >= 0.95 ? r[w] : null)),
      line: { color: col()[i], width: 2 }, connectgaps: false,
      hovertemplate: "%{x}: %{y:.2f} bp<extra>" + names[k] + "</extra>" })),
      base({ title: "Time allowed", type: "category" }, { title: w === "expected" ? "Expected cost (bp)" : "Risk: spread of the market's move (bp)",
        zeroline: true }), cfg);
  }
  [sym, size, what].forEach((e) => e.addEventListener("change", draw));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  draw();
})();
