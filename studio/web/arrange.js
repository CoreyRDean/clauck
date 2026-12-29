'use strict';
// All coordinates are in canvas units. The editor owns the undo transaction.
const Arrange = (() => {
  const column = 320, lane = 176, left = 60, top = 160;
  const clamp = value => Math.max(-100000, Math.min(100000, Math.round(value)));

  function initial({nodes}, kind, selection) {
    if (!nodes.length) return {x:left, y:top};
    const selected = nodes.find(n => n.id === selection);
    const input = kind === 'input';
    const anchor = input
      ? (selected && selected.kind !== 'input' ? selected :
         nodes.find(n => n.kind === 'cycle' || n.kind === 'repeat') ||
         nodes.find(n => n.kind !== 'input'))
      : selected || nodes[nodes.length - 1];
    const x = clamp(anchor ? anchor.x + (input ? -column : column) : nodes[0].x);
    const base = clamp((anchor || nodes[0]).y);
    // Alternate above and below the target. One occupied card blocks at most
    // two lanes. Keep positions inside the graph's coordinate limits.
    for (let i = 0; i <= 2 * nodes.length; i++) {
      for (const y of [base + lane*i, base - lane*i]) {
        if (Math.abs(y) <= 100000 &&
            !nodes.some(n => Math.abs(x - n.x) < 232 && Math.abs(y - n.y) < 142))
          return {x,y};
      }
    }
    throw Error('No free lane for this step.');
  }

  // Order a column by its neighbors. Fit the desired centers to the available
  // height, pooling adjacent groups whenever their cards would overlap.
  function align(cards, side, height) {
    for (const card of cards) {
      const neighbors = card[side];
      card.goal = neighbors.size
        ? [...neighbors].sort((a,b) => a.order - b.order).reduce((sum,n) => sum + n.row, 0) / neighbors.size
        : card.row;
    }
    cards.sort((a,b) => a.goal - b.goal || a.order - b.order);
    const groups = [];
    cards.forEach((card,i) => {
      const group = {sum:card.goal - i, count:1};
      while (groups.length) {
        const prev = groups[groups.length - 1];
        if (prev.sum / prev.count <= group.sum / group.count) break;
        group.sum += prev.sum;
        group.count += prev.count;
        groups.pop();
      }
      groups.push(group);
    });
    let i = 0;
    for (const group of groups) {
      const offset = Math.max(0, Math.min(height - cards.length, group.sum / group.count));
      for (let j = 0; j < group.count; j++, i++) cards[i].row = i + offset;
    }
  }

  function pipeline(cards, positions, y) {
    const layers = [];
    const remaining = new Set(cards);
    while (remaining.size) {
      const ready = [...remaining].filter(n => ![...n.parents].some(p => remaining.has(p)));
      // Circular drafts have no valid dependency order. Break the tie locally
      // and leave the graph and its validation errors intact.
      if (!ready.length) ready.push(remaining.values().next().value);
      layers.push(ready);
      for (const n of ready) remaining.delete(n);
    }
    const height = Math.max(...layers.map(layer => layer.length));
    for (const layer of layers)
      layer.forEach((n,i) => n.row = i + (height - layer.length) / 2);
    for (let pass = 0; pass < 3; pass++) {
      for (const layer of layers) align(layer,'parents',height);
      for (let i = layers.length - 1; i >= 0; i--) align(layers[i],'children',height);
    }
    layers.forEach((layer,i) => {
      for (const n of layer) positions.set(n.id, {x:left + i*column, y:y + Math.round(lane*n.row)});
    });
    return y + height*lane + 48;
  }

  function layout({nodes, edges}) {
    const positions = new Map();
    const cards = new Map(nodes.map(({id,kind},order) =>
      [id, {id, kind, order, parents:new Set(), children:new Set()}]));
    for (const {from,to} of edges) {
      const a = cards.get(from), b = cards.get(to);
      if (!a || !b) continue;
      a.children.add(b);
      b.parents.add(a);
    }
    let y = top;
    const visited = new Set(), loose = [];
    for (const seed of cards.values()) {
      if (visited.has(seed)) continue;
      if (!seed.parents.size && !seed.children.size) {
        loose.push(seed);
        continue;
      }
      const component = new Set([seed]);
      for (const n of component) {
        visited.add(n);
        for (const p of n.parents) component.add(p);
        for (const c of n.children) component.add(c);
      }
      y = pipeline([...component].sort((a,b) => a.order - b.order), positions, y);
    }
    // Leave unwired drafts compact, with inputs first in reading order.
    const inputs = loose.filter(n => n.kind === 'input');
    const steps = loose.filter(n => n.kind !== 'input');
    const rows = Math.max(1, Math.round(Math.sqrt(loose.length)));
    function place(group, x) {
      if (!group.length) return x;
      const width = Math.ceil(group.length / rows);
      group.forEach((n,i) => positions.set(n.id,
        {x:x + i%width*column, y:y + Math.floor(i/width)*lane}));
      return x + width*column;
    }
    place(steps, place(inputs, left));
    return positions;
  }
  return {layout, initial};
})();
