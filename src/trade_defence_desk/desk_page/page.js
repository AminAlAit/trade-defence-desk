// The script of the desk page. Python sends the data, this file draws page.html with it and
// remembers what the visitor opened. Values go in as plain text, never as HTML.

const KIND = {
  agree: { chip: 'Python and AI agree', chipCls: 'chip agree', icon: 'equal' },
  person: { chip: 'Needs a person', chipCls: 'chip person', icon: 'person' },
  reg: { chip: 'Registered, no rate yet', chipCls: 'chip reg', icon: 'reg' },
  none: { chip: 'No rate in this act', chipCls: 'chip reg', icon: 'none' },
};
const PILES = [
  { is: 'right', icon: 'agree', cls: 'crate agree', pileCls: 'pile', label: 'accepted and right' },
  { is: 'wrong', icon: 'wrong', cls: 'crate wrong', pileCls: 'pile', label: 'accepted, but wrong' },
  { is: 'person', icon: 'person', cls: 'crate person', pileCls: 'pile crowd', label: 'went to a person' },
];
const PAGES = { about: 'About', built: "How it's built" }; // the pages next to the examples
const PARTS = ['found', 'examples', 'trust']; // the parts of the first page in the menu
const FIRST = 5; // acts in the list before "Show all"
const SLOW = 20000; // ... until the window says that the AI models are slow
const LONGEST = 110000; // milliseconds until the saved read shows if Python stays silent
const GAP = '\u00a0'; // between thousands, like in Python
// Streamlit's page around the app, if there is one and it is on the same site.
const OUTER = (() => {
  try { return parent !== window && parent.history.state !== undefined ? parent : null; } catch { return null; }
})();
// Online the steps go into the history of the page around the app. The frame's own steps are gone
// when that page is loaded again, and Back would do nothing.
const TOP = OUTER || window;
const mine = () => (TOP.history.state && TOP.history.state.desk) || {};

// ---------------------------------------------------------------- the page

const lex = (celex) => `https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:${celex}`;
// the acts of the examples are all regulations
const regulation = (act) => { const [year, n] = act.split('/'); return lex(`3${year}R${n.padStart(4, '0')}`); };
const anchor = (act) => 'act-' + act.replace('/', '-');

// The small container of an example: open when both found the same.
function doors(kind) {
  const bad = kind === 'person', shut = bad ? ' shut' : '';
  return { cls: `box ${kind}`, left: `door${shut}`, right: `door r${shut}`, sign: bad ? 'stop' : 'nothing', icon: KIND[kind].icon };
}

class Desk {
  constructor(root) {
    this.root = root;
    this.box = root.querySelector('#app');
    this.template = root.querySelector('#page').content;
    this.scroller = document.querySelector('[data-testid="stMain"]') || document.scrollingElement;
    this.open = { act: '', all: false, example: '', part: '', watching: false, pick: '2656', token: '', run: '', fresh: false, saved: false, named: '' };
    this.shown = null;
    this.panelRef = (el) => { this.panel = el; };
    this.headRef = (el) => el.focus({ preventScroll: true });
    this.endRef = (el) => { this.end = el; };
    this.noteRef = (el) => { this.line = el; };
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

  // An address of a page that does not exist shows the first page.
  lost() {
    const place = this.place().slice(1);
    return !!place && !this.at() && !PARTS.includes(place);
  }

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

  // Streamlit's frame and the font can arrive after the first drawing and move everything. So the
  // page goes to its place again, until the visitor does something.
  settle(go) {
    const again = new ResizeObserver(go), done = new AbortController();
    const end = () => { again.disconnect(); done.abort(); };
    go();
    again.observe(this.box);
    setTimeout(end, 5000);
    const options = { signal: done.signal, capture: true, passive: true };
    for (const what of ['wheel', 'touchmove', 'pointerdown', 'click', 'keydown']) window.addEventListener(what, end, options);
    TOP.addEventListener('popstate', end, options);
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
      const { deskTop, deskFocus, deskWindow } = mine();
      this.back = true;
      this.before = null;
      this.set({ example: this.at(), watching: !!deskWindow });
      if (deskWindow) this.start({ pick: deskWindow.act, run: deskWindow.run });
      this.back = false;
      if (deskTop != null) this.scroller.scrollTop = deskTop; else this.jump(this.place().slice(1));
      if (!deskWindow) this.focus(this.buttons()[deskFocus]);
    }, { signal });
    addEventListener('desk-read', () => {
      const sent = this.sent(), { deskWindow } = mine();
      if (sent) {
        if (sent.run.done < 5) { this.seen = sent.token; this.begun = Math.min(this.begun, Date.now() - 1000 * sent.run.secs); }
        // Forward and a reload come back to this result
        if (this.open.watching && deskWindow) this.note({ act: this.open.pick, run: sent.run.id });
      }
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
      const part = link.hash.slice(1);
      if (Object.hasOwn(PAGES, part)) { this.show(part); return; }
      if (this.open.example) this.show('', link.hash); else { this.leave(); this.push(link.hash, {}); }
      const head = this.jump(part).querySelector('h2');
      head.tabIndex = -1;
      head.focus({ preventScroll: true });
      this.keep(this.scroller.scrollTop);
    }, { signal });
    // Streamlit's own link for the keyboard
    document.addEventListener('click', (e) => {
      if (!e.target.closest('[data-testid="stSkipToContent"]')) return;
      e.preventDefault();
      e.stopPropagation();
      this.scroller.scrollTop = 0;
      this.focus();
    }, { signal, capture: true });
    // from here on the visitor scrolls the window, not the page
    for (const what of ['wheel', 'touchmove', 'click']) {
      this.box.addEventListener(what, (e) => {
        if (e.target.closest(what === 'click' ? '.panel summary' : '.panel')) this.touched = true;
      }, { signal, passive: true });
    }
    this.box.addEventListener('mousedown', (e) => {
      if (!e.target.classList.contains('over')) return;
      e.preventDefault();
      if (e.detail < 2) this.shut(); // the second half of a double click opened the window
    }, { signal });
  }

  // ------------------------------------------------ what buttons do

  show(id, part = '') {
    if (id === this.open.example && this.open.watching) this.shut();
    this.set({ example: id, part, watching: false });
    this.scroller.scrollTop = 0;
    this.focus();
  }

  home() { this.show(''); }

  // Shows the last read of this act the visitor asked for. If there is none, Python starts one.
  read(id) {
    this.before = null;
    this.start({ pick: id });
  }

  again() {
    this.before = null;
    this.start({ fresh: true });
  }

  // An earlier result. Until it is here, the result on the screen stays. While a read runs there is
  // none, so the saved one shows at once in short.
  older(id) {
    const sent = this.sent();
    if (sent && sent.run.done >= 5) this.before = sent;
    this.start({ run: id });
  }

  start({ pick = this.open.pick, run = '', fresh = false }) {
    const token = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    if (!run) this.root.querySelectorAll('.panel details').forEach((d) => { d.open = false; });
    this.asked = this.begun = Date.now();
    this.touched = this.opened = false;
    this.step = -1;
    this.set({ watching: true, token, pick, run, fresh, saved: run === 'saved' });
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
    if (Date.now() - this.asked > LONGEST) { this.set({ saved: true }); return; }
    // the checks of the page set deskSaved, so that they cost no new read
    this.ask({ id: S.pick, token: S.token, run: S.run || window.deskSaved || '', new: S.fresh });
    this.draw(); // the seconds
    this.next = setTimeout(() => this.look(), 1000);
  }

  watch(id) {
    this.opener = this.pressed;
    this.leave();
    this.write('pushState', { deskTop: this.scroller.scrollTop, deskWindow: { act: id, run: '' } }, this.place());
    this.read(id);
  }

  // The act and the result in the window, for the history.
  note(deskWindow) {
    if (JSON.stringify(mine().deskWindow) !== JSON.stringify(deskWindow)) this.write('replaceState', { ...mine(), deskWindow }, this.place());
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
    const old = !sent && (!S.saved || Date.now() - this.asked < 3000) ? this.before : null;
    const got = sent && !sent.run.failed && (sent.run.done >= 5 || !S.saved) ? sent.run : old && old.run;
    const run = got || (S.saved || sent ? example.run : waiting), over = run.done >= 5;
    const fresh = this.seen === S.token && run.id !== 'saved' && !run.saved;
    const when = run.id === 'saved' ? `This is the saved result of ${example.readOn}.` : `This is the result of ${run.at}, by ${run.model}.`;
    let note = 'Reading now. This can take up to 90 seconds.';
    if (run.done === 2 && !run.heard && Date.now() - this.begun > SLOW) {
      note = 'The free AI models are slow right now. You can wait, or look at the saved result.';
    }
    if (sent && sent.run.failed) note = `${sent.run.failed} ${when}`;
    else if (sent && sent.full) note = `You have started 5 new reads, that is the limit. ${when}`;
    else if (run.saved) note = `No new result: ${run.why}. The AI's part is from ${run.saved}.`;
    else if (over) note = fresh ? `Read just now by ${run.model}, in ${run.secs} seconds.` : when;
    const steps = run.steps.map((s, i) => this.stepView(s, i, run));
    // for screen readers: one sentence for each step
    const quotes = over && run.steps[3].end === 'warn' ? `${run.steps[3].said}. ` : '';
    const status = over ? `${run.steps[4].said} ${quotes}${note}` : `Step ${run.done + 1} of 5: ${run.steps[run.done].name}`;
    const line = (r) => ({ chip: '', chipCls: '', ...r, ...KIND[r.kind], on: r.id === run.id, go: () => this.older(r.id) });
    const past = [...(sent || old || { past: [] }).past, example.run].map(line);
    const goOn = S.example === S.pick ? 'Close' : 'Open the full example';
    return { note, steps, over, reading: !over, at: run.done, status, past, hasPast: over && past.length > 1, goOn, fresh };
  }

  stepView(s, i, run) {
    const over = run.done >= 5, now = i === run.done && !over, done = i < run.done, more = done ? s.more : null;
    const ai = now && i === 2, heard = ai && run.heard;
    const far = heard ? `${heard.writing ? 'Writing its answer' : 'Thinking'}: ${heard.letters.toLocaleString('en').replaceAll(',', GAP)} letters so far` : 'Waiting for the AI model';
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
    const e = this.data.examples[id], who = this.data.real ? e.who : e.who.replace(/^An? /, 'a made-up ');
    return {
      ...e, ...KIND[e.kind], link: regulation(e.act), who, hasEur: !!e.eur, noEur: !e.eur,
      strCls: e.striped === '0%' ? '' : 'str', hasTable: e.table.length > 0, open: () => this.show(id),
      importer: `The importer is ${who}. This act covers ${['this purchase', 'these two purchases', 'these three purchases'][e.lines.length - 1]}.`,
      table: e.table.map(([n, r]) => ({ n, r })),
      lines: e.lines.map(([g, w, v, r, x]) => ({
        g, w, c: `${x || v} euros`, v: e.eur ? `${r} of ${v} euros` : 'bought in 2025',
      })),
      quotes: e.quotes.map(([a, m, b, p]) => ({ a, m, b, p })),
      moves: e.moves.map(([x, t, a], i) => ({ x, t, a, link: regulation(a), cls: i === e.moves.length - 1 ? 'now' : '' })),
      doors: doors(e.kind), watch: () => this.watch(id),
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
        name_it: (e) => {
          if (!e.target.matches(':focus-visible')) return;
          this.set({ named: label });
          // on a small or enlarged screen the line with the name is further down
          this.root.querySelector('.ground').scrollIntoView({ block: 'nearest' });
          e.target.scrollIntoView({ block: 'nearest' });
        },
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
      page: D, lost: this.lost(), now: { [S.example]: 'page' }, ground: S.named || D.ground, isHome: !S.example, isAbout: S.example === 'about', isBuilt: S.example === 'built', isCase: !!D.examples[S.example],
      k: D.examples[S.example] ? this.exampleView(S.example) : null,
      goHome: () => this.home(),
      hero: { ...paper, a: a.trim(), m, py: rate, ai: rate, pairs },
      refused: { goods: tyres.goods, since: tyres.news, chip: tyres.chip, open: () => this.show('2650') },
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
      piles: PILES.map((p) => ({ ...p, label: `${D.test[p.is]} ${p.label}`, items: Array.from({ length: D.test[p.is] }) })),
      watching: S.watching, covered: S.watching ? '' : null, w, steps: w.steps,
      panelRef: this.panelRef, headRef: this.headRef, endRef: this.endRef, noteRef: this.noteRef,
      openWatch: () => this.watch('2656'), closeWatch: () => this.shut(),
      again: () => this.again(), skip: () => this.older('saved'), openResult: () => (S.example === S.pick ? this.shut() : this.show(S.pick)),
      picks: [...new Set(['2656', '2647', '2650', D.examples[S.example] ? S.example : S.pick, S.pick])].map((id) => ({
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
      // the window was open when the page was loaded again
      const { act, run } = mine().deskWindow || {};
      if (this.has(act)) { Object.assign(S, { pick: act, watching: true }); setTimeout(() => this.start({ pick: act, run: run || 'saved' })); }
    }
    this.tell(); // after a lost connection the first address is back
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
        const { deskTop } = mine(), part = this.place().slice(1);
        this.settle(() => { if (deskTop != null) this.scroller.scrollTop = deskTop; else this.jump(part); });
        return;
      }
      this.push(PAGES[S.example] ? '#' + S.example : S.example ? '#example-' + S.example : S.part, { deskTop: 0 });
    }
  }

  // In the window: a pressed button that is gone hands the focus to the next one. The running step
  // stays in view, and at the end the result opens, unless the visitor has scrolled or clicked. For
  // a result from before, the line that says so comes into view.
  follow(had, { over, fresh, at }) {
    if (had && !had.isConnected) this.end.querySelector('button').focus({ preventScroll: true });
    const steps = this.panel.querySelectorAll('.steps>li');
    if (!over && at !== this.step && !this.touched) steps[at].scrollIntoView({ block: 'nearest' });
    const result = steps[4].querySelector('details'), opens = over && result && !this.opened;
    if (!this.touched && (opens || (over && !this.ended))) {
      if (opens) this.opened = result.open = true;
      (fresh ? this.end : this.line).scrollIntoView({ block: 'nearest' });
    }
    this.step = at;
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
