/* "Today" screen: tap a habit to mark the day.
 * Each tap sends the exact wanted value (API "done"); without network the
 * tick goes to window.PendingChecks and is sent when the phone is online.
 */
(function () {
  'use strict';

  const dataEl = document.getElementById('today-data');
  if (!dataEl) return;

  const page = JSON.parse(dataEl.textContent);
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const list = document.getElementById('today-list');
  const items = list ? Array.from(list.querySelectorAll('.today-item')) : [];
  const doneEl = document.getElementById('today-done');
  const dueEl = document.getElementById('today-due');
  const progress = document.getElementById('today-progress');
  const barFill = document.getElementById('today-bar-fill');
  const allDone = document.getElementById('today-all-done');
  const pending = window.PendingChecks;
  const seq = new Map(); // habit id -> number of the latest request
  let offlineToastShown = false;
  let xp = page.xp || 0;
  let lastDone = null; // done count after the previous summary update

  // ------------------------------------------------------------------
  // Game layer (style B): XP, levels, confetti
  // ------------------------------------------------------------------

  function gameOn() {
    return document.documentElement.getAttribute('data-style') === 'b';
  }

  // Same rules as services.level_for_xp.
  function levelFor(points) {
    let level = 1;
    let need = 100;
    while (points >= need) { points -= need; level += 1; need += 50; }
    return { level: level, inLevel: points, need: need };
  }

  function levelTitle(level) {
    let title = '';
    (page.level_titles || []).forEach(function (pair) { if (level >= pair[0]) title = pair[1]; });
    return title;
  }

  function renderXp() {
    const fill = document.getElementById('game-xp-fill');
    if (!fill) return;
    const l = levelFor(xp);
    document.getElementById('game-level').textContent = l.level;
    document.getElementById('game-level-num').textContent = l.level;
    document.getElementById('game-title').textContent = levelTitle(l.level);
    document.getElementById('game-xp').textContent = l.inLevel;
    document.getElementById('game-xp-need').textContent = l.need;
    const bar = document.getElementById('game-xp-bar');
    bar.setAttribute('aria-valuenow', l.inLevel);
    bar.setAttribute('aria-valuemax', l.need);
    fill.style.width = (l.inLevel * 100 / l.need) + '%';
  }

  function addXp(delta) {
    const before = levelFor(xp).level;
    xp = Math.max(0, xp + delta);
    renderXp();
    const after = levelFor(xp).level;
    if (after > before && gameOn()) {
      toast('Новый уровень ' + after + ' · ' + levelTitle(after), 'ok');
      confetti();
    }
  }

  function confetti() {
    if (!gameOn() || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const canvas = document.createElement('canvas');
    canvas.className = 'confetti';
    canvas.setAttribute('aria-hidden', 'true');
    document.body.appendChild(canvas);
    const ctx = canvas.getContext('2d');
    const ratio = window.devicePixelRatio || 1;
    canvas.width = innerWidth * ratio;
    canvas.height = innerHeight * ratio;
    ctx.scale(ratio, ratio);
    const colors = ['#6366F1', '#0EA5E9', '#10B981', '#F59E0B', '#F43F5E', '#8B5CF6'];
    const parts = [];
    for (let i = 0; i < 90; i++) {
      parts.push({
        x: innerWidth / 2 + (Math.random() - 0.5) * 80,
        y: innerHeight * 0.35,
        vx: (Math.random() - 0.5) * 9,
        vy: -Math.random() * 9 - 3,
        size: 5 + Math.random() * 5,
        spin: Math.random() * Math.PI,
        color: colors[i % colors.length],
      });
    }
    const start = performance.now();
    function frame(now) {
      const t = now - start;
      ctx.clearRect(0, 0, innerWidth, innerHeight);
      parts.forEach(function (p) {
        p.vy += 0.25;
        p.x += p.vx;
        p.y += p.vy;
        p.spin += 0.15;
        ctx.save();
        ctx.globalAlpha = Math.max(0, 1 - t / 1600);
        ctx.translate(p.x, p.y);
        ctx.rotate(p.spin);
        ctx.fillStyle = p.color;
        ctx.fillRect(-p.size / 2, -p.size / 4, p.size, p.size / 2);
        ctx.restore();
      });
      if (t < 1600) requestAnimationFrame(frame);
      else canvas.remove();
    }
    requestAnimationFrame(frame);
  }

  function toast(message, kind) {
    const node = document.createElement('div');
    node.className = 'toast ' + (kind || 'error');
    node.setAttribute('role', kind === 'error' || !kind ? 'alert' : 'status');
    node.textContent = message;
    document.getElementById('toasts').appendChild(node);
    setTimeout(function () {
      node.classList.add('leaving');
      setTimeout(function () { node.remove(); }, 250);
    }, 3200);
  }

  function setState(item, done) {
    item.classList.toggle('is-done', done);
    item.setAttribute('aria-pressed', done ? 'true' : 'false');
    if (done) setSkipped(item, false); // ticking a skipped day clears the skip
    const streakEl = item.querySelector('.today-streak b');
    const streak = Number(item.dataset.streak) + (done ? 1 : 0);
    if (streakEl) streakEl.textContent = streak;
    item.classList.toggle('is-hot', Boolean(streakEl) && streak >= 3);
    const week = item.querySelector('.today-week');
    if (week) week.querySelector('b').textContent = Number(week.dataset.done) + (done ? 1 : 0);
  }

  function setSkipped(item, skipped) {
    item.classList.toggle('is-skip', skipped);
    item.dataset.due = !skipped && item.dataset.planned === '1' ? '1' : '0';
  }

  function dueItems() {
    return items.filter(function (i) { return i.dataset.due === '1'; });
  }

  function setQueued(item, queued) {
    item.classList.toggle('is-queued', queued);
  }

  // Progress counts the habits due today: planned and not skipped.
  function updateSummary() {
    if (!items.length) return;
    const due = dueItems();
    const done = due.filter(function (i) { return i.classList.contains('is-done'); }).length;
    doneEl.textContent = done;
    dueEl.textContent = due.length;
    progress.setAttribute('aria-valuenow', done);
    progress.setAttribute('aria-valuemax', due.length);
    barFill.style.width = (due.length ? done * 100 / due.length : 0) + '%';
    const complete = due.length > 0 && done === due.length;
    allDone.hidden = !complete;
    if (lastDone !== null && complete && lastDone < done) confetti();
    lastDone = done;
  }

  // Excused day: long press. Needs the network, unlike ticks.
  async function toggleSkip(item) {
    const habitId = Number(item.dataset.habit);
    const skip = !item.classList.contains('is-skip');
    const wasDone = item.classList.contains('is-done');
    if (navigator.vibrate) navigator.vibrate(20);
    function apply(skipped, done) {
      if (item.classList.contains('is-done') !== done) addXp(done ? page.xp_per_check : -page.xp_per_check);
      setState(item, done);
      setSkipped(item, skipped);
      updateSummary();
    }
    apply(skip, wasDone && !skip);
    try {
      const response = await fetch(page.toggle, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ habit_id: habitId, date: page.date, skip: skip }),
      });
      const json = await response.json().catch(function () { return {}; });
      if (!response.ok) throw new Error(json.error || ('Ошибка сервера (' + response.status + ')'));
      pending.remove(habitId, page.date);
      setQueued(item, false);
      toast(skip ? 'Пропуск: этот день не считается.' : 'Пропуск снят.', 'info');
    } catch (error) {
      apply(!skip, wasDone);
      toast(error.message === 'Failed to fetch' ? 'Пропуск можно отметить только онлайн.' : error.message);
    }
  }

  async function send(item, done) {
    const habitId = Number(item.dataset.habit);
    const number = (seq.get(habitId) || 0) + 1;
    seq.set(habitId, number);
    let response;
    try {
      response = await fetch(page.toggle, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ habit_id: habitId, date: page.date, done: done }),
      });
    } catch (networkError) {
      if (seq.get(habitId) !== number) return;
      pending.set(habitId, page.date, done);
      setQueued(item, true);
      if (!offlineToastShown) {
        offlineToastShown = true;
        toast('Нет сети — отметка сохранена и отправится позже.', 'info');
      }
      return;
    }
    if (seq.get(habitId) !== number) return; // a newer tap is in flight
    const json = await response.json().catch(function () { return {}; });
    if (response.ok) {
      pending.remove(habitId, page.date);
      setQueued(item, false);
      setState(item, json.done);
    } else {
      setState(item, !done);
      addXp(done ? -page.xp_per_check : page.xp_per_check);
      toast(json.error || ('Ошибка сервера (' + response.status + ')'));
    }
    updateSummary();
  }

  const LONG_PRESS_MS = 500;
  let press = null;
  let suppressClick = false;
  let lastSkipAt = 0; // Android also fires contextmenu after a long press

  items.forEach(function (item) {
    item.addEventListener('pointerdown', function (e) {
      suppressClick = false;
      if (e.button !== 0) return; // right click goes through contextmenu
      press = {
        x: e.clientX,
        y: e.clientY,
        timer: setTimeout(function () {
          press = null;
          suppressClick = true;
          lastSkipAt = Date.now();
          toggleSkip(item);
        }, LONG_PRESS_MS),
      };
    });
    ['pointerup', 'pointercancel', 'pointerleave', 'pointermove'].forEach(function (type) {
      item.addEventListener(type, function (e) {
        if (!press) return;
        if (type === 'pointermove' && Math.hypot(e.clientX - press.x, e.clientY - press.y) < 10) return;
        clearTimeout(press.timer);
        press = null;
      });
    });
    item.addEventListener('contextmenu', function (e) {
      e.preventDefault(); // right click on a computer = skip
      if (Date.now() - lastSkipAt > 800) toggleSkip(item);
    });
    item.addEventListener('click', function () {
      if (suppressClick) { suppressClick = false; return; }
      const done = item.getAttribute('aria-pressed') !== 'true';
      setState(item, done);
      updateSummary();
      addXp(done ? page.xp_per_check : -page.xp_per_check);
      if (done && navigator.vibrate) navigator.vibrate(12);
      item.classList.remove('pop');
      void item.offsetWidth;
      item.classList.add('pop');
      send(item, done);
    });
  });

  // A cached copy of the page may be older than ticks waiting in the queue.
  function applyQueue() {
    const queue = pending.all();
    items.forEach(function (item) {
      const entry = queue[pending.key(item.dataset.habit, page.date)];
      setQueued(item, Boolean(entry));
      if (entry) setState(item, entry.done);
      const streakEl = item.querySelector('.today-streak b');
      item.classList.toggle('is-hot', Boolean(streakEl) && Number(streakEl.textContent) >= 3);
    });
    updateSummary();
  }

  document.addEventListener('pending-checks:flushed', function (event) {
    if (event.detail.dropped.length) toast('Часть отметок не удалось сохранить: привычка удалена или день недоступен.');
    applyQueue();
  });

  applyQueue();
  renderXp();

  const copyBtn = document.getElementById('copy-habits');
  if (copyBtn && page.copy) {
    copyBtn.addEventListener('click', async function () {
      copyBtn.disabled = true;
      try {
        const response = await fetch(page.copy, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
          body: '{}',
        });
        const json = await response.json().catch(function () { return {}; });
        if (!response.ok) throw new Error(json.error || ('Ошибка сервера (' + response.status + ')'));
        if (!json.copied) {
          toast('В прошлом месяце нет привычек для переноса.', 'info');
          copyBtn.disabled = false;
          return;
        }
        window.location.reload();
      } catch (error) {
        copyBtn.disabled = false;
        toast(error.message === 'Failed to fetch' ? 'Нет связи с сервером.' : error.message);
      }
    });
  }
})();
