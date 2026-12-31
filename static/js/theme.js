/* Light/dark theme: toggle button, saved choice, and colours for Chart.js.
 * The saved theme is applied by an inline script in <head> to avoid a flash;
 * this file wires the button and exposes window.AppTheme for the chart pages.
 */
(function () {
  'use strict';

  const root = document.documentElement;
  const listeners = [];

  function token(name) {
    return getComputedStyle(root).getPropertyValue(name).trim();
  }

  function isDark() {
    const forced = root.getAttribute('data-theme');
    if (forced) return forced === 'dark';
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  }

  function colors() {
    return {
      text: token('--text'),
      muted: token('--muted'),
      line: token('--line'),
      grid: token('--line'),
      panel: token('--panel'),
      track: token('--track'),
      accent: token('--accent'),
      accentSoft: token('--accent-soft'),
      success: token('--success'),
    };
  }

  // Shared Chart.js defaults + tooltip style for the current theme.
  function applyChartDefaults(Chart) {
    const c = colors();
    Chart.defaults.color = c.muted;
    Chart.defaults.borderColor = c.line;
    Chart.defaults.font.family = root.getAttribute('data-style') === 'c' ? 'Nunito, system-ui, sans-serif' : 'Inter, system-ui, sans-serif';
    Chart.defaults.font.size = 11;
    return {
      backgroundColor: c.panel,
      borderColor: c.line,
      borderWidth: 1,
      titleColor: c.text,
      bodyColor: c.text,
      titleFont: { weight: '600' },
      padding: 10,
      cornerRadius: 8,
      displayColors: false,
    };
  }

  function notify() {
    listeners.forEach(function (fn) { fn(); });
  }

  function setTheme(theme) {
    root.setAttribute('data-theme', theme);
    try { localStorage.setItem('theme', theme); } catch (e) { /* private mode */ }
    notify();
  }

  document.querySelectorAll('[data-theme-toggle]').forEach(function (btn) {
    btn.addEventListener('click', function () { setTheme(isDark() ? 'light' : 'dark'); });
  });

  // Style variants to compare: "" is the base look; the rest live in app.css under [data-style].
  const STYLES = [
    { key: '', label: 'Базовый' },
    { key: 'a', label: 'A · Спокойный' },
    { key: 'b', label: 'B · Игровой' },
    { key: 'c', label: 'C · Тёплый' },
  ];

  function currentStyle() {
    const key = root.getAttribute('data-style') || '';
    return STYLES.find(function (s) { return s.key === key; }) || STYLES[0];
  }

  function showStyle() {
    const label = currentStyle().label;
    document.querySelectorAll('[data-style-label]').forEach(function (el) { el.textContent = label; });
  }

  document.querySelectorAll('[data-style-toggle]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      const next = STYLES[(STYLES.indexOf(currentStyle()) + 1) % STYLES.length];
      if (next.key === 'c' && !document.getElementById('font-c')) {
        const font = document.createElement('link');
        font.rel = 'stylesheet';
        font.id = 'font-c';
        font.href = 'https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;700;800&display=swap';
        document.head.appendChild(font);
      }
      if (next.key) root.setAttribute('data-style', next.key);
      else root.removeAttribute('data-style');
      try { localStorage.setItem('style', next.key); } catch (e) { /* private mode */ }
      showStyle();
      notify();
    });
  });
  showStyle();

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
    if (!root.getAttribute('data-theme')) notify();
  });

  window.AppTheme = {
    colors: colors,
    applyChartDefaults: applyChartDefaults,
    onChange: function (fn) { listeners.push(fn); },
  };
})();
