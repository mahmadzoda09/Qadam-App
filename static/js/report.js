/* Report page charts. */
(function () {
  'use strict';

  const printBtn = document.getElementById('print-report');
  if (printBtn) printBtn.addEventListener('click', function () { window.print(); });

  const dataEl = document.getElementById('report-data');
  if (!dataEl || !window.Chart || !document.getElementById('trend-chart')) return;

  const data = JSON.parse(dataEl.textContent);
  const Chart = window.Chart;
  let charts = [];

  function hexToRgba(hex, alpha) {
    const n = parseInt(hex.slice(1), 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + alpha + ')';
  }

  function render() {
    charts.forEach(function (chart) { chart.destroy(); });
    const tooltip = window.AppTheme.applyChartDefaults(Chart);
    const c = window.AppTheme.colors();
    const percentAxis = {
      min: 0,
      max: 100,
      ticks: { stepSize: 25, callback: function (v) { return v + '%'; } },
      grid: { color: c.grid },
    };
    const base = { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } };

    charts = [];
    charts.push(new Chart(document.getElementById('trend-chart'), {
      type: 'line',
      data: {
        labels: data.trend.map(function (t) { return t.short; }),
        datasets: [{
          data: data.trend.map(function (t) { return t.percent; }),
          borderColor: c.accent,
          backgroundColor: hexToRgba(c.accent, 0.1),
          pointBackgroundColor: c.accent,
          pointRadius: 4,
          tension: 0.35,
          fill: true,
          spanGaps: true,
        }],
      },
      options: Object.assign({}, base, {
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, tooltip, {
            callbacks: {
              title: function (items) { return data.trend[items[0].dataIndex].label; },
              label: function (item) { return Math.round(item.raw) + '%'; },
            },
          }),
        },
        scales: { x: { grid: { display: false } }, y: percentAxis },
      }),
    }));

    charts.push(new Chart(document.getElementById('weekday-chart'), {
      type: 'bar',
      data: {
        labels: data.weekday_labels,
        datasets: [{
          data: data.weekday_percent,
          backgroundColor: c.accent,
          borderRadius: 6,
          maxBarThickness: 34,
        }],
      },
      options: Object.assign({}, base, {
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, tooltip, {
            callbacks: { label: function (item) { return Math.round(item.raw) + '%'; } },
          }),
        },
        scales: { x: { grid: { display: false } }, y: percentAxis },
      }),
    }));

    charts.push(new Chart(document.getElementById('daily-chart'), {
      type: 'bar',
      data: {
        labels: data.per_day_done.map(function (_, i) { return i + 1; }),
        datasets: [{
          data: data.per_day_done,
          backgroundColor: data.per_day_done.map(function (_, i) {
            return i < data.counted_days ? c.accent : hexToRgba(c.accent, 0.25);
          }),
          borderRadius: 3,
          maxBarThickness: 14,
        }],
      },
      options: Object.assign({}, base, {
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, tooltip, {
            callbacks: { label: function (item) { return item.raw + ' из ' + data.habit_count; } },
          }),
        },
        scales: {
          x: { grid: { display: false }, ticks: { autoSkip: true, maxRotation: 0 } },
          y: { beginAtZero: true, max: Math.max(1, data.habit_count), ticks: { precision: 0, maxTicksLimit: 6 }, grid: { color: c.grid } },
        },
      }),
    }));
  }

  render();
  window.AppTheme.onChange(render);
})();
