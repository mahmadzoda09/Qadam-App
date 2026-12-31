/* Habit page: tick days in the calendar (right click / long press = skip)
 * and show the numbers the server sends back, so schedules and skips are
 * counted by the same rules as everywhere else. */
(function () {
  'use strict';

  const calendar = document.getElementById('calendar');
  const dataEl = document.getElementById('habit-data');
  if (!calendar || !dataEl) return;

  const urls = JSON.parse(dataEl.textContent);
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const blockItems = Array.from(document.querySelectorAll('#block-list li'));
  const LONG_PRESS_MS = 500;
  let press = null;
  let suppressClick = false;
  let lastSkipAt = 0; // Android also fires contextmenu after a long press

  function toast(message) {
    const box = document.getElementById('toasts');
    const node = document.createElement('div');
    node.className = 'toast';
    node.setAttribute('role', 'alert');
    node.textContent = message;
    box.appendChild(node);
    setTimeout(function () { node.remove(); }, 3200);
  }

  function render(h) {
    document.getElementById('h-percent').textContent = Math.round(h.percent) + '%';
    document.getElementById('h-done').textContent = h.done;
    document.getElementById('h-possible').textContent = h.possible;
    document.getElementById('h-skipped').textContent = h.skipped;
    document.getElementById('h-skipped-line').hidden = !h.skipped;
    document.getElementById('h-current').textContent = h.current_streak;
    document.getElementById('h-best').textContent = h.best_streak;
    blockItems.forEach(function (li, index) {
      const b = h.blocks[index];
      if (!b) return;
      li.querySelector('.week-pct').textContent = Math.round(b.percent) + '% · ' + b.done + '/' + b.possible;
      li.querySelector('.bar-fill').style.width = b.percent + '%';
    });
  }

  async function send(input, body) {
    const response = await fetch(urls.toggle, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify(Object.assign({ habit_id: Number(input.dataset.habit), date: input.dataset.iso }, body)),
    });
    const json = await response.json().catch(function () { return {}; });
    if (!response.ok) throw new Error(json.error || 'Ошибка сервера (' + response.status + ')');
    input.checked = json.done;
    input.classList.toggle('is-skip', json.skipped);
    render(json.habit);
  }

  function errorText(error) {
    return error.message === 'Failed to fetch' ? 'Нет связи с сервером.' : error.message;
  }

  async function toggleSkip(input) {
    if (input.disabled || input.dataset.pending) return;
    const was = { done: input.checked, skipped: input.classList.contains('is-skip') };
    lastSkipAt = Date.now();
    if (navigator.vibrate) navigator.vibrate(20);
    input.dataset.pending = '1';
    input.checked = false;
    input.classList.toggle('is-skip', !was.skipped);
    try {
      await send(input, { skip: !was.skipped });
    } catch (error) {
      input.checked = was.done;
      input.classList.toggle('is-skip', was.skipped);
      toast(errorText(error));
    } finally {
      delete input.dataset.pending;
    }
  }

  calendar.addEventListener('click', function (e) {
    const chk = e.target.closest('.chk');
    if (!chk) return;
    if (chk.dataset.pending || suppressClick) e.preventDefault();
    suppressClick = false;
  });

  calendar.addEventListener('change', async function (e) {
    const input = e.target;
    if (!input.classList.contains('chk')) return;
    const wanted = input.checked;
    const wasSkipped = input.classList.contains('is-skip');
    input.dataset.pending = '1';
    input.classList.remove('is-skip', 'pop');
    void input.offsetWidth;
    input.classList.add('pop');
    try {
      await send(input, {});
    } catch (error) {
      input.checked = !wanted;
      input.classList.toggle('is-skip', wasSkipped);
      toast(errorText(error));
    } finally {
      delete input.dataset.pending;
    }
  });

  calendar.addEventListener('contextmenu', function (e) {
    const chk = e.target.closest('.cal-day') && e.target.closest('td').querySelector('.chk');
    if (!chk) return;
    e.preventDefault();
    if (Date.now() - lastSkipAt > 800) toggleSkip(chk);
  });

  calendar.addEventListener('pointerdown', function (e) {
    const day = e.target.closest('.cal-day');
    suppressClick = false;
    if (!day || e.pointerType === 'mouse') return;
    const chk = day.querySelector('.chk');
    press = {
      x: e.clientX,
      y: e.clientY,
      timer: setTimeout(function () { press = null; suppressClick = true; toggleSkip(chk); }, LONG_PRESS_MS),
    };
  });
  ['pointerup', 'pointercancel', 'pointermove'].forEach(function (type) {
    calendar.addEventListener(type, function (e) {
      if (!press) return;
      if (type === 'pointermove' && Math.hypot(e.clientX - press.x, e.clientY - press.y) < 10) return;
      clearTimeout(press.timer);
      press = null;
    });
  });
})();
