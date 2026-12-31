/* PWA glue on every page: service worker, install prompt, offline banner,
 * and the queue of ticks made without network (window.PendingChecks).
 */
(function () {
  'use strict';

  const script = document.currentScript;
  const swUrl = script && script.dataset.sw;
  const toggleUrl = script && script.dataset.toggle;
  const QUEUE_KEY = 'pending-checks';
  const DISMISS_KEY = 'install-dismissed';

  function storageGet(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function storageSet(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* private mode */ }
  }

  // ------------------------------------------------------------------
  // Service worker
  // ------------------------------------------------------------------

  // Registered right away: the load event can hang on slow external fonts.
  if ('serviceWorker' in navigator && swUrl) {
    navigator.serviceWorker.register(swUrl, { scope: '/' }).catch(function () { /* not fatal */ });
  }

  // Login/register pages: forget pages cached for the previous user.
  if (document.body.classList.contains('auth-page') && !document.body.classList.contains('offline-page')) {
    if ('caches' in window) caches.delete('pages').catch(function () {});
  }

  // ------------------------------------------------------------------
  // Offline banner
  // ------------------------------------------------------------------

  const offlineBar = document.getElementById('offline-bar');
  function updateOnline() {
    if (offlineBar) offlineBar.hidden = navigator.onLine;
  }
  window.addEventListener('online', updateOnline);
  window.addEventListener('offline', updateOnline);
  updateOnline();

  // ------------------------------------------------------------------
  // Offline queue of ticks: { "habitId|date": {habit_id, date, done} }.
  // Each entry sets an exact value (API "done"), so replaying is safe.
  // ------------------------------------------------------------------

  function readQueue() {
    try { return JSON.parse(storageGet(QUEUE_KEY) || '{}') || {}; } catch (e) { return {}; }
  }
  function writeQueue(queue) {
    storageSet(QUEUE_KEY, JSON.stringify(queue));
  }

  let flushing = null;

  function flush() {
    if (flushing || !toggleUrl || !navigator.onLine) return flushing || Promise.resolve();
    const queue = readQueue();
    const keys = Object.keys(queue);
    if (!keys.length) return Promise.resolve();
    const token = document.querySelector('meta[name="csrf-token"]');
    const sent = [];
    const dropped = [];

    flushing = keys.reduce(function (chain, key) {
      return chain.then(function (stop) {
        if (stop) return true;
        return fetch(toggleUrl, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token ? token.content : '' },
          body: JSON.stringify(queue[key]),
        }).then(function (response) {
          // 400/404: the tick can never apply (habit deleted, bad date) — drop it.
          // 403 (logged out) and 5xx: keep it for a later attempt.
          if (response.ok) sent.push(key);
          else if (response.status === 400 || response.status === 404) dropped.push(key);
          else return true;
          return false;
        }).catch(function () { return true; });
      });
    }, Promise.resolve(false)).then(function () {
      const current = readQueue();
      sent.concat(dropped).forEach(function (key) {
        // Keep entries that changed again while this flush was running.
        if (current[key] && current[key].done === queue[key].done) delete current[key];
      });
      writeQueue(current);
      flushing = null;
      document.dispatchEvent(new CustomEvent('pending-checks:flushed', { detail: { sent: sent, dropped: dropped } }));
    });
    return flushing;
  }

  window.PendingChecks = {
    key: function (habitId, date) { return habitId + '|' + date; },
    all: readQueue,
    set: function (habitId, date, done) {
      const queue = readQueue();
      queue[habitId + '|' + date] = { habit_id: habitId, date: date, done: done };
      writeQueue(queue);
    },
    remove: function (habitId, date) {
      const queue = readQueue();
      delete queue[habitId + '|' + date];
      writeQueue(queue);
    },
    flush: flush,
  };

  window.addEventListener('online', flush);
  setTimeout(flush, 0);

  // ------------------------------------------------------------------
  // Install prompt (Android/desktop Chrome) and iOS hint
  // ------------------------------------------------------------------

  const card = document.getElementById('install-card');
  if (!card) return;
  const installBtn = document.getElementById('install-btn');
  const hint = document.getElementById('install-hint');
  const standalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  let deferredPrompt = null;

  if (standalone || storageGet(DISMISS_KEY)) return;

  if (isIos) {
    hint.textContent = 'Нажмите «Поделиться», затем «На экран „Домой“».';
    card.hidden = false;
  }

  window.addEventListener('beforeinstallprompt', function (event) {
    event.preventDefault();
    deferredPrompt = event;
    installBtn.hidden = false;
    card.hidden = false;
  });

  installBtn.addEventListener('click', function () {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    deferredPrompt.userChoice.finally(function () {
      deferredPrompt = null;
      card.hidden = true;
    });
  });

  window.addEventListener('appinstalled', function () { card.hidden = true; });

  document.getElementById('install-close').addEventListener('click', function () {
    card.hidden = true;
    storageSet(DISMISS_KEY, '1');
  });
})();
