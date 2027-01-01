'use strict';

// Geometry lives for one draw. It never becomes part of a saved graph or undo entry.
function wireRouter(nodes) {
  const grids = new Map();

  function clear(x1, y1, x2, y2, pad, skipA, skipB) {
    const left = Math.min(x1,x2)-pad, right = Math.max(x1,x2)+pad;
    const top = Math.min(y1,y2)-pad, bottom = Math.max(y1,y2)+pad;
    return !nodes.some(n => n !== skipA && n !== skipB &&
      left < n.x+208 && right > n.x && top < n.y+118 && bottom > n.y);
  }

  return function route(a,b,offset=0,peers=1) {
    const x = a.x+208, y = a.y+59, end = b.x, to = b.y+59;
    const mid = (x+end)/2, level = (y+to)/2+offset;
    // The control points of the original curves fit inside this rectangle.
    if (end-x >= 32 && clear(x,Math.min(y,to,level),end,Math.max(y,to,level),8,a,b)) {
      const gap = Math.min(40,(end-x)*.36);
      const d = offset
        ? `M${x} ${y} C${x+gap} ${y} ${mid-gap/2} ${level} ${mid} ${level} S${end-gap} ${to} ${end} ${to}`
        : curve(a,end,to);
      const slope = offset ? 0 : Math.atan2(to-y,end-x-Math.max(32,(end-x)*.46));
      return {d, arrow:chevron(mid,level,slope), x:mid, y:level-8, width:end-x-4};
    }
    const start = [x,y], finish = [end,to];
    if (end > x && y === to && clear(x,y,end,to,0,a,b))
      return rounded([start,finish],0);

    // Prefer one horizontal channel. Tight manual layouts can require a
    // smaller clearance, or a maze route around staggered rows of cards.
    for (const pad of [16,8,2,0.25]) {
      const left = x+pad, right = end-pad;
      if (!clear(x,y,left,y,pad,a) || !clear(right,to,end,to,pad,b)) continue;
      const lanes = [];
      if (Math.abs(to-y) > 118+2*pad) lanes.push(level);
      const above = Math.min(y,to)-59-pad, below = Math.max(y,to)+59+pad;
      if (offset) {
        const extra = Math.max(0,Math.abs(offset)-(peers%2?0:Math.min(29,150/peers)));
        lanes.push(offset < 0 ? above-extra : below+extra);
      }
      if (to !== y) lanes.push(y+Math.sign(to-y)*75,to-Math.sign(to-y)*75);
      lanes.push(above,below);
      for (const h of lanes) {
        const margin = Math.min(8,pad);
        if (clear(left,y,left,h,margin) && clear(left,h,right,h,margin) && clear(right,h,right,to,margin))
          return rounded([start,[left,y],[left,h],[right,h],[right,to],finish],margin);
      }
      if (!grids.has(pad)) grids.set(pad,channelGrid(nodes,pad));
      const path = grids.get(pad)(left,y,right,to);
      if (path) return rounded([start,...path,finish],pad);
    }
    // A manually overlapped card can cover a socket entirely.
    return {d:curve(a,end,to), arrow:'', x:mid, y:level-8, width:0};
  };
}

function chevron(x,y,angle) {
  const dx = Math.cos(angle), dy = Math.sin(angle);
  return `M${x-4*dx+5*dy} ${y-4*dy-5*dx} L${x+3*dx} ${y+3*dy} L${x-4*dx-5*dy} ${y-4*dy+5*dx}`;
}

function rounded(points,pad) {
  const p = [];
  for (const [x,y] of points) {
    const a = p.at(-2), b = p.at(-1);
    if (b && b[0] === x && b[1] === y) continue;
    if (a && ((a[0] === x && b[0] === x) || (a[1] === y && b[1] === y))) p.pop();
    p.push([x,y]);
  }
  let d = 'M'+p[0].join(' '), arrow = '', longest = 0, width = 0;
  let tx = p[0][0], ty = p[0][1];
  for (let i=1; i<p.length; i++) {
    const [x,y] = p[i], dx = x-p[i-1][0], dy = y-p[i-1][1];
    const length = Math.abs(dx)+Math.abs(dy);
    if (length > longest && length >= 28) {
      longest = length;
      arrow = chevron(x-dx/2,y-dy/2,Math.atan2(dy,dx));
    }
    if (Math.abs(dx) > width) {
      width = Math.abs(dx);
      tx = x-dx/2;
      ty = y-8;
    }
    if (i === p.length-1) { d += ` L${x} ${y}`; break; }
    const [nx,ny] = p[i+1];
    const r = Math.min(12,pad,length/2,(Math.abs(nx-x)+Math.abs(ny-y))/2);
    d += ` L${x-r*Math.sign(dx)} ${y-r*Math.sign(dy)} Q${x} ${y} ${x+r*Math.sign(nx-x)} ${y+r*Math.sign(ny-y)}`;
  }
  return {d,arrow,x:tx,y:ty,width:width-20};
}

// Only card boundaries and port heights can require a change of direction.
// Store blocked grid edges, not just vertices, so a single step cannot skip a card.
function channelGrid(nodes,pad) {
  const sorted = values => [...new Set(values)].sort((a,b)=>a-b);
  const xs = sorted(nodes.flatMap(n=>[n.x-pad,n.x+208+pad]));
  const ys = sorted(nodes.flatMap(n=>[n.y-pad,n.y+59,n.y+118+pad]));
  const w = xs.length, size = w*ys.length;
  const blocked = new Uint8Array(size);
  for (const n of nodes) {
    const l = xs.indexOf(n.x-pad), r = xs.indexOf(n.x+208+pad);
    const t = ys.indexOf(n.y-pad), b = ys.indexOf(n.y+118+pad);
    for (let j=t+1;j<b;j++) for (let i=l;i<r;i++) blocked[j*w+i] |= 1;
    for (let j=t;j<b;j++) for (let i=l+1;i<r;i++) blocked[j*w+i] |= 2;
  }
  const prev = new Int32Array(size), queue = new Int32Array(size);
  return (x,y,end,to) => {
    const start = ys.indexOf(y)*w+xs.indexOf(x), goal = ys.indexOf(to)*w+xs.indexOf(end);
    prev.fill(-1);
    prev[start] = queue[0] = start;
    let tail = 1;
    for (let head=0;head<tail && prev[goal]===-1;head++) {
      const k = queue[head], col = k%w;
      if (col && !(blocked[k-1]&1) && prev[k-1]===-1) { prev[k-1]=k; queue[tail++]=k-1; }
      if (col+1<w && !(blocked[k]&1) && prev[k+1]===-1) { prev[k+1]=k; queue[tail++]=k+1; }
      if (k>=w && !(blocked[k-w]&2) && prev[k-w]===-1) { prev[k-w]=k; queue[tail++]=k-w; }
      if (k+w<size && !(blocked[k]&2) && prev[k+w]===-1) { prev[k+w]=k; queue[tail++]=k+w; }
    }
    if (prev[goal]===-1) return null;
    const path = [];
    for (let k=goal;;k=prev[k]) {
      path.push([xs[k%w],ys[Math.floor(k/w)]]);
      if (k===start) return path.reverse();
    }
  };
}
