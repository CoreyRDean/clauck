'use strict';
globalThis.Rehearsal = (() => {
  const states = new Set(['completed','simulated','blocked','failed','skipped']);
  const labels = {
    input:['Input','input','inputs'],
    local:['Local result','local result','local results'],
    sample:['Sample reply','sample reply','sample replies'],
    derived:['Based on sample','result based on samples','results based on samples'],
    blocked:['Blocked','blocked'], failed:['Failed','failed'], skipped:['Skipped','skipped']
  };
  function category(step) {
    // The simulated flag tracks ancestry even when a step produced no result.
    if (step.status !== 'completed' && step.status !== 'simulated') return step.status;
    if (step.status === 'simulated' || step.simulated) return step.kind === 'agent' ? 'sample' : 'derived';
    return step.kind === 'input' ? 'input' : 'local';
  }
  function ancestors(g, target) {
    if (target === null) return g.nodes;
    const ids = new Set([target]), parents = new Map();
    for (const {from,to} of g.edges) {
      if (!parents.has(to)) parents.set(to,[]);
      parents.get(to).push(from);
    }
    for (const id of ids) for (const parent of parents.get(id) || []) ids.add(parent);
    return g.nodes.filter(n => ids.has(n.id));
  }
  function sampleValue(schema) {
    if (schema?.enum?.length) return schema.enum[0];
    switch (schema?.type) {
      case 'object': return Object.fromEntries((schema.required || []).map(k => [k,sampleValue(schema.properties?.[k])]));
      case 'array': return [];
      case 'boolean': return false;
      case 'integer': case 'number': return 0;
      default: return 'Sample text';
    }
  }
  function sampleTemplate(n) {
    if (n.config.contract?.schema) return sampleValue(n.config.contract.schema);
    return Object.fromEntries((n.config.fields || []).map(k => [k,'Sample text']));
  }
  function entries(nodes) {
    const inputs = nodes.filter(n => n.kind === 'input');
    const agents = nodes.filter(n => n.kind === 'agent');
    return [...inputs,...agents].map((node,i) => ({
      node, id:'tryValue'+i, sample:node.kind === 'agent',
      type:node.kind === 'agent' ? 'object' : node.out
    }));
  }
  function control({node,id,type,sample}) {
    const hint = type === 'text' ? (node.config?.required ? 'Required text' : 'Text') :
      ({array:'List',object:'Fields',boolean:'True or false',number:'Number'})[type];
    const label = node.label+' · '+hint;
    const editor = type === 'boolean'
      ? '<label>'+esc(label)+'<select id="'+id+'"><option value="">Choose a value</option><option value="true">True</option><option value="false">False</option></select></label>'
      : field(id,label,'',type === 'number' ? null : 2,true);
    const inside = '<div class="tryValue">'+editor+'</div>';
    if (!sample) return inside;
    return '<details class="trySample"><summary>Sample for '+esc(node.label)+'</summary>'+
      '<p>Leave this blank to stop here. To test later steps, enter a made-up reply or edit the example.</p>'+
      button(id+'Example','Fill sample fields')+inside+'</details>';
  }
  function collect(fields) {
    const rawInputs = [], rawSamples = [];
    for (const {node,type,sample,input,editor} of fields) {
      const value = input.value;
      const problem = input.hidden && editor?.problem();
      if (problem) throw Error(node.label+' · '+problem);
      if (type !== 'text' && !value.trim()) continue;
      if (type !== 'text') {
        let parsed;
        try { parsed = JSON.parse(value); }
        catch { throw Error(node.label+' · Enter a valid '+type+' value.'); }
        const kind = Array.isArray(parsed) ? 'array' : parsed === null ? 'null' : typeof parsed;
        if (kind !== type) throw Error(node.label+' · Expected '+type+' but found '+kind+'.');
      }
      // Forward exact digits and duplicate keys for the local parser to validate.
      (sample ? rawSamples : rawInputs).push([node.id,value]);
    }
    return {rawInputs:Object.fromEntries(rawInputs),rawSamples:Object.fromEntries(rawSamples)};
  }
  // Match the run plan on a validated graph. Each repeat includes its body once per round.
  function runSteps(g) {
    let total = g.nodes.length;
    for (const {kind,config} of g.nodes) {
      if (kind !== 'cycle' && kind !== 'repeat') continue;
      const rounds = kind === 'repeat' ? config.limit : 1;
      if (rounds) total += rounds * runSteps(g.packages[config.pin]);
    }
    return total;
  }
  function result(data, target, g) {
    const {edges} = g;
    if (data?.mode !== 'rehearsal' || data.target !== target || !states.has(data.status) ||
        !Array.isArray(data.steps) || !data.steps.length ||
        data.steps.some(s => !states.has(s.status)) ||
        (target !== null && !data.steps.some(s => s.id === target))) {
      throw Error('Could not verify the rehearsal result. Check the graph and try again.');
    }
    const {steps} = data;
    // Focus the cause of a block even if an older report lists a consumer first.
    const blocked = steps.filter(s => s.status === 'blocked');
    const unresolved = new Set(blocked.map(s => s.id));
    const waiting = new Set(edges.filter(e => unresolved.has(e.from)).map(e => e.to));
    const sources = new Set(edges.map(e => e.from));
    const issue = steps.find(s => s.status === 'failed') ||
      blocked.find(s => !waiting.has(s.id)) || blocked[0];
    const ends = g.nodes.filter(n => !sources.has(n.id) && !['halt','input'].includes(n.kind));
    const finalSteps = steps.filter(s => ends.some(n => n.id === s.id));
    const inactive = target === null && ends.length && !issue && finalSteps.length === ends.length &&
      finalSteps.every(s => s.status === 'skipped');
    const focus = issue || steps.find(s => s.id === target) ||
      finalSteps.find(s => s.status !== 'skipped') || finalSteps[0] || steps[steps.length-1];
    const categories = steps.map(category);
    const counts = new Map();
    for (const key of categories) counts.set(key, (counts.get(key) || 0) + 1);
    const complete = data.status === 'completed' && !data.simulated && !issue &&
      !counts.has('sample') && !counts.has('derived');
    const skipped = counts.get('skipped') || 0;
    const summary = [complete ? (steps.length - skipped)+' of '+steps.length+' done' :
      steps.length + (steps.length === 1 ? ' step' : ' steps')];
    if (complete && skipped) summary.push(skipped+' skipped');
    for (const [key,[,one,many = one]] of Object.entries(labels)) {
      if (complete && key === 'skipped') continue;
      const count = counts.get(key);
      if (count) summary.push(count + ' ' + (count === 1 ? one : many));
    }
    const hint = inactive ? '<p class="notice">All final steps were skipped. If you need a result, select the last step in the editor and choose <strong>Require this result</strong>.</p>' : '';
    const heading = issue ? 'Stopped at '+issue.label : inactive ? 'No final output on this route' :
      data.status === 'skipped' ? 'Selected step skipped' :
      counts.has('sample') || counts.has('derived') ? 'Preview with sample values' : 'Local preview complete';
    const total = target === null && steps.length === g.nodes.length ? runSteps(g) : steps.length;
    const nested = total - steps.length;
    const note = nested > 0 ? '<p>Each nested Cycle counts once here. Runs also count the '+
      nested+(nested === 1 ? ' step' : ' steps')+' inside, for '+total+' total.</p>' : '';
    return '<h3>'+esc(heading)+'</h3><p>'+summary.join(' · ')+'</p>'+hint+note+
      steps.map((s,i) => {
        const key = categories[i], label = labels[key][0];
        const status = key === 'sample' || key === 'derived' ? 'simulated' : s.status;
        const done = status === 'completed' || status === 'simulated';
        const output = done && Object.hasOwn(s,'output')
          ? '<pre>'+esc(typeof s.output === 'string' && s.output !== '' ? s.output : json(s.output))+'</pre>' : '';
        return '<details class="tryStep '+status+'"'+(s === focus ? ' open' : '')+'><summary>'+
          '<span class="tryIndex">'+(i+1)+'</span><strong>'+esc(s.label)+'</strong><span class="tryBadge">'+label+'</span></summary>'+
          '<div><small>'+esc(s.kind)+' · '+esc(s.id)+'</small>'+
          (s.reason ? '<p>'+esc(s.reason)+'</p>' : '')+
          (s.passNumber&&done?'<p>Condition met on pass '+esc(s.passNumber)+'.</p>':'')+
          (Object.hasOwn(s,'lastResult')?'<p>Last result · pass '+esc(s.passNumber)+'</p><pre>'+esc(json(s.lastResult))+'</pre>':'')+
          (s.lastResultOmitted?'<p>The last result is too large to display.</p>':'')+
          output+'</div></details>';
      }).join('');
  }
  function available() {
    return !locked && !snapshot && !parents.length && !repair && !CycleEditor.active() && graph.nodes.length > 0;
  }
  function open(target = null) {
    if (!finishInspectorEdit() || !available() || $('modal').open) return;
    const scope = epoch;
    let revisionAtOpen = revision, g = copy(graph);
    const selected = target === null ? null : g.nodes.find(n => n.id === target);
    if (target !== null && !selected) return;
    const nodes = ancestors(g,target), fields = entries(nodes);
    const count = fields.filter(f => !f.sample).length;
    modal('Try safely', '<div id="trySheet"><div id="tryBody"><section class="tryIntro">'+
      '<div class="kicker">Local rehearsal · '+(selected ? 'One step and its inputs' : 'Whole graph')+'</div>'+
      '<h3>'+esc(selected?.label ?? g.name)+'</h3>'+
      '<p>Studio calculates local steps in a temporary workspace. It stops for decisions and skips model calls. Nothing is sent to a model, saved in Runs or scheduled.</p></section>'+
      '<section id="tryFields">'+(count ? '<h3>Try your own values</h3><p>Use made-up data. Leave a value missing to see where it is needed.</p>' :
        '<p>No inputs needed for this path.</p>')+
      fields.filter(f => !f.sample).map(control).join('')+
      (fields.some(f => f.sample) ? '<h3>Optional model replies</h3>'+fields.filter(f => f.sample).map(control).join('') : '')+
      '</section><section id="tryResults" tabindex="-1" aria-label="Rehearsal results" hidden></section></div>'+
      '<footer><p id="tryStatus" role="status" aria-atomic="true">Closing clears these values.</p>'+
      '<div class="row">'+button('tryReset','Reset')+button('trySubmit','Rehearse','primary')+'</div></footer></div>');
    const sheet = $('trySheet'), submit = $('trySubmit'), status = $('tryStatus'), output = $('tryResults');
    const active = () => $('modal').open && $('trySheet') === sheet;
    let generation = 0, busy = false;
    function edited() {
      generation++;
      output.hidden = true;
      output.replaceChildren();
      status.textContent = 'Rehearse again to check these values.';
    }
    const group = $('tryFields');
    // Guided editors consume bubbling events, including invalid partial changes.
    group.addEventListener('input',edited,true);
    group.addEventListener('change',edited,true);
    for (const f of fields) {
      f.input = $(f.id);
      if (f.type === 'object' || f.type === 'array') {
        f.editor = ValueEditor.mount(f.input,{type:f.type,label:f.node.label});
      }
      if (f.sample) $(f.id+'Example').onclick = () => {
        f.input.value = json(sampleTemplate(f.node));
        f.editor.sync();
        edited();
      };
    }
    $('tryReset').onclick = () => {
      for (const f of fields) {
        f.editor?.destroy();
        f.input.value = '';
        if (f.editor) f.editor = ValueEditor.mount(f.input,{type:f.type,label:f.node.label});
      }
      edited();
      $('tryBody').scrollTop = 0;
      status.textContent = 'Values and results cleared.';
      submit.textContent = 'Rehearse';
    };
    const current = () => scope === epoch && revisionAtOpen === revision && available() && same(g,graph);
    submit.onclick = async () => {
      if (!active() || busy) return;
      const token = generation;
      output.hidden = true;
      output.replaceChildren();
      busy = submit.disabled = true;
      const changed = 'The graph changed. Close this rehearsal and open it again.';
      try {
        if (!current()) throw Error(changed);
        const values = collect(fields);
        status.textContent = 'Calculating locally…';
        const data = await api('rehearse',{graph:g,target,...values});
        if (!active() || generation !== token) return;
        if (!current()) throw Error(changed);
        output.innerHTML = result(data,target,g);
        output.hidden = false;
        output.focus();
        output.scrollIntoView({block:'start'});
        submit.textContent = 'Rehearse again';
        status.textContent = 'Rehearsal only · Edit any value to try again.';
      } catch (error) {
        if (!active() || generation !== token) return;
        if (!current()) { status.textContent = changed; return; }
        // A local field edit leaves the sample controls and typed values intact.
        const fix = typeof offerField === 'function' && offerField(error, {
          host:output, current:() => active() && token === generation && current(),
          changed:() => {
            revisionAtOpen = revision;
            g = copy(graph);
            edited();
            status.textContent = 'Step updated. Your values are still here. Rehearse to check again.';
            submit.focus();
          }
        });
        status.textContent = fix ? 'Check the field before rehearsing again.' : error.message;
      } finally {
        busy = submit.disabled = false;
      }
    };
  }
  return {open,available};
})();
