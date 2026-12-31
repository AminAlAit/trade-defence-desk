// The script of the desk page. Python sends the data, this file draws page.html with it and
// remembers what the visitor opened. Values go in as plain text, never as HTML.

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
  dots: 'M3.5 8h.01M8 8h.01M12.5 8h.01',
  stop: 'M8 2.5v7M8 13.2v.01',
  equal: 'M2.5 5.2h11M2.5 10.8h11',
  nothing: 'M0 0',
};
SHAPE.none = SHAPE.reg;
const KIND = {
  agree: { chip: 'Python and AI agree', chipCls: 'chip agree', icon: 'equal' },
  person: { chip: 'Needs a person', chipCls: 'chip person', icon: 'person' },
  reg: { chip: 'Registered, no rate yet', chipCls: 'chip reg', icon: 'reg' },
  none: { chip: 'No rate in this act', chipCls: 'chip reg', icon: 'none' },
};
const PILES = [
  { n: 1, icon: 'agree', cls: 'crate agree', pileCls: 'pile', label: '1 accepted and right' },
  { n: 2, icon: 'wrong', cls: 'crate wrong', pileCls: 'pile', label: '2 accepted, but wrong' },
  { n: 16, icon: 'person', cls: 'crate person', pileCls: 'pile crowd', label: '16 went to a person' },
];
const PAGES = { about: 'About', built: "How it's built" }; // the pages next to the examples
const FIRST = 5; // acts in the list before "Show all"
const SLOW = 20000; // ... until the window says that the AI models are slow
const LONGEST = 110000; // milliseconds until the saved read shows if Python stays silent
const SVG = 'http://www.w3.org/2000/svg';
// Streamlit's page around the app, if there is one and it is on the same site.
const OUTER = (() => {
  try { return parent !== window && parent.history.state !== undefined ? parent : null; } catch { return null; }
})();
// Online the steps go into the history of the page around the app. The frame's own steps are gone
// when that page is loaded again, and Back would do nothing.
const TOP = OUTER || window;
const mine = () => (TOP.history.state && TOP.history.state.desk) || {};

// ---------------------------------------------------------------- the template
// {{ name }} is a value, <when test> shows a part, <each of as> repeats one, <icon> draws one.
// The parser moves unknown tags out of a table, so table tags are written x-table, x-tr, ...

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

// ---------------------------------------------------------------- the page

const lex = (celex) => `https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:${celex}`;
// the acts of the examples are all regulations
const regulation = (act) => { const [year, n] = act.split('/'); return lex(`3${year}R${n.padStart(4, '0')}`); };
// The act in the reading window and the page behind it. A restart of the server loads the page anew,
// then its window opens again with the saved read. Some browsers block this memory; then the window
// stays shut.
function remember(what) { try { sessionStorage.setItem('deskRead', what); } catch { /* blocked */ } }
function remembered() { try { return sessionStorage.getItem('deskRead') || ''; } catch { return ''; } }
const anchor = (act) => 'act-' + act.replace('/', '-');

// The small container: doors shut until both reads are in, open only when both have a result.
function doors(kind, done, stopped) {
  const over = done >= 5, bad = kind === 'person';
  const sign = (at, no) => (done > at ? (no ? 'stop' : 'agree') : done === at ? 'dots' : 'nothing');
  return {
    cls: 'box ' + (over ? kind : 'idle'),
    pyDoor: 'door' + (!over || stopped ? ' shut' : ''),
    aiDoor: 'door r' + (over && (stopped || !bad) ? '' : ' shut'),
    pyIcon: sign(1, stopped),
    aiIcon: sign(2, over && bad && !stopped),
    icon: over ? { agree: 'equal', reg: 'reg', person: 'person' }[kind] : 'nothing',
  };
}

class Desk {
  constructor(root) {
    this.root = root;
    this.box = root.querySelector('#app');
    this.template = root.querySelector('#page').content;
    this.scroller = document.querySelector('[data-testid="stMain"]') || document.scrollingElement;
    this.open = { act: '', all: false, example: '', watching: false, pick: '2656', token: '', older: '', saved: false, named: '' };
    this.shown = null;
    this.panelRef = (el) => { this.panel = el; };
    this.headRef = (el) => el.focus({ preventScroll: true });
    this.endRef = (el) => { this.end = el; };
    this.noteRef = (el) => { this.note = el; };
    this.listen();
  }

  set(changes) { Object.assign(this.open, changes); this.draw(); }

  // ------------------------------------------------ places and the Back button

  // Where the visitor is: '#example-2656', '#about', '#built', a part of the first page, or ''. On a
  // laptop this is the end of the address. Online every "#" makes Streamlit's page around the app add
  // a step of its own, so there each step keeps the place in its state, and the visitor sees it as
  // ?show=example-2656.
  place() {
    const { place } = mine();
    return place == null ? location.hash : place;
  }

  // One step in the history. What Streamlit keeps in it stays.
  write(how, state, place) {
    const desk = OUTER ? { ...state, place } : state;
    TOP.history[how]({ ...TOP.history.state, desk }, '', OUTER ? this.address(place) : place || '#');
  }

  address(place) {
    const { pathname, search } = TOP.location, query = new URLSearchParams(search);
    query.delete('show');
    if (place) query.set('show', place.slice(1));
    return pathname + (`${query}` && '?' + query);
  }

  // Streamlit's page writes an address of its own after a lost connection.
  tell() {
    const { pathname, search, hash } = TOP.location;
    if (OUTER && this.address(this.place()) !== pathname + search + hash) this.write('replaceState', mine(), this.place());
  }

  // The place in the address that was opened. A link with "#" from elsewhere works too.
  opened() {
    const { hash, search } = OUTER.location, show = new URLSearchParams(search).get('show');
    return hash || (show ? '#' + show : '');
  }

  // '' is the first page, 'about' or 'built' one of PAGES, and a number one of the examples
  at() {
    const place = this.place();
    const id = (place.match(/^#example-(\d+)$/) || ['', ''])[1] || place.slice(1);
    return Object.hasOwn(PAGES, id) || this.has(id) ? id : '';
  }

  has(id) { return Object.hasOwn(this.data.examples, id); }

  buttons() { return [...this.root.querySelectorAll('#app a, #app button')]; }

  focus(el) {
    const h1 = this.root.querySelector('h1');
    h1.tabIndex = -1;
    (el || h1).focus({ preventScroll: true });
  }

  // Before a step forward: the place and the button to come back to.
  leave() {
    this.keep(this.scroller.scrollTop);
    const deskFocus = this.buttons().indexOf(this.pressed);
    this.write('replaceState', { ...mine(), deskFocus }, this.place());
  }

  keep(top) {
    clearTimeout(this.later);
    TOP.history.replaceState({ ...TOP.history.state, desk: { ...mine(), deskTop: top } }, '');
  }

  // The reading window has an entry of its own in the browser's history. A page that is opened from
  // the window takes its place.
  push(place, state) {
    this.write(mine().deskWindow ? 'replaceState' : 'pushState', state, place);
  }

  jump(id) {
    const el = this.root.getElementById(id);
    if (el) el.scrollIntoView(); else this.scroller.scrollTop = 0;
    return el;
  }

  listen() {
    const stop = new AbortController(), { signal } = stop;
    this.stop = () => { stop.abort(); clearTimeout(this.later); clearTimeout(this.next); this.lock(false); };
    history.scrollRestoration = 'manual';
    TOP.addEventListener('popstate', () => {
      clearTimeout(this.later);
      this.tell();
      if (this.closing) { this.closing = false; return; }
      const { deskTop, deskFocus, deskWindow = false } = mine();
      this.back = true;
      this.set({ example: this.at(), watching: deskWindow });
      if (deskWindow) this.older('saved');
      this.back = false;
      if (deskTop != null) this.scroller.scrollTop = deskTop; else this.jump(this.place().slice(1));
      if (!deskWindow) this.focus(this.buttons()[deskFocus]);
    }, { signal });
    addEventListener('desk-read', () => {
      const sent = this.sent();
      this.draw();
      if (sent && !this.next && sent.run.done < 5 && !sent.run.failed) this.look();
    }, { signal });
    document.addEventListener('keydown', (e) => { if (this.open.watching) this.keys(e); }, { signal, capture: true });
    this.box.addEventListener('click', (e) => { this.pressed = e.target.closest('a, button'); }, { signal, capture: true });
    this.scroller.addEventListener('scroll', () => {
      clearTimeout(this.later);
      this.later = setTimeout(() => this.keep(this.scroller.scrollTop), 120);
    }, { signal, passive: true });
    this.box.addEventListener('click', (e) => {
      const link = e.target.closest('a[href^="#"]');
      if (!link) return;
      e.preventDefault();
      if (Object.hasOwn(PAGES, link.hash.slice(1))) { this.show(link.hash.slice(1)); return; }
      this.leave();
      this.push(link.getAttribute('href'), {});
      const head = this.jump(link.getAttribute('href').slice(1)).querySelector('h2');
      head.tabIndex = -1;
      head.focus({ preventScroll: true });
      this.keep(this.scroller.scrollTop);
    }, { signal });
    this.box.addEventListener('mousedown', (e) => {
      if (!e.target.classList.contains('over')) return;
      e.preventDefault();
      if (e.detail < 2) this.shut(); // the second half of a double click opened the window
    }, { signal });
  }

  // ------------------------------------------------ what buttons do

  show(id) {
    if (id === this.open.example && this.open.watching) this.shut();
    this.set({ example: id, watching: false });
    this.scroller.scrollTop = 0;
    this.focus();
  }

  home() { this.show(''); }

  read(id) {
    this.before = null;
    this.start({ pick: id, older: '', saved: false });
  }

  // A result from before: the saved one or one of the last few. Until it is here, the result on
  // the screen stays. While a read runs there is none, so the saved one shows at once in short.
  older(id) {
    const sent = this.sent();
    if (sent && sent.run.done >= 5) this.before = sent;
    this.start({ older: id, saved: id === 'saved' });
  }

  start(changes) {
    const token = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    if (!changes.older) this.root.querySelectorAll('.panel details').forEach((d) => { d.open = false; });
    this.begun = Date.now();
    this.set({ watching: true, token, ...changes });
    this.look();
  }

  // The read this visitor asked for, as far as Python has sent it.
  sent() {
    const live = window.deskRead;
    return live && live.token === this.open.token ? live : null;
  }

  // Asks Python every second until this read is over. A question that gets lost does no harm.
  look() {
    clearTimeout(this.next);
    this.next = 0;
    const S = this.open, sent = this.sent();
    if (!S.watching || (sent && (sent.run.done >= 5 || sent.run.failed))) return;
    if (Date.now() - this.begun > LONGEST) { this.set({ saved: true }); return; }
    // the checks of the page set deskSaved, so that they cost no new read
    this.ask({ id: S.pick, token: S.token, run: S.older || window.deskSaved || '' });
    this.draw(); // the seconds
    this.next = setTimeout(() => this.look(), 1000);
  }

  watch(id) {
    this.opener = this.pressed;
    this.leave();
    this.write('pushState', { deskTop: this.scroller.scrollTop, deskWindow: true }, this.place());
    this.read(id);
  }

  shut() {
    this.set({ watching: false });
    if (mine().deskWindow) { this.closing = true; TOP.history.back(); }
    this.focus(this.opener && this.opener.isConnected ? this.opener : null);
  }

  keys(e) {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); this.shut(); return; }
    if (e.key !== 'Tab') return;
    const all = this.panel.querySelectorAll('button'), first = all[0], last = all[all.length - 1];
    const at = this.root.activeElement, out = !at || !this.panel.contains(at);
    if (e.shiftKey && (out || at === first || at.id === 'watch-h')) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (out || at === last)) { e.preventDefault(); first.focus(); }
  }

  lead(act) {
    this.leave();
    this.push(this.place(), {});
    this.set({ act, all: this.open.all || this.data.acts.findIndex((a) => a.act === act) >= FIRST });
    const row = this.root.getElementById(anchor(act));
    row.querySelector('button').focus({ preventScroll: true });
    row.scrollIntoView();
    this.keep(this.scroller.scrollTop);
  }

  all(all) {
    this.set({ all });
    if (!all) { this.pressed.scrollIntoView({ block: 'nearest' }); return; }
    const next = this.data.acts[FIRST];
    if (next) this.root.getElementById(anchor(next.act)).querySelector('button').focus({ preventScroll: true });
  }

  // ------------------------------------------------ what the template shows

  watchView() {
    const S = this.open, example = this.data.examples[S.pick], sent = this.sent();
    const waiting = { done: 0, steps: example.run.steps.map(({ name }) => ({ name })) };
    const old = !sent && (!S.saved || Date.now() - this.begun < 3000) ? this.before : null;
    const got = sent && !sent.run.failed && (sent.run.done >= 5 || !S.saved) ? sent.run : old && old.run;
    const run = got || (S.saved || sent ? example.run : waiting), over = run.done >= 5;
    let note = 'Reading now. This can take up to 90 seconds.';
    if (run.done === 2 && !run.heard && Date.now() - this.begun > SLOW) {
      note = 'The free AI models are slow right now. You can wait, or look at the saved result.';
    }
    if (sent && sent.run.failed) note = `${sent.run.failed} This is the saved result of ${example.readOn}.`;
    else if (sent && sent.full && !S.older) note = `You have started 5 new reads, so this is the saved result of ${example.readOn}.`;
    else if (run.id === 'saved') note = `This is the saved result of ${example.readOn}.`;
    else if (run.saved) note = `No new result: ${run.why}. The AI's part is from the saved result of ${example.readOn}.`;
    else if (over) note = `Read ${S.older ? 'on ' + run.at : 'just now'}, in ${run.secs} seconds.`;
    const steps = run.steps.map((s, i) => this.stepView(s, i, run));
    // for screen readers: one sentence for each step
    const quotes = over && run.steps[3].end === 'warn' ? `${run.steps[3].said}. ` : '';
    const status = over ? `${run.steps[4].said} ${quotes}${note}` : `Step ${run.done + 1} of 5: ${run.steps[run.done].name}`;
    const line = (r, at) => ({
      at, how: `${r.model}, ${r.secs} s`, ...KIND[r.kind], on: r.id === run.id, go: () => this.older(r.id),
    });
    const past = [...(sent || old || { past: [] }).past.map((r) => line(r, r.at)), line(example.run, example.run.at)];
    const goOn = S.example === S.pick ? 'Close' : 'Open the full example', saved = run.id === 'saved' || run.saved;
    return { note, steps, over, reading: !over, status, past, hasPast: over && past.length > 1, goOn, saved };
  }

  stepView(s, i, run) {
    const over = run.done >= 5, now = i === run.done && !over, done = i < run.done, more = done ? s.more : null;
    const ai = now && i === 2, heard = ai && run.heard;
    const far = heard ? `${heard.writing ? 'Writing its answer' : 'Thinking'}: ${heard.letters.toLocaleString('en')} letters so far` : 'Waiting for the AI model';
    return {
      h: s.name, d: done ? s.said : ai ? far : now ? 'Working' : '',
      t: done ? s.took : ai ? `${Math.floor((Date.now() - this.begun) / 1000)} s` : '',
      cls: done ? s.end : now ? 'busy' : 'wait', mark: done ? (s.end === 'warn' ? '!' : '✓') : i + 1,
      heard: heard ? heard.tail : '', plain: !more,
      more: more && {
        facts: more.facts.map(([k, v]) => ({ k, v })), hasFacts: more.facts.length > 0,
        head: more.head, hasRows: more.rows.length > 0, cls: `rt c${more.head.length}`, about: `${s.name}: the table`,
        rows: more.rows.map((r) => r.map((x, c) => ({ x, cls: c === 0 ? '' : c < 3 ? 'r' : x === 'Same' ? 'ok' : 'no' }))),
        quotes: more.quotes.map((q) => ({ ...q, cls: q.ok ? '' : 'bad', icon: q.ok ? 'agree' : 'wrong' })), hasQuotes: more.quotes.length > 0,
        raw: more.raw, link: more.link && regulation(more.link),
      },
    };
  }

  exampleView(id) {
    const e = this.data.examples[id], real = this.data.real, name = real ? e.who : e.who[0].toLowerCase() + e.who.slice(1);
    return {
      ...e, ...KIND[e.kind], link: regulation(e.act), whoLow: name, hasEur: !!e.eur, noEur: !e.eur,
      strCls: e.striped === '0%' ? '' : 'str', hasTable: e.table.length > 0, open: () => this.show(id),
      madeUp: real ? `Importer: ${name}, with made-up purchases.` : `Made-up importer: ${name}.`,
      table: e.table.map(([n, r]) => ({ n, r })), watchName: e.watch || 'Watch the app read this act',
      lines: e.lines.map(([g, w, v, r, x]) => ({
        g, w, c: `${x || v} euros`, v: e.eur ? `${r} of ${v} euros` : 'bought in 2025',
      })),
      quotes: e.quotes.map(([a, m, b, p]) => ({ a, m, b, p })),
      moves: e.moves.map(([x, t, a], i) => ({ x, t, a, link: regulation(a), cls: i === e.moves.length - 1 ? 'now' : '' })),
      doors: doors(e.kind, 5, e.kind === 'person'), watch: () => this.watch(id),
    };
  }

  view() {
    const S = this.open, D = this.data;
    const acts = Object.fromEntries(D.acts.map((a) => [a.act, a]));
    const box = (n, day) => {
      const a = acts[n], kind = KIND[a.kind], name = a.goods.split(',')[0], long = `${name}, act ${n.split('/')[1]}`;
      const label = `${day}: ${a.goods}${a.from ? ', from ' + a.from : ''}. ${kind.chip}`;
      const twin = D.acts.some((b) => b !== a && b.goods === a.goods) && long.length < 29; // two lines
      return {
        name: twin ? long : name, cls: 'crate ' + a.kind, icon: kind.icon, open: S.act === n,
        label, go: () => this.lead(n),
        name_it: (e) => { if (e.target.matches(':focus-visible')) this.set({ named: label }); },
        unname: () => { if (S.named === label) this.set({ named: '' }); },
      };
    };
    const paper = this.exampleView('2656'), tyres = this.exampleView('2650');
    const [a, m] = D.examples['2656'].quotes[0], rate = D.examples['2656'].table[0][1];
    const pairs = [...rate].map((x, i) => ({
      py: x, ai: x, cls: /\d/.test(x) ? 'pair d' : 'pair s', delay: `${80 + 100 * i}ms`,
    }));
    const w = this.watchView();
    return {
      page: D, ground: S.named || D.ground, isHome: !S.example, isAbout: S.example === 'about', isBuilt: S.example === 'built', isCase: !!D.examples[S.example],
      k: D.examples[S.example] ? this.exampleView(S.example) : null,
      goHome: () => this.home(),
      hero: { ...paper, a: a.trim(), m, py: rate, ai: rate, pairs },
      refused: { goods: tyres.goods, chip: tyres.chip, open: () => this.show('2650') },
      legend: D.legend.map((l) => ({ text: l.text, icon: KIND[l.kind].icon, cls: 'mini crate ' + l.kind })),
      bays: D.bays.map((bay) => ({
        ...bay, crates: bay.acts.map((n) => box(n, bay.day + (bay.month || ''))),
        all: () => { this.set({ all: true }); this.jump('found'); },
      })),
      rows: (S.all ? D.acts : D.acts.slice(0, FIRST)).map((r) => ({
        ...r, ...KIND[r.kind], open: S.act === r.act, arrCls: S.act === r.act ? 'arr up' : 'arr', link: lex(r.celex),
        origin: r.from ? 'from ' + r.from : '', anchor: anchor(r.act),
        toggle: () => this.set({ act: S.act === r.act ? '' : r.act }),
        hasCase: !!r.example, openCase: () => this.show(r.example), diary: r.diary.map(([t, x]) => ({ t, x })),
        facts: r.facts.map(([k, v]) => ({ k, v })), hasFacts: r.facts.length > 0,
        table: r.table.map(([n, r, c]) => ({ n, r, c })), hasTable: r.table.length > 0, noTable: !r.table.length,
        tableHead: r.kind === 'agree' ? 'Rates in this act' : 'Rates Python read, not compared',
      })),
      all: S.all, allLabel: S.all ? 'Show fewer' : `Show all ${D.acts.length}`, toggleAll: () => this.all(!S.all),
      accepted: ['2656', '2393', '2311'].map((id) => this.exampleView(id)),
      others: ['2647', '2650'].map((id) => this.exampleView(id)),
      piles: PILES.map((p) => ({ ...p, items: Array.from({ length: p.n }) })),
      watching: S.watching, covered: S.watching ? '' : null, w, steps: w.steps,
      panelRef: this.panelRef, headRef: this.headRef, endRef: this.endRef, noteRef: this.noteRef,
      openWatch: () => this.watch('2656'), closeWatch: () => this.shut(),
      again: () => this.read(S.pick), skip: () => this.older('saved'), openResult: () => (S.example === S.pick ? this.shut() : this.show(S.pick)),
      picks: ['2656', '2647', '2650'].map((id) => ({
        label: D.examples[id].pick, on: S.pick === id, go: () => this.read(id),
      })),
    };
  }

  // ------------------------------------------------ drawing

  lock(on) {
    const el = this.scroller, bar = el.offsetWidth - el.clientWidth;
    if (on === !!this.locked) return;
    this.locked = on;
    el.style.overflow = on ? 'hidden' : '';
    el.style.paddingRight = on && bar ? `${bar}px` : '';
  }

  draw() {
    const S = this.open, first = this.shown === null, refs = [];
    if (first) {
      if (OUTER && !('place' in mine())) this.write('replaceState', mine(), this.opened());
      S.example = this.at();
      const [id, behind = ''] = remembered().split('#');
      if (this.has(id) && '#' + behind === (this.place() || '#')) { Object.assign(S, { pick: id, watching: true, saved: true }); setTimeout(() => this.older('saved')); }
    }
    this.tell(); // after a lost connection the first address is back
    remember(S.watching ? S.pick + this.place() : '');
    if (!first && !this.back && !mine().deskWindow && S.example !== this.shown) this.leave();
    const now = document.createElement('div'), view = this.view();
    this.template.childNodes.forEach((c) => build(c, view, now, '', refs));
    const had = this.root.activeElement;
    patch(this.box, now);
    refs.forEach(([el, ref]) => el.isConnected && ref(el));
    this.lock(S.watching);
    if (S.watching) this.follow(had, view.w);
    const D = this.data, name = PAGES[S.example] || (S.example && D.examples[S.example].goods);
    document.title = (name ? `${name} | ` : '') + 'Trade Defence Desk';
    if (S.example !== this.shown) {
      this.shown = S.example;
      if (this.back) return;
      if (first) {
        const { deskTop } = mine();
        if (deskTop != null) this.scroller.scrollTop = deskTop; else this.jump(this.place().slice(1));
        return;
      }
      this.push(PAGES[S.example] ? '#' + S.example : S.example ? '#example-' + S.example : '', { deskTop: 0 });
    }
  }

  // In the window: a pressed button that is gone hands the focus to the next one, and the end of a
  // read comes into view. For a saved result that is the line that says so.
  follow(had, { over, saved }) {
    if (had && !had.isConnected) this.end.querySelector('button').focus({ preventScroll: true });
    if (over && !this.ended) (saved ? this.note : this.end).scrollIntoView({ block: 'nearest' });
    this.ended = over;
  }
}

const desks = new WeakMap();

export default function ({ parentElement, data, setTriggerValue }) {
  let desk = desks.get(parentElement);
  if (!desk) {
    desk = new Desk(parentElement);
    desks.set(parentElement, desk);
  }
  desk.data = data;
  desk.ask = (what) => setTriggerValue('read', what);
  desk.draw();
  return () => { desk.stop(); desks.delete(parentElement); };
}
