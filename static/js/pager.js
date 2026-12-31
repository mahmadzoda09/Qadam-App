/* Month switcher: picking a month in the native month picker opens it at once.
 * Browsers without <input type="month"> (it falls back to text) keep the "Перейти" button. */
(function () {
  'use strict';

  const form = document.querySelector('.pager-jump');
  if (!form) return;
  const input = form.elements.to;
  if (input.type !== 'month') return;

  form.classList.add('is-auto');
  input.addEventListener('change', function () {
    if (input.value && input.value !== input.defaultValue) form.submit();
  });
})();
