'use strict';
// The clock measures the open request, never remote work or progress.
// Omit the label to decorate an existing status without repeating its text.
globalThis.StudioWait = (() => {
  const current = new WeakMap();
  function start(host, label = '') {
    if (!host) return;
    current.get(host)?.stop();
    const started = performance.now();
    const row = document.createElement('span');
    const caption = document.createElement('span');
    const clock = document.createElement('span');
    row.className = 'studioWait';
    if (!label) row.setAttribute('aria-hidden', 'true');
    clock.className = 'waitClock';
    clock.setAttribute('aria-hidden', 'true');
    if (label && !host.closest('[role="status"],[aria-live]')) caption.setAttribute('role','status');
    row.append(caption, clock);
    host.append(row);
    let timer;
    function stage(text) {
      if (current.get(host) !== handle || caption.textContent === text) return;
      if (text) row.removeAttribute('aria-hidden');
      caption.textContent = text;
    }
    function stop() {
      if (timer === undefined) return;
      clearInterval(timer);
      timer = undefined;
      row.remove();
      if (current.get(host) === handle) current.delete(host);
    }
    function tick() {
      if (!row.isConnected || row.closest('dialog:not([open])')) return stop();
      const elapsed = Math.floor((performance.now() - started) / 1000);
      // Keep timer changes outside the accessibility tree and the host's
      // textContent. Several form controls use their status as a blocking reason.
      clock.dataset.elapsed = elapsed < 60 ? elapsed + 's' :
        (elapsed>=3600 ? Math.floor(elapsed/3600)+'h ' : '') + Math.floor(elapsed % 3600 / 60) + 'm ' + String(elapsed % 60).padStart(2,'0') + 's';
    }
    const handle = {stage, stop};
    current.set(host, handle);
    stage(label);
    timer = setInterval(tick, 1000);
    tick();
    return handle;
  }
  return {start};
})();
