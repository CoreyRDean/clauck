'use strict';
const EvidencePresenter = (() => {
  function timelineKey(rows) {
    if (!Array.isArray(rows) || !rows.length) return null;
    const keys = new Set(['date', 'time', 'timestamp', 'at', 'start', 'startDate', 'start_date', 'createdAt', 'created_at']);
    const iso = /^(\d{4})-(\d{2})-(\d{2})(?:T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(?:Z|[+-](?:(?:0\d|1[0-3]):[0-5]\d|14:00)))?$/;
    let key = null;
    for (const row of rows) {
      if (!row || typeof row !== 'object' || Array.isArray(row)) return null;
      const fields = Object.keys(row).filter(name => keys.has(name));
      if (fields.length !== 1 || (key !== null && fields[0] !== key)) return null;
      key = fields[0];
      const value = row[key];
      const parts = typeof value === 'string' && iso.exec(value);
      if (!parts) return null;
      // Check the supplied date before any offset conversion or rollover.
      const year = Number(parts[1]), month = Number(parts[2]), day = Number(parts[3]);
      const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
      const days = [0,31,leap ? 29 : 28,31,30,31,30,31,31,30,31,30,31];
      if (!year || month < 1 || month > 12 || day < 1 || day > days[month]) return null;
    }
    return key;
  }
  // Preserve the first record's column order. Check every row, including the last.
  function tableKeys(rows) {
    if (!Array.isArray(rows) || !rows.length) return null;
    let columns;
    for (const row of rows) {
      if (row === null || typeof row !== 'object' || Array.isArray(row)) return null;
      const proto = Object.getPrototypeOf(row);
      if (proto !== null && Object.getPrototypeOf(proto) !== null) return null;
      const keys = Reflect.ownKeys(row);
      if (!keys.length) return null;
      if (!columns) columns = keys;
      if (keys.length !== columns.length) return null;
      for (const key of columns) {
        if (typeof key !== 'string' || !key.trim()) return null;
        const cell = Object.getOwnPropertyDescriptor(row, key);
        if (!cell?.enumerable || !Object.hasOwn(cell, 'value')) return null;
        const value = cell.value;
        if (value !== null && typeof value !== 'string' &&
            typeof value !== 'boolean' && !Number.isFinite(value)) return null;
      }
    }
    return columns;
  }

  function element(tag, name, text) {
    const el = document.createElement(tag);
    if (name) el.className = name;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function keyLabel(key) {
    return !key || key.trim() !== key || /^"|\s{2}|[\r\n\t]/.test(key) ? JSON.stringify(key) : key;
  }

  function scalar(value) {
    const string = typeof value === 'string';
    // Preserve line breaks. Quote strings that look like other JSON values.
    const ambiguous = string && (!value.trim() || /^(?:true|false|null)$/.test(value.trim()) ||
      /^["[{]/.test(value.trim()) || Number.isFinite(Number(value)));
    const el = element('span', string ? 'evText' : 'evLiteral',
      string && !ambiguous ? value : JSON.stringify(value));
    el.setAttribute('dir', 'auto');
    return el;
  }

  // Grow the current view in source order. Keep the complete JSON available immediately.
  function pages(host, count, size, add) {
    let shown = 0;
    const more = element('button', 'evMore');
    more.type = 'button';
    const progress = element('span', 'evCount');
    progress.setAttribute('role', 'status');
    progress.tabIndex = -1;
    function advance() {
      const expanding = shown > 0;
      const end = Math.min(shown + size, count);
      while (shown < end) add(shown++);
      progress.textContent = shown + ' of ' + count + ' shown';
      more.textContent = 'Show ' + Math.min(size, count - shown) + ' more';
      more.hidden = shown === count;
      if (expanding && more.hidden) progress.focus();
    }
    advance();
    if (shown < count) {
      more.addEventListener('click', advance);
      host.append(progress, more);
    }
  }

  function table(host, rows, keys) {
    const frame = element('div', 'evTable');
    frame.tabIndex = 0;
    frame.setAttribute('role', 'region');
    frame.setAttribute('aria-label', 'Data table');
    const grid = element('table'), head = element('thead'), row = element('tr'), body = element('tbody');
    for (const key of keys) {
      const th = element('th', '', keyLabel(key));
      th.setAttribute('scope', 'col');
      row.append(th);
    }
    head.append(row);
    grid.append(element('caption', '', rows.length === 1 ? '1 row' : rows.length + ' rows'), head, body);
    frame.append(grid);
    host.append(frame);
    pages(host, rows.length, 40, i => {
      const tr = element('tr');
      for (const key of keys) {
        const cell = element('td');
        cell.append(scalar(rows[i][key]));
        tr.append(cell);
      }
      body.append(tr);
    });
  }

  function fields(host, value, depth, skip) {
    const keys = Object.keys(value).filter(key => key !== skip);
    if (!keys.length) {
      if (!skip) host.append(element('span', 'evLiteral', '{}'));
      return;
    }
    const list = element('dl', 'evFields');
    host.append(list);
    pages(host, keys.length, 24, i => {
      const key = keys[i];
      const term = element('dt', '', keyLabel(key));
      const description = element('dd');
      present(description, value[key], depth + 1);
      list.append(term, description);
    });
  }

  function present(host, value, depth) {
    if (value === null || typeof value !== 'object') {
      host.append(scalar(value));
      return;
    }
    if (depth >= 2) {
      const nested = element('pre', 'evNested', JSON.stringify(value, null, 2));
      nested.tabIndex = 0;
      host.append(nested);
      return;
    }
    if (!Array.isArray(value)) return fields(host, value, depth);
    if (!value.length) {
      host.append(element('span', 'evLiteral', '[]'));
      return;
    }
    const date = timelineKey(value);
    const columns = date ? null : tableKeys(value);
    if (columns && columns.length <= 12) return table(host, value, columns);
    const list = element('ol', date ? 'evTimeline' : 'evList');
    if (date) host.append(element('div', 'evOrder', date + ' · in source order'));
    host.append(list);
    pages(host, value.length, 24, i => {
      const entry = element('li');
      if (date) {
        const stamp = element('time', '', value[i][date]);
        stamp.setAttribute('datetime', value[i][date]);
        entry.append(stamp);
        fields(entry, value[i], depth, date);
      } else present(entry, value[i], depth + 1);
      list.append(entry);
    });
  }

  // A record can contain answers, ordinary data, or both. Only a bound form
  // supplies question and choice labels. Keep the original keys in Full JSON.
  function answer(host, value, field) {
    const text = (label, muted = false) => {
      const el = element('span', muted ? 'evAbsent' : 'evAnswer', label);
      el.setAttribute('dir', 'auto');
      host.append(el);
    };
    if (value === null) return text(field ? 'No answer' : 'No value', true);
    if (typeof value === 'boolean') return text(value ? 'Yes' : 'No');
    if (typeof value === 'number') return text(String(value));
    if (field && ['choice', 'multiple'].includes(field.kind) && Array.isArray(field.options)) {
      const options = new Map(field.options.map(option => [option.value, option.label]));
      const values = field.kind === 'choice' ? [value] : value;
      if (Array.isArray(values) && values.length && values.every(v => options.has(v))) {
        if (field.kind === 'choice') {
          const label = options.get(value);
          if (typeof label !== 'string') return present(host, value, 1);
          return text(label.trim() === 'No answer' ? JSON.stringify(label) : label);
        }
        const list = element('ul', 'evList');
        for (const v of values) list.append(element('li', '', options.get(v)));
        host.append(list);
        return;
      }
    }
    if (typeof value === 'string' && ['No answer', 'No value', 'No', 'Yes'].includes(value)) {
      return text(JSON.stringify(value));
    }
    present(host, value, 1);
  }

  function record(host, value, metadata) {
    let keys = Object.keys(value);
    const questions = new Map((metadata.fields || []).map(field => [field.id, field]));
    if (questions.size === keys.length && keys.every(key => questions.has(key))) {
      keys = [...questions.keys()];
    } else questions.clear();
    const names = keys.map(key => questions.get(key)?.label || metadata.groups?.get(key)?.label || keyLabel(key));
    const seen = new Set(), repeated = new Set();
    for (const name of names) {
      if (seen.has(name)) repeated.add(name);
      seen.add(name);
    }
    const list = element('dl', 'evFields evResult');
    host.append(list);
    pages(host, keys.length, 24, i => {
      const key = keys[i], group = metadata.groups?.get(key);
      const term = element('dt', group ? 'evGroup' : '', names[i]);
      term.setAttribute('dir', 'auto');
      if (repeated.has(names[i])) term.append(element('small', 'evKey', keyLabel(key)));
      const description = element('dd');
      if (group) record(description, value[key], group);
      else answer(description, value[key], questions.get(key));
      list.append(term, description);
    });
  }

  function disclosure(host, label, value, name, literal = false) {
    const details = element('details');
    const pre = element('pre', name, literal ? value : JSON.stringify(value, null, 2));
    pre.tabIndex = 0;
    details.append(element('summary', '', label), pre);
    host.append(details);
  }

  function mount(container, value, options = {}) {
    const root = element('div', 'evView');
    if (options.label) root.append(element('strong', 'evLabel', options.label));
    if (value === undefined) root.append(element('p', '', 'No recorded value.'));
    else {
      const result = options.result;
      if (result?.preview) record(root, result.preview, result);
      else if (result?.fields || result?.groups?.size) record(root, value, result);
      else present(root, value, 0);
      if (result?.preview) disclosure(root, 'Original text', value, 'evRaw', true);
      else disclosure(root, 'Full JSON', value, 'evRaw');
    }
    if (options.provenance !== undefined) disclosure(root, 'Source details', options.provenance, 'evSource');
    container.replaceChildren(root);
  }

  return {mount};
})();
