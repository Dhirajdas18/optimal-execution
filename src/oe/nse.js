(() => {
  const D = JSON.parse(document.getElementById("oe-nse").textContent);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => matchMedia("(max-width: 600px)").matches;
  const cfg = document.getElementById("nse-cfg"), fill = document.getElementById("nse-fill");
  const gap = document.getElementById("nse-gap");
  const short = (c) => c.split(" (")[0];
  const sgn = (x) => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(1);
  const base = () => ({ paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"),
    font: { color: css("--text-2"), size: 12 } });
  function timing() {
    const r = D.timing.find((x) => x.config === cfg.value);
    const names = ["open", "day's VWAP", "close"], keys = ["open", "vwap", "close"];
    Plotly.react("c-nse-timing", [{ type: "bar", x: names, y: keys.map((k) => r[k]),
      marker: { color: [css("--accent"), css("--accent-2"), css("--green")] },
      hovertemplate: "%{x}: %{y:+.1f} bp<extra></extra>" }],
      { ...base(), margin: { l: 56, r: 16, t: 8, b: 48 },
        xaxis: { gridcolor: css("--grid") },
        yaxis: { title: "Fill vs signal close (bp, + = worse)", gridcolor: css("--grid"), zeroline: true } },
      { displaylogo: false, responsive: true });
    gap.textContent = `${short(r.config)}, ${r.fills.toLocaleString()} fills: VWAP − open ${sgn(r.vwap_minus_open)} ± ${r.vwap_minus_open_se.toFixed(1)} bp, close − open ${sgn(r.close_minus_open)} ± ${r.close_minus_open_se.toFixed(1)} bp (± one standard error of the daily mean).`;
  }
  function capacity() {
    const col = [css("--accent"), css("--accent-2"), css("--green"), css("--violet"), css("--text-2"), css("--muted")];
    const cfgs = [...new Set(D.capacity.map((x) => x.config))];
    const traces = cfgs.map((c, i) => {
      const r = D.capacity.filter((x) => x.config === c && x.fill === fill.value && x.model === "max");
      return { type: "scatter", mode: "lines+markers", name: short(c), x: r.map((x) => x.capital / 1e7),
        y: r.map((x) => (x.wiped_out ? null : x.sharpe)), line: { color: col[i % col.length], width: 2 },
        hovertemplate: "₹%{x} cr: Sharpe %{y:.2f}<extra>" + short(c) + "</extra>" };
    });
    const caps = D.capitals.map((c) => c / 1e7);
    traces.push({ type: "scatter", mode: "lines", name: `Nifty 50 with dividends (Sharpe ${D.nifty.sharpe.toFixed(2)})`,
      x: [caps[0], caps[caps.length - 1]], y: [D.nifty.sharpe, D.nifty.sharpe], hoverinfo: "skip",
      line: { color: css("--text-2"), dash: "dot", width: 1.5 } });
    Plotly.react("c-nse-capacity", traces, { ...base(), margin: { l: 56, r: 16, t: 8, b: narrow() ? 150 : 90 },
      xaxis: { title: "Capital (₹ crore)", type: "log", gridcolor: css("--grid"), tickvals: caps,
        ticktext: caps.map(String) },
      yaxis: { title: "After-cost Sharpe", gridcolor: css("--grid"), zeroline: true },
      legend: { orientation: "h", y: narrow() ? -0.3 : -0.25, yanchor: "top" } }, { displaylogo: false, responsive: true });
  }
  cfg.addEventListener("change", timing);
  fill.addEventListener("change", capacity);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { timing(); capacity(); });
  timing(); capacity();
})();
