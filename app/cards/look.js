// Before either card's own script, and heard before it: the person's look, and an answer that draws nothing (app/look.py). After
// that, what both cards draw the same.
/** What a card wears: values for the names in places.css, and Spotter's own rules for what has no name there (app/own_look_card.py). A look
    in a person's own words comes in layers, [name, values, rules] each, and 1 picked colour is a layer of 2 values. asks: the names of the
    layers of a look that is to be looked at once it is drawn (wears.fit), and undefined where the server already knows it no longer passes. */
const wears = (() => {
  const root = document.documentElement.style, beside = document.head.appendChild(document.createElement('style'));
  let on = [], layers = [], hides = '', asks = [];
  /** The first so many layers, laid on in their order. A form that is drawn as its number alone stays so without them. */
  function put(many = layers.length) {
    for (const name of on) root.removeProperty(name);
    const some = layers.slice(0, many), values = Object.assign({}, ...some.map(l => l[1]));
    on = Object.keys(values);
    for (const name of on) root.setProperty(name, values[name]);
    beside.textContent = [hides, ...some.map(l => l[2])].join('\n').trim();
  }
  function hears(look) {
    layers = (look?.layers ?? [['colours', look?.names ?? {}, '']]).filter(([, values, rules]) => rules || Object.keys(values).length); hides = look?.hides ?? '';
    asks = look?.lost ? undefined : look?.layers ? layers.map(l => l[0]) : [];
    put();
  }
  return { hears, put, asks: () => asks };
})();
{
  const CLOSED = [1, 0], APART = 100; // the heights an empty card asks for, and the milliseconds between: an app may close at 1 and leave a gap at 0, or leave a line at 1 and close at 0
  const own = result => result?._meta?.['spotter/card'];
  addEventListener('message', e => {
    if (e.source !== parent || e.data?.jsonrpc !== '2.0') return;
    const { method, params, result } = e.data, sent = own(params) ?? own(result), card = sent?.card ?? sent; // an answer that draws nothing has no card, and says so in place of it
    if (!card) return;
    if (card.nothing) {
      // A card that is up asked for more, and cards were turned off since: it hears of no figures and stays as it is.
      if (method !== 'ui/notifications/tool-result') return void delete result?._meta;
      e.stopImmediatePropagation();
      // By a clock, not by a drawn frame: a page that is off the screen draws none.
      return CLOSED.forEach((height, i) => setTimeout(() => parent.postMessage({ jsonrpc: '2.0', method: 'ui/notifications/size-changed', params: { height } }, '*'), i * APART));
    }
    wears.hears(card.look);
  });
}
// What both cards draw the same: a card by its places (docs/contracts/card-says.md), in places.css. It works out no number: a bare
// one only places a mark, and every figure comes with its words. Every word goes in as text, never as markup.
const places = (() => {
  const SIDE = { under: 'of at most', reach: 'of at least' }; // between a sum and its target
  const LEAST = 36, SMALLEST = 26, LINES = 2; // px: an answer on 1 line is no smaller than the first, and on more lines no smaller than the second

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
  /** The small peak, where a new best is told: it stands before the words that say so. */
  const peak = best => best ? [make('i', 'peak-of')] : [];
  const upper = text => text.slice(0, 1).toUpperCase() + text.slice(1);
  /** Facts in one line of small words. */
  const joined = (...facts) => facts.filter(Boolean).join('. ');
  /** A figure inside a sentence, with what is not sure of it right after it, so it is told of this figure and no other. */
  const noted = ({ words, note }, said = words) => note ? `${said}, ${note.slice(0, 1).toLowerCase()}${note.slice(1)}` : said;

  /** A sum and its target. The unit is the one that was sent, and stands once where both end in it. Words can have none: "6,200" steps. */
  function against(now, target, side) {
    const unit = ` ${target.unit}`, short = [now, target].every(f => f.words.endsWith(unit)) ? now.words.slice(0, -unit.length) : now.words;
    return make('b', '', short, make('span', 'side', ` ${SIDE[side]} `), target.words);
  }
  /** A name and its figure on one line, the figure on a line of its own where both have no room, and small words under them. */
  const fact = (name, figure, words, best) => make('li', '', make('p', 'pair-up', make('span', '', name), figure), ...(words ? [make('p', 'label', ...peak(best), words)] : []));
  /** A name with its figure in a list, and in brackets what goes with the figure, such as that it is over. */
  const named = (name, { words, note } = {}, ...signs) => {
    const beside = [...signs, note].filter(Boolean).map(s => s[0].toLowerCase() + s.slice(1)).join(', ');
    return [name, words, beside && `(${beside})`].filter(Boolean).join(' ');
  };
  /** What more than 5 leave out: a short bar for each that has a target, then how many, then each by its name and figure. */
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

  const ROOM_PAST = .08, ROOM_TORN = .14; // of the target: how far a bar runs past a limit at the least, whole and torn
  const known = f => f?.value ?? 0, over = r => r.stands === 'over';
  /** The parts of a bar, one after the other: [how long, what it is]. Up to the target what is left to it is empty, and past it the
      bar holds the whole day. Past a limit it is cut into stripes; past a number to reach it runs on. seen: what is past a limit is as long
      as its stripes need, and longer where its end is torn too, so that a bar just past it is a little longer than true. along: where a sum
      then stands, so that all of what is past it is drawn longer by the same. share: how much of it is filled. */
  function cut(row, seen) {
    const { day, target, side } = row, open = row.torn || day.without > 0, sum = known(day), past = side === 'under' && sum > target.value, limit = past ? target.value : sum;
    const longer = past && seen ? Math.max(1, target.value * (open ? ROOM_TORN : ROOM_PAST) / (sum - limit)) : 1, along = v => v > limit ? limit + (v - limit) * longer : v;
    const now = along(sum), before = along(known(row.before));
    const ends = [...new Set([before, limit, now])].filter(x => x > 0).sort((a, b) => a - b), whole = Math.max(now, target.value);
    const parts = ends.map((end, i) => {
      const from = ends[i - 1] ?? 0;
      return [end - from, [from >= before ? 'added' : 'earlier', from >= limit && 'beyond', from === before && from && 'starts', end === now && open && 'torn'].filter(Boolean).join(' ')];
    });
    return { whole, parts: now < whole ? [...parts, [whole - now, 'empty']] : parts, at: target.value / whole, along, share: now / whole };
  }
  const pieces = parts => parts.map(([long, name]) => {
    const i = make('i', name);
    i.style.flexGrow = String(long);
    return i;
  });

  /** Where a bar's mark stands, and how much of the bar is filled, for a drawing that stands at the end of that (app/own_look_card.css). */
  const marked = (way, at, share) => { way.style.setProperty('--goal-at', `${at * 100}%`); way.style.setProperty('--share', String(share)); };

  /** One thing over the day: its name, its figure against its target, and its bar. With no target, or a sum nobody knows, the words are all. */
  function counted(row, i, dial) {
    const { day, target, side } = row, drawn = target && day.value != null;
    if (drawn && dial && row.id === 'calories') return make('li', 'count round', ...round(row), ...small(day.note));
    const e = make('li', 'count', make('p', 'pair-up', make('span', '', row.name), drawn ? against(day, target, side) : make('b', '', day.words)));
    if (drawn) {
      const { whole, parts, at, along, share } = cut(row, true), way = make('div', 'meter', ...pieces(parts)), box = make('div', i ? 'reach' : 'reach first', way);
      marked(way, at, share);
      way.classList.toggle('full', at < 1);
      e.append(box);
      const pick = make('i', 'touched');
      if (row.entries?.length) way.append(pick);
      meals(box, row, whole, x => { const r = way.getBoundingClientRect(); return (x - r.left) / r.width; }, (from, to) => { pick.style.left = `${from * 100}%`; pick.style.right = `${100 - to * 100}%`; }, along);
    }
    e.append(...small(day.note));
    return e;
  }
  const RUNS = 1.2, FROM = -200, TURN = 220, INNER = 71, OUTER = 93, TOOTH = 4; // a dial runs to 1.2 times its target. Its start and its sweep, in degrees, and its 2 edges and what is torn off its end, in a box 200 wide
  const on = (far, radius) => { const at = (FROM + far * TURN) * Math.PI / 180; return `${(100 + radius * Math.cos(at)).toFixed(2)} ${(100 + radius * Math.sin(at)).toFixed(2)}`; };
  const shape = (name, d) => { const e = document.createElementNS('http://www.w3.org/2000/svg', 'path'); e.setAttribute('class', name); e.setAttribute('d', d); return e; };
  const across = (far, inner, outer) => `M${on(far, inner)}L${on(far, outer)}`;
  const sweep = (from, to, radius, back) => `A${radius} ${radius} 0 ${+((to - from) * TURN > 180)} ${back ? 0 : 1} ${on(back ? from : to, radius)}`;
  /** A stretch of a dial between 2 shares of its way. torn: its end is torn off, as a bar's is. */
  const band = (from, to, torn) => `M${on(from, OUTER)}${sweep(from, to, OUTER)}${torn ? [1, 2, 3].map(i => `L${on(i % 2 ? Math.max(from, to - TOOTH / TURN) : to, OUTER - i * (OUTER - INNER) / 4)}`).join('') : ''}L${on(to, INNER)}${sweep(from, to, INNER, true)}Z`;
  /** The day's calories round a dial, for who chose one: the same parts as a bar's. Its sum stands inside it. */
  function round(row) {
    const { day, target, side } = row, whole = target.value * RUNS, far = v => between(0, v / whole, 1), aim = far(target.value), svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    let sum = 0;
    const parts = cut(row).parts.filter(([, name]) => name !== 'empty').map(([long, name]) => [far(sum), far(sum += long), name]).filter(([from, to]) => to > from);
    svg.setAttribute('viewBox', '0 0 200 137');
    svg.append(shape('way-round', band(0, 1)), ...parts.map(([from, to, name]) => shape(name, band(from, to, name.includes('torn')))));
    svg.append(shape('tenths', Array.from({ length: 11 }, (_, i) => (i + 1) / 10).filter(x => x !== 1).map(x => across(x / RUNS, INNER, OUTER)).join('')));
    svg.append(...parts.filter(([, , name]) => name.includes('starts')).map(([from]) => shape('start', across(from, INNER, OUTER))));
    svg.append(...parts.filter(([, , name]) => name.includes('beyond')).map(([from, to, name]) => [from, name.includes('torn') ? to - (TOOTH + 2) / TURN : to]).filter(([from, to]) => to > from)
      .map(([from, to]) => shape('stripes', `M${on(from, 82)}${sweep(from, to, 82)}`)));
    svg.append(shape('under-target', across(aim, INNER - 1, OUTER + 1)), shape('target-at', across(aim, INNER - 5, OUTER + 6)));
    svg.setAttribute('aria-hidden', 'true');
    const said = against(day, target, side), [now, ...of] = said.childNodes, box = make('div', 'reach', svg, make('div', 'inside-it', make('b', '', now), make('span', 'label', ...[...of].map(x => x.textContent)))), pick = shape('touched-arc', '');
    if (row.entries?.length) svg.append(pick);
    meals(box, row, whole, (x, y) => {
      const r = svg.getBoundingClientRect(), at = Math.atan2(y - r.top - r.width / 2, x - r.left - r.width / 2) * 180 / Math.PI;
      return ((at > 90 ? at - 360 : at) - FROM) / TURN;
    }, (from, to) => pick.setAttribute('d', band(between(0, from, 1), between(0, to, 1))));
    return [box];
  }
  /** What a bar or a dial is made of, meal by meal, for a hand on it: told over the words above, so nothing moves and no finger covers it.
      share: how far along it a place on the screen lies. put: marks a stretch of it. along: as cut has it. */
  function meals(box, { name, day, target, side, entries }, whole, share, put, along = v => v) {
    if (!entries?.length) return;
    let sum = 0;
    const ends = entries.map(x => along(sum += known(x.figure))), n = entries.length, least = Math.min(whole / 16, whole / n), from = [0, ...ends].slice(0, n);
    // Each part is found where it is drawn, moved only so far that each has room for a finger, one that added nothing too.
    for (let i = n - 1, next = whole; i >= 0; i--) next = from[i] = Math.min(from[i], next - least);
    const told = make('div', 'told-over');
    box.append(told);
    const find = (x, y) => { const v = between(0, share(x, y), 1) * whole; return Math.max(0, from.findLastIndex(f => f <= v)); };
    touch(box, `${name}: ${kept(day.words)} ${SIDE[side]} ${kept(target.words)}`, n, find, i => {
      const x = entries[i];
      box.classList.toggle('is-touched', !!x);
      if (!x) return '';
      const start = ends[i - 1] ?? 0, foods = x.rows.map(([what, much, figure]) => make('li', '', make('span', '', what, make('small', '', much && ` ${much}`)), make('b', '', figure)));
      put(start / whole, ends[i] / whole);
      const list = make('ul', '', ...foods), room = () => told.getBoundingClientRect().top >= box.closest('.panel').getBoundingClientRect().top + 6;
      told.replaceChildren(make('p', 'pair-up', make('span', '', x.name), make('b', '', x.figure.words)), ...small(x.figure.note), list);
      for (let shown = foods.length; !room() && shown > 1;) { // it stays on the card: what has no room is counted
        list.children[--shown].remove();
        told.querySelector('.uncounted')?.remove();
        told.append(make('p', 'uncounted', `and ${foods.length - shown} more`));
      }
      return kept([`${x.name}, ${noted(x.figure)}`, ...x.rows.map(r => r.filter(Boolean).join(', '))].join('. '));
    });
  }
  function bars({ rows, more }, stood, of, dial) {
    const list = make('ul', 'counts', ...rows.map((r, i) => counted(r, i, dial)));
    if (more) list.append(make('li', '', ...rest(more.count, more.rows.map(r => named(r.name, r.listed ?? r.day, over(r) && 'over')), more.rows.filter(r => r.target).map(r => {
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
    if (was?.best) since.append(...peak(true), 'New best', last ? '. ' : '');
    if (last) since.append(kept(`Last time ${last}, ${was.when}`));
    return make('li', 'lift', ...(own ? [] : [make('span', 'lift-name', row.name)]), setsOf(row), ...(!own && row.figure && heavy(row) ? [make('b', 'load', row.figure)] : []), ...(since.hasChildNodes() ? [since] : []));
  }
  function sets({ rows, more }, stood, { id }) {
    const said = r => named(r.name, { words: heavy(r) && r.figure }, stood.get(r.id)?.best && 'new best');
    return [make('ul', 'lifts', ...rows.map(r => lift(r, stood.get(r.id), r.id === id)), ...(more ? [make('li', '', ...rest(more.count, more.rows.map(said)))] : []))];
  }

  // -------------------------------------------------------------- a line, or bars from 0

  const ROOM = 9; // px between the points of a line, on average, for each to have its dot: closer, the dots would run together
  const DAY = 864e5, SVG = 'http://www.w3.org/2000/svg', AIR = 10, SIDE_OF = 6; // px over and under a graph, and beside it
  const scale = (a, b, p, q) => v => b === a ? (p + q) / 2 : p + (v - a) / (b - a) * (q - p);
  const near = (all, to) => all.reduce((a, v, i) => Math.abs(v - to) <= Math.abs(all[a] - to) ? i : a, 0);
  /** Where each mark of a line stands, in a graph of w by h. marks: [{t, v: [across, down]}], the known ones, in days. */
  function plot({ points, low, high, adds, going, breaks, goal, targets, plans = [] }, w, h) {
    // Days stand as far apart as they were. What fell on one day shares the width of that day, the last of it on the day itself.
    const days = points.map(p => Date.parse(p[0]) / DAY), t = days.map((d, i) => d - (days.lastIndexOf(d) - i) / days.filter(x => x === d).length);
    const ends = [...t, ...plans.flatMap(p => p.points.map(q => Date.parse(q[0]) / DAY))], from = Math.min(...ends), to = Math.max(...ends);
    // Bars are as wide as the 2 nearest marks let them be.
    const apart = Math.min(...t.slice(1).map((d, i) => d - t[i]).filter(d => d > 0)), step = adds ? w / ((to - from) / apart + 1 || 1) : 0, wide = Math.min(36, step > 8 ? step - 4 : step * .66);
    const base = h - AIR, X = scale(from, to, adds ? step / 2 : SIDE_OF, w - (adds ? step / 2 : SIDE_OF + 4)), Y = scale(low, high, base, AIR), xs = t.map(X);
    const known = points.flatMap((p, i) => p[1] === null ? [] : [i]), cuts = new Set(breaks.map(b => b.after));
    // The days before which the pen is lifted, since nobody knows what was between: after a break, and after a mark with no figure.
    const lifted = new Set(known.filter((i, k) => k && (known[k - 1] !== i - 1 || cuts.has(i - 1))).map(i => t[i])), floor = [];
    if (adds) { // the ground line breaks at an empty mark that is over, and never by how far apart 2 days are
      let edge = 0;
      points.forEach((p, i) => { if (p[1] !== null || going && i === points.length - 1) return; if (xs[i] - step / 2 > edge + 1) floor.push([edge, xs[i] - step / 2]); edge = xs[i] + step / 2; });
      if (w > edge + 1) floor.push([edge, w]);
    }
    // Each bar has the target of its own days over it, as wide as its place, so that equal ones are 1 line. With none sent, the goal is every bar's.
    const aims = adds ? points.map((_, i) => targets ? targets[i] : goal && [goal.number, 'reach']).map((aim, i) => aim && { number: aim[0], y: Y(aim[0]), side: aim[1], reached: aim[1] === 'reach' && points[i][1] !== null && points[i][1] >= aim[0], from: xs[i] - step / 2, to: xs[i] + step / 2 }) : [];
    return { t, xs, base, wide, floor, aims, lifted, known, dotted: xs.at(-1) - xs[0] >= ROOM * (xs.length - 1), marks: known.map(i => ({ t: t[i], v: [xs[i], Y(points[i][1])] })),
      level: adds ? undefined : goal && Y(goal.number), ways: plans.map(p => p.points.map(q => [X(Date.parse(q[0]) / DAY), Y(q[1])])) };
  }
  const n1 = v => v.toFixed(1), through = at => at.map(([x, y], i) => `${i ? 'L' : 'M'}${n1(x)} ${n1(y)}`).join('');
  const SEEN = 8, THROUGH = 3, TEAR = 6, STRIPE = 10; // px: how far a bar stands past its limit at the least, so that its stripes are seen; how far past a number it reached, so that it runs through its line; how deep a tear is; and how far apart the cuts of a stripe stand
  const DASH = 6, GAP = 5; // px: a target's line, over the bars and cut into them (places.css has the same)
  /** Cuts from corner to corner over a box, each kept inside it. */
  function stripes(left, top, right, bottom) {
    const out = [], apart = between(4, (right - left) * .55, STRIPE);
    for (let k = Math.ceil((left - bottom) / apart) * apart; k < right - top; k += apart) { // each runs along x - y = k
      const a = Math.max(left, k + top), b = Math.min(right, k + bottom);
      if (b > a) out.push(`M${n1(a)} ${n1(a - k)}L${n1(b)} ${n1(b - k)}`);
    }
    return out.join('');
  }
  const shown = new WeakMap(); // each graph of a card, and what puts a day up on it: all of them read the same day

  /** Each of the 2 ends in words stands under the mark it is of: the middle of both as near as the row's edges and the other word let it.
      from, to: where the 2 marks are. Words with no room for both in 1 row are on 2, where neither is in the other's way. */
  function stand(row, from, to) {
    const ends = [...row.children], w = row.getBoundingClientRect().width;
    for (const e of ends) e.style.transform = '';
    const [a, b] = ends.map(e => e.getBoundingClientRect()), first = from - a.width / 2, last = to - b.width / 2, end = w - b.width;
    const apart = a.top === b.top ? b.left - a.left : -w; // the least from the start of the one to the start of the other
    const at = between(0, Math.min(first, (first + last - apart) / 2), Math.min(w - a.width, end - apart)), then = between(Math.max(0, at + apart), last, end);
    [at, then - (b.left - a.left)].forEach((x, i) => { ends[i].style.transform = `translateX(${x}px)`; });
  }

  /** The graph of a line, which takes the width it is given. It has no words in it. label: what it is of, for who hears it. ends: its 2
      ends in words, which stand under it. */
  function graph(line, label, ends) {
    const { points, adds, torn = [], going } = line, box = make('div', 'plotted'), svg = document.createElementNS(SVG, 'svg'), paths = {};
    svg.setAttribute('aria-hidden', 'true');
    for (const name of ['floor', 'level', 'way', 'column', 'column now', 'cuts', 'to-do', 'under-target', 'target-line', 'target-between', 'target-cut', 'run', 'marks', 'clear', 'latest', 'upright']) {
      paths[name] = document.createElementNS(SVG, 'path');
      paths[name].setAttribute('class', name);
      svg.append(paths[name]);
    }
    const here = make('p', 'told-point'), put = (name, d) => paths[name].setAttribute('d', d), last = points.findLastIndex(p => p[1] !== null);
    box.append(svg, here);
    let at, w = 0, h = 0;
    /** marks: where they stand now, which is on their way while a graph glides to other figures. A graph that is out of sight, as where a look
        draws it as its number alone, was never laid out and has none. */
    function draw(marks = at?.marks) {
      if (!at) return;
      const v = marks.map(m => m.v), end = v.at(-1);
      if (adds) {
        // A sum that is not whole ends torn, what is over a limit is cut to the ground, and what is left of a day that goes on is an outline.
        const open = new Set(torn), left = x => n1(x - at.wide / 2), right = x => n1(x + at.wide / 2);
        const stood = v.map(([x, y], i) => { const aim = at.aims[at.known[i]], past = aim?.reached ? THROUGH : aim?.side === 'under' && points[at.known[i]][1] > aim.number ? SEEN : 0; return [x, past ? Math.min(y, aim.y - past - (open.has(at.known[i]) ? TEAR : 0)) : y]; });
        const foot = y => Math.min(y + TEAR, at.base); // where a tear begins, and the cuts of what is over stop
        const teeth = (x, y) => { const n = Math.max(1, Math.round(at.wide / 9)); return `V${n1(y)}` + Array.from({ length: n * 2 }, (_, k) => `L${n1(x - at.wide / 2 + at.wide * (k + 1) / n / 2)} ${n1(k % 2 ? y : foot(y))}`).join(''); };
        const column = ([x, y], i) => at.base - y < .4 ? '' : `M${left(x)} ${at.base}${open.has(at.known[i]) ? teeth(x, y) : `V${n1(y)}H${right(x)}`}V${at.base}Z`;
        const past = ([x, y], i) => { const aim = at.aims[at.known[i]], top = open.has(at.known[i]) ? foot(y) + 2 : y; return aim?.side === 'under' && top < aim.y ? stripes(x - at.wide / 2, top, x + at.wide / 2, aim.y) : ''; };
        // Today is an open place until it is over, from what it holds so far up to its target. Gold is the latest day that counts: today while it goes on, else the last that is whole.
        const today = points.length - 1, held = at.known.at(-1) === today, x = at.xs[today], y = held ? stood.at(-1)[1] : at.base, aim = at.aims[today];
        const whole = at.known.findLastIndex(i => !open.has(i)), latest = going && held || whole < 0 ? v.length - 1 : whole;
        put('column', stood.map((p, i) => i === latest ? '' : column(p, i)).join('')); put('column now', column(stood[latest], latest)); put('cuts', stood.map(past).join('')); paths.cuts.style.strokeWidth = `${n1(between(1.6, at.wide * .22, 4))}px`;
        put('to-do', going && aim && y > aim.y ? `M${left(x + .75)} ${n1(y)}V${n1(aim.y)}H${right(x - .75)}V${n1(y)}` : '');
        return;
      }
      const dot = ([x, y]) => `M${n1(x)} ${n1(y)}h0`;
      put('run', v.map((p, i) => !i || at.lifted.has(marks[i].t) ? dot(p) : `L${n1(p[0])} ${n1(p[1])}`).join(''));
      put('marks', at.dotted ? v.map(dot).join('') : ''); put('clear', dot(end)); put('latest', dot(end));
    }
    function size() {
      if (!box.clientWidth) return;
      if (box.clientWidth === w) return void (ends && under()); // the same width, and it can be other letters
      w = box.clientWidth; h = Math.round(between(96, w * .26, 150));
      svg.setAttribute('viewBox', `0 0 ${w} ${h}`); svg.setAttribute('height', h);
      at = plot(line, w, h);
      put('floor', at.floor.map(([a, b]) => `M${n1(a)} ${at.base + 1}H${n1(b)}`).join('')); put('level', at.level === undefined ? '' : `M0 ${n1(at.level)}H${w}`); put('way', at.ways.map(through).join(''));
      // The line stands over a bar that is short of it. One that reached it runs through, with the dashes that fit whole cut into its middle: one too thin for any stands before the line, which is seen between the bars.
      const half = at.wide / 2, n = Math.max(0, Math.floor((at.wide - 4 + GAP) / (DASH + GAP))), first = (n * DASH + (n - 1) * GAP) / -2, reached = at.aims.flatMap((a, i) => a?.reached ? [[a, at.xs[i]]] : []);
      put('target-cut', reached.flatMap(([a, x]) => Array.from({ length: n }, (_, k) => `M${n1(x + first + k * (DASH + GAP))} ${n1(a.y)}h${DASH}`)).join(''));
      put('target-between', reached.map(([a, x]) => `M${n1(a.from)} ${n1(a.y)}H${n1(x - half)}M${n1(x + half)} ${n1(a.y)}H${n1(a.to)}`).join(''));
      put('under-target', at.aims.flatMap(a => a && !a.reached ? [`M${n1(a.from)} ${n1(a.y)}H${n1(a.to)}`] : []).join('')); put('target-line', at.aims.reduce(([d, last], a) => a && !a.reached ? [d + (last && last.y === a.y ? `H${n1(a.to)}` : `M${n1(a.from)} ${n1(a.y)}H${n1(a.to)}`), a] : [d, null], ['', null])[0]);
      draw(); if (ends) under();
    }
    const under = () => stand(ends, at.marks[0].v[0], at.marks.at(-1).v[0]);
    /** Its figure and its day stand over a point that is read. The large figure of the card is the latest one, and stays. */
    function read(i) {
      const p = points[i];
      box.classList.toggle('is-read', !!p);
      if (!p || !at) return '';
      const x = at.xs[i], y = p[1] === null ? at.base : at.marks[at.known.indexOf(i)].v[1];
      put('upright', `M${n1(x)} 0V${at.base}`);
      here.replaceChildren(make('b', '', p[2]), ' ', kept(p[3]));
      const half = here.offsetWidth / 2;
      here.style.left = `${between(half, x, Math.max(half, w - half))}px`; here.style.top = `${y - 14}px`;
      return kept(`${p[2]}, ${p[3]}`);
    }
    touch(box, kept(`${label}: ${points[last][2]}, ${points[last][3]}`), points.length, x => near(at.xs, x - box.getBoundingClientRect().left), i => {
      for (const other of box.closest('.places')?.querySelectorAll('.plotted') ?? []) if (other !== box) shown.get(other)?.(at.t[i]);
      return read(i);
    });
    shown.set(box, t => t === undefined ? read(-1) : at && read(near(at.t, t)));
    new ResizeObserver(size).observe(box);
    return Object.assign(box, { size, draw, marks: () => at?.marks ?? [] });
  }

  const key = (kind, words) => make('p', `goal-key ${kind}`, words);
  /** The names of the marks under a graph. And the figure of each in words, for a look that draws a graph as its number alone (places.css). */
  const byMark = (names, points) => [make('p', 'mark-names', ...names.map(n => make('span', '', n))),
    make('ul', 'by-mark label', ...names.map((n, i) => make('li', 'pair-up', make('span', '', n), make('span', '', points[i][2]))))];
  /** A graph and what stands under it: its 2 ends in words, then what its marks are, what is missing, and what a dashed line is. */
  function graphed(one, label) {
    const { points, by, gaps = [], breaks, goal, plans = [], names } = one, known = points.filter(p => p[1] !== null), end = p => make('span', '', `${p[2]}, ${p[3]}`), told = breaks.slice(-2), more = breaks.length - told.length;
    const ends = names ? undefined : make('p', 'two-ends', end(known[0]), end(known.at(-1)));
    return [graph(one, label, ends), ...(ends ? [ends] : byMark(names, points)), ...[by, ...gaps, ...told.map(b => b.words), more && `${more} more ${more > 1 ? 'breaks' : 'break'} before that`].filter(Boolean).flatMap(small),
      ...(goal ? [key('for-goal', `${goal.name ?? 'Goal'} ${goal.words}`)] : []), ...plans.map(p => key('for-way', upper(p.label)))];
  }
  const line = ({ lines }, _, { name }) => lines.flatMap(one => [...(lines.length > 1 && one.name ? [make('p', 'line-name', one.name)] : []), ...graphed(one, one.name ?? name)]);

  // -------------------------------------------------------------- a way to a goal, groups side by side, and entries in words

  /** How much of the way to a goal is done: a bar that fills up to its mark, and stays empty where a person went the other way. */
  function path({ start, now, goal }) {
    const done = goal === start ? 1 : between(0, (now - start) / (goal - start), 1), way = make('div', 'meter', ...pieces([[done, 'added'], [1 - done, 'empty']].filter(([long]) => long)));
    marked(way, 1, done);
    return [make('div', 'reach first', way)];
  }
  /** Groups of a thing in the answer's order, each as long as it is of the largest. One with no figure has its words and no bar. */
  function amounts({ rows }) {
    const most = Math.max(...rows.map(r => r.number ?? 0));
    return [make('ul', 'amounts', ...rows.map(r => {
      const e = make('li', '', make('p', 'pair-up', make('span', '', r.name), make('b', r.number === null ? 'unknown-one' : '', r.words)));
      if (r.number > 0) { e.append(make('i', 'as-long')); e.lastChild.style.width = `${r.number / most * 100}%`; }
      return e;
    }))];
  }
  const list = ({ rows }) => [make('ul', 'entries', ...rows.map(r => make('li', '', r)))];

  const PICTURES = { bars, sets, line, path, amounts, list };
  const picture = (p, stood, of, row, own, dial) => place('picture', 'div', ...(own ? [own] : PICTURES[p?.kind]?.(p, stood, of, dial) ?? []), ...(row ? [row] : []));
  /** What stands of a lift is told under its sets, found by its id, and not a second time over the picture: [by id, the rest]. */
  function apart({ compared: rows }, p) {
    const drawn = new Set(p?.kind === 'sets' ? [...p.rows, ...(p.more?.rows ?? [])].map(r => r.id) : []), is = r => drawn.has(r.id);
    const left = rows.filter(r => !is(r)).map(r => r.kind === 'more' ? { ...r, rows: r.rows.filter(x => !is(x)) } : r).map(r => r.kind === 'more' ? { ...r, count: r.rows.length } : r);
    return [new Map(rows.flatMap(r => r.kind === 'more' ? r.rows : [r]).filter(is).map(r => [r.id, r])), left.filter(r => r.count !== 0)];
  }


  /** The last sessions of a lift, a row each: the day, the weight, and the sets. */
  const sessions = rows => rows.length ? [make('li', 'last-times', ...rows.map(r => make('p', 'last-time', make('span', '', r.when), make('b', '', r.figure), setsOf(r))))] : [];
  /** What the answer is held against: words, or a row for each thing, and then the last sessions. */
  function compared(rows) {
    const figureOf = r => r.now ?? (r.sets ? { words: r.sets } : r.was);
    const said = rows.filter(r => r.kind !== 'session').map(r => {
      if (r.kind === 'more') return make('li', '', ...rest(r.count, r.rows.map(x => x.words ?? named(x.name, x.listed ?? figureOf(x), over(x) && 'over'))));
      if ('words' in r) return make('li', '', r.words);
      const { now, was } = r, large = figureOf(r), figure = r.target ? against(now, r.target, r.side) : make('b', '', large?.words ?? '');
      return fact(r.name, figure, joined(large?.note, now && was && `Was ${noted(was)}, ${r.when}`, !r.target && r.left?.words, !r.target && r.stands && upper(r.stands)));
    });
    return place('compared', 'ul', ...said, ...sessions(rows.filter(r => r.kind === 'session')));
  }
  const next = rows => place('next', 'div', ...rows.map(r => make('p', '', r.words)));

  /** One thing by its places. picture: whether its picture has room. row: what stands under the picture, or in its place where it has none.
      own: a picture that a card draws itself. dial: whether the person chose a dial for their calories. */
  function part(p, { picture: room = true, row, own, dial } = {}) {
    const drawn = room ? p.picture : undefined, [stood, left] = apart(p, drawn);
    const e = make('section', 'thing', ...place('name', 'h3', p.name), ...place('answer', 'p', make('span', '', p.answer.words)),
      ...(p.note ? [make('p', 'aside', ...peak(p.best), p.note)] : []), ...(p.answer.note && !(drawn?.rows ?? []).some(r => r.day?.note === p.answer.note) ? [make('p', 'aside', p.answer.note)] : []), ...compared(left), ...picture(drawn, stood, p, row, own, dial), ...next(p.next));
    e.dataset.id = p.id;
    return e;
  }
  /** A thing that stands in 1 row: its name, its figure, and in small words what that is held against, what is next and its note. */
  function brief(p) {
    const said = joined(...p.compared.filter(r => r.kind !== 'session').map(r => r.words), ...p.next.map(r => r.words)), note = joined(p.note, p.answer.note);
    const e = make('section', 'thing in-brief', make('p', 'pair-up', make('span', '', p.name), make('b', '', p.answer.words)),
      ...(said || note ? [make('p', 'label', said && note ? `${said}. ` : said, ...peak(p.best), note)] : []));
    e.dataset.id = p.id;
    return e;
  }
  /** The other things of a message, a line of words each: what is new, repeated or not logged is said, and no colour tells it. */
  const lines = some => some.length ? [make('ul', 'beside', ...some.map(l => fact(l.name, l.figure ? make('b', '', l.figure.words) : '',
    joined(l.words, l.figure?.note, l.was && `Was ${noted(l.was)}`, l.day && noted(l.day, `${l.day.words} today`), l.left?.words), l.best)))] : [];

  /** A whole card. Each part is a card by itself, as 2 examples are, and the lines stand on the last. */
  function card({ parts, lines: others, look }) {
    const all = parts.length ? parts.map(p => [part(p, { dial: look?.chart === 'dial' })]) : [[]];
    all.at(-1).push(...lines(others));
    const e = make('article', 'places', ...all.map(of => make('div', 'panel', ...of)));
    e.setAttribute('aria-label', 'Spotter');
    return e;
  }

  /** Whether something of a card stands in a box: its words, a graph, a bar, a set, or the row of periods, which has its line to itself. */
  function taken(root, { left, top, right, bottom }) {
    const words = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), of = document.createRange(), hits = r => r.width && r.right > left && r.left < right && r.bottom > top && r.top < bottom;
    while (words.nextNode()) { of.selectNodeContents(words.currentNode); if ([...of.getClientRects()].some(hits)) return true; }
    return [...root.querySelectorAll('svg, .meter, .held, .periods')].some(e => hits(e.getBoundingClientRect()));
  }
  /** What only the drawn card can tell. Sets that have no room in 1 row are narrower first (the sheet does that), then the weights go up
      beside the names, in every lift alike, and only then do sets go on in a second row. An answer is as large as its line lets it be, and
      stands on 2 where that would be too small. The buttons at the foot stand beside the last words where those leave room. */
  function fit(root) {
    for (const one of root.querySelectorAll('.plotted')) one.size(); // called on a draw too: a frame that is off the screen is told of no change
    for (const list of root.querySelectorAll('.places :is(.lifts, .last-times)')) {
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
    for (const row of root.querySelectorAll('.places .periods')) { // cut short all together, so that they read as 1 row
      row.classList.remove('in-short');
      row.classList.toggle('in-short', row.scrollWidth > row.clientWidth + 1);
    }
    for (const foot of root.querySelectorAll('.places .foot')) {
      foot.classList.add('shares');
      const { left, top, right, bottom } = foot.firstChild.getBoundingClientRect(), all = foot.parentElement.querySelector('.things');
      foot.classList.toggle('shares', !taken(all, { left: left - 4, top: top + 6, right: foot.getBoundingClientRect().right, bottom }));
    }
  }
  return { brief, card, fit, kept, part };
})();

// A look in a person's own words, looked at as it was drawn: each word and each graph is still read, and the card is about as tall as it was.
/** wears.fit(stage): what places.fit does, and for a card in a look of that kind the look at it too. A look answers only for what it
    broke, never for what is so on Spotter's own card in the same forms. What it broke gives way in 1 order, the last layer first: the
    drawings, the sizes, the letters, and then the whole look, with a line under the card that says so. A check that breaks is a look that is
    not worn. Gives { left, why }, the layers it took off and what was wrong, and nothing for a card with no such look.
    wears.words(that): what the assistant is told of it, so that it can mend the look: it sees no card. */
wears.words = ({ left, why } = { left: [] }) => left.length ? `The person's own look was not drawn whole on this card. Left off: ${left.join(', ')}. Why: ${why.slice(0, 4).join('. ')}.` : '';
wears.fit = (() => {
  const TALLER = 1.5, USUAL = 400; // a card is at most this many times as tall as Spotter's own, and up to so many px it is never too tall
  const LEAST = 13, SEEN = 4.5, SEEN_LARGE = 3, ROOM = .15; // px of a word, how far it stands out from what is behind it, and the part of its size that no drawing comes nearer than
  const LOST = "Your look could not be drawn here. This is Spotter's own look.";
  const DRAWINGS = '.panel, .meter', ON_A_TOUCH = '.told-over, .told-point'; // whose ::before and ::after a drawing is, and the words that a touch brings
  const rested = new WeakSet(); // the cards that have come to rest once

  const bright = c => c.slice(0, 3).map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
  const apart = (a, b) => { const [low, high] = [bright(a) + .05, bright(b) + .05].sort((x, y) => x - y); return high / low; };
  const colours = text => [...text.matchAll(/rgba?\(([^)]+)\)/g)].map(m => m[1].split(/[\s,/]+/).filter(Boolean).map(Number));
  const solid = c => c && (c.length < 4 || c[3] >= .99);
  const over = (c, ground) => solid(c) ? c : c.slice(0, 3).map((v, i) => v * c[3] + ground[i] * (1 - c[3]));

  function wordsOf(card) {
    const out = [], walk = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    for (let n; (n = walk.nextNode());) if (n.data.trim() && !n.parentElement.closest(ON_A_TOUCH) && n.parentElement.checkVisibility()) out.push(n);
    return out;
  }
  /** Some words are there twice, in full and cut short, and the room there is decides which is drawn: in a look it may be the other one. */
  const asDrawn = node => { const e = node.parentElement; return e.matches('.in-full, .cut-short') && !e.checkVisibility() ? e.parentElement.querySelector(e.matches('.in-full') ? '.cut-short' : '.in-full').firstChild : node; };
  const graphsOf = card => [...card.querySelectorAll('.meter, .round svg, .plotted > svg, .body')].filter(e => e.checkVisibility());

  /** What is hit at each place. drawings: only a look's own drawing can be. The card is moved for the moment, so that each place is inside the
      frame whatever height the app has given it by now. No frame of that is drawn. */
  function hits(stage, spots, drawings) {
    const card = stage.querySelector('.places'), out = [], step = Math.max(1, innerHeight) / 2;
    let up = 0;
    card.classList.toggle('drawings-alone', drawings);
    for (const i of spots.map((_, i) => i).sort((a, b) => spots[a][1] - spots[b][1])) {
      const [x, y] = spots[i], need = Math.max(0, Math.floor(y / step) * step - step / 2);
      if (need !== up) stage.style.transform = (up = need) ? `translateY(${-up}px)` : '';
      out[i] = document.elementFromPoint(x, y - up);
    }
    stage.style.transform = ''; card.classList.remove('drawings-alone');
    return out;
  }
  const DOWN = [.2, .5, .8], spread = r => [.08, .5, .92].flatMap(a => DOWN.map(b => [r.left + r.width * a, r.top + r.height * b]));
  const round = (l, room) => [l.left - room, l.left + 1, l.left + l.width / 2, l.right - 1, l.right + room].flatMap(x => DOWN.map(b => [x, l.top + l.height * b]));

  /** What is wrong with 1 word by itself, or its lines where nothing is. */
  function readable(node) {
    const e = node.parentElement, box = e.closest('.panel')?.getBoundingClientRect(), range = document.createRange(), style = getComputedStyle(e), px = parseFloat(style.fontSize);
    range.selectNodeContents(node);
    const lines = [...range.getClientRects()].filter(r => r.width >= 1 && r.height >= 1);
    if (!box || !lines.length) return 'is not drawn';
    if (lines.some(l => l.left < box.left - 1 || l.right > box.right + 1 || l.top < box.top - 2 || l.bottom > box.bottom + 2)) return 'runs off the card';
    if (!(px >= LEAST)) return `is ${px} px, too small to read`;
    const [ink] = colours(style.webkitTextFillColor), behind = [];
    let ground, faded = !solid(ink), added = false;
    for (let a = e; a && !a.matches('.places'); a = a.parentElement) {
      const s = getComputedStyle(a), [back] = colours(s.backgroundColor);
      faded ||= s.opacity < .5 || s.visibility !== 'visible';
      added ||= s.direction !== 'ltr' || ['::before', '::after'].some(x => !['none', 'normal', '""'].includes(getComputedStyle(a, x).content));
      if (ground) continue;
      if (s.backgroundImage.includes('url(')) return 'stands on a picture';
      behind.push(...colours(s.backgroundImage).filter(c => c[3] !== 0));
      if (solid(back)) ground = back;
    }
    if (added) return 'has something added or is turned round';
    if (faded || !ground) return 'is faded or hidden';
    const needs = px >= 24 || (px >= 18.66 && style.fontWeight >= 700) ? SEEN_LARGE : SEEN, is = Math.min(...[ground, ...behind.map(c => over(c, ground))].map(c => apart(ink, c)));
    return is >= needs - .01 ? lines : `stands ${is.toFixed(1)} apart from what is behind it, and needs ${needs}`;
  }

  /** Everything that is wrong with what stands on the card. words and graphs: those of the card in Spotter's own look. */
  function faults(stage, words, graphs) {
    const out = new Set(), read = [], page = document.documentElement, card = stage.querySelector('.places');
    for (const node of words.map(asDrawn)) {
      const text = node.data.trim(), said = `"${text.length > 24 ? `${text.slice(0, 24)}...` : text}"`, found = readable(node), room = parseFloat(getComputedStyle(node.parentElement).fontSize) * ROOM;
      if (typeof found === 'string') out.add(`${said} ${found}`);
      else read.push({ e: node.parentElement, said, lines: found, near: found.map(l => round(l, room)) });
    }
    // Round a card's corners stands the chat's own ground: the page behind the card is see-through, and light or dark as the app says (theme.js).
    if ([page, document.body, stage, card].some(e => { const s = getComputedStyle(e); return s.backgroundImage !== 'none' || colours(s.backgroundColor)[0]?.[3] !== 0; })) out.add('the page behind the card is painted');
    if (page.style.colorScheme && getComputedStyle(page).colorScheme !== page.style.colorScheme) out.add('the page is not light or dark as the chat app is');

    const all = read.flatMap(t => t.lines.map(r => [t.said, r.left, r.top + r.height * .22, r.right, r.bottom - r.height * .22]));
    all.forEach((a, i) => { for (const b of all.slice(i + 1)) if (Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 1 && Math.min(a[4], b[4]) - Math.max(a[2], b[2]) > 1) out.add(`${a[0]} and ${b[0]} stand on each other`); });
    for (const e of graphs) { const r = e.getBoundingClientRect(); if (!e.checkVisibility() || r.width < 40 || r.height < (e.matches('.meter') ? 8 : 40)) out.add('a graph is not drawn'); }

    const signs = [...card.querySelectorAll('.beyond, .torn')].map(e => e.getBoundingClientRect()).filter(r => r.width >= 1); // they mean the same in every look
    const asked = [...read.flatMap(t => t.near.map(spots => ({ spots, most: 0, wrong: `${t.said} shares its place with the look's own drawing` }))),
      ...graphs.map(e => ({ spots: spread(e.getBoundingClientRect()), most: 3, wrong: "a graph is covered by the look's own drawing" })), ...signs.map(r => ({ spots: spread(r), most: 0, wrong: "the look's own drawing stands on a sign" }))];
    const drawn = hits(stage, asked.flatMap(x => x.spots), true);
    for (const x of asked) if (drawn.splice(0, x.spots.length).filter(e => e?.matches(DRAWINGS)).length > x.most) out.add(x.wrong);
    const ends = read.map(t => t.lines.flatMap(l => [l.left + 2, l.left + l.width / 2, l.right - 2].map(x => [x, l.top + l.height / 2]))), front = hits(stage, ends.flat(), false);
    read.forEach((t, i) => { if (front.splice(0, ends[i].length).some(f => f !== t.e && !t.e.contains(f))) out.add(`${t.said} is covered or cut`); });
    return [...out];
  }

  function lay(stage, card, names) {
    const height = () => card.getBoundingClientRect().height, on = n => { wears.put(n); places.fit(stage); };
    on(0);
    const least = height(), words = wordsOf(card), graphs = graphsOf(card), before = new Set(faults(stage, words, graphs)), why = new Set();
    let n = names.length;
    for (; n; n--) {
      on(n);
      const now = height(), wrong = faults(stage, words, graphs).filter(x => !before.has(x));
      if (now > least * TALLER + .5 && now > USUAL) wrong.push(`the card is ${(now / least).toFixed(2)} times as tall as in Spotter's own look, and may be ${TALLER}`);
      if (!wrong.length) break;
      wrong.forEach(x => why.add(x));
    }
    if (!n) on(0);
    return { left: names.slice(n), why: [...why] };
  }

  /** Nothing moves while a card is fitted, measured or looked at. It moves once, as it comes, and not again when a phone is turned. */
  return stage => {
    const card = stage.querySelector('.places'), names = wears.asks();
    if (!card) return;
    card.querySelector('.under-it')?.remove();
    if (names && !names.length) return void places.fit(stage);
    let out = { left: [], why: [] };
    card.classList.add('at-rest');
    try { if (names) out = lay(stage, card, names); else places.fit(stage); } catch {
      stage.style.transform = '';
      wears.put(0); places.fit(stage);
      out = { left: names, why: ['the check of it broke'] };
    }
    if (!names || out.left.length === names.length) card.append(Object.assign(document.createElement('p'), { className: 'under-it', textContent: LOST }));
    if (!rested.has(card)) card.classList.remove('at-rest');
    rested.add(card);
    return out;
  };
})();
