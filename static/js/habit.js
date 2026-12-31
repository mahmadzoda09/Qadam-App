/* Habit page: tick days in the calendar and refresh the habit's numbers. */
(function () {
  'use strict';

  const calendar = document.getElementById('calendar');
  const dataEl = document.getElementById('habit-data');
  if (!calendar || !dataEl) return;

  const urls = JSON.parse(dataEl.textContent);
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const possible = Number(calendar.dataset.possible) || 0;
  const boxes = Array.from(calendar.querySelectorAll('.chk'));
  const blockItems = Array.from(document.querySelectorAll('#block-list li'));

  function toast(message) {
    const box = document.getElementById('toasts');
    const node = document.createElement('div');
    node.className = 'toast';
    node.setAttribute('role', 'alert');
    node.textContent = message;
    box.appendChild(node);
    setTimeout(function () { node.remove(); }, 3200);
  }

  function pct(done, total) {
    return total > 0 ? Math.round(done * 100 / total) : 0;
  }

  // Same rules as services.compute_streaks.
  function streaks(doneDays, counted) {
    let best = 0;
    let run = 0;
    for (let d = 1; d <= counted; d++) {
      run = doneDays.has(d) ? run + 1 : 0;
      best = Math.max(best, run);
    }
    let current = 0;
    let d = counted;
    if (d && !doneDays.has(d)) d -= 1;
    while (d >= 1 && doneDays.has(d)) { current += 1; d -= 1; }
    return [current, best];
  }

  function refresh() {
    const done = new Set();
    boxes.forEach(function (b) { if (b.checked && !b.disabled) done.add(Number(b.dataset.day)); });
    const s = streaks(done, possible);
    document.getElementById('h-percent').textContent = pct(done.size, possible) + '%';
    document.getElementById('h-done').textContent = done.size;
    document.getElementById('h-current').textContent = s[0];
    document.getElementById('h-best').textContent = s[1];

    blockItems.forEach(function (li, index) {
      const start = index * 7 + 1;
      const end = index < 4 ? start + 6 : 31;
      let blockDone = 0;
      let blockPossible = 0;
      for (let d = start; d <= Math.min(end, possible); d++) {
        blockPossible += 1;
        if (done.has(d)) blockDone += 1;
      }
      const p = pct(blockDone, blockPossible);
      li.querySelector('.week-pct').textContent = p + '% · ' + blockDone + '/' + blockPossible;
      li.querySelector('.bar-fill').style.width = p + '%';
    });
  }

  calendar.addEventListener('click', function (e) {
    const chk = e.target.closest('.chk');
    if (chk && chk.dataset.pending) e.preventDefault();
  });

  calendar.addEventListener('change', async function (e) {
    const input = e.target;
    if (!input.classList.contains('chk')) return;
    const wanted = input.checked;
    input.dataset.pending = '1';
    input.classList.remove('pop');
    void input.offsetWidth;
    input.classList.add('pop');
    refresh();
    try {
      const response = await fetch(urls.toggle, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ habit_id: Number(input.dataset.habit), date: input.dataset.iso }),
      });
      const json = await response.json().catch(function () { return {}; });
      if (!response.ok) throw new Error(json.error || 'Ошибка сервера (' + response.status + ')');
      input.checked = json.done;
    } catch (error) {
      input.checked = !wanted;
      toast(error.message === 'Failed to fetch' ? 'Нет связи с сервером.' : error.message);
    } finally {
      delete input.dataset.pending;
      refresh();
    }
  });
})();
