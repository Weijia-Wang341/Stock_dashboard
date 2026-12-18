function chartLayoutBase(extra) {
  const dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  const gridColor = dark ? "#2b2f40" : "#e2e4ec";
  const fontColor = dark ? "#eceefb" : "#1a1d29";
  return Object.assign(
    {
      margin: { l: 45, r: 20, t: 10, b: 30 },
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: { color: fontColor, size: 12 },
      xaxis: { gridcolor: gridColor, rangeslider: { visible: false } },
      yaxis: { gridcolor: gridColor },
      legend: { orientation: "h", y: -0.15 },
    },
    extra || {}
  );
}

function renderCandlestick(elementId, data) {
  if (!data || !data.dates || !data.dates.length) return;
  const traces = [
    {
      x: data.dates,
      open: data.open,
      high: data.high,
      low: data.low,
      close: data.close,
      type: "candlestick",
      name: "Price",
      increasing: { line: { color: "#16a34a" } },
      decreasing: { line: { color: "#dc2626" } },
    },
    { x: data.dates, y: data.ema20, type: "scatter", mode: "lines", name: "EMA20", line: { color: "#f59e0b", width: 1.3 } },
    { x: data.dates, y: data.sma50, type: "scatter", mode: "lines", name: "SMA50", line: { color: "#0ea5e9", width: 1.3 } },
    { x: data.dates, y: data.sma200, type: "scatter", mode: "lines", name: "SMA200", line: { color: "#8b8fa3", width: 1.3 } },
  ];
  Plotly.newPlot(elementId, traces, chartLayoutBase({ height: 420 }), { displayModeBar: false, responsive: true });
}

function renderSectorBar(elementId, sectors) {
  if (!sectors || !sectors.length) return;
  const sorted = [...sectors].sort((a, b) => (a.rs_20d || -999) - (b.rs_20d || -999));
  const trace = {
    x: sorted.map((s) => s.rs_20d),
    y: sorted.map((s) => `${s.sector} (${s.etf})`),
    type: "bar",
    orientation: "h",
    marker: { color: sorted.map((s) => (s.rs_20d >= 0 ? "#16a34a" : "#dc2626")) },
  };
  Plotly.newPlot(elementId, [trace], chartLayoutBase({ height: Math.max(260, sorted.length * 32), xaxis: { title: "20D return vs SPY (pp)" } }), {
    displayModeBar: false,
    responsive: true,
  });
}

function renderEquityCurve(elementId, data) {
  if (!data || !data.dates || !data.dates.length) return;
  const trace = { x: data.dates, y: data.equity, type: "scatter", mode: "lines", name: "Strategy equity", line: { color: "#3b5bfd" } };
  Plotly.newPlot(elementId, [trace], chartLayoutBase({ height: 320 }), { displayModeBar: false, responsive: true });
}

function renderEquityVsBenchmark(elementId, data) {
  if (!data || !data.dates || !data.dates.length) return;
  const singlePoint = data.dates.length === 1;
  const mode = singlePoint ? "lines+markers" : "lines";
  const traces = [
    { x: data.dates, y: data.equity, type: "scatter", mode, name: "Paper portfolio", line: { color: "#3b5bfd", width: 2 }, marker: { size: 7 } },
  ];
  if (data.benchmark && data.benchmark.some((v) => v !== null && v !== undefined)) {
    traces.push({ x: data.dates, y: data.benchmark, type: "scatter", mode, name: "SPY (same cash)", line: { color: "#8b8fa3", width: 1.5, dash: "dot" }, marker: { size: 6 } });
  }
  const dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  Plotly.newPlot(
    elementId,
    traces,
    chartLayoutBase({
      height: 320,
      xaxis: { type: "date", tickformat: "%b %d", gridcolor: dark ? "#2b2f40" : "#e2e4ec", rangeslider: { visible: false } },
    }),
    { displayModeBar: false, responsive: true }
  );
}
