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
  const rest = (count, names) => [make('p', 'and-more', `and ${count} more`), ...small(names.join(', '))];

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
    const e = make('section', 'thing', ...place('name', 'h3', p.name), ...place('answer', 'p', make('span', '', p.answer.words)),
      ...[p.note, p.answer.note].filter(Boolean).map(words => make('p', 'aside', words)), ...compared(p.compared), ...next(p.next));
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

  /** What only the drawn card can tell: an answer is as large as its line lets it be, and stands on 2 where that would be too small. */
  function fit(root) {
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
  return { card, fit };
})();
