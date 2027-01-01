// Studio owns appearance. The browser cache supplies the initial paint. Never include it in a graph or a builder request.
(() => {
  'use strict';
  const key = 'clauck.studio.appearance.v1';
  const modes = ['Dark', 'Light', 'System'];
  const accents = ['Orange', 'Cobalt', 'Lagoon', 'Iris', 'Rose'];
  const dark = matchMedia('(prefers-color-scheme: dark)');
  const contrast = matchMedia('(prefers-contrast: more)');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const root = document.documentElement;

  function settings(value) {
    return {
      mode: modes.includes(value?.mode) ? value.mode : modes[0],
      accent: accents.includes(value?.accent) ? value.accent : accents[0],
      contrast: value?.contrast === true,
      motion: value?.motion === true
    };
  }

  function read() {
    try { return settings(JSON.parse(localStorage.getItem(key))); }
    catch { return settings(); }
  }

  let choice = read();
  let panel;
  function apply() {
    const scheme = choice.mode === 'System' ? (dark.matches ? 'Dark' : 'Light') : choice.mode;
    root.dataset.theme = scheme.toLowerCase();
    root.dataset.accent = choice.accent.toLowerCase();
    root.toggleAttribute('data-more-contrast', choice.contrast || contrast.matches);
    root.toggleAttribute('data-reduce-motion', choice.motion || motion.matches);
    // Send only the fixed palette name and the resolved scheme. The Mac host
    // draws the mark locally. Browser sessions need no native bridge.
    if (send) {
      try { window.webkit?.messageHandlers?.studioAccent?.postMessage({accent:choice.accent, scheme}); }
      catch { /* A replaced web view cannot receive appearance updates. */ }
    }
    if (!panel) return;
    for (const input of panel.querySelectorAll('input[type=radio]')) {
      input.checked = choice[input.name] === input.value;
    }
    for (const [name, query] of [['contrast', contrast], ['motion', motion]]) {
      const input = panel.querySelector('input[name=' + name + ']');
      input.checked = choice[name] || query.matches;
      input.disabled = query.matches;
      input.parentElement.querySelector('small').hidden = !query.matches;
    }
    panel.querySelector('output').textContent = scheme + ' · ' + choice.accent;
  }

  let send, pending, saving = false;
  async function save() {
    if (!send || saving) return;
    saving = true;
    const notice = panel.querySelector('[role=status]');
    while (pending) {
      const value = pending;
      pending = null;
      try {
        await send('save-appearance', value);
        notice.hidden = true;
      } catch {
        notice.hidden = false;
      }
    }
    saving = false;
  }

  function update(next) {
    choice = settings(next);
    apply();
    try { localStorage.setItem(key, JSON.stringify(choice)); } catch {}
    pending = choice;
    panel.querySelector('[role=status]').hidden = !!send;
    save();
  }

  window.StudioAppearance = {
    load(value, api) {
      if (send || typeof api !== 'function') return;
      send = api;
      // A choice made during startup takes precedence over the bootstrap response.
      if (pending) { apply(); save(); }
      else if (modes.includes(value?.mode) && accents.includes(value?.accent) &&
               typeof value.contrast === 'boolean' && typeof value.motion === 'boolean') {
        choice = settings(value);
        apply();
      } else apply();
    }
  };

  // The templates use only the fixed lists above.
  function group(name, title, options) {
    return `<fieldset><legend>${title}</legend><div class="themeChoices">
      ${options.map(value => `<label>
        <input type="radio" name="${name}" value="${value}">
        <span class="themeSample" data-sample="${value.toLowerCase()}" aria-hidden="true"></span>
        ${value}
      </label>`).join('')}
    </div></fieldset>`;
  }

  function mount() {
    const anchor = document.getElementById('inbox');
    if (!anchor || document.getElementById('appearance')) return;
    const trigger = document.createElement('button');
    trigger.id = 'appearance';
    trigger.type = 'button';
    trigger.title = 'Appearance';
    trigger.setAttribute('aria-label', trigger.title);
    trigger.setAttribute('aria-haspopup', 'dialog');
    trigger.setAttribute('aria-controls', 'appearancePanel');
    trigger.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18Z" fill="currentColor"/></svg>';
    panel = document.createElement('dialog');
    panel.id = 'appearancePanel';
    panel.setAttribute('aria-labelledby', 'appearanceTitle');
    panel.innerHTML = `
      <div class="row"><h2 id="appearanceTitle">Appearance</h2><span class="grow"></span><output></output></div>
      ${group('mode', 'Theme', modes)}
      ${group('accent', 'Accent', accents)}
      <div class="themeAccess">
        <label><input type="checkbox" name="contrast">Increase contrast<small>System</small></label>
        <label><input type="checkbox" name="motion">Reduce motion<small>System</small></label>
      </div>
      <p hidden role="status">Studio could not save this appearance. <button type="button" id="retryAppearance">Try again</button></p>
      <div class="row"><button type="button" id="resetAppearance">Reset</button><span class="grow"></span><button type="button" class="primary">Done</button></div>`;
    anchor.before(trigger);
    document.body.append(panel);
    apply();
    trigger.onclick = () => {
      panel.showModal();
      panel.querySelector('input[name=mode]:checked').focus();
    };
    panel.onchange = ({target}) => update({...choice,
      [target.name]: target.type === 'checkbox' ? target.checked : target.value});
    panel.querySelector('#retryAppearance').onclick = () => update(choice);
    panel.querySelector('#resetAppearance').onclick = () => update();
    panel.querySelector('.primary').onclick = () => panel.close();
    // Keep graph shortcuts out of the native dialog. Leave Escape to the browser.
    panel.onkeydown = event => event.stopPropagation();
    panel.onclose = () => trigger.focus();
    panel.onclick = event => {
      if (event.target !== panel) return;
      const r = panel.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right ||
          event.clientY < r.top || event.clientY > r.bottom) panel.close();
    };
  }

  apply();
  for (const query of [dark, contrast, motion]) query.addEventListener('change', apply);
  window.addEventListener('storage', event => {
    if (!send && !pending && (event.key === key || event.key === null)) {
      choice = read();
      apply();
    }
  });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
