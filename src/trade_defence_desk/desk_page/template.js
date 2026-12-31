// The small template engine of the desk page. page.js uses it to draw page.html.
// {{ name }} is a value, <when test> shows a part, <each of as> repeats one, <icon> draws one.
// The parser moves unknown tags out of a table, so table tags are written x-table, x-tr, ...

const SVG = 'http://www.w3.org/2000/svg';
const SHAPE = {
  agree: 'M3 8.5l3.2 3L13 4.5',
  person: 'M8 7.6a2.5 2.5 0 1 0 0-5a2.5 2.5 0 0 0 0 5zM3 13.6c.6-2.7 2.5-4 5-4s4.4 1.3 5 4',
  reg: 'M8 2.2a5.8 5.8 0 1 0 0 11.6a5.8 5.8 0 0 0 0-11.6zM8 5v3.2l2.1 1.3',
  wrong: 'M4 4l8 8M12 4l-8 8',
  next: 'M6 3.5l4.5 4.5L6 12.5',
  back: 'M10 3L5 8l5 5',
  down: 'M3.5 6l4.5 4.5L12.5 6',
  close: 'M3.5 3.5l9 9M12.5 3.5l-9 9',
  play: 'M4 2.5v11l9-5.5z',
  stop: 'M8 2.5v7M8 13.2v.01',
  equal: 'M2.5 5.2h11M2.5 10.8h11',
  nothing: 'M0 0',
};
SHAPE.none = SHAPE.reg;

const HOLE = /\{\{ (.+?) \}\}/g;
const WHOLE = /^\{\{ (.+?) \}\}$/;
const look = (scope, path) => path.split('.').reduce((o, k) => (o == null ? undefined : o[k]), scope);
const fill = (text, scope) => text.replace(HOLE, (_, path) => look(scope, path) ?? '');

function icon(node, scope) {
  const el = document.createElementNS(SVG, 'svg');
  const shape = fill(node.getAttribute('shape'), scope), size = node.getAttribute('size');
  const line = { fill: 'none', stroke: 'currentColor', 'stroke-width': node.getAttribute('line') || '2.2' };
  line['stroke-linecap'] = node.hasAttribute('square') ? 'square' : 'round';
  line['stroke-linejoin'] = 'round';
  const look = shape === 'play' ? { fill: 'currentColor' } : line;
  const all = { ...look, viewBox: '0 0 16 16', width: size, height: size, 'aria-hidden': 'true' };
  if (node.hasAttribute('class')) all.class = fill(node.getAttribute('class'), scope);
  for (const [name, value] of Object.entries(all)) el.setAttribute(name, value);
  el.appendChild(document.createElementNS(SVG, 'path')).setAttribute('d', SHAPE[shape]);
  return el;
}

// Every node remembers its place in the template, so the next drawing can find it again.
function build(node, scope, out, key, refs) {
  if (node.nodeType !== 1 && node.nodeType !== 3) return;
  const add = (el) => { el.from = node; el.key = key; out.append(el); };
  if (node.nodeType === 3) return add(document.createTextNode(fill(node.data, scope)));
  const tag = node.localName.replace(/^x-/, '');
  const inside = (sc, to, k) => node.childNodes.forEach((c) => build(c, sc, to, k, refs));
  if (tag === 'icon') return add(icon(node, scope));
  if (tag === 'when') return void (look(scope, node.getAttribute('test')) && inside(scope, out, key));
  if (tag === 'each') {
    const name = node.getAttribute('as');
    look(scope, node.getAttribute('of')).forEach((it, i) => inside({ ...scope, [name]: it }, out, `${key}.${i}`));
    return;
  }
  const el = document.createElement(tag);
  el.on = {};
  for (const { name, value } of node.attributes) {
    const whole = value.match(WHOLE), v = whole ? look(scope, whole[1]) : fill(value, scope);
    if (name.startsWith('on')) {
      el.on[name.slice(2)] = v;
      el.addEventListener(name.slice(2), (e) => el.on[e.type](e));
    } else if (name === 'ref') refs.push([el, v]);
    else if (v != null) el.setAttribute(name, v);
  }
  inside(scope, el, '');
  add(el);
}

// Changes only what is different, so focus stays and nothing moves twice.
function patch(was, now) {
  const old = [...was.childNodes], left = new Set(old);
  let at = was.firstChild;
  for (const n of [...now.childNodes]) {
    const o = old.find((x) => left.has(x) && x.from === n.from && x.key === n.key);
    if (!o) { was.insertBefore(n, at); continue; }
    left.delete(o);
    if (o === at) at = at.nextSibling; else was.insertBefore(o, at);
    if (o.nodeType === 3) { if (o.data !== n.data) o.data = n.data; continue; }
    // "open" on a fold belongs to the visitor
    for (const { name } of [...o.attributes]) if (!n.hasAttribute(name) && name !== 'open') o.removeAttribute(name);
    for (const { name, value } of n.attributes) if (o.getAttribute(name) !== value) o.setAttribute(name, value);
    o.on = n.on;
    patch(o, n);
  }
  left.forEach((x) => x.remove());
}

