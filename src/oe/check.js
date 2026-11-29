(() => {
  const D = JSON.parse(document.getElementById("oe-check").textContent);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => matchMedia("(max-width: 600px)").matches;
  const sym = document.getElementById("ck-sym");
  const sizes = [0.001, 0.01, 0.05], hs = [600, 3600, 14400];
  const hl = (h) => (h < 3600 ? h / 60 + " min" : h / 3600 + " h");
  function draw() {
    const col = [css("--accent"), css("--accent-2"), css("--green")];
    const traces = sizes.map((s, i) => {
      const r = hs.map((h) => D.results[`${sym.value}|${s}|${h}`]);
      return { type: "bar", name: (100 * s).toFixed(1) + "% of a day", x: hs.map(hl), y: r.map((x) => x.gain),
        error_y: { type: "data", array: r.map((x) => x.gain_se), color: css("--text-2") }, marker: { color: col[i] },
        text: r.map((x) => x.pick), textposition: "none", hovertemplate: "%{x}, %{text}: %{y:+.2f} bp<extra>" + (100 * s).toFixed(1) + "%</extra>" };
    });
    Plotly.react("c-check", traces, { margin: { l: 56, r: 16, t: 8, b: narrow() ? 120 : 72 }, barmode: "group",
      paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"), font: { color: css("--text-2"), size: 12 },
      xaxis: { title: "Time allowed", gridcolor: css("--grid") },
      yaxis: { title: "Cheaper than TWAP (bp)", gridcolor: css("--grid"), zeroline: true },
      legend: { orientation: "h", y: narrow() ? -0.45 : -0.3, yanchor: "top" } }, { displaylogo: false, responsive: true });
  }
  sym.addEventListener("change", draw);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  draw();
})();
