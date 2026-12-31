// Only the combined private hosts provide a revision index.
(() => {
  'use strict';
  const here = location.origin.match(/^https:\/\/(?:pr-([1-9][0-9]*)-)?preview\.clauck\.app$/);
  if (!here) return;
  const label = document.querySelector('[data-review-link]');
  if (!label) return;
  const link = document.createElement('a');
  link.href = '/_preview';
  link.textContent = here[1] ? 'Review PR #' + here[1] : 'Review staging';
  label.replaceChildren('/ ', link);
})();
