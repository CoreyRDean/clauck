'use strict';
globalThis.ValueEditor = (() => {
  // These limits apply only to the editor. Keep larger values in the JSON field.
  const valueChars = 65536;
  function valueBudget() {
    let remaining = 500;
    return function check(depth, container) {
      if (--remaining < 0) throw Error('This editor can show up to 500 values. Use the JSON field for more.');
      if (container && depth >= 16) throw Error('This editor can show up to 16 nested levels. Use the JSON field for more.');
    };
  }

  function checkValueSize(length) {
    if (length > valueChars) throw Error('This value is too long for the editor. Use the JSON field.');
  }

  function checkValueString(text) {
    if (typeof text !== 'string' || /[\ud800-\udfff]/u.test(text))
      throw Error('Enter valid Unicode text for each name and text value.');
    return text;
  }

  function checkValueKey(keys, key) {
    if (keys.has(key)) throw Error('Two fields have the same name. Give each field a unique name.');
    keys.add(key);
  }

  // Only convert a number to check its range. Keep the original digits and exponent.
  function checkValueNumber(text) {
    if (typeof text !== 'string' || !/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(text)
        || !Number.isFinite(Number(text)))
      throw Error('Enter a finite number, such as 12 or -0.5.');
    return text;
  }

  function parseValue(raw, type) {
    if (typeof raw !== 'string') throw Error('Enter a JSON value.');
    checkValueSize(raw.length);
    const check = valueBudget();
    const quoted = /"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/y;
    const scalar = /true|false|null|[-+0-9.eE]+/y;
    let at = 0;
    function space() {
      while (/[ \t\r\n]/.test(raw[at])) at++;
    }
    function take(char) {
      space();
      if (raw[at] !== char) return false;
      at++;
      return true;
    }
    function read(pattern, message) {
      pattern.lastIndex = at;
      const token = pattern.exec(raw);
      if (!token) throw Error(message + ' Check position ' + (at + 1) + '.');
      at = pattern.lastIndex;
      return token[0];
    }
    function string() {
      return checkValueString(JSON.parse(read(quoted, 'Check the double quotes and escapes.')));
    }
    function value(depth) {
      const object = take('{');
      const container = object || take('[');
      check(depth, container);
      if (container) {
        const end = object ? '}' : ']';
        const keys = new Set();
        const children = [];
        if (!take(end)) {
          do {
            space();
            if (object) {
              const key = string();
              checkValueKey(keys, key);
              if (!take(':')) throw Error('Put a colon after each field name.');
              const child = value(depth + 1);
              child.key = key;
              children.push(child);
            } else children.push(value(depth + 1));
          } while (take(','));
          if (!take(end)) throw Error('Check the commas and close the value with ' + end + '.');
        }
        return {type: object ? 'object' : 'array', children};
      }
      if (raw[at] === '"') return {type: 'string', value: string()};
      const token = read(scalar, 'Enter a value.');
      if (token === 'null') return {type: 'null', value: token};
      if (token === 'true' || token === 'false') return {type: 'boolean', value: token};
      return {type: 'number', value: checkValueNumber(token)};
    }
    const root = value(0);
    space();
    if (at !== raw.length) throw Error('Remove the extra text after the value.');
    if (type && root.type !== type) throw Error('Use the ' + type + ' type for this input.');
    return root;
  }

  // Validate and serialize in one walk so the highlighted control and the
  // submitted text always follow the same rules.
  function serializeValue(root) {
    const parts = [];
    const check = valueBudget();
    const path = [];
    let field = 'type';
    let size = 0;
    function count(length) {
      size += length;
      checkValueSize(size);
    }
    function quote(text) {
      if (typeof text === 'string') checkValueSize(size + text.length);
      const token = JSON.stringify(checkValueString(text));
      count(token.length);
      parts.push(token);
    }
    function visit(node) {
      field = 'type';
      if (!node || typeof node !== 'object') throw Error('Choose a value type.');
      const {type, children, value} = node;
      const object = type === 'object';
      const container = object || type === 'array';
      check(path.length, container);
      if (container) {
        if (!Array.isArray(children)) throw Error('Check the items in this value.');
        const keys = new Set();
        count(2);
        parts.push(object ? '{' : '[');
        for (let i = 0; i < children.length; i++) {
          path.push(i);
          const child = children[i];
          field = object ? 'key' : 'type';
          if (i) {
            count(1);
            parts.push(',');
          }
          if (object) {
            const key = child && child.key;
            quote(key);
            checkValueKey(keys, key);
            parts.push(':');
            count(1);
          }
          visit(child);
          path.pop();
        }
        parts.push(object ? '}' : ']');
        return;
      }
      if (!['string', 'number', 'boolean', 'null'].includes(type)) throw Error('Choose a value type.');
      field = 'value';
      if (type === 'string') quote(value);
      else {
        if (typeof value === 'string') count(value.length);
        if (type === 'number') checkValueNumber(value);
        if (type === 'boolean' && value !== 'true' && value !== 'false') throw Error('Choose true or false.');
        if (type === 'null' && value !== 'null') throw Error('Choose null.');
        parts.push(value);
      }
    }
    try {
      visit(root);
      return {raw:parts.join(''), problem:null};
    } catch (error) {
      return {problem:{message:error.message, path, field}};
    }
  }

  // Paths use row positions so that a field can keep focus while its name changes.
  function editValue(root, action, path, value) {
    const group = row => row && (row.type === 'object' || row.type === 'array') && Array.isArray(row.children);
    if (!Array.isArray(path)) throw Error('Select a row.');
    let row = root, parent = null;
    for (const index of path) {
      if (!group(row) || !Number.isInteger(index) || index < 0 || index >= row.children.length || !row.children[index])
        throw Error('Select an existing row.');
      parent = row;
      row = row.children[index];
    }
    if (action === 'add') {
      if (!group(row)) throw Error('Add items to a list or an object.');
      const child = {type:'string', value:''};
      if (row.type === 'object') {
        const keys = new Set(row.children.map(member => member.key));
        let n = 1;
        while (keys.has('field' + n)) n++;
        child.key = 'field' + n;
      }
      row.children.push(child);
      return path.concat(row.children.length - 1);
    }
    // Keep partial numbers and names editable. Check the complete draft before use.
    if (action === 'value') {
      if (typeof value !== 'string' || !(row.type === 'string' || row.type === 'number' ||
          (row.type === 'boolean' && (value === 'true' || value === 'false'))))
        throw Error('Enter a value that matches the selected type.');
      row.value = value;
      return path;
    }
    if (!parent) throw Error('Select a row inside the top level.');
    const siblings = parent.children, index = path[path.length - 1];
    const container = path.slice(0, -1);
    switch (action) {
      case 'remove':
        siblings.splice(index, 1);
        return siblings.length ? container.concat(Math.min(index, siblings.length - 1)) : container;
      case 'up':
      case 'down': {
        const target = index + (action === 'up' ? -1 : 1);
        if (target < 0 || target >= siblings.length) throw Error('This row cannot move farther.');
        siblings[index] = siblings[target];
        siblings[target] = row;
        return container.concat(target);
      }
      case 'key':
        if (parent.type !== 'object' || typeof value !== 'string') throw Error('Enter a field name in an object.');
        row.key = value;
        return path;
      case 'type':
        if (!['object', 'array', 'string', 'number', 'boolean', 'null'].includes(value))
          throw Error('Select a valid type.');
        if (row.type === value) return path;
        row.type = value;
        if (value === 'object' || value === 'array') {
          delete row.value;
          row.children = [];
        } else {
          delete row.children;
          row.value = {string:'', number:'0', boolean:'false', null:'null'}[value];
        }
        return path;
      default:
        throw Error('Select an available edit.');
    }
  }

  function suggestValue(raw, type) {
    if (type !== 'object' && type !== 'array') throw Error('Choose a list or an object.');
    if (typeof raw !== 'string' || !raw.trim()) throw Error('Paste some text first.');
    if (raw.length > valueChars) throw Error('Paste a shorter sample.');
    if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ud800-\udfff]/u.test(raw))
      throw Error('Remove invalid characters from the text.');
    let isJSON = true;
    try { JSON.parse(raw); } catch { isJSON = false; }
    if (isJSON) throw Error('This is already JSON. Check that it matches the selected type.');

    const lines = raw.split(/\r\n?|\n/);
    if (lines[lines.length - 1] === '') lines.pop();
    if (lines.length > 499) throw Error('Use up to 499 lines.');
    const fields = Object.create(null);
    lines.forEach((line, index) => {
      const where = 'Line ' + (index + 1);
      if (!line.trim()) throw Error(where + ' is blank. Add text or remove the line.');
      if (/^\s*[\[{"}\]]/.test(line))
        throw Error(where + ' looks like JSON. Check the JSON or use plain text.');
      if (type === 'array') return;
      const split = line.search(/[:=]/);
      const name = line.slice(0, split).trim();
      const value = line.slice(split + 1).trim();
      if (split < 1 || !name || !value || /^\/\//.test(value))
        throw Error(where + ' needs a name and a value. Try “color: green”.');
      if (name in fields) throw Error(where + ' repeats a name. Use each name once.');
      fields[name] = value;
    });
    const result = JSON.stringify(type === 'array' ? lines : fields);
    if (result.length > valueChars) throw Error('The converted JSON is too long. Use a shorter sample.');
    return {
      raw: result,
      explanation: type === 'array'
        ? 'Each line becomes one text item. Spaces and punctuation stay in the text.'
        : 'The first colon or equals sign separates each name from its value. Outer spaces are removed. All values stay text.'
    };
  }

  function renderValue(root, label, act) {
    const types = [
      ['string', 'Text'], ['number', 'Number'], ['boolean', 'Yes or no'],
      ['null', 'No value (null)'], ['array', 'List'], ['object', 'Object']
    ];

    function element(tag, className, text) {
      const el = document.createElement(tag);
      if (className) el.className = className;
      if (text !== undefined) el.textContent = text;
      return el;
    }

    // Guided JSON fields must preserve the same spelling as the raw JSON.
    function literal(tag) {
      const control = element(tag);
      control.setAttribute('autocorrect', 'off');
      control.setAttribute('autocapitalize', 'off');
      control.setAttribute('spellcheck', 'false');
      control.setAttribute('autocomplete', 'off');
      return control;
    }

    function select(choices) {
      const control = element('select');
      for (const [value, title] of choices) {
        const option = element('option', '', title);
        option.value = value;
        control.append(option);
      }
      return control;
    }

    function render(node, path, parent, title, context) {
      const group = element('fieldset', 've-node');
      group.append(element('legend', 've-title', title));
      const fields = element('div', 've-fields');

      function identify(control, action, name) {
        control.dataset.vePath = path.join('.');
        control.dataset.veAction = action;
        control.setAttribute('aria-label', name + ' · ' + context);
      }

      function field(action, name, control, value, event) {
        const wrapper = element('label', 've-field ve-' + action);
        identify(control, action, name);
        control.value = value;
        wrapper.append(element('span', '', name), control);
        // Textareas expose LF even when the stored field uses CRLF or CR.
        // Keep the field's convention for every input until the next redraw.
        const ending = typeof value === 'string' && value.match(/\r\n|[\r\n]/)?.[0];
        if (ending && value.replace(/\r\n|[\r\n]/g, ending) !== value) {
          control.readOnly = true;
          wrapper.append(element('small', '', 'Mixed line endings. Use Edit JSON to change this field.'));
        } else {
          control[event] = () => act(action, path, ending
            ? control.value.replace(/\r\n|[\r\n]/g, ending) : control.value, event === 'oninput');
        }
        fields.append(wrapper);
      }

      function button(action, name, disabled = false) {
        const control = element('button', 've-' + action, name);
        control.type = 'button';
        control.disabled = disabled;
        identify(control, action, name);
        control.onclick = () => act(action, path);
        return control;
      }

      if (parent?.type === 'object') {
        const key = literal('textarea');
        key.rows = 1;
        field('key', 'Field name', key, node.key, 'oninput');
      }
      if (parent) field('type', 'Type', select(types), node.type, 'onchange');
      if (node.type === 'string') {
        const text = literal('textarea');
        text.rows = 2;
        field('value', 'Text', text, node.value, 'oninput');
      } else if (node.type === 'number') {
        // Preserve intermediate input such as "-" and "1e" for validation.
        const number = literal('input');
        number.type = 'text';
        number.inputMode = 'decimal';
        field('value', 'Number', number, node.value, 'oninput');
      } else if (node.type === 'boolean') {
        field('value', 'Value', select([['true', 'Yes'], ['false', 'No']]), node.value, 'onchange');
      }
      if (parent || fields.children.length) group.append(fields);

      if (parent) {
        const index = path[path.length - 1];
        const actions = element('div', 've-actions');
        actions.append(button('up', 'Move up', index === 0),
          button('down', 'Move down', index === parent.children.length - 1),
          button('remove', 'Remove'));
        group.append(actions);
      }
      if (node.type === 'array' || node.type === 'object') {
        const list = node.type === 'array';
        const children = element('div', 've-children');
        if (!node.children.length) {
          children.append(element('p', 've-empty', list ? 'No items yet.' : 'No fields yet.'));
        }
        node.children.forEach((child, index) => {
          const childTitle = (list ? 'Item ' : 'Field ') + (index + 1);
          children.append(render(child, path.concat(index), node, childTitle, context + ' · ' + childTitle));
        });
        group.append(children, button('add', list ? 'Add item' : 'Add field'));
      }
      return group;
    }

    return render(root, [], null, label, label);
  }

  const mounted = new WeakMap();
  function mount(textarea, {type, label}) {
    if (!['object', 'array'].includes(type)) throw Error('Choose a list or an object.');
    mounted.get(textarea)?.destroy();
    const list = type === 'array';
    const empty = list ? '[]' : '{}';
    const noun = list ? 'list' : 'object';
    const originalHidden = textarea.hidden;
    const history = [];
    let raw, root, issue, marked, destroyed = false, guided = true, typing = '';
    const locked = () => textarea.disabled || textarea.readOnly;
    const element = (tag, cls, text) => {
      const el = document.createElement(tag);
      if (cls) el.className = cls;
      if (text) el.textContent = text;
      return el;
    };
    const panel = element('section', 've-editor');
    panel.setAttribute('aria-label', label || noun);
    const bar = element('div', 've-toolbar');
    const status = element('div', 've-status');
    status.setAttribute('role', 'status');
    const preview = element('div', 've-preview');
    const tree = element('div', 've-tree');
    panel.append(bar, status, preview, tree);
    // Keep the textarea first for existing answer collectors and outside our event boundary.
    (textarea.closest('label') || textarea).after(panel);
    for (const name of ['input', 'change']) panel.addEventListener(name, event => event.stopPropagation());

    function button(parent, title, run) {
      const btn = element('button', '', title);
      btn.type = 'button';
      btn.onclick = () => {
        if (destroyed) return;
        if (raw !== textarea.value || locked()) return sync();
        run();
      };
      parent.append(btn);
      return btn;
    }
    const toggle = button(bar, '', () => {
      guided = !guided;
      read();
      if (!guided) textarea.focus();
    });
    const setEmpty = button(bar, 'Use an empty ' + noun, () => replace(empty));
    const convert = button(bar, 'Preview conversion', () => {
      try {
        const suggestion = suggestValue(raw, type);
        parseValue(suggestion.raw, type);
        preview.replaceChildren(element('p', '', suggestion.explanation),
          element('pre', '', JSON.stringify(JSON.parse(suggestion.raw), null, 2)));
        preview.hidden = false;
        button(preview, 'Use this ' + noun, () => replace(suggestion.raw)).focus();
        button(preview, 'Cancel', () => {
          clearPreview();
          convert.focus();
        });
      } catch (error) {
        status.textContent = error.message;
      }
    });
    const undo = button(bar, 'Undo', () => {
      if (issue && guided) {
        read();
        notify();
      } else if (history.length) {
        textarea.value = history.pop();
        read();
        notify();
      }
    });
    function clearPreview() {
      preview.hidden = true;
      preview.replaceChildren();
    }
    function control(path, action) {
      return tree.querySelector('[data-ve-path="' + path.join('.') + '"][data-ve-action="' + action + '"]');
    }
    function feedback() {
      marked?.removeAttribute('aria-invalid');
      marked = issue?.path && control(issue.path, issue.field);
      marked?.setAttribute('aria-invalid', 'true');
      const pending = Boolean(guided && issue);
      toggle.disabled = pending || !root;
      undo.hidden = !pending && !history.length;
      undo.textContent = pending ? 'Revert incomplete edit' : 'Undo';
      setEmpty.hidden = !guided || raw !== '';
      const hint = list ? 'Paste one item per line.' : 'Paste one pair per line, like “color: green”.';
      let message = '';
      if (pending) message = issue.message + ' Fix or revert this edit before continuing.';
      else if (!guided) message = (issue ? issue.message : 'Enter JSON.') + ' ' + hint;
      else if (raw === '') message = 'No answer yet.';
      else if (root.children.length) message = 'Changing the type replaces the value. You can undo the change.';
      if (status.textContent !== message) status.textContent = message;
    }
    function draw() {
      tree.replaceChildren();
      if (guided) tree.append(renderValue(root, label || noun, act));
      tree.hidden = !guided;
      feedback();
    }
    function read() {
      raw = textarea.value;
      typing = '';
      issue = null;
      clearPreview();
      try {
        root = parseValue(raw === '' ? empty : raw, type);
      } catch (error) {
        root = null;
        issue = {message:error.message};
        guided = false;
      }
      panel.hidden = locked();
      textarea.hidden = guided && !locked();
      toggle.textContent = guided ? 'Edit JSON or paste text' : 'Edit fields';
      convert.hidden = guided || !issue;
      draw();
    }
    function notify() {
      textarea.dispatchEvent(new Event('input', {bubbles:true}));
    }
    function remember(group) {
      if (!group || typing !== group) {
        history.push(raw);
        if (history.length > 20) history.shift();
      }
      typing = group;
    }
    function replace(text) {
      remember('');
      textarea.value = text;
      guided = true;
      read();
      toggle.focus();
      notify();
    }
    function act(action, path, value, typed) {
      if (destroyed || !guided) return;
      if (locked() || textarea.value !== raw) return sync();
      const inline = action === 'key' || action === 'value';
      if (issue && !inline) {
        draw();
        marked?.focus();
        return;
      }
      let target;
      try {
        target = editValue(root, action, path, value);
        const serialized = serializeValue(root);
        issue = serialized.problem;
        if (issue) {
          if (!inline) throw Error(issue.message);
          feedback();
          notify();
          return;
        }
        const next = serialized.raw;
        remember(typed ? action + ':' + path.join('.') : '');
        textarea.value = raw = next;
      } catch (error) {
        read();
        status.textContent = error.message;
        return;
      }
      if (inline) feedback();
      else {
        draw();
        const focus = control(target, action === 'type' ? 'type' : 'key')
          || control(target, 'value') || control(target, 'add') || control(target, 'type');
        focus?.focus();
        if (action === 'add') focus?.select?.();
      }
      notify();
    }
    function onInput() {
      if (textarea.value === raw) return;
      history.length = 0;
      guided = false;
      read();
    }
    function sync(replace = false) {
      if (destroyed) return;
      // A confirmed import can replace an incomplete edit even when the last valid JSON is unchanged.
      if (replace === true || textarea.value !== raw) {
        history.length = 0;
        read();
      } else {
        panel.hidden = locked();
        textarea.hidden = guided && !locked();
      }
    }
    function destroy() {
      if (destroyed) return;
      destroyed = true;
      textarea.removeEventListener('input', onInput);
      textarea.hidden = originalHidden;
      panel.remove();
      mounted.delete(textarea);
    }
    // Incomplete guided edits leave the last valid textarea value intact.
    // The host must check problem() before it collects an answer.
    // A raw JSON host can validate the exact text independently. Never
    // suppress a pending guided edit: it has no matching serialized value.
    const api = {sync, destroy, problem:({validateRaw=false}={}) =>
      validateRaw && !guided && raw===textarea.value ? '' : issue?.message || ''};
    textarea.addEventListener('input', onInput);
    mounted.set(textarea, api);
    read();
    return api;
  }
  // Keep raw input authoritative, including whitespace and the original number spelling.
  function mountScalar(textarea, {type, label}) {
    const boolean = type === 'boolean';
    if (!boolean && type !== 'number') return null;
    mounted.get(textarea)?.destroy();
    const originalHidden = textarea.hidden;
    const panel = document.createElement('div');
    panel.className = 've-editor';
    const control = document.createElement(boolean ? 'select' : 'input');
    control.dataset.veAction = 'scalar';
    control.id = textarea.id + '-scalar';
    control.setAttribute('aria-label', label + (boolean ? ' · Yes or no' : ' · Number'));
    if (boolean) {
      for (const [value, text] of [['','Choose yes or no'],['true','Yes'],['false','No']]) {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = text;
        control.append(option);
      }
    } else {
      control.type = 'text';
      control.inputMode = 'decimal';
      control.placeholder = 'Enter a number';
      control.setAttribute('autocorrect','off');
      control.setAttribute('autocapitalize','off');
      control.setAttribute('spellcheck','false');
      control.setAttribute('autocomplete','off');
    }
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.dataset.veAction = 'raw';
    const tip = document.createElement('small');
    tip.setAttribute('role','status');
    panel.append(control, toggle, tip);
    (textarea.closest('label') || textarea).after(panel);
    let guided = true, raw, issue, destroyed = false;
    function sync() {
      if (destroyed) return;
      const changed = raw !== textarea.value;
      raw = textarea.value;
      let token = '';
      issue = '';
      if (raw === '') issue = boolean ? 'Choose yes or no.' : 'Enter a number.';
      else {
        try { token = parseValue(raw, type).value; }
        catch {
          issue = boolean ? 'Choose yes or no, or enter true or false.' : 'Enter a finite number, such as 12 or -0.5.';
          if (changed) guided = false;
        }
      }
      if (changed || !guided) control.value = token;
      panel.hidden = textarea.disabled || textarea.readOnly;
      textarea.hidden = guided && !panel.hidden;
      control.hidden = !guided;
      toggle.disabled = !guided && raw !== '' && !!issue;
      tip.textContent = toggle.disabled ? 'Correct or clear this value to return to the guided field.' : '';
      toggle.textContent = guided ? 'Edit JSON' : boolean ? 'Choose yes or no' : 'Edit number';
      control.setAttribute('aria-invalid', String(!!issue && !!raw));
    }
    toggle.onclick = () => {
      if (destroyed || toggle.disabled || panel.hidden) return;
      guided = !guided;
      sync();
      (guided ? control : textarea).focus();
    };
    control[boolean ? 'onchange' : 'oninput'] = () => {
      if (destroyed || !guided || textarea.disabled || textarea.readOnly || textarea.value !== raw) return sync();
      raw = textarea.value = control.value;
      sync();
      textarea.dispatchEvent(new Event('input', {bubbles:true}));
    };
    for (const name of ['input','change']) panel.addEventListener(name, event => event.stopPropagation());
    function destroy() {
      if (destroyed) return;
      destroyed = true;
      textarea.removeEventListener('input', sync);
      textarea.hidden = originalHidden;
      panel.remove();
      mounted.delete(textarea);
    }
    const api = {sync, destroy, controlId:control.id, problem:()=>issue, focus:()=>control.focus()};
    mounted.set(textarea, api);
    textarea.addEventListener('input', sync);
    sync();
    return api;
  }
  return {mount, mountScalar};
})();
