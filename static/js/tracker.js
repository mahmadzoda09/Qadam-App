/* Qadam — tracker page.
 * State comes from the server once (json_script). After that every change
 * goes through the JSON API, and the server's `stats` object is the only
 * source for charts, percentages, top-5 and the donut.
 */
(function () {
  'use strict';

  const dataEl = document.getElementById('page-data');
  if (!dataEl) return;

  const page = JSON.parse(dataEl.textContent);
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const urls = page.urls;
  const monthId = page.month.id;
  const monthGenitive = page.month.genitive;

  const state = {
    habits: page.habits.map(normalizeHabit),
    stats: page.stats,
  };

  // Flat day list with the colour of the block each day belongs to.
  const days = [];
  page.grid.blocks.forEach(function (block) {
    block.days.forEach(function (d, i) {
      days.push(Object.assign({}, d, {
        color: block.color, blockKey: block.key, blockStart: i === 0,
        isWeekend: d.weekday === 'сб' || d.weekday === 'вс',
      }));
    });
  });

  const els = {
    gridWrap: document.getElementById('grid-wrap'),
    gridToolbar: document.getElementById('grid-toolbar'),
    emptyState: document.getElementById('empty-state'),
    emptyForm: document.getElementById('empty-add-form'),
    addExamples: document.getElementById('add-examples'),
    copyBtn: document.getElementById('copy-habits'),
    weekBars: document.getElementById('week-bars'),
    barsCaption: document.getElementById('bars-caption'),
    topList: document.getElementById('top-list'),
    pctBody: document.getElementById('pct-body'),
    donutValue: document.getElementById('donut-value'),
    donutCaption: document.getElementById('donut-caption'),
    toasts: document.getElementById('toasts'),
    modal: document.getElementById('confirm-modal'),
    modalText: document.getElementById('confirm-text'),
    modalOk: document.getElementById('confirm-ok'),
    modalCancel: document.getElementById('confirm-cancel'),
  };

  const charts = { bar: null, area: null, donut: null };

  // ------------------------------------------------------------------
  // Helpers
  // ------------------------------------------------------------------

  function normalizeHabit(h) {
    return { id: h.id, emoji: h.emoji || '', name: h.name, color: h.color, order: h.order, checks: new Set(h.checks) };
  }

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function pct(value) {
    return Math.round(Number(value) || 0) + '%';
  }

  function clampPct(value) {
    return Math.max(0, Math.min(100, Number(value) || 0));
  }

  function habitUrl(template, id) {
    return template.replace('/0/', '/' + id + '/');
  }

  function findHabit(id) {
    return state.habits.find(function (h) { return h.id === id; });
  }

  function hexToRgba(hex, alpha) {
    const n = parseInt(hex.slice(1), 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + alpha + ')';
  }

  async function api(url, body) {
    let response;
    try {
      response = await fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
          'X-Requested-With': 'fetch',
        },
        body: JSON.stringify(body || {}),
      });
    } catch (networkError) {
      throw new Error('Нет связи с сервером. Проверьте подключение.');
    }
    let json = null;
    try { json = await response.json(); } catch (e) { json = null; }
    if (!response.ok) {
      throw new Error((json && json.error) || ('Ошибка сервера (' + response.status + ')'));
    }
    return json || {};
  }

  function toast(message, kind) {
    const node = document.createElement('div');
    node.className = 'toast ' + (kind || 'error');
    node.setAttribute('role', kind === 'error' || !kind ? 'alert' : 'status');
    node.textContent = message;
    els.toasts.appendChild(node);
    setTimeout(function () {
      node.classList.add('leaving');
      setTimeout(function () { node.remove(); }, 250);
    }, 3200);
  }

  // ------------------------------------------------------------------
  // In-page confirm dialog
  // ------------------------------------------------------------------

  function confirmDialog(text) {
    return new Promise(function (resolve) {
      const previousFocus = document.activeElement;
      els.modalText.textContent = text;
      els.modal.hidden = false;
      els.modalCancel.focus();

      function close(result) {
        els.modal.hidden = true;
        els.modalOk.removeEventListener('click', onOk);
        els.modalCancel.removeEventListener('click', onCancel);
        els.modal.removeEventListener('click', onBackdrop);
        document.removeEventListener('keydown', onKey, true);
        if (previousFocus && document.contains(previousFocus)) previousFocus.focus();
        resolve(result);
      }
      function onOk() { close(true); }
      function onCancel() { close(false); }
      function onBackdrop(e) { if (e.target === els.modal) close(false); }
      function onKey(e) {
        if (e.key === 'Escape') { e.preventDefault(); close(false); }
        if (e.key === 'Tab') {
          // Keep focus inside the dialog.
          e.preventDefault();
          (document.activeElement === els.modalOk ? els.modalCancel : els.modalOk).focus();
        }
      }
      els.modalOk.addEventListener('click', onOk);
      els.modalCancel.addEventListener('click', onCancel);
      els.modal.addEventListener('click', onBackdrop);
      document.addEventListener('keydown', onKey, true);
    });
  }

  // ------------------------------------------------------------------
  // Grid rendering
  // ------------------------------------------------------------------

  function dayAria(habit, day) {
    return habit.name + ' — ' + day.day + ' ' + monthGenitive;
  }

  function dayClasses(day, extra) {
    const list = ['day-col'];
    if (day.blockStart) list.push('block-start');
    if (day.is_today) list.push('is-today');
    if (day.is_future) list.push('is-future');
    if (day.isWeekend) list.push('is-weekend');
    if (extra) list.push(extra);
    return list.join(' ');
  }

  function habitRowHtml(habit) {
    let html = '<tr class="habit-row" data-id="' + habit.id + '" style="--hc:' + habit.color + '">';
    html += '<th scope="row" class="sticky-col habit-cell"><div class="habit">' +
      '<button type="button" class="icon-btn drag-handle" aria-label="Переместить: ' + esc(habit.name) +
      ' (стрелки вверх/вниз)" title="Перетащите, чтобы изменить порядок">⋮⋮</button>' +
      '<span class="habit-dot" aria-hidden="true"></span>' +
      '<span class="habit-emoji" aria-hidden="true">' + esc(habit.emoji) + '</span>' +
      '<span class="habit-name" title="Двойной клик — изменить">' + esc(habit.name) + '</span>' +
      '<span class="habit-actions">' +
      '<a class="icon-btn open" href="' + habitUrl(urls.habit_page, habit.id) + '" aria-label="Страница привычки: ' + esc(habit.name) + '" title="Статистика привычки">↗</a>' +
      '<button type="button" class="icon-btn edit" aria-label="Изменить: ' + esc(habit.name) + '" title="Изменить">✎</button>' +
      '<button type="button" class="icon-btn del" aria-label="Удалить: ' + esc(habit.name) + '" title="Удалить">✕</button>' +
      '</span></div></th>';
    days.forEach(function (day) {
      const checked = habit.checks.has(day.iso);
      html += '<td class="cell ' + dayClasses(day) + '" style="--c:' + day.color + '">' +
        '<input type="checkbox" class="chk" data-habit="' + habit.id + '" data-iso="' + day.iso + '"' +
        ' aria-label="' + esc(dayAria(habit, day)) + '"' +
        (checked ? ' checked' : '') + (day.is_future ? ' disabled' : '') + '></td>';
    });
    html += '<td class="pct-col row-pct">' + rowPctHtml(habit.id) + '</td></tr>';
    return html;
  }

  function rowPctHtml(habitId) {
    const info = state.stats.per_habit_percent.find(function (h) { return h.id === habitId; });
    const value = info ? info.percent : 0;
    return '<span class="row-pct-value">' + pct(value) + '</span>' +
      '<span class="row-pct-track" aria-hidden="true"><span style="width:' + clampPct(value) + '%"></span></span>';
  }

  function renderGrid() {
    const hasHabits = state.habits.length > 0;
    els.emptyState.hidden = hasHabits;
    els.gridWrap.hidden = !hasHabits;
    els.gridToolbar.hidden = !hasHabits;
    if (!hasHabits) {
      els.gridWrap.innerHTML = '';
      return;
    }

    const scrollLeft = els.gridWrap.scrollLeft;
    const scrollTop = els.gridWrap.scrollTop;
    const totalCols = days.length;

    // One <col> per column so the fixed layout can share the free width between days.
    let cols = '<colgroup><col class="col-habit">';
    days.forEach(function () { cols += '<col class="col-day">'; });
    cols += '<col class="col-pct"></colgroup>';

    let head = '<thead><tr class="row-block"><th class="sticky-col corner" rowspan="2" scope="col">Привычки' +
      '<span class="col-resizer" role="separator" aria-orientation="vertical" tabindex="0" ' +
      'aria-label="Ширина колонки привычек (стрелки влево/вправо)" title="Потяните, чтобы изменить ширину. Двойной клик — сброс"></span></th>';
    page.grid.blocks.forEach(function (block) {
      head += '<th class="block-title block-start" colspan="' + block.days.length + '" scope="colgroup" style="--c:' +
        block.color + '"><span class="block-label">' + esc(block.title) + '</span></th>';
    });
    head += '<th class="pct-col pct-head" rowspan="2" scope="col">%</th></tr><tr class="row-date">';
    days.forEach(function (day) {
      head += '<th class="date-num ' + dayClasses(day) + '" style="--c:' + day.color + '" scope="col"' +
        (day.is_today ? ' aria-current="date"' : '') + '><span class="wd">' + esc(day.weekday) + '</span>' +
        '<span class="dn">' + day.day + '</span></th>';
    });
    head += '</tr></thead>';

    const body = '<tbody class="habit-body">' + state.habits.map(habitRowHtml).join('') + '</tbody>';

    const addRow = '<tbody><tr class="add-row"><th class="sticky-col habit-cell" scope="row">' +
      '<form class="add-form" id="grid-add-form" autocomplete="off">' +
      '<input class="input emoji-input" name="emoji" maxlength="8" placeholder="🙂" aria-label="Эмодзи новой привычки">' +
      '<input class="input name-input" name="name" maxlength="120" placeholder="+ Добавить привычку" aria-label="Название новой привычки" required>' +
      '<button type="submit" class="btn btn-primary" aria-label="Добавить привычку">+</button>' +
      '</form></th><td colspan="' + (totalCols + 1) + '"></td></tr></tbody>';

    let foot = '<tfoot><tr class="row-done"><th class="sticky-col" scope="row">Выполнено</th>';
    days.forEach(function (day, i) {
      foot += '<td class="done-cell ' + dayClasses(day) + '" style="--c:' + day.color + '" data-iso="' + day.iso + '">' +
        (day.is_future ? '' : (state.stats.per_day_done[i] || 0)) + '</td>';
    });
    foot += '<td class="pct-col"></td></tr></tfoot>';

    els.gridWrap.innerHTML = '<table class="grid" style="--days:' + totalCols + '">' + cols + head + body + addRow + foot + '</table>';
    paintFooter();
    els.gridWrap.scrollLeft = scrollLeft;
    els.gridWrap.scrollTop = scrollTop;
  }

  // Footer cells are tinted by how much of the day's goal was done (0–4 steps).
  function paintFooter() {
    const goal = state.habits.length;
    els.gridWrap.querySelectorAll('.done-cell').forEach(function (cell) {
      const n = parseInt(cell.textContent, 10);
      const level = !goal || isNaN(n) || n <= 0 ? 0 : Math.min(4, Math.ceil((n / goal) * 4));
      cell.dataset.level = level;
      cell.title = isNaN(n) ? '' : n + ' из ' + goal;
    });
  }

  function renderFooter() {
    const cells = els.gridWrap.querySelectorAll('.done-cell');
    cells.forEach(function (cell, i) {
      cell.textContent = days[i].is_future ? '' : (state.stats.per_day_done[i] || 0);
    });
    els.gridWrap.querySelectorAll('.row-pct').forEach(function (cell) {
      cell.innerHTML = rowPctHtml(Number(cell.parentElement.dataset.id));
    });
    paintFooter();
  }

  function bumpFooter(iso, delta) {
    const cell = els.gridWrap.querySelector('.done-cell[data-iso="' + iso + '"]');
    if (cell) cell.textContent = Math.max(0, (parseInt(cell.textContent, 10) || 0) + delta);
    paintFooter();
  }

  // ------------------------------------------------------------------
  // Dashboard + side panel rendering
  // ------------------------------------------------------------------

  function renderWeekBars() {
    els.weekBars.innerHTML = state.stats.per_week_percent.map(function (w) {
      const size = (page.grid.blocks.find(function (b) { return b.key === w.key; }) || { days: [] }).days.length;
      return '<div class="week-bar" style="--c:' + w.color + ';flex-grow:' + size + '">' +
        '<div class="week-bar-head"><span class="week-name">' + esc(w.title) + '</span>' +
        '<span class="week-pct">' + pct(w.percent) + '</span></div>' +
        '<div class="bar-track" role="progressbar" aria-label="' + esc(w.title) + '" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' +
        Math.round(w.percent) + '"><div class="bar-fill" style="width:' + clampPct(w.percent) + '%"></div></div></div>';
    }).join('');
    els.barsCaption.textContent = 'цель: ' + state.stats.habit_count + ' в день';
  }

  function renderSide() {
    const s = state.stats;
    if (!s.top5.length) {
      els.topList.innerHTML = '<li class="top-empty">Добавьте привычки — здесь появится рейтинг.</li>';
    } else {
      els.topList.innerHTML = s.top5.map(function (item) {
        return '<li class="top-item"><span class="top-rank">' + item.rank + '</span>' +
          '<span class="top-emoji" aria-hidden="true">' + esc(item.emoji) + '</span>' +
          '<span class="top-name" title="' + esc(item.name) + '">' + esc(item.name) + '</span>' +
          '<span class="top-pct">' + pct(item.percent) + '</span></li>';
      }).join('');
    }

    if (!s.per_habit_percent.length) {
      els.pctBody.innerHTML = '<tr><td colspan="3" class="muted">Нет привычек</td></tr>';
    } else {
      els.pctBody.innerHTML = s.per_habit_percent.map(function (h) {
        return '<tr><td><span class="pct-name" title="' + esc(h.name) + '">' + esc(h.emoji) + ' ' + esc(h.name) + '</span></td>' +
          '<td class="pct-value">' + pct(h.percent) + '</td>' +
          '<td><div class="bar-track" role="progressbar" aria-label="' + esc(h.name) + '" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' +
          Math.round(h.percent) + '"><div class="bar-fill" style="width:' + clampPct(h.percent) + '%"></div></div></td></tr>';
      }).join('');
    }

    els.donutValue.textContent = pct(s.overall_percent);
    els.donutCaption.textContent = s.overall_possible
      ? 'Отмечено ' + s.overall_done + ' из ' + s.overall_possible
      : 'Пока нечего считать';
  }

  // ------------------------------------------------------------------
  // Charts
  // ------------------------------------------------------------------

  function chartFallback(canvasId) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const box = canvas.parentElement;
    canvas.remove();
    const note = document.createElement('div');
    note.className = 'chart-fallback';
    note.textContent = 'Графики недоступны: не удалось загрузить Chart.js';
    box.appendChild(note);
  }

  function initCharts() {
    if (!window.Chart) {
      chartFallback('bar-chart');
      chartFallback('area-chart');
      chartFallback('donut-chart');
      return;
    }
    const Chart = window.Chart;
    const tooltip = window.AppTheme.applyChartDefaults(Chart);
    const c = window.AppTheme.colors();

    charts.bar = new Chart(document.getElementById('bar-chart'), {
      type: 'bar',
      data: {
        labels: days.map(function (d) { return d.day; }),
        datasets: [{
          data: state.stats.per_day_done.slice(),
          backgroundColor: days.map(function (d) { return d.is_future ? hexToRgba(c.accent, 0.25) : c.accent; }),
          borderRadius: 4,
          borderSkipped: false,
          maxBarThickness: 18,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 250 },
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, tooltip, {
            callbacks: {
              title: function (items) {
                const d = days[items[0].dataIndex];
                return d.day + ' ' + monthGenitive + ', ' + d.weekday;
              },
              label: function (item) {
                return 'Выполнено: ' + item.raw + ' из ' + state.stats.habit_count;
              },
            },
          }),
        },
        scales: {
          x: { grid: { display: false }, ticks: { autoSkip: true, maxRotation: 0 } },
          y: {
            beginAtZero: true,
            max: Math.max(1, state.stats.habit_count),
            ticks: { precision: 0, maxTicksLimit: 6 },
            grid: { color: c.grid },
          },
        },
      },
    });

    charts.area = new Chart(document.getElementById('area-chart'), {
      type: 'line',
      data: {
        labels: days.map(function (d) { return d.day; }),
        datasets: [{
          data: state.stats.cumulative_series.slice(),
          borderColor: c.accent,
          borderWidth: 2,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointBackgroundColor: c.accent,
          tension: 0.4,
          fill: true,
          spanGaps: false,
          backgroundColor: function (ctx) {
            const area = ctx.chart.chartArea;
            if (!area) return hexToRgba(c.accent, 0.15);
            const g = ctx.chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
            g.addColorStop(0, hexToRgba(c.accent, 0.28));
            g.addColorStop(1, hexToRgba(c.accent, 0));
            return g;
          },
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 250 },
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, tooltip, {
            filter: function (item) { return item.raw !== null; },
            callbacks: {
              title: function (items) { return items[0].label + ' ' + monthGenitive; },
              label: function (item) { return 'С начала месяца: ' + pct(item.raw); },
            },
          }),
        },
        scales: {
          x: { grid: { display: false }, ticks: { autoSkip: true, maxTicksLimit: 8, maxRotation: 0 } },
          y: {
            min: 0,
            max: 100,
            ticks: { stepSize: 25, callback: function (v) { return v + '%'; } },
            grid: { color: c.grid },
          },
        },
      },
    });

    charts.donut = new Chart(document.getElementById('donut-chart'), {
      type: 'doughnut',
      data: {
        datasets: [{
          data: donutData(state.stats.overall_percent),
          backgroundColor: [c.accent, c.track],
          borderWidth: 0,
          hoverOffset: 0,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '78%',
        animation: { duration: 400 },
        events: [],
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
      },
    });
  }

  function donutData(percent) {
    const p = clampPct(percent);
    return [p, 100 - p];
  }

  function updateCharts() {
    const s = state.stats;
    if (charts.bar) {
      charts.bar.data.datasets[0].data = s.per_day_done.slice();
      charts.bar.options.scales.y.max = Math.max(1, s.habit_count);
      charts.bar.update();
    }
    if (charts.area) {
      charts.area.data.datasets[0].data = s.cumulative_series.slice();
      charts.area.update();
    }
    if (charts.donut) {
      charts.donut.data.datasets[0].data = donutData(s.overall_percent);
      charts.donut.update();
    }
  }

  function applyStats(stats) {
    state.stats = stats;
    renderFooter();
    renderWeekBars();
    renderSide();
    updateCharts();
  }

  function setHabits(list) {
    state.habits = list.map(normalizeHabit);
  }

  // ------------------------------------------------------------------
  // Toggle (optimistic)
  // ------------------------------------------------------------------

  function pop(input) {
    input.classList.remove('pop');
    void input.offsetWidth; // restart the animation
    input.classList.add('pop');
  }

  function setLocalCheck(habit, iso, done) {
    if (!habit) return;
    if (done) habit.checks.add(iso); else habit.checks.delete(iso);
  }

  async function onToggle(input) {
    const habitId = Number(input.dataset.habit);
    const iso = input.dataset.iso;
    const habit = findHabit(habitId);
    const done = input.checked;

    input.dataset.pending = '1';
    setLocalCheck(habit, iso, done);
    pop(input);
    bumpFooter(iso, done ? 1 : -1);

    try {
      const result = await api(urls.toggle, { habit_id: habitId, date: iso });
      const live = findHabit(habitId);
      setLocalCheck(live, iso, result.done);
      if (document.contains(input)) input.checked = result.done;
      applyStats(result.stats);
    } catch (error) {
      setLocalCheck(findHabit(habitId), iso, !done);
      if (document.contains(input)) input.checked = !done;
      bumpFooter(iso, done ? -1 : 1);
      toast(error.message);
    } finally {
      delete input.dataset.pending;
    }
  }

  // ------------------------------------------------------------------
  // Create / edit / delete
  // ------------------------------------------------------------------

  async function submitAddForm(form) {
    const emojiInput = form.elements.emoji;
    const nameInput = form.elements.name;
    const name = nameInput.value.trim();
    if (!name) {
      toast('Введите название привычки.');
      nameInput.focus();
      return;
    }
    if (name.length > 120) {
      toast('Название не длиннее 120 символов.');
      return;
    }
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      const result = await api(urls.create, { month_id: monthId, emoji: emojiInput.value.trim(), name: name });
      state.habits.push(normalizeHabit(result.habit));
      state.stats = result.stats;
      renderGrid();
      applyStats(result.stats);
      const next = document.getElementById('grid-add-form');
      if (next) next.elements.name.focus();
    } catch (error) {
      toast(error.message);
    } finally {
      button.disabled = false;
    }
  }

  function startEdit(row) {
    if (!row || row.classList.contains('editing')) return;
    const habit = findHabit(Number(row.dataset.id));
    if (!habit) return;
    row.classList.add('editing');
    const box = row.querySelector('.habit');
    box.innerHTML = '<form class="edit-form" autocomplete="off">' +
      '<input class="input emoji-input" name="emoji" maxlength="8" value="' + esc(habit.emoji) + '" aria-label="Эмодзи">' +
      '<input class="input name-input" name="name" maxlength="120" value="' + esc(habit.name) + '" aria-label="Название" required>' +
      '<button type="submit" class="icon-btn" style="opacity:1" aria-label="Сохранить">✓</button></form>';
    const form = box.querySelector('form');
    const nameInput = form.elements.name;
    nameInput.focus();
    nameInput.select();

    let finished = false;
    async function finish(save) {
      if (finished) return;
      finished = true;
      const emoji = form.elements.emoji.value.trim();
      const name = nameInput.value.trim();
      const changed = emoji !== habit.emoji || name !== habit.name;
      if (!save || !changed) {
        renderGrid();
        focusRow(habit.id, '.habit-name');
        return;
      }
      if (!name) {
        toast('Название не может быть пустым.');
        renderGrid();
        return;
      }
      try {
        const result = await api(habitUrl(urls.update, habit.id), { emoji: emoji, name: name });
        habit.emoji = result.habit.emoji;
        habit.name = result.habit.name;
        habit.color = result.habit.color;
        const row = els.gridWrap.querySelector('.habit-row[data-id="' + habit.id + '"]');
        if (row) row.style.setProperty('--hc', habit.color);
        [state.stats.per_habit_percent, state.stats.top5].forEach(function (list) {
          list.forEach(function (item) {
            if (item.id === habit.id) { item.emoji = habit.emoji; item.name = habit.name; }
          });
        });
        renderSide();
        toast('Сохранено', 'ok');
      } catch (error) {
        toast(error.message);
      }
      renderGrid();
      focusRow(habit.id, '.edit');
    }

    form.addEventListener('submit', function (e) { e.preventDefault(); finish(true); });
    form.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { e.preventDefault(); finish(false); }
    });
    form.addEventListener('focusout', function (e) {
      if (!form.contains(e.relatedTarget)) finish(true);
    });
  }

  function focusRow(habitId, selector) {
    const row = els.gridWrap.querySelector('.habit-row[data-id="' + habitId + '"]');
    const target = row && row.querySelector(selector);
    if (target && target.focus) target.focus({ preventScroll: true });
  }

  async function deleteHabit(row) {
    const habit = findHabit(Number(row.dataset.id));
    if (!habit) return;
    const ok = await confirmDialog('«' + (habit.emoji ? habit.emoji + ' ' : '') + habit.name +
      '» и все её отметки за месяц будут удалены.');
    if (!ok) return;
    try {
      const result = await api(habitUrl(urls.delete, habit.id), {});
      state.habits = state.habits.filter(function (h) { return h.id !== habit.id; });
      state.stats = result.stats;
      renderGrid();
      applyStats(result.stats);
      toast('Привычка удалена', 'info');
    } catch (error) {
      toast(error.message);
    }
  }

  // ------------------------------------------------------------------
  // Reorder (pointer drag + keyboard arrows)
  // ------------------------------------------------------------------

  let drag = null;

  function currentRowIds() {
    return Array.from(els.gridWrap.querySelectorAll('.habit-row')).map(function (r) { return Number(r.dataset.id); });
  }

  async function saveOrder(newIds, oldIds) {
    if (newIds.join(',') === oldIds.join(',')) return;
    const byId = new Map(state.habits.map(function (h) { return [h.id, h]; }));
    state.habits = newIds.map(function (id) { return byId.get(id); });
    const statById = new Map(state.stats.per_habit_percent.map(function (h) { return [h.id, h]; }));
    state.stats.per_habit_percent = newIds.map(function (id) { return statById.get(id); }).filter(Boolean);
    renderSide();
    try {
      await api(urls.reorder, { month_id: monthId, ordered_ids: newIds });
    } catch (error) {
      state.habits = oldIds.map(function (id) { return byId.get(id); });
      state.stats.per_habit_percent = oldIds.map(function (id) { return statById.get(id); }).filter(Boolean);
      renderGrid();
      renderSide();
      toast(error.message);
    }
  }

  function onDragStart(e, handle) {
    if (e.button !== undefined && e.button !== 0) return;
    const row = handle.closest('.habit-row');
    if (!row) return;
    e.preventDefault();
    handle.setPointerCapture(e.pointerId);
    drag = { row: row, handle: handle, before: currentRowIds(), pointerId: e.pointerId };
    row.classList.add('dragging');
    document.body.classList.add('is-dragging');
  }

  function onDragMove(e) {
    if (!drag || e.pointerId !== drag.pointerId) return;
    e.preventDefault();
    const tbody = drag.row.parentElement;
    const y = e.clientY;
    const others = Array.from(tbody.children).filter(function (r) { return r !== drag.row; });
    let placed = false;
    for (let i = 0; i < others.length; i++) {
      const rect = others[i].getBoundingClientRect();
      if (y < rect.top + rect.height / 2) {
        if (drag.row.nextElementSibling !== others[i]) tbody.insertBefore(drag.row, others[i]);
        placed = true;
        break;
      }
    }
    if (!placed && tbody.lastElementChild !== drag.row) tbody.appendChild(drag.row);

    // Auto-scroll the grid while dragging near its edges.
    const wrapRect = els.gridWrap.getBoundingClientRect();
    if (y < wrapRect.top + 90) els.gridWrap.scrollTop -= 10;
    else if (y > wrapRect.bottom - 30) els.gridWrap.scrollTop += 10;
  }

  function onDragEnd(e) {
    if (!drag || (e.pointerId !== undefined && e.pointerId !== drag.pointerId)) return;
    drag.row.classList.remove('dragging');
    document.body.classList.remove('is-dragging');
    const before = drag.before;
    drag = null;
    saveOrder(currentRowIds(), before);
  }

  function onHandleKey(e, handle) {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
    e.preventDefault();
    const row = handle.closest('.habit-row');
    const before = currentRowIds();
    if (e.key === 'ArrowUp' && row.previousElementSibling) {
      row.parentElement.insertBefore(row, row.previousElementSibling);
    } else if (e.key === 'ArrowDown' && row.nextElementSibling) {
      row.parentElement.insertBefore(row.nextElementSibling, row);
    } else {
      return;
    }
    handle.focus();
    saveOrder(currentRowIds(), before);
  }

  // ------------------------------------------------------------------
  // Grid size: cell size (S/M/L) and habit column width, saved per browser
  // ------------------------------------------------------------------

  const CELL_SIZES = { s: { cell: 28, chk: 18 }, m: { cell: 34, chk: 22 }, l: { cell: 44, chk: 30 } };
  const COL_MIN = 140;
  const COL_MAX = 600;
  const COL_STEP = 40;
  let resize = null;

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }

  function storageSet(key, value) {
    try {
      if (value === null) window.localStorage.removeItem(key);
      else window.localStorage.setItem(key, value);
    } catch (e) { /* storage unavailable: setting just isn't remembered */ }
  }

  function applyCellSize(size) {
    const preset = CELL_SIZES[size] || CELL_SIZES.m;
    els.gridWrap.style.setProperty('--cell', preset.cell + 'px');
    els.gridWrap.style.setProperty('--chk', preset.chk + 'px');
    els.gridToolbar.querySelectorAll('[data-size]').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.dataset.size === size));
    });
  }

  function currentColWidth() {
    const corner = els.gridWrap.querySelector('.corner');
    return corner ? corner.getBoundingClientRect().width : 270;
  }

  function setColWidth(px, save) {
    if (px === null) {
      els.gridWrap.style.removeProperty('--habit-col');
      if (save) storageSet('hg.habitCol', null);
      return;
    }
    const width = Math.round(Math.max(COL_MIN, Math.min(COL_MAX, px)));
    els.gridWrap.style.setProperty('--habit-col', width + 'px');
    if (save) storageSet('hg.habitCol', String(width));
  }

  els.gridToolbar.addEventListener('click', function (e) {
    const sizeBtn = e.target.closest('[data-size]');
    if (sizeBtn) {
      applyCellSize(sizeBtn.dataset.size);
      storageSet('hg.cellSize', sizeBtn.dataset.size);
      return;
    }
    const colBtn = e.target.closest('[data-col]');
    if (colBtn) {
      const dir = Number(colBtn.dataset.col);
      if (dir === 0) setColWidth(null, true);
      else setColWidth(currentColWidth() + dir * COL_STEP, true);
    }
  });

  els.gridWrap.addEventListener('pointerdown', function (e) {
    const handle = e.target.closest('.col-resizer');
    if (!handle) return;
    e.preventDefault();
    handle.setPointerCapture(e.pointerId);
    resize = { pointerId: e.pointerId, startX: e.clientX, startWidth: currentColWidth() };
    document.body.classList.add('is-resizing');
  });
  els.gridWrap.addEventListener('pointermove', function (e) {
    if (!resize || e.pointerId !== resize.pointerId) return;
    setColWidth(resize.startWidth + e.clientX - resize.startX, false);
  });
  function endResize(e) {
    if (!resize || e.pointerId !== resize.pointerId) return;
    resize = null;
    document.body.classList.remove('is-resizing');
    setColWidth(currentColWidth(), true);
  }
  els.gridWrap.addEventListener('pointerup', endResize);
  els.gridWrap.addEventListener('pointercancel', endResize);
  els.gridWrap.addEventListener('dblclick', function (e) {
    if (e.target.closest('.col-resizer')) setColWidth(null, true);
  });
  els.gridWrap.addEventListener('keydown', function (e) {
    if (!e.target.classList || !e.target.classList.contains('col-resizer')) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      setColWidth(currentColWidth() + (e.key === 'ArrowRight' ? 20 : -20), true);
    }
  });

  applyCellSize(storageGet('hg.cellSize') || 'm');
  const savedCol = Number(storageGet('hg.habitCol'));
  if (savedCol) setColWidth(savedCol, false);

  // ------------------------------------------------------------------
  // Bulk actions
  // ------------------------------------------------------------------

  async function runBulk(button, url, successMessage) {
    button.disabled = true;
    try {
      const result = await api(url, {});
      setHabits(result.habits);
      state.stats = result.stats;
      renderGrid();
      applyStats(result.stats);
      const count = result.copied !== undefined ? result.copied : result.added;
      if (count > 0) toast(successMessage(count), 'ok');
      else toast('Все эти привычки уже есть в этом месяце.', 'info');
    } catch (error) {
      toast(error.message);
    } finally {
      button.disabled = false;
    }
  }

  // ------------------------------------------------------------------
  // Events
  // ------------------------------------------------------------------

  els.gridWrap.addEventListener('click', function (e) {
    const chk = e.target.closest('.chk');
    if (chk && chk.dataset.pending) {
      e.preventDefault(); // ignore clicks while the previous toggle is in flight
      return;
    }
    const editBtn = e.target.closest('.icon-btn.edit');
    if (editBtn) { startEdit(editBtn.closest('.habit-row')); return; }
    const delBtn = e.target.closest('.icon-btn.del');
    if (delBtn) { deleteHabit(delBtn.closest('.habit-row')); }
  });

  els.gridWrap.addEventListener('change', function (e) {
    if (e.target.classList.contains('chk')) onToggle(e.target);
  });

  els.gridWrap.addEventListener('dblclick', function (e) {
    if (e.target.closest('.habit-name, .habit-emoji')) startEdit(e.target.closest('.habit-row'));
  });

  els.gridWrap.addEventListener('submit', function (e) {
    if (e.target.id === 'grid-add-form') { e.preventDefault(); submitAddForm(e.target); }
  });

  els.gridWrap.addEventListener('pointerdown', function (e) {
    const handle = e.target.closest('.drag-handle');
    if (handle) onDragStart(e, handle);
  });
  els.gridWrap.addEventListener('pointermove', onDragMove);
  els.gridWrap.addEventListener('pointerup', onDragEnd);
  els.gridWrap.addEventListener('pointercancel', onDragEnd);
  els.gridWrap.addEventListener('keydown', function (e) {
    const handle = e.target.closest && e.target.closest('.drag-handle');
    if (handle) onHandleKey(e, handle);
  });

  els.emptyForm.addEventListener('submit', function (e) {
    e.preventDefault();
    submitAddForm(els.emptyForm).then(function () {
      if (state.habits.length) els.emptyForm.reset();
    });
  });

  els.addExamples.addEventListener('click', function () {
    runBulk(els.addExamples, urls.examples, function (n) { return 'Добавлено примеров: ' + n; });
  });

  els.copyBtn.addEventListener('click', function () {
    runBulk(els.copyBtn, urls.copy, function (n) { return 'Скопировано привычек: ' + n; });
  });

  // ------------------------------------------------------------------
  // Boot
  // ------------------------------------------------------------------

  function syncTopbarHeight() {
    const bar = document.querySelector('.topbar');
    document.documentElement.style.setProperty('--topbar-h', (bar ? bar.offsetHeight : 0) + 'px');
  }
  syncTopbarHeight();
  window.addEventListener('resize', syncTopbarHeight);

  renderGrid();
  renderWeekBars();
  renderSide();
  initCharts();
  window.AppTheme.onChange(function () {
    if (!window.Chart) return;
    ['bar', 'area', 'donut'].forEach(function (key) {
      if (charts[key]) charts[key].destroy();
      charts[key] = null;
    });
    initCharts();
  });

  // Bring today's column into view on first load (only if it is off-screen).
  const todayCell = els.gridWrap.querySelector('thead .is-today.date-num');
  if (todayCell && todayCell.offsetLeft + todayCell.offsetWidth > els.gridWrap.clientWidth) {
    const habitCol = els.gridWrap.querySelector('.corner');
    const offset = todayCell.offsetLeft - (habitCol ? habitCol.offsetWidth : 0) - 3 * todayCell.offsetWidth;
    els.gridWrap.scrollLeft = Math.max(0, offset);
  }
})();
