// Before either card's own script, and heard before it: the person's colours, and an answer that draws nothing (app/look.py). After
// that, what both cards draw the same.
{
  const CLOSED = [1, 0], APART = 100; // the heights an empty card asks for, and the milliseconds between: an app may close at 1 and leave a gap at 0, or leave a line at 1 and close at 0
  const own = result => result?._meta?.['spotter/card'], root = document.documentElement.style;
  let worn = [];
  addEventListener('message', e => {
    if (e.source !== parent || e.data?.jsonrpc !== '2.0') return;
    const { method, params, result } = e.data, sent = own(params) ?? own(result), card = sent?.card ?? sent; // the card by its places says for itself whether it draws, whatever stands beside it
    if (!card) return;
    if (card.nothing) {
      // A card that is up asked for more, and cards were turned off since: it hears of no figures and stays as it is.
      if (method !== 'ui/notifications/tool-result') return void delete result?._meta;
      e.stopImmediatePropagation();
      // By a clock, not by a drawn frame: a page that is off the screen draws none.
      return CLOSED.forEach((height, i) => setTimeout(() => parent.postMessage({ jsonrpc: '2.0', method: 'ui/notifications/size-changed', params: { height } }, '*'), i * APART));
    }
    for (const name of worn) root.removeProperty(name);
    const names = (card.look ?? sent.look)?.names ?? {}, all = names['--field'] ? { ...names, '--before': names['--field'] } : names; // 1 colour by its 2 names, one in each drawing
    worn = Object.keys(all);
    for (const name of worn) root.setProperty(name, all[name]);
  });
}
// What both cards draw the same: a card by its places (docs/contracts/card-says.md), in places.css. It works out no number: a bare
// one only places a mark, and every figure comes with its words. Every word goes in as text, never as markup.
const places = (() => {
  const SIDE = { under: 'of at most', reach: 'of at least' }; // between a sum and its target
  const LEAST = 40, SMALLEST = 26, LINES = 2; // px: an answer on 1 line is no smaller than the first, and on more lines no smaller than the second

  /** A number never breaks from the word after it. */
  const kept = text => text.replace(/(\d) (?=\p{L})/gu, '$1\u00a0');
  const make = (tag, name = '', ...of) => {
    const e = document.createElement(tag);
    if (name) e.className = name;
    e.append(...of.filter(x => x != null && x !== '').map(x => typeof x === 'string' ? kept(x) : x));
    return e;
  };
  const between = (low, v, high) => Math.min(high, Math.max(low, v));
  /** One of the 5 places, and none where there is nothing to say. */
  const place = (name, tag, ...of) => {
    if (!of.length) return [];
    const e = make(tag, '', ...of);
    e.dataset.place = name;
    return [e];
  };
  const small = words => words ? [make('p', 'label', words)] : [];
  const upper = text => text.slice(0, 1).toUpperCase() + text.slice(1);
  /** Facts in one line of small words. */
  const joined = (...facts) => facts.filter(Boolean).join('. ');

  /** A sum and its target. The unit stands once where both end in the same one. */
  function against(now, target, side) {
    const unit = target.words.slice(target.words.lastIndexOf(' ')), short = now.words.endsWith(unit) ? now.words.slice(0, -unit.length) : now.words;
    return make('b', '', short, make('span', 'side', ` ${SIDE[side]} `), target.words);
  }
  /** A name and its figure on one line, the figure on a line of its own where both have no room, and small words under them. */
  const fact = (name, figure, words) => make('li', '', make('p', 'pair-up', make('span', '', name), figure), ...small(words));
  /** What more than 5 leave out: a short bar for each that has a target, then how many, then their names. */
  const rest = (count, names, stubs = []) => [make('div', 'and-more', ...(stubs.length ? [make('span', 'stubs', ...stubs)] : []), `and ${count} more`), ...small(names.join(', '))];

  /** Reading a graph by hand, the same on every graph: a mouse reads by passing over it, a finger as soon as it lands, the arrow
      keys one by one. Letting go or clicking keeps what is read; the same again, or Escape, lets it go. A finger that moves up or
      down still scrolls the chat (touch-action in the sheet).
      n: how many things it can say. find: which of them lies at a place on the screen. put: puts it up, -1 for at rest, and gives
      its words. */
  function touch(on, label, n, find, put) {
    let at = -1, held, met, stays = -1, again = -2; // met: what the press landed on. A click is told in whole pixels, so on the line between 2 parts its own place can say the other one
    const go = i => {
      if (i === at) return;
      at = i;
      const said = put(i);
      on.setAttribute('aria-valuenow', String(i + 1));
      on.setAttribute('aria-valuetext', i < 0 ? label : said);
    };
    const keep = i => go(stays = i), where = e => find(e.clientX, e.clientY);
    on.tabIndex = 0;
    on.classList.add('touch');
    const says = { role: 'slider', 'aria-label': label, 'aria-valuemin': '0', 'aria-valuemax': String(n), 'aria-valuenow': '0', 'aria-valuetext': label };
    for (const [name, value] of Object.entries(says)) on.setAttribute(name, value);
    const hears = (name, does) => on.addEventListener(name, does);
    hears('pointerdown', e => {
      if (e.button || held !== undefined) return;
      held = e.pointerId; met = where(e); again = met === stays ? stays : -2;
      if (e.isTrusted) on.setPointerCapture(e.pointerId);
      go(met);
    });
    hears('pointermove', e => { if (held === e.pointerId || (held === undefined && e.pointerType !== 'touch')) go(where(e)); });
    hears('pointerup', e => { if (held === e.pointerId) { held = undefined; keep(met = where(e)); } });
    hears('pointercancel', () => { held = undefined; go(stays); });
    hears('click', e => { const i = met ?? where(e); keep(i === again ? -1 : i); again = -2; met = undefined; }); // a browser may cancel the press of a plain tap and send only the click
    hears('pointerleave', () => { if (held === undefined) go(stays); });
    hears('keydown', e => {
      const to = { ArrowLeft: at - 1, ArrowUp: at - 1, ArrowRight: at + 1, ArrowDown: at + 1, Home: 0, End: n - 1, Escape: -1 }[e.key];
      if (to === undefined || (e.key === 'Escape' && at < 0)) return;
      e.preventDefault();
      keep(e.key === 'Escape' ? -1 : between(0, to, n - 1));
    });
  }

  // -------------------------------------------------------------- bars: what adds up over the day

  const known = f => f?.value ?? 0, over = r => r.stands === 'over';
  /** The parts of a bar, one after the other: [how long, what it is]. Up to the target what is left to it is empty, and past it the
      bar holds the whole day. Past a limit it is cut into stripes; past a number to reach it runs on. */
  function cut(row) {
    const { day, target, side } = row, now = known(day), before = known(row.before), limit = side === 'under' && now > target.value ? target.value : now;
    const ends = [...new Set([before, limit, now])].filter(x => x > 0).sort((a, b) => a - b), whole = Math.max(now, target.value);
    const parts = ends.map((end, i) => {
      const from = ends[i - 1] ?? 0;
      return [end - from, [from >= before ? 'added' : 'earlier', from >= limit && 'beyond', from === before && from && 'starts', end === now && day.without > 0 && 'torn'].filter(Boolean).join(' ')];
    });
    return { whole, parts: now < whole ? [...parts, [whole - now, 'empty']] : parts, at: target.value / whole };
  }
  const pieces = parts => parts.map(([long, name]) => {
    const i = make('i', name);
    i.style.flexGrow = String(long);
    return i;
  });

  /** One thing over the day: its name, its figure against its target, and its bar. With no target, or a sum nobody knows, the words are all. */
  function counted(row, i) {
    const { day, target, side } = row, drawn = target && day.value != null;
    const e = make('li', 'count', make('p', 'pair-up', make('span', '', row.name), drawn ? against(day, target, side) : make('b', '', day.words)));
    if (drawn) {
      const { whole, parts, at } = cut(row), way = make('div', 'meter', ...pieces(parts)), box = make('div', i ? 'reach' : 'reach first', way);
      way.style.setProperty('--goal-at', `${at * 100}%`);
      way.classList.toggle('full', at < 1);
      e.append(box);
      if (row.entries?.length) meals(box, way, row, whole);
    }
    e.append(...small(day.note));
    return e;
  }
  /** What a bar is made of, meal by meal, for a hand on it: told over the words above, so nothing moves and no finger covers it. */
  function meals(box, way, { name, day, target, side, entries }, whole) {
    let sum = 0;
    const ends = entries.map(x => sum += known(x.figure)), n = entries.length, least = Math.min(whole / 16, whole / n), from = [0, ...ends].slice(0, n);
    // Each part is found where it is drawn, moved only so far that each has room for a finger, one that added nothing too.
    for (let i = n - 1, next = whole; i >= 0; i--) next = from[i] = Math.min(from[i], next - least);
    const pick = make('i', 'touched'), told = make('div', 'told-over');
    way.append(pick);
    box.append(told);
    const find = x => { const r = way.getBoundingClientRect(), v = between(0, (x - r.left) / r.width, 1) * whole; return Math.max(0, from.findLastIndex(f => f <= v)); };
    touch(box, `${name}: ${kept(day.words)} ${SIDE[side]} ${kept(target.words)}`, n, find, i => {
      const x = entries[i];
      box.classList.toggle('is-touched', !!x);
      if (!x) return '';
      const start = ends[i - 1] ?? 0, foods = x.rows.map(([what, much, figure]) => make('li', '', make('span', '', what, make('small', '', much && ` ${much}`)), make('b', '', figure)));
      pick.style.left = `${start / whole * 100}%`; pick.style.right = `${100 - ends[i] / whole * 100}%`;
      const list = make('ul', '', ...foods), room = () => told.getBoundingClientRect().top >= box.closest('.panel').getBoundingClientRect().top + 6;
      told.replaceChildren(make('p', 'pair-up', make('span', '', x.name), make('b', '', x.figure.words)), list);
      for (let shown = foods.length; !room() && shown > 1;) { // it stays on the card: what has no room is counted
        list.children[--shown].remove();
        told.querySelector('.uncounted')?.remove();
        told.append(make('p', 'uncounted', `and ${foods.length - shown} more`));
      }
      return kept([`${x.name}, ${x.figure.words}`, ...x.rows.map(r => r.filter(Boolean).join(', '))].join('. '));
    });
  }
  function bars({ rows, more }) {
    const list = make('ul', 'counts', ...rows.map(counted));
    if (more) list.append(make('li', '', ...rest(more.count, more.rows.map(r => over(r) ? `${r.name} (over)` : r.name), more.rows.filter(r => r.target).map(r => {
      const stub = make('i', over(r) ? 'stub beyond' : 'stub', make('i'));
      stub.firstChild.style.width = `${Math.min(1, known(r.day) / r.target.value) * 100}%`;
      return stub;
    }))));
    return [list];
  }

  // -------------------------------------------------------------- sets

  const heavy = row => row.blocks.some(b => b.weight || b.steps?.some(s => s[1]));
  /** One set: what was done, cut into its block, and the weight under it where it is not the one beside them all. A set that went on, such
      as a drop set, is 1 block of its steps, joined on one base line, each as high as its weight is of the heaviest. */
  function block({ words, steps, under, todo }) {
    const name = todo ? 'done todo' : 'done', told = under ? under.split(', ') : [];
    const held = (word, small, share = 1) => {
      const e = make('span', 'held', make('i', name, word), ...(small ? [make('small', '', small)] : []));
      e.style.setProperty('--share', String(share));
      return e;
    };
    if (!(steps?.length > 1)) return held(words, under);
    // A weight is told where it changes. Where the words are not as many as the changes, they stand under the block as they came.
    const turns = steps.map(([, weight], i) => !i || weight !== steps[i - 1][1]), paired = turns.filter(Boolean).length === told.length, top = Math.max(...steps.map(s => s[1]));
    const stair = make('span', 'stair', ...steps.map(([word, weight], i) => held(word, paired && turns[i] ? told.shift() : '', 1 - (top - weight) / (Math.abs(top) || 1))));
    return paired || !under ? stair : make('span', 'whole', stair, make('small', '', under));
  }
  /** The sets of one lift in a row. More that was said of a set is told over it when it is touched. */
  function setsOf({ blocks, text }) {
    const all = blocks.map(block), e = make('span', 'sets', ...all), told = make('span', 'told-over'), stops = blocks.flatMap((b, i) => b.says ? [i] : []);
    if (!stops.length) {
      e.setAttribute('role', 'img');
      e.setAttribute('aria-label', kept(text || blocks.map(b => b.words).join(', ')));
      return e;
    }
    e.append(told);
    const on = (x, i) => { const r = all[i].getBoundingClientRect(); return x >= r.left && x <= r.right; };
    touch(e, kept(text), stops.length, x => stops.findIndex(i => on(x, i)), at => {
      const says = kept(blocks[stops[at]]?.says ?? '');
      e.classList.toggle('is-touched', !!says);
      stops.forEach((i, k) => all[i].classList.toggle('pointed', k === at));
      told.textContent = says;
      return says;
    });
    return e;
  }
  /** A lift: its name, its sets, the weight they are at, and how it stands to the last time. What is the part itself has its name and
      its figure over it already. */
  function lift(row, was, own) {
    const last = was?.sets ?? was?.was?.words, since = make('span', 'last');
    if (was?.best) since.append(make('i', 'peak-of'), 'New best', last ? '. ' : '');
    if (last) since.append(kept(`Last time ${last}, ${was.when}`));
    return make('li', 'lift', ...(own ? [] : [make('span', 'lift-name', row.name)]), setsOf(row), ...(!own && row.figure && heavy(row) ? [make('b', 'load', row.figure)] : []), ...(since.hasChildNodes() ? [since] : []));
  }
  function sets({ rows, more }, stood, id) {
    const said = r => `${r.name}${heavy(r) && r.figure ? ` ${r.figure}` : ''}${stood.get(r.id)?.best ? ' (new best)' : ''}`;
    return [make('ul', 'lifts', ...rows.map(r => lift(r, stood.get(r.id), r.id === id)), ...(more ? [make('li', '', ...rest(more.count, more.rows.map(said)))] : []))];
  }

  const PICTURES = { bars, sets };
  const picture = (p, stood, id) => PICTURES[p?.kind] ? place('picture', 'div', ...PICTURES[p.kind](p, stood, id)) : [];
  /** What stands of a lift is told under its sets, found by its id, and not a second time over the picture: [by id, the rest]. */
  function apart({ picture: p, compared: rows }) {
    const drawn = new Set(p?.kind === 'sets' ? [...p.rows, ...(p.more?.rows ?? [])].map(r => r.id) : []), is = r => drawn.has(r.id);
    const left = rows.filter(r => !is(r)).map(r => r.kind === 'more' ? { ...r, rows: r.rows.filter(x => !is(x)) } : r).map(r => r.kind === 'more' ? { ...r, count: r.rows.length } : r);
    return [new Map(rows.flatMap(r => r.kind === 'more' ? r.rows : [r]).filter(is).map(r => [r.id, r])), left.filter(r => r.count !== 0)];
  }


  /** What the answer is held against: words, or a row for each thing. */
  function compared(rows) {
    const said = rows.map(r => {
      if (r.kind === 'more') return make('li', '', ...rest(r.count, r.rows.map(x => x.name)));
      if ('words' in r) return make('li', '', r.words);
      const { now, was } = r, figure = r.target ? against(now, r.target, r.side) : make('b', '', now?.words ?? r.sets ?? was?.words ?? '');
      return fact(r.name, figure, joined(now?.note, now && was && `Was ${was.words}, ${r.when}`, !r.target && r.stands && upper(r.stands)));
    });
    return said.length ? place('compared', 'ul', ...said) : [];
  }
  const next = rows => place('next', 'div', ...rows.map(r => make('p', '', r.words)));

  /** One thing by its places. */
  function part(p) {
    const [stood, left] = apart(p);
    const e = make('section', 'thing', ...place('name', 'h3', p.name), ...place('answer', 'p', make('span', '', p.answer.words)),
      ...[p.note, p.answer.note].filter(Boolean).map(words => make('p', 'aside', words)), ...compared(left), ...picture(p.picture, stood, p.id), ...next(p.next));
    e.dataset.id = p.id;
    return e;
  }
  /** The other things of a message, a line of words each: what is new, repeated or not logged is said, and no colour tells it. */
  const lines = some => some.length ? [make('ul', 'beside', ...some.map(l => fact(l.name, l.figure ? make('b', '', l.figure.words) : '',
    joined(l.words, l.was && `Was ${l.was.words}`, l.day && `${l.day.words} today`, l.left?.words))))] : [];

  /** A whole card. Each part is a card by itself, as 2 examples are, and the lines stand on the last. */
  function card({ parts, lines: others }) {
    const all = parts.length ? parts.map(p => [part(p)]) : [[]];
    all.at(-1).push(...lines(others));
    const e = make('article', 'places', ...all.map(of => make('div', 'panel', ...of)));
    e.setAttribute('aria-label', 'Spotter');
    return e;
  }

  /** What only the drawn card can tell. Sets that have no room in 1 row are narrower first (the sheet does that), then the weights go up
      beside the names, in every lift alike, and only then do sets go on in a second row. An answer is as large as its line lets it be, and
      stands on 2 where that would be too small. */
  function fit(root) {
    for (const list of root.querySelectorAll('.places .lifts')) {
      const over = () => [...list.querySelectorAll('.sets')].some(s => s.scrollWidth > s.clientWidth + 1);
      list.classList.remove('load-up', 'goes-on');
      list.classList.toggle('load-up', over());
      list.classList.toggle('goes-on', over());
    }
    for (const e of root.querySelectorAll('.places [data-place="answer"]')) {
      e.style.fontSize = '';
      e.classList.remove('wraps');
      const inside = e.firstChild, full = parseFloat(getComputedStyle(e).fontSize), wide = inside.getBoundingClientRect().width;
      if (wide <= e.clientWidth || !e.clientWidth) continue;
      const one = Math.floor(full * e.clientWidth / wide);
      e.classList.toggle('wraps', one < LEAST);
      let size = Math.max(one, LEAST);
      e.style.fontSize = `${size}px`;
      while (one < LEAST && size > SMALLEST && inside.getClientRects().length > LINES) e.style.fontSize = `${--size}px`;
    }
  }
  return { between, card, fit, touch };
})();
