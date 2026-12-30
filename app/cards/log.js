// The card for something just logged. It is handed words and figures (app/services/cards.py) and works none out: only the places
// on a graph are its own. Every word goes in as text, never as markup, and nothing is loaded from anywhere.
'use strict';

const KEY = 'spotter/card'; // where the figures stand beside the answer
const root = document.getElementById('root');

// ---------------------------------------------------------------- the talk with the chat app: MCP Apps, 2026-01-26

const waiting = new Map();
let count = 0;
// The card cannot know the app's address, and says nothing private: that it is there, and how tall it is.
const post = message => parent.postMessage({ jsonrpc: '2.0', ...message }, '*');
const notify = (method, params = {}) => post({ method, params });
const request = (method, params) => new Promise((ok, no) => { waiting.set(++count, { ok, no }); post({ id: count, method, params }); });

function hear({ source, data }) {
  if (source !== parent || data?.jsonrpc !== '2.0') return;
  const { id, method, params, result, error } = data;
  if (!method) {
    const asked = waiting.get(id);
    waiting.delete(id);
    if (error) asked?.no(new Error('refused')); else asked?.ok(result);
  } else if (method === 'ui/notifications/tool-result') show(params ?? {});
  else if (id !== undefined) {
    const known = method === 'ping' || method === 'ui/resource-teardown';
    post(known ? { id, result: {} } : { id, error: { code: -32601, message: 'Not known here' } });
  }
}

// ---------------------------------------------------------------- small things every part uses

/** A number is never parted from its unit at the end of a line. */
const kept = text => text.replace(/(\d) (kg|lb|km|mi|kcal|g|ml|cm|h|s|m|reps?)\b/g, '$1\u00a0$2');
const make = (tag, name = '', ...of) => {
  const e = document.createElement(tag);
  if (name) e.className = name;
  e.append(...of.map(x => typeof x === 'string' ? kept(x) : x));
  return e;
};
/** A drawing. inside is made here of numbers and of names in this file, and holds no word that was handed over. */
const drawn = (name, inside, w, h, more = '') => {
  const e = make('div', name);
  e.innerHTML = `<svg viewBox="0 0 ${w} ${h}" ${more} aria-hidden="true">${inside}</svg>`;
  return e;
};
const between = (low, v, high) => Math.min(high, Math.max(low, v));

/** Words that give way to others in their own place while a graph is touched. What is under them never moves: the others take no
    room of their own. */
function swap(e) {
  const read = make('span', 'read');
  e.replaceChildren(make('span', 'rest', ...e.childNodes), read);
  e.classList.add('swap');
  return (...of) => { e.classList.toggle('on', of.length > 0); read.replaceChildren(...of.map(x => typeof x === 'string' ? kept(x) : x)); };
}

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

// ---------------------------------------------------------------- the day's food: dials, bars, and one graph of many

/** Where each part of a dial ends. */
const ends = d => { let sum = 0; return d.parts.map(p => sum += p[0]); };
/** How far a dial or a bar goes: a sixth past the goal, so there is room to go past it. With no goal it ends where the day stands. */
const full = d => d.of ? d.of * 1.2 : d.now || 1;
/** Where the hand finds each part of a dial or a bar: where it is drawn, moved only so far that each has room for a finger, a meal
    that added nothing and one far past the goal too. Gives how to find the part at a place. */
function parts(d) {
  const top = full(d), n = d.parts.length, least = Math.min(top / 16, top / n), from = [0, ...ends(d)].slice(0, n);
  for (let i = n - 1, next = top; i >= 0; i--) next = from[i] = Math.min(from[i], next - least);
  for (let i = 0, first = 0; i < n; i++) first = (from[i] = Math.max(from[i], first)) + least;
  return v => Math.max(0, from.findLastIndex(x => x <= v));
}

/** What stands behind the part of a graph that is touched, in a bubble that points at it. It takes the place of the words beside
    the graph, so nothing moves and no finger covers it. Its figures stand in columns, or right after the name when a word is too
    wide for its column. When not all of it fits, how much of each food was eaten gives way first, then foods are counted, and a
    name too long is shortened. */
function bubble(words) {
  const box = make('div', 'bubble'), inside = document.createRange();
  const over = () => { inside.selectNodeContents(box); return inside.getBoundingClientRect().bottom > box.getBoundingClientRect().bottom - 7; };
  const wide = () => [...box.querySelectorAll('li > *, p > *')].some(x => x.scrollWidth > x.clientWidth + 1);
  words.append(box);
  return (title, heads, foods = [], to = null) => {
    words.classList.toggle('told', foods.length > 0);
    if (!foods.length || !to) return;
    const amount = much => make('i', '', ...much.split(/(?=, )/).map((m, k) => make('span', k ? '' : 'much', k ? m : ` ${m}`)));
    const list = make('ul', '', ...foods.map(([what, much, ...figures]) =>
      make('li', '', make('span', '', what, amount(much)), ...heads.map((_, i) => make('b', '', figures[i])))));
    box.style.setProperty('--figures', String(heads.length));
    // A row of the one graph leaves the rest of the card free, the dial too, which the calories in here make up for: the bubble
    // takes all of it, beside the graph or over it.
    const mine = words.getBoundingClientRect(), card = words.parentElement.getBoundingClientRect();
    const one = to.closest('.one')?.getBoundingClientRect(), beside = !!one && one.left >= mine.right - 1;
    words.classList.toggle('over', !!one);
    box.style.marginRight = one && !beside ? `${mine.right - one.right}px` : '';
    box.style.marginBottom = one ? `${mine.bottom - (beside ? card.bottom - 6 : one.top + 2)}px` : '';
    box.style.marginTop = beside ? `${card.top - mine.top}px` : '';
    delete box.dataset.to; // its pointer is no part of what has to fit
    box.replaceChildren(make('p', '', make('b', '', title), ...heads.map(h => make('span', '', h))), list);
    box.classList.remove('tight', 'brief');
    box.classList.toggle('tight', wide());
    box.classList.toggle('brief', over());
    for (let shown = foods.length; over() && shown > 1;) {
      list.children[--shown].remove();
      box.querySelector('.more')?.remove();
      box.append(make('p', 'more', `and ${foods.length - shown} more`));
    }
    const name = list.querySelector('span').firstChild, of = name.data.split(' ');
    while (over() && of.length > 1) { of.pop(); name.data = `${of.join(' ')}…`; }
    const a = box.getBoundingClientRect(), b = to.getBoundingClientRect(), below = b.top >= a.bottom - 24 && b.left < a.right;
    box.dataset.to = below ? 'below' : 'beside';
    box.style.setProperty('--to', `${below ? between(18, b.left + b.width / 2 - a.left, a.width - 18) : between(18, b.top + b.height / 2 - a.top, a.height - 18)}px`);
  };
}

/** The meals of a day, on every dial at once: a meal touched on one is read on all of them, and what it was made of is told. */
function meals(gauges, foods, tell, head) {
  const shown = gauges.map(g => {
    const left = swap(g.box.querySelector('.left')), under = g.box.querySelector('.of'), of = under ? swap(under) : () => {}, to = ends(g.dial);
    return i => {
      const p = g.dial.parts[i];
      if (!p) { left(); of(); g.mark(0, 0); return ''; }
      const unit = p[3] ?? g.dial.unit;
      left(make('b', '', p[2]), unit); of(make('b', '', p[1])); g.mark(to[i - 1] ?? 0, to[i]);
      return `${p[1]}, ${p[2]} ${unit}`.trim();
    };
  });
  for (const g of gauges) {
    const find = parts(g.dial);
    touch(g.box, `${g.dial.name}: ${g.dial.left} ${g.dial.says}`, g.dial.parts.length, (x, y) => find(g.at(x, y)), i => {
      const said = shown.map(put => put(i)), name = g.dial.parts[i]?.[1];
      const two = [0, Math.max(1, gauges.indexOf(g))].filter(k => gauges[k]); // the bubble has room for 2 figures of a food: the first thing tracked, and the one that is touched
      const list = foods[i]?.map(([what, much, ...figures]) => [what, much, ...two.map(k => figures[k])]);
      head?.(...(name ? [name] : []));
      tell(name ?? '', two.map(k => gauges[k].dial.name), list, g.box.querySelector('.pick'));
      return said[0] && [...two.map(k => said[k]), ...(list ?? []).map(f => f.join(', '))].join('. ');
    });
  }
}

/** Where red begins: past a goal to stay under, and nowhere else. Red has no other meaning on a card. */
const redFrom = d => d.under ? d.of : Infinity;

/** A part of the day's goal, as a speedometer. A tenth is one block. The mark stands at 5/6 of the way round, so there is room to
    go past it. */
function dial(d) {
  const { name, now, add, of, left, says, whole } = d, FULL = full(d), FROM = -200, TURN = 220, R = 82, before = now - add, red = redFrom(d);
  const at = v => FROM + between(0, v / FULL, 1) * TURN;
  const p = (deg, r) => `${(100 + r * Math.cos(deg * Math.PI / 180)).toFixed(2)} ${(100 + r * Math.sin(deg * Math.PI / 180)).toFixed(2)}`;
  const round = (a, b, r) => at(b) - at(a) < .3 ? '' : `M${p(at(a), r)}A${r} ${r} 0 ${at(b) - at(a) > 180 ? 1 : 0} 1 ${p(at(b), r)}`;
  const arc = (kind, a, b) => `<path class="${kind}" d="${round(a, b, R)}"/>`;
  const seams = Array.from({ length: 11 }, (_, i) => i + 1).filter(i => i !== 10).map(i => `M${p(at(i * of / 10), 70)}L${p(at(i * of / 10), 94)}`).join('');
  const box = drawn('dial', `<circle class="face" cx="100" cy="100" r="62"/>${arc('track', 0, FULL)}${arc('before', 0, Math.min(before, red))}${arc('mine', Math.min(before, red), Math.min(now, red))}${arc('past', red, now)}<path class="seams" d="${seams}"/><path class="bed" d="M${p(at(of), 70)}L${p(at(of), 94)}"/><path class="mark" d="M${p(at(of), 66)}L${p(at(of), 99)}"/><path class="pick"/><g class="needle" style="--at:${(at(now) + 90).toFixed(1)}deg;--from:${FROM + 90}deg"><path d="M95.8 37L100 2L104.2 37Z"/></g>`, 200, 136);
  box.append(make('p', 'left', make('b', '', left), says));
  const svg = box.querySelector('svg'), pick = box.querySelector('.pick');
  return {
    dial: d, box: make('div', 'gauge', box, make('p', 'of', make('b', '', name), ` of ${whole}`)),
    at: (x, y) => {
      const r = svg.getBoundingClientRect(), k = 200 / r.width, a = Math.atan2((y - r.top) * k - 100, (x - r.left) * k - 100) * 180 / Math.PI;
      return between(0, ((a > 90 ? a - 360 : a) - FROM) / TURN, 1) * FULL;
    },
    mark: (a, b) => pick.setAttribute('d', round(a, b, 97)),
  };
}

/** The same as a bar: for a thing with no goal, and for a row of many. */
function bar(d, when) {
  const { name, now, add, left, says, whole } = d, red = redFrom(d), top = full(d), old = Math.min(now - add, top), shown = Math.min(now, top); // the dial's own scale and mark
  const cut = [['before', Math.min(old, red)], ['mine', Math.min(shown, red) - Math.min(old, red)], ['past', shown - red], ['', top - now]];
  const pick = make('i', 'pick'), way = make('div', d.of ? 'bar' : 'bar open', ...cut.filter(x => x[1] > 0).map(([kind, v]) => {
    const i = make('i', kind);
    i.style.flexGrow = String(v);
    return i;
  }), pick), share = v => `${Math.min(1, v / top) * 100}%`;
  return {
    dial: d, box: make('div', 'gauge', make('p', 'left', make('b', '', left), says), way, make('p', 'of', ...(whole ? [make('b', '', name), ` of ${whole}`] : [d.unit === 'kcal' ? `Eaten ${when}` : `${name} eaten ${when}`]))),
    at: x => { const r = way.getBoundingClientRect(); return between(0, (x - r.left) / r.width, 1) * top; },
    mark: (a, b) => { pick.style.left = share(a); pick.style.right = `calc(100% - ${share(b)})`; },
  };
}

/** More than 2 things are one graph: a row for each on one scale, how far it is to its goal, so one line is the goal of all of
    them. A word most rows share stands once, over them. */
function together(all, when) {
  const word = d => d.says.slice(d.unit.length).trim(), words = all.map(word), many = w => words.filter(x => x === w).length;
  const most = words.reduce((a, b) => many(b) > many(a) ? b : a), aim = all.some(d => d.of);
  const title = `${most} ${when}`.trim(), head = make('b', '', title[0].toUpperCase() + title.slice(1)), aims = make('i', aim ? 'aims' : 'aims free');
  const rows = all.map((d, i) => {
    const g = bar(d, when), own = word(d);
    g.box.classList.add('row');
    if (!d.of) g.box.classList.add('free');
    g.box.style.gridRow = String(i + 2);
    g.box.querySelector('.left').replaceChildren(make('b', '', d.left), own === most ? d.unit : `${d.unit} ${own || 'so far'}`);
    g.box.querySelector('.of').remove();
    g.box.prepend(make('p', 'what', d.name));
    return g;
  });
  aims.style.gridRow = `2 / span ${all.length}`;
  return { box: make('div', 'one', make('p', 'head', make('span', '', aim ? 'Goal' : ''), head), aims, ...rows.map(g => g.box)), rows, head: swap(head) };
}

// ---------------------------------------------------------------- a line on its water

const WATER = [['field', 0], ['field-2', 13], ['field-3', 30]]; // 3 flat blocks of colour that take the line's own shape, like a wave cut in wood
const APART = 9; // px between the points of a line, on average, for each to have its dot: closer, the dots would run together
let made = 0;
function trail({ says, reads, points, breaks = [], goal, aim, passed }) {
  const W = 300, H = 124, FLOOR = 62, END = 280, v = points.map(p => p[1]), last = points.length - 1;
  const all = goal === undefined ? v : [...v, goal], low = Math.min(...all), high = Math.max(...all), TOP = goal === high ? 24 : 14;
  const y = n => TOP + (1 - (high === low ? .5 : (n - low) / (high - low))) * (H - FLOOR - TOP);
  // Days stand as far apart as they were. What fell on one day shares the width of that day, the last of it on the day itself.
  const t = points.map(([day], i) => { const on = points.filter(p => p[0] === day), after = points.findLastIndex(p => p[0] === day) - i; return Date.parse(day) / 864e5 - after / on.length; });
  const x = i => (t[i] - t[0]) / (t[last] - t[0]) * END;
  const step = i => `${x(i).toFixed(1)} ${y(v[i]).toFixed(1)}`, id = `water${made++}`;
  const shore = `M${v.map((_, i) => step(i)).join('L')}`;
  // Where the record breaks off the pen is lifted: nobody knows what was between.
  const line = v.map((_, i) => i && !breaks.includes(i - 1) ? `L${step(i)}` : `M${step(i)}h0`).join('');
  const level = goal === undefined ? '' : `<path class="goal" d="M0 ${y(goal).toFixed(1)}H${W}"/>`;
  const box = drawn('trail', `<clipPath id="${id}c"><path id="${id}" d="${shore}H${W}V${H}H0Z"/></clipPath><g clip-path="url(#${id}c)">${WATER.map(([c, down]) => `<use href="#${id}" y="${down}" class="${c}"/>`).join('')}</g>${level}<path class="line" d="${line}"/><path class="dots" d="${v.map((_, i) => `M${step(i)}h0`).join('')}"/>`, W, H, 'preserveAspectRatio="none"');
  const dots = box.querySelector('.dots');
  new ResizeObserver(() => { dots.style.display = box.clientWidth * END / W / last < APART ? 'none' : ''; }).observe(box);
  const sun = make('i', passed ? 'sun passed' : 'sun');
  sun.style.left = `${END / W * 100}%`; sun.style.top = `${y(v[last]) / H * 100}%`;
  box.append(sun, make('p', 'says', says, make('span', '', `: ${reads}`)));
  if (goal !== undefined) {
    const g = make('p', 'aim', aim);
    g.style.top = `${y(goal) / H * 100}%`;
    box.dataset.goal = y(v[0]) > y(goal) ? 'above' : 'below';
    box.append(g);
  }
  const at = make('i', 'at', make('i')), here = make('p', 'here');
  box.append(at, here);
  const find = px => {
    const r = box.getBoundingClientRect(), to = (px - r.left) / r.width * W;
    return points.reduce((a, _, i) => Math.abs(x(i) - to) <= Math.abs(x(a) - to) ? i : a, 0);
  };
  touch(box, `${says}: ${reads}`, points.length, find, i => {
    const p = points[i];
    box.classList.toggle('on', !!p);
    if (!p) return '';
    at.style.left = `${x(i) / W * 100}%`; at.style.setProperty('--y', `${y(p[1]) / H * 100}%`);
    // Its day and its figure stand over the point: the large figure is the latest one, and stays.
    here.replaceChildren(make('b', '', p[3]), p[2]);
    const half = here.offsetWidth / 2, wide = box.clientWidth;
    here.style.left = `${between(half + 6, x(i) / W * wide, wide - half - 6)}px`; here.style.top = `${y(p[1]) / H * box.clientHeight - 16}px`;
    return `${p[2]}, ${p[3]}`;
  });
  return box;
}

// ---------------------------------------------------------------- sets

/** Each set is a block with what was done cut into it. A set that went on, such as a drop set, is one block of its parts, joined on one
    base line, each as high as its weight is of the heaviest. A weight that is not the large one stands under its block. */
const blocks = sets => {
  const told = sets.under?.some(set => set.some(Boolean));
  return make('span', told ? 'blocks told-under' : 'blocks', ...sets.blocks.map((one, n) => {
    const parts = typeof one === 'string' ? [[one, 0]] : one.parts, top = Math.max(...parts.map(p => p[1]));
    return make('span', parts.length > 1 ? 'set steps' : 'set', ...parts.map(([word, weight], k) => {
      const block = make('i', '', word), under = sets.under?.[n]?.[k];
      block.style.setProperty('--share', String(1 - (top - weight) / (Math.abs(top) || 1)));
      return make('span', 'part', block, ...(under ? [make('em', '', k ? make('span', 'then', 'then ') : '', under)] : []));
    }));
  }));
};
/** The sign of a new best, the same on both cards: a small peak, and the word for it. */
const peak = () => make('span', 'new-best', drawn('peak', '<path d="M6 1L11.5 11H.5Z"/>', 12, 12), 'New best');

/** What a hand finds in rows of sets: a row, then each set in it that more is said of. list: what holds the rows. lines: [{row, sets, tell}],
    tell(name, figure) for a row's own words, or with nothing for at rest; with no tell they stand over the row, as a set's words
    stand over the set, so nothing moves. */
function reach(list, label, lines, name) {
  const tag = make('p', 'tag'), stops = lines.flatMap((l, i) => [{ i }, ...l.sets.blocks.map((one, n) => ({ i, says: one.says, on: l.row.querySelector('.blocks').children[n] })).filter(s => s.says)]);
  list.append(tag);
  const find = (x, y) => {
    const over = stops.findIndex(s => s.on && (r => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom)(s.on.getBoundingClientRect()));
    const i = lines.findIndex(l => y < l.row.getBoundingClientRect().bottom);
    return over < 0 ? stops.findIndex(s => s.i === (i < 0 ? lines.length - 1 : i)) : over;
  };
  touch(list, label, stops.length, find, at => {
    const stop = stops[at] ?? {}, { i } = stop, line = lines[i], own = line && !stop.says && !line.tell;
    const says = own ? line.sets.says?.join(' ') : stop.says, on = own ? line.row : stop.on;
    lines.forEach((l, n) => l.tell?.(...(n === i && !says && l.sets.says || [])));
    stops.forEach(s => s.on?.classList.toggle('picked', s.on === on));
    list.classList.toggle('tagged', !!says);
    tag.textContent = says ?? '';
    if (says) tag.style.bottom = `${list.getBoundingClientRect().bottom - on.getBoundingClientRect().top + 8}px`;
    return at < 0 ? '' : [name(i), says ?? lines[i].sets.says?.join(' ') ?? lines[i].sets.load].filter(Boolean).join(', ');
  });
}

/** Lifts in one message, a row each. */
function rows(all) {
  const lines = all.map(({ name, sets, best }) => {
    const called = make('span', '', make('span', '', name), ...(best ? [peak()] : [])), load = make('b', '', sets.load), row = make('li', '', called, blocks(sets), load), put = [swap(called), swap(load)];
    return { row, sets, tell: (...says) => put.forEach((p, i) => p(...(says[i] ? [says[i]] : []))) };
  }), box = make('div', 'rows', make('ul', '', ...lines.map(l => l.row)));
  reach(box, 'Lifts', lines, i => all[i].best ? `${all[i].name}, new best` : all[i].name);
  return box;
}

/** The sets of the one lift, under its figure. */
function alone(own) {
  const line = make('div', '', blocks(own)), box = make('div', 'alone', line);
  if (own.says || own.blocks.some(b => b.says)) reach(box, own.text || `${own.blocks.length} sets`, [{ row: line, sets: own }], () => '');
  return box;
}

/** A new best in one row: its sign, what it is, what it is now and what it was. */
const rise = ({ what, now, was }, says) => {
  const row = make('p', 'rise', peak(), make('b', '', now), make('small', '', what), make('small', '', `Was ${was}`));
  row.setAttribute('role', 'img');
  row.setAttribute('aria-label', `${says}. Was ${was}`);
  return row;
};

// ---------------------------------------------------------------- the card

/** flat: the day as a bar, for who likes it so, in place of a dial. */
function tile(t, only, flat) {
  const name = make('h3', '', t.name), figure = make('p', 'figure', t.figure ?? ''), words = make('div', 'words', name), box = make('section', 'tile', words);
  box.dataset.kind = t.kind;
  if (t.figure) { figure.style.setProperty('--letters', String(t.figure.length)); words.append(figure); }
  if (t.sets) words.append(alone(t.sets));
  if (t.rise) words.append(rise(t.rise, t.best));
  else if (t.best && !t.rows) words.append(make('p', 'best', t.best));
  if (t.note) words.append(make('p', 'note', t.note));
  let graph;
  if (t.trail) graph = trail(t.trail);
  else if (t.rows) graph = rows(t.rows);
  else if (t.dials?.length) {
    const own = only ? t.dials : t.dials.slice(0, 1), round = d => d.of && !flat, big = d => round(d) ? dial(d) : bar(d, t.when);
    if (own.length < 3) {
      const gauges = own.map(big);
      meals(gauges, t.foods, bubble(words));
      graph = make('div', 'dials', ...gauges.map(g => g.box));
    } else {
      const first = round(own[0]) ? [dial(own[0])] : [], one = together(own.slice(first.length), t.when);
      meals([...first, ...one.rows], t.foods, bubble(words), one.head);
      graph = make('div', 'dials many', ...first.map(g => g.box), one.box);
      box.style.setProperty('--rows', String(one.rows.length));
    }
  }
  if (graph) { graph.classList.add('graph'); box.append(graph); }
  return box;
}

/** What has no graph: a plain row each. A correction is drawn in its parts: what it is, large, and what it was under that. */
const plain = lines => make('ul', 'lines', ...lines.map(({ mark, name, words, figure, was, estimated, pairs = [], left }) => {
  const parted = was || pairs.length, small = text => make('small', '', text);
  const said = parted ? pairs.map(([now, old]) => make('span', 'pair', ...(now ? [now] : []), ...(old ? [small(`Was ${old}`)] : []))) : words ? [make('span', '', words)] : [];
  const li = make('li', '', make('p', '', make('b', '', name), ...said),
    ...(figure ? [make('strong', '', figure, ...(was ? [small(`Was ${was}`)] : []), ...(parted && estimated ? [small('Estimated')] : []))] : []), ...(parted && left ? [make('p', 'today', left)] : []));
  li.dataset.mark = mark;
  if (parted) li.classList.add('parted');
  return li;
}));

/** apart: each tile is a card by itself, as an example of 2 cards is. card: the same by its places, which is drawn where there is one. */
function draw({ tiles = [], lines = [], look = {}, apart = false, card }) {
  if (card) return put(places.card(card));
  const log = make('article', 'log');
  log.setAttribute('aria-label', 'Spotter');
  for (const some of apart ? tiles.map(t => [t]) : tiles.length ? [tiles] : []) {
    const all = make('div', 'tiles', ...some.map(t => tile(t, some.length === 1, look.chart === 'bar')));
    all.dataset.n = String(some.length);
    log.append(all);
  }
  if (lines.length) log.append(plain(lines));
  put(log);
}
function put(drawn) {
  root.replaceChildren(drawn);
  broad = tall = 0;
  size();
}

/** What only the drawn card can tell. A figure in tall letters is as large as its column lets it be, and sets that would break
    over 2 lines beside their name go under it. */
function fit() {
  places.fit(root);
  for (const list of root.querySelectorAll('.rows')) {
    list.classList.remove('under');
    list.classList.toggle('under', [...list.querySelectorAll('.blocks')].some(b => b.lastChild.offsetTop > b.firstChild.offsetTop));
  }
  for (const f of root.querySelectorAll('.figure')) {
    f.style.fontSize = '';
    if (f.scrollWidth > f.clientWidth && f.clientWidth) f.style.fontSize = `${Math.floor(parseFloat(getComputedStyle(f).fontSize) * f.clientWidth / f.scrollWidth)}px`;
  }
}

/** The figures that came beside the answer. An app may keep them back, and an answer may have none: then the answer's own first
    words, so no card is ever empty. */
function asked({ _meta, structuredContent, isError }) {
  const card = _meta?.[KEY];
  if (card?.card?.parts) return card;
  if (card?.tiles?.length || card?.lines?.length) return card;
  const said = String(structuredContent?.summary ?? '').split(/(?<=\.) /)[0].replace(/\.$/, '');
  return { lines: [isError || structuredContent?.error ? { mark: 'none', name: 'One try did not go in', words: 'Nothing from that try was saved' } : { mark: 'new', name: 'Logged', words: said }] };
}

/** The seal round a card lets no font file in. One handed over as bytes is not a file. */
const type = Promise.all(JSON.parse(document.getElementById('fonts').textContent).map(({ name, weight, data }) => {
  const f = new FontFace(name, Uint8Array.from(atob(data), c => c.charCodeAt(0)), { weight });
  document.fonts.add(f);
  return f.load();
})).catch(() => {});

async function show(result) {
  await Promise.race([type, new Promise(ok => setTimeout(ok, 1500))]);
  draw(asked(result));
}

let tall = 0, broad = 0;
/** Fits the card to its width and asks for its height. Called on a draw too: a frame that is off the screen is told of no change. */
function size() {
  const { width } = root.getBoundingClientRect();
  if (width !== broad) { broad = width; fit(); }
  const height = Math.ceil(root.getBoundingClientRect().height);
  if (height && height !== tall) notify('ui/notifications/size-changed', { height: tall = height });
}
new ResizeObserver(size).observe(root);
addEventListener('message', hear);
request('ui/initialize', { appInfo: { name: 'Spotter', version: '1' }, appCapabilities: { availableDisplayModes: ['inline'] }, protocolVersion: '2026-01-26' })
  .then(() => notify('ui/notifications/initialized'), () => {});
