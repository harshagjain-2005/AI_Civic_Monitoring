// All-history visualizations and keyboard-accessible paths into the recent ledger.
(function () {
  "use strict";
  const CG = window.CivicGuard;
  const el = id => document.getElementById(id);
  const charts = new Map();
  const number = new Intl.NumberFormat("en-US");
  const display = n => number.format(n);
  const percent = (n, total) => total ? (n / total * 100).toFixed(1) + "%" : "—";
  const dateLabel = new Intl.DateTimeFormat("en", {month: "short", day: "numeric", timeZone: "UTC"});
  const categories = [
    {key: "garbage", series: "littering", name: "Littering"},
    {key: "trespassing", series: "trespassing", name: "Trespassing"},
    {key: "noparking", series: "parking", name: "No parking"},
  ];
  let counts = CG.bootstrap.counts;
  let risks = CG.bootstrap.riskDistribution;
  let data = CG.bootstrap.analytics;

  function node(tag, cls, text) {
    const item = document.createElement(tag);
    item.className = cls;
    if (text !== undefined) item.textContent = text;
    return item;
  }

  function reviewButton(cls, filter, camera) {
    const item = node("button", cls);
    item.type = "button";
    item.title = "Review recent matches";
    item.addEventListener("click", () => CG.drillToViolations(filter, camera));
    return item;
  }

  function replaceRows(parent, rows) {
    const index = Array.from(parent.children).indexOf(document.activeElement);
    parent.replaceChildren(...rows);
    if (index >= 0) parent.children[index]?.focus({preventScroll: true});
  }

  function addChartData(id, rows) {
    const chart = el(id);
    const panel = chart.closest(".panel");
    if (chart.tagName === "CANVAS") {
      chart.setAttribute("role", "img");
      chart.setAttribute("aria-label", panel.querySelector(".panel-title").textContent.trim() + ". Exact values follow.");
    }
    let details = panel.querySelector(".chart-data");
    if (!details) {
      details = node("details", "chart-data");
      details.append(node("summary", "", "View data"), node("div", ""));
      panel.append(details);
    }
    const values = rows.map(([text, filter, camera]) => {
      const item = filter ? reviewButton("", filter, camera) : node("p", "");
      item.textContent = text;
      return item;
    });
    replaceRows(details.lastChild, values.length ? values : [node("p", "", "No incidents recorded.")]);
  }

  function updateMetrics(summary) {
    el("an-total").textContent = display(summary.total);
    const setMetric = (key, value, unit) => {
      el("an-" + key).textContent = value == null ? "—" : value + unit;
      el("an-" + key).classList.toggle("unavailable", value == null);
      const ring = el("ring-" + key);
      ring.setAttribute("stroke-dasharray", Math.min(100, Math.max(0, value || 0)) + " 100");
    };
    setMetric("highrisk-pct", summary.total ? summary.high_risk_pct : null, "%");
    setMetric("avg-risk", summary.avg_risk, "");
    setMetric("avg-quality", summary.avg_quality, "%");
  }

  function categoryLegend(values, total) {
    const rows = () => categories.map(({name, key, series}, index) => {
      const row = reviewButton("category-row", key);
      row.dataset.series = series;
      row.append(node("i", "legend-key"), node("span", "", name),
        node("strong", "", display(values[index])), node("span", "share", percent(values[index], total)));
      return row;
    });
    for (const id of ["category", "overview"]) {
      el(id + "-total").textContent = display(total);
      replaceRows(el(id + "-legend"), rows());
    }
    const labels = categories.map(({name, key}, i) => [name + " · " + display(values[i]), key]);
    addChartData("barChart", labels);
    addChartData("overviewMiniChart", labels);
  }

  function track(count, max, highRisk = 0) {
    const rail = node("span", "rank-track");
    rail.setAttribute("aria-hidden", "true");
    const fill = node("span", "rank-fill");
    fill.style.width = (max ? 100 * count / max : 0) + "%";
    if (highRisk > 0 && count) {
      const high = node("span", "rank-high");
      high.style.width = 100 * highRisk / count + "%";
      fill.append(high);
    }
    rail.append(fill);
    return rail;
  }

  function renderRisk() {
    const levels = [["low", "Low", "0–39"], ["medium", "Medium", "40–69"], ["high", "High", "70–100"]];
    const total = levels.reduce((sum, [id]) => sum + risks[id], 0);
    const rows = levels.map(([id, name, range]) => {
      const row = id === "high" ? reviewButton("rank-row", "highrisk") : node("div", "rank-row");
      row.dataset.series = id;
      const label = node("span", "rank-label", name);
      label.append(node("span", "range", range));
      row.append(label, node("strong", "", display(risks[id])), node("span", "share", percent(risks[id], total)), track(risks[id], total));
      return row;
    });
    replaceRows(el("riskChart"), rows);
    addChartData("riskChart", levels.map(([id, name, range]) =>
      [name + " (" + range + ") · " + display(risks[id]), id === "high" ? "highrisk" : null]));
  }

  function renderCameras() {
    // The API orders by verified volume. The pink area is a subset of each total.
    const cameras = data.by_camera;
    const cap = cameras[0]?.total || 0;
    el("camera-caption").textContent = cameras.length > 8 ? "Top 8 · High risk / Total" : "High risk / Total";
    const rows = cameras.slice(0, 8).map(c => {
      const row = reviewButton("rank-row", "all", c.camera_id || "_unrecorded");
      const high = c.high_risk || 0;
      const label = c.camera_name + " · " + display(c.total) + " incidents · " + display(high) + " high risk";
      row.title = label + ". Review recent matches.";
      row.setAttribute("aria-label", row.title);
      row.append(node("span", "rank-label", c.camera_name), node("span", "risk-amount", display(high)),
        node("strong", "", display(c.total)), track(c.total, cap, high));
      return row;
    });
    replaceRows(el("cameraChart"), rows.length ? rows : [node("p", "chart-empty", "No incidents recorded yet.")]);
    addChartData("cameraChart", cameras.map(c =>
      [c.camera_name + " · " + display(c.total) + " total · " + display(c.high_risk || 0) + " high risk", "all", c.camera_id || "_unrecorded"]));
  }

  // Label short series directly. Dense histories keep exact counts in the tooltip and table.
  const dailyTotals = {
    id: "dailyTotals",
    afterDatasetsDraw(chart) {
      const {ctx, data, chartArea} = chart;
      if (chartArea.width < data.labels.length * 52) return;
      const visible = chart.getSortedVisibleDatasetMetas();
      if (!visible.length) return;
      ctx.save();
      ctx.font = "600 12px Inter, sans-serif";
      ctx.fillStyle = chart.options.color;
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      data.labels.forEach((_date, i) => {
        const total = visible.reduce((sum, meta) => sum + data.datasets[meta.index].data[i], 0);
        const top = Math.min(...visible.map(meta => meta.data[i].y));
        ctx.fillText(display(total), visible[0].data[i].x, top - 5);
      });
      ctx.restore();
    },
  };

  function drawCharts(values, total, days) {
    for (const chart of charts.values()) chart.destroy();
    charts.clear();
    if (!window.Chart) return;
    const styles = getComputedStyle(document.body);
    const token = name => styles.getPropertyValue("--" + name).trim();
    const colors = categories.map(c => token("series-" + c.series));
    const tooltip = {
      backgroundColor: token("surface-2"), titleColor: token("text-primary"),
      bodyColor: token("text-secondary"), borderColor: token("border-strong"), borderWidth: 1,
      padding: 12, cornerRadius: 8, boxPadding: 4, usePointStyle: true,
    };
    Chart.defaults.color = token("text-secondary");
    Chart.defaults.font.family = "'Inter', system-ui, sans-serif";
    const base = {
      responsive: true, maintainAspectRatio: false,
      animation: matchMedia("(prefers-reduced-motion: reduce)").matches ? false : {duration: 180},
    };

    for (const id of ["barChart", "overviewMiniChart"]) {
      const canvas = el(id);
      canvas.parentElement.classList.toggle("no-series", !total);
      charts.set(id, new Chart(canvas, {
        type: "doughnut",
        data: {
          labels: categories.map(c => c.name),
          datasets: [{
            data: values, backgroundColor: colors, borderColor: token("surface-1"),
            borderWidth: 3, borderRadius: 5, hoverOffset: 3,
          }],
        },
        options: {
          ...base, cutout: "74%", layout: {padding: 4},
          onClick: (_event, hits) => {
            if (hits.length) CG.drillToViolations(categories[hits[0].index].key);
          },
          onHover: (_event, hits) => { canvas.style.cursor = hits.length ? "pointer" : "default"; },
          plugins: {legend: {display: false}, tooltip},
        },
      }));
    }

    if (!days.length) return;
    const labels = days.map(d => {
      const date = new Date(d.date + "T00:00:00Z");
      return Number.isNaN(date.valueOf()) ? d.date : dateLabel.format(date);
    });
    charts.set("timelineChart", new Chart(el("timelineChart"), {
      type: "bar",
      plugins: [dailyTotals],
      data: {
        labels,
        datasets: categories.map((c, i) => ({
          label: c.name, data: days.map(day => day[c.key] || 0),
          backgroundColor: colors[i], borderRadius: 5, maxBarThickness: 48, stack: "day",
        })),
      },
      options: {
        ...base,
        layout: {padding: {top: 20}},
        interaction: {mode: "index", intersect: false},
        plugins: {
          legend: {position: "bottom", labels: {
            usePointStyle: true, pointStyle: "circle", boxWidth: 7, boxHeight: 7, padding: 14, font: {size: 11},
          }},
          tooltip: {...tooltip, callbacks: {title: items => {
            const day = days[items[0].dataIndex];
            return day.date + " · " + display(day.total) + " total";
          }}},
        },
        scales: {
          x: {stacked: true, ticks: {maxRotation: 0, maxTicksLimit: 7}, grid: {display: false}, border: {display: false}},
          y: {stacked: true, beginAtZero: true, ticks: {precision: 0, maxTicksLimit: 6},
            grid: {color: token("border-subtle")}, border: {display: false, dash: [4, 4]}},
        },
      },
    }));
  }

  function categoryValues() {
    return [counts.garbage ?? counts.littering ?? 0, counts.trespassing || 0, counts.noparking || 0].map(Number);
  }
  function redraw() {
    const values = categoryValues();
    const total = values.reduce((sum, n) => sum + n, 0);
    const days = data.timeline.filter(day => day.date !== "Unknown");
    el("timelineChart").parentElement.hidden = !days.length;
    el("timeline-empty").classList.toggle("hidden", days.length > 0);
    drawCharts(values, total, days);
  }
  CG.renderAnalytics = function (nextCounts, nextRisk, analytics) {
    counts = nextCounts || counts;
    risks = nextRisk || risks;
    data = {...data, ...analytics};
    updateMetrics(data.summary);
    const values = categoryValues();
    categoryLegend(values, values.reduce((sum, n) => sum + n, 0));
    renderRisk();
    renderCameras();
    addChartData("timelineChart", data.timeline.map(d => [
      d.date + " · " + display(d.total) + " total · " + categories.map(c => display(d[c.key] || 0) + " " + c.name.toLowerCase()).join(" · "),
    ]));
    redraw();
  };
  CG.resizeCharts = () => charts.forEach(chart => chart.resize());
  CG.renderAnalytics();
  CG.onThemeChange(redraw);
})();
