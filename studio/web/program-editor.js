'use strict';
// This is a local, undoable draft. The host checks the full configuration
// using the runtime's validator before any changes go into the graph.
const ProgramEditor=(()=>{
  const types = ['text', 'object', 'boolean', 'number', 'array'];
  const ops = ['literal', 'field', 'upper', 'lower', 'trim', 'concat', 'add', 'equals', 'count', 'record', 'array'];
  const multiple = ['concat', 'add', 'record', 'array'];
  const reserved = ['constructor', 'prototype', 'toString', 'hasOwnProperty'];
  const slug = s => typeof s === 'string' && /^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(s) && !reserved.includes(s);
  const object = v => v !== null && typeof v === 'object' && !Array.isArray(v);
  const shape = (v, keys) => object(v) && Object.keys(v).sort().join(' ') === keys.split(' ').sort().join(' ') && Object.keys(v).length === keys.split(' ').length;
  const check = (ok, message) => { if (!ok) throw new Error(message); };
  const element = (parent, tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    parent.appendChild(node);
    return node;
  };
  const field = (parent, title, tag) => {
    const label = element(parent, 'label', title + ' ');
    const control = element(label, tag);
    if (tag !== 'select') {
      for (const [key,value] of Object.entries(exactAttributes)) control.setAttribute(key,value);
    }
    return control;
  };
  const button = (parent, title, action, disabled = false) => {
    const b = element(parent, 'button', title);
    b.type = 'button';
    b.disabled = disabled;
    b.addEventListener('click', action);
    return b;
  };
  const pick = (parent, title, choices, value, action) => {
    const select = field(parent, title, 'select');
    for (const item of choices) {
      const [key, caption] = Array.isArray(item) ? item : [item, item];
      const option = element(select, 'option', caption);
      option.value = key;
    }
    select.value = value;
    select.addEventListener('change', () => action(select.value));
    return select;
  };

  // Keep literal number spellings intact, including large integers and floats.
  class Numeric {
    constructor(token) { this.token = token; }
  }
  function parse(source) {
    check(typeof source === 'string', 'Expected JSON text.');
    try { JSON.parse(source); } catch (_) { throw new Error('Correct the JSON syntax.'); }
    const tokens = source.match(/"(?:\\[\s\S]|[^"\\])*"|[{}\[\],:]|[^\s{}\[\],:"]+/g);
    let pos = 0;
    function read(depth) {
      check(depth < 512, 'Reduce literal nesting.');
      const token = tokens[pos++];
      if (token === '{' || token === '[') {
        const array = token === '[';
        const result = array ? [] : Object.create(null);
        const end = array ? ']' : '}';
        while (tokens[pos] !== end) {
          if (array) result.push(read(depth + 1));
          else {
            const key = read(depth + 1);
            check(!Object.prototype.hasOwnProperty.call(result, key), 'Remove duplicate JSON keys.');
            pos++;
            result[key] = read(depth + 1);
          }
          if (tokens[pos] === ',') pos++;
        }
        pos++;
        return result;
      }
      if (/^[-0-9]/.test(token)) {
        check(!/[.eE]/.test(token) || Number.isFinite(Number(token)), 'Use finite numbers.');
        return new Numeric(token);
      }
      const value = JSON.parse(token);
      if (typeof value === 'string') check(!/[\uD800-\uDFFF]/u.test(value), 'Correct invalid Unicode.');
      return value;
    }
    return read(0);
  }
  function encode(value) {
    if (value instanceof Numeric) return value.token;
    if (Array.isArray(value)) return '[' + value.map(encode).join(',') + ']';
    if (object(value)) return '{' + Object.keys(value).map(k => JSON.stringify(k) + ':' + encode(value[k])).join(',') + '}';
    return JSON.stringify(value);
  }
  function kind(value) {
    if (value instanceof Numeric) return 'number';
    if (Array.isArray(value)) return 'array';
    if (object(value)) return 'object';
    if (typeof value === 'string') return 'text';
    if (typeof value === 'boolean') return 'boolean';
    return null;
  }
  const defaults = t => ({ text: '', number: new Numeric('0'), boolean: false, object: Object.create(null), array: [] })[t];
  // A fixed value is edited by field, one nested level at a time. Numeric
  // tokens never pass through a floating-point conversion when saved.
  function checkEntry(input, reason, original) {
    // Navigation redraws nested forms. While a field is incomplete, keep
    // its text in view and offer an explicit way back to its last value.
    const workspace=input.closest('#stepWorkspace');
    if(!workspace)return;
    if(reason){
      if(!input.hasAttribute('data-incomplete')){
        input.dataset.incomplete='';
        input.setAttribute('aria-invalid','true');
        for(const el of workspace.querySelectorAll('button,input,select,textarea')){
          if(el!==input&&!el.disabled){el.dataset.held='';el.disabled=true;}
        }
        const issue=element(input.parentNode,'span');
        issue.className='entryWarning bad';
        issue.setAttribute('role','alert');
        element(issue,'span',reason);
        button(issue,'Revert field',()=>{
          input.value=original;
          input.dispatchEvent(new Event('input'));
          input.focus();
        });
      }
    }else if(input.hasAttribute('data-incomplete')){
      delete input.dataset.incomplete;
      input.removeAttribute('aria-invalid');
      for(const el of workspace.querySelectorAll('[data-held]')){
        delete el.dataset.held;el.disabled=false;
      }
      input.parentNode.querySelector('.entryWarning')?.remove();
    }
  }
  function fields(root, data, onChange, readOnly=false, table=false) {
    const trail=[];
    const form=document.createElement('div');
    form.className='valueEditor';
    root.appendChild(form);
    function render(){
      const value=trail.reduce((current,k)=>current[k],data);
      const array=Array.isArray(value);
      const keys=Object.keys(value);
      const mapping=table&&!trail.length;
      form.replaceChildren();
      const address=element(form,'div');
      address.className='row wrap address';
      const home=button(address,table?'All examples':'All fields',()=>{trail.length=0;render();});
      home.disabled=trail.length===0;
      home.dataset.navigate='';
      trail.forEach((k,i)=>{
        element(address,'span','›');
        const back=button(address,k||'Empty name',()=>{trail.length=i+1;render();},i===trail.length-1);
        back.dataset.navigate='';
      });
      const add=button(address,array?'Add item':mapping?'Add example':'Add field',()=>{
        const initial=mapping?Object.create(null):'';
        if(array) value.push(initial);
        else {
          let k=mapping?'Example':'field';
          for(let i=2;Object.hasOwn(value,k);i++) k=(mapping?'Example ':'field')+i;
          value[k]=initial;
        }
        onChange();render();
        const el=form.querySelector('.valueRow:last-child :is(input,textarea)');
        if(el){el.focus();el.select();}
      });
      if(readOnly) add.remove();
      const list=element(form,'div');
      if(!keys.length) element(list,'p',array?'No items yet.':'No fields yet.');
      const set=(key,next)=>{
        Object.defineProperty(value,key,{value:next,enumerable:true,writable:true,configurable:true});
        onChange();
      };
      keys.forEach((k,i)=>{
        const row=element(list,'div');row.className='valueRow';
        const heading=element(row,'div');heading.className='row wrap';
        if(array)element(heading,'b','Item '+(i+1));
        else{
          const name=field(heading,mapping?'When the text is':'Field','input');
          name.value=k;name.readOnly=readOnly;
          name.addEventListener('input',()=>{
            const next=name.value;
            const invalid=k!==next&&(!next.trim()||Object.hasOwn(value,next));
            checkEntry(name,invalid?'Enter a unique name.':'',k);
            if(invalid||k===next){onChange();return;}
            const old=value[k];delete value[k];k=next;
            set(next,old);
          });
        }
        const type=kind(value[k])||'empty';
        if(!mapping){
          const select=pick(heading,'Type',['text','number','boolean','object','array','empty'],type,t=>{
            set(k,t==='empty'?null:defaults(t));render();
          });
          select.disabled=readOnly;
        }
        if(!readOnly){
          const remove=button(heading,'Remove',()=>{
            if(array)value.splice(i,1);else delete value[k];
            onChange(); render();
          });
          remove.className='danger';remove.setAttribute('aria-label','Remove '+(array?'item '+(i+1):k));
        }
        const entry=value[k];
        if(['object','array'].includes(type)){
          const count=Object.keys(entry).length;
          const caption=mapping?'Edit result':type==='object'?'Open fields':'Open list';
          const inside=button(row,caption+' ('+count+')  ›',()=>{trail.push(k);render();});
          inside.dataset.navigate='';inside.className='openValue';
          if(count)element(row,'small',type==='object'?Object.keys(entry).slice(0,6).join(' · '):'List of '+count+' items');
        }else if(type==='boolean'){
          const choose=pick(row,'Value',['true','false'],String(entry),v=>set(k,v==='true'));
          choose.disabled=readOnly;
        }else if(type!=='empty'){
          const input=field(row,'Value',type==='number'?'input':'textarea');
          input.readOnly=readOnly;
          input.value=type==='number'?entry.token:entry;
          if(type==='text'){
            input.rows=entry.length>120?5:2;
            input.oninput=()=>set(k,input.value);
          }else input.oninput=()=>{
            let v;
            try{v=parse(input.value);}catch(_){}
            const valid=v instanceof Numeric;
            checkEntry(input,valid?'':'Enter a valid number.',value[k].token);
            if(valid)set(k,v);else onChange();
          };
        }
      });
    }
    render();
  }

  function mount(root,raw,ports,onChange,readOnly=false) {
    const captions={literal:'Use a fixed value',field:'Read a field',upper:'Uppercase text',lower:'Lowercase text',
      trim:'Trim extra space',concat:'Combine text',add:'Add numbers',equals:'Compare values',
      count:'Count items',record:'Group into an object',array:'Build a list'};
    const output = (op, type) => {
      if (op === 'literal' || op === 'field') return type;
      if (op === 'count' || op === 'add') return 'number';
      if (op === 'equals') return 'boolean';
      if (op === 'record') return 'object';
      if (op === 'array') return 'array';
      return 'text';
    };
    function candidates(env, step, index) {
      return Array.from(env).filter(([name, type]) => {
        switch (step.op) {
          case 'field': return type === (index ? 'text' : 'object');
          case 'add': return type === 'number';
          case 'count': return ['array', 'object', 'text'].includes(type);
          case 'equals': return !index || type === env.get(step.args[0]);
          case 'record': return !step.args.some((a, i) => i !== index && a === name);
          case 'array': return true;
          default: return type === 'text';
        }
      }).map(([name, type]) => [name, name + ' (' + type + ')']);
    }
    let program, inputs;
    function validate(p) {
      check(shape(p, 'version steps result') && p.version instanceof Numeric && p.version.token === '1', 'Use exactly version 1, steps and result.');
      check(Array.isArray(p.steps) && p.steps.length >= 1 && p.steps.length <= 32, 'Use 1 to 32 steps.');
      const env = new Map(inputs);
      p.steps.forEach((s, i) => {
        const at = 'Step ' + (i + 1) + ': ';
        check(shape(s, 'let op args type'), at + 'use exactly let, op, args and type.');
        check(slug(s.let) && !env.has(s.let), at + 'choose a unique, valid step name.');
        check(ops.includes(s.op) && types.includes(s.type) && output(s.op, s.type) === s.type, at + 'check operation and output type.');
        const limit = s.op === 'array' ? 256 : 32;
        check(Array.isArray(s.args) && s.args.length >= 1 && s.args.length <= limit, at + 'use 1 to '+limit+' arguments.');
        if (s.op === 'literal') {
          check(s.args.length === 1 && kind(s.args[0]) === s.type, at + 'match the literal to its type.');
        } else {
          const arity = ['field', 'equals'].includes(s.op) ? 2 : 1;
          check(multiple.includes(s.op) || s.args.length === arity, at + 'check the argument count.');
          s.args.forEach((name, j) => check(slug(name) && candidates(env, s, j).some(([k]) => k === name), at + 'choose compatible earlier sources and distinct record keys.'));
        }
        env.set(s.let, s.type);
      });
      check(slug(p.result) && env.has(p.result), 'Choose an existing result.');
      return env;
    }
    root.replaceChildren();
    try {
      check(object(ports), 'Supply an input port map.');
      inputs = new Map(Object.entries(ports));
      for (const [name, type] of inputs) check(slug(name) && types.includes(type), 'Correct input port names and types.');
      program = parse(raw);
      validate(program);
    } catch (error) {
      const warning = element(root, 'p', 'Read-only. ' + error.message + ' Correct the program or its ports in the source editor, then reopen.');
      warning.setAttribute('role', 'alert');
      return false;
    }

    const panel = element(root, 'div');
    const status = element(root, 'p');
    status.setAttribute('role', 'status');
    const errors = new Map();
    status.className='bad';
    function publish() {
      try {
        check(!errors.size, errors.values().next().value);
        validate(program);
      } catch (error) {
        status.textContent = error.message;
        onChange(null);
        return;
      }
      status.textContent = '';
      const next = encode(program);
      if (!readOnly) onChange(next);
    }
    function refresh(focus) {
      render();
      if (focus) {
        const target = panel.querySelector('[data-focus="' + focus + '"]');
        if (target) target.focus();
      }
      publish();
    }
    function initialize(s, env) {
      s.type = output(s.op, s.type);
      s.args = [];
      if (s.op === 'literal') s.args.push(defaults(s.type));
      else {
        const count = ['field', 'equals'].includes(s.op) ? 2 : 1;
        for (let j = 0; j < count; j++) {
          const first = candidates(env, s, j)[0];
          s.args.push(first ? first[0] : '');
        }
      }
    }
    function literal(parent, s, i) {
      if (s.type === 'boolean') {
        pick(parent, 'Value', ['true', 'false'], String(s.args[0]), v => {
          s.args[0] = v === 'true';
          publish();
        });
        return;
      }
      const text = s.type === 'text';
      const structured = ['object', 'array'].includes(s.type);
      if(structured){
        fields(parent,s.args[0],publish,readOnly);
        return;
      }
      const input = field(parent, 'Value', s.type === 'number' ? 'input' : 'textarea');
      const draft = errors.get(s);
      input.value = draft ? draft.value : text ? s.args[0] : encode(s.args[0]);
      if (draft) input.setAttribute('aria-invalid', 'true');
      input.addEventListener('input', () => {
        try {
          const value = text ? input.value : parse(input.value);
          check(kind(value) === s.type && (!text || !/[\uD800-\uDFFF]/u.test(value)), 'Enter a valid ' + s.type + ' value.');
          s.args[0] = value;
          errors.delete(s);
          input.removeAttribute('aria-invalid');
        } catch (e) {
          errors.set(s, { value: input.value, toString: () => 'Step ' + (i + 1) + ': ' + e.message });
          input.setAttribute('aria-invalid', 'true');
        }
        publish();
      });
    }
    function render() {
      panel.replaceChildren();
      panel.className='programSteps';
      const env = new Map(inputs);
      element(panel, 'p', 'Sources: ' + (Array.from(inputs, ([k, t]) => k + ' (' + t + ')').join(', ') || 'no input ports'));
      program.steps.forEach((s, i) => {
        const earlier=()=>new Map([...inputs,...program.steps.slice(0,i).map(p=>[p.let,p.type])]);
        const available = new Map(env);
        const box = element(panel, 'fieldset');
        element(box, 'legend', 'Step ' + (i + 1));
        const name = field(box, 'Label', 'input');
        name.value = s.let;
        name.maxLength = 48;
        name.dataset.focus = 'name' + i;
        name.addEventListener('input', () => {
          const next = name.value;
          const invalid=!slug(next) || inputs.has(next) || program.steps.some(other => other !== s && other.let === next);
          checkEntry(name,invalid?'Use a unique label starting with a letter. Then use letters, digits, _ or -.':'',s.let);
          if(invalid||s.let===next){publish();return;}
          const old = s.let;
          s.let = next;
          for (const later of program.steps.slice(i + 1)) {
            if (later.op !== 'literal') later.args = later.args.map(a => a === old ? next : a);
          }
          if (program.result === old) program.result = next;
          for(const option of panel.querySelectorAll('select[data-focus^=arg] option,select[data-focus=result] option')){
            if(option.value===old){
              option.value=next;
              option.textContent=next+option.textContent.slice(old.length);
            }
          }
          publish();
        });
        const operation = pick(box, 'Action', ops.map(k=>[k,captions[k]]), s.op, op => {
          errors.delete(s);
          s.op = op;
          initialize(s, earlier());
          refresh('op' + i);
        });
        operation.dataset.focus = 'op' + i;
        if (s.op === 'literal' || s.op === 'field') {
          const type = pick(box, 'Type', types, s.type, t => {
            s.type = t;
            if (s.op === 'literal') {
              errors.delete(s);
              s.args = [defaults(t)];
            }
            refresh('type' + i);
          });
          type.dataset.focus = 'type' + i;
        } else element(box, 'span', ' Output: ' + s.type);
        if (s.op === 'literal') literal(box, s, i);
        else {
          s.args.forEach((arg, j) => {
            const row = element(box, 'div');
            const options = candidates(available, s, j);
            const valid = options.some(([k]) => k === arg);
            if (!valid) options.unshift(['', arg ? 'Replace incompatible source: ' + arg : 'Choose a compatible source']);
            const title = s.op === 'field' ? (j ? 'Field name' : 'Object source') : j ? 'Operand ' + (j + 1) : 'Source';
            const select = pick(row, title, options, valid ? arg : '', value => {
              s.args[j] = value;
              refresh('arg' + i + '-' + j);
            });
            select.dataset.focus = 'arg' + i + '-' + j;
            if (!valid) select.setAttribute('aria-invalid', 'true');
            if (multiple.includes(s.op)) button(row, 'Remove operand ' + (j + 1), () => {
              s.args.splice(j, 1);
              refresh('arg' + i + '-' + Math.min(j, s.args.length - 1));
            }, s.args.length <= 1);
          });
          if (multiple.includes(s.op)) {
            const choices = candidates(available, s, s.args.length);
            button(box, 'Add operand', () => {
              s.args.push(candidates(earlier(),s,s.args.length)[0][0]);
              refresh('arg' + i + '-' + (s.args.length - 1));
            }, s.args.length >= (s.op === 'array' ? 256 : 32) || !choices.length);
          }
        }
        const used = program.result === s.let || program.steps.slice(i + 1).some(other => other.op !== 'literal' && other.args.includes(s.let));
        const remove = button(box, 'Remove step ' + (i + 1), () => {
          errors.delete(s);
          program.steps.splice(i, 1);
          refresh('name' + Math.min(i, program.steps.length - 1));
        }, used || program.steps.length <= 1);
        if (used) remove.title = 'Choose another result or operand before removing this step.';
        env.set(s.let, s.type);
      });
      button(panel, 'Add step', () => {
        let n = 1;
        while (env.has('step' + n)) n++;
        program.steps.push({ let: 'step' + n, op: 'literal', args: [''], type: 'text' });
        refresh('name' + (program.steps.length - 1));
      }, program.steps.length >= 32);
      const result = pick(panel, 'Result', Array.from(env, ([k, t]) => [k, k + ' (' + t + ')']), program.result, value => {
        program.result = value;
        refresh('result');
      });
      result.dataset.focus = 'result';
      element(panel, 'small', 'The result determines the output type. Remove a step only after removing its references.');
      if(readOnly){
        panel.querySelectorAll('input,textarea').forEach(el=>el.readOnly=true);
        panel.querySelectorAll('select,button:not([data-navigate])').forEach(el=>el.disabled=true);
      }
    }
    render();
    return true;
  }
  return {mount,parse,encode,fields,kind};
})();
