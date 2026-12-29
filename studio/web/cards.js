'use strict';

const cardIcon = (() => {
  const drawings = new Map([
    ['input', 'M9 3 L17 3 L17 17 L9 17 M2 10 L13 10 M9 6 L13 10 L9 14'],
    ['script', 'M6 6 L2 10 L6 14 M14 6 L18 10 L14 14 M12 3 L8 17'],
    ['agent', 'M8 3 Q9 10 15 11 Q9 12 8 18 Q7 12 2 11 Q7 10 8 3 Z M15 2 L15 7 M12.5 4.5 L17.5 4.5'],
    ['review', 'M15 8.5 C15 17.2 2 17.2 2 8.5 C2 -.1 15 -.1 15 8.5 Z M13 13 L18 18 M5.5 7 L11.5 7 M5.5 10 L9 10'],
    ['check', 'M10 1.5 L18.5 10 L10 18.5 L1.5 10 Z M7 8.5 L13 8.5 M7 11.5 L13 11.5'],
    ['human', 'M13.5 6 C13.5 10.7 6.5 10.7 6.5 6 C6.5 1.3 13.5 1.3 13.5 6 Z M3 17.5 C3 10 17 10 17 17.5'],
    ['loop', 'M2 10 Q2 5 7 5 L17 5 M14 2 L17 5 L14 8 M18 10 Q18 15 13 15 L3 15 M6 12 L3 15 L6 18'],
    ['cycle', 'M2 7 L10 2.5 L18 7 L10 11.5 Z M2 12.5 L10 17 L18 12.5'],
    ['repeat', 'M5 10 L10 7 L15 10 L10 13 Z M2 9 Q2 4 7 4 L15 4 M13 2 L15 4 L13 6 M18 11 Q18 16 13 16 L5 16 M7 14 L5 16 L7 18']
  ]);
  return function cardIcon(node) {
    const d = drawings.get(node?.kind) || 'M4 4 L16 4 L16 16 L4 16 Z';
    return `<svg aria-hidden="true" focusable="false" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"><path d="${d}"/></svg>`;
  };
})();

function cardCopy(node, child = null) {
  const c = node?.config ?? {};
  const card = (kind, detail) => ({kind, detail});
  const filled = value => typeof value === 'string' && value.trim().length > 0;
  const hasPasses = Number.isInteger(c.limit) && c.limit >= 0 && c.limit <= 25;
  const value = CycleEditor.returnValue?.(node);
  if (value) return {kind:'Cycle output', detail:'From ' + value.source.label, title:'Return ' + value.output.id};
  switch (node?.kind) {
    case 'input':
      return card('Input', 'Provided at run start');
    case 'script':
    case 'check':
    case 'loop': {
      const kind = node.kind === 'script' ? 'Action' : node.kind === 'check' ? 'Check' : 'Loop';
      if (!ops[node.kind].split(' ').includes(c.op)) return card(kind, 'Choose an action');
      if (node.kind !== 'loop') return card(kind, Steps.action(node));
      if (!hasPasses) return card(kind, 'Set a pass limit');
      if (!c.limit) return card(kind, c.until ? 'Check stop phrase' : 'Pass through');
      const verb = {upper:'Uppercase', lower:'Lowercase', trim:'Trim', append:'Append text'}[c.op];
      return card(kind, verb + (c.until ? ' · up to ' : ' · ') + c.limit + '×');
    }
    case 'agent':
      if (!filled(c.prompt)) return card('AI agent', 'Add instructions');
      if (!Array.isArray(c.fields) || !c.fields.length || !c.fields.every(filled))
        return card('AI agent', 'Set output fields');
      return card('AI agent', c.fields.length + (c.fields.length === 1 ? ' output field' : ' output fields'));
    case 'review':
      if (!filled(c.target)) return card('Review', 'Choose an agent');
      if (!Array.isArray(c.criteria) || !c.criteria.length || !c.criteria.every(filled))
        return card('Review', 'Add criteria');
      return card('Review', c.criteria.length + (c.criteria.length === 1 ? ' criterion' : ' criteria'));
    case 'human':
      if (!filled(c.prompt)) return card('Person', 'Add instructions');
      if (!c.form) return card('Person', 'Ask for approval');
      switch (c.form.mode) {
        case 'manual': return card('Person', 'Your form');
        case 'guided': return card('Person', 'Agent layout');
        case 'adaptive': return card('Person', 'Agent questions');
        default: return card('Person', 'Check the form');
      }
    case 'cycle':
    case 'repeat': {
      const repeat = node.kind === 'repeat';
      const kind = repeat ? 'Cycle loop' : 'Cycle';
      if (!filled(c.pin)) return card(kind, 'Choose a Cycle');
      if (!child) return card(kind, 'Missing Cycle');
      if (repeat && !hasPasses) return card(kind, 'Set a pass limit');
      if (repeat && !c.limit) return card(kind, 'Pass through');
      return card(kind, (repeat ? c.limit + '× · ' : '') + 'v' + child.version);
    }
    default:
      return card('Step', 'Check step type');
  }
}

// Use displayState so nested holds and inactive paths match the run inspector.
function cardState(state, snapshotRun) {
  if (!state) return null;
  if (snapshotRun?.needsBaseline) return {label:'Unverified', tone:'unverified'};
  const tone = state.status;
  if (snapshotRun?.needsRecovery && tone === 'running')
    return {label:'Interrupted', tone:'interrupted'};
  switch (tone) {
    case 'ready': return {label:'Ready', tone};
    case 'pending': return {label:'Blocked', tone};
    case 'paused': return {label:'Paused', tone};
    case 'inactive': return {label:'Inactive', tone};
    case 'limited': return {label:'Call limit', tone};
    case 'running': return {label:'Running', tone};
    case 'waiting': return {label:'Needs input', tone};
    case 'completed': return {label:'Completed', tone};
    case 'skipped': return {label:'Skipped', tone};
    case 'cancelled': return {label:'Cancelled', tone};
    case 'rejected': return {label:'Rejected', tone};
    case 'failed': return {label:'Failed', tone};
    case 'uncertain': return {label:'Uncertain', tone};
    default: return {label:'Unknown', tone:'unknown'};
  }
}

function renderNodeCard(n, state, child, update, context = {}) {
  const {kind, detail, title = n.label} = cardCopy(n, child);
  const status = context.status ?? cardState(state, context.run);
  const count = child?.nodes?.length;
  const version = child ? 'v' + child.version : '';
  const change = update ? 'Update v' + update.version : '';
  const parts = [title, kind, detail, n.out];
  if (child) {
    if (!detail.includes(version)) parts.push(version);
    parts.push(n.config.pin);
    if (context.canOpen) parts.push('Double-click to open');
    else if (context.snapshot && n.kind === 'repeat') {
      if (n.config.limit) parts.push('Select to inspect a round');
    } else if (context.locked) parts.push('Select to inspect this Cycle');
  }
  if (change) parts.push(change);
  if (status) parts.push(status.label);
  const countLabel = Number.isInteger(count) ? count + (count === 1 ? ' step' : ' steps') : '';
  const caption = child && (status || change) ? version : [detail, countLabel].filter(Boolean).join(' · ');
  return `<div class="cardBody" title="${esc(parts.filter(Boolean).join(' · '))}">
    <div class="cardKind">${cardIcon(n)}<span class="cut">${esc(kind)}</span>
      <span class="cardOutput cut">${esc(n.out)} <span aria-hidden="true">→</span></span>
    </div>
    <strong class="cardTitle" dir="auto">${esc(title)}</strong>
    <div class="cardNote">
      ${status ? `<span class="cardStatus cut" data-tone="${status.tone}">${esc(status.label)}</span>` : ''}
      ${!status || child ? `<span class="cut">${esc(caption)}</span>` : ''}
      ${change ? `<span class="cardUpdate cut">${esc(change)}</span>` : ''}
    </div>
  </div>`;
}
