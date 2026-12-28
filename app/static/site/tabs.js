// The 4 signed-in pages: a meal picked out of the day, a day read along a line, a day read off the 7 bars. With scripts off
// every row still opens and every link still leads. No figure is worked out here: each is the server's, already in words.

// An address that points into a fold inside a fold: page.js opens the nearest, this the ones round it.
const unfold = () => { for (let at = location.hash && document.getElementById(location.hash.slice(1)); at; at = at.parentElement) if (at.tagName === 'DETAILS') at.open = true; };
addEventListener('hashchange', unfold); unfold();

// What a page says at rest, and the way back to it.
const words = place => {
  const kept = [...place.childNodes];
  return { say: text => place.replaceChildren(text), rest: () => place.replaceChildren(...kept) };
};

// What a page does once it stands: at the first load, and when a tab that was loaded ahead takes its place.
const begin = () => {
  // Today: opening a meal turns its share of the dial and the bars gold, and the figures become the meal's.
  const day = document.querySelector('[data-eaten]');
  if (day) {
    const meals = [...document.querySelectorAll('[data-meal]')], big = words(day.querySelector('[data-big]')), name = words(day.querySelector('h2')), note = words(day.querySelector('[data-note]'));
    const rows = [...day.querySelectorAll('[data-picks]')].map(row => ({ picks: row.dataset.picks.split('|'), said: words(row.querySelector('.said')) }));
    const show = () => {
      const picked = meals.find(meal => meal.open);
      for (const meal of meals) meal.classList.toggle('lit', meal === picked);
      for (const share of day.querySelectorAll('[data-pick]')) share.toggleAttribute('hidden', share.dataset.pick !== picked?.dataset.meal);
      if (!picked) return [big, name, note, ...rows.map(row => row.said)].forEach(place => place.rest());
      big.say(picked.dataset.figure); name.say(picked.dataset.name);
      note.say([...picked.querySelectorAll('.entry-name')].map(food => food.textContent).join(', '));
      for (const row of rows) { const figure = document.createElement('b'); figure.textContent = row.picks[picked.dataset.meal]; row.said.say(figure); }
    };
    for (const meal of meals) meal.addEventListener('toggle', () => { if (meal.open) for (const other of meals) if (other !== meal) other.open = false; show(); });
    show();
  }

  // A line over days: a finger, a mouse or the arrow keys along it read a day. Away from it, or Escape, is the page at rest.
  for (const box of document.querySelectorAll('[data-read]')) {
    const trail = box.querySelector('.trail');
    if (!trail) continue;
    const points = JSON.parse(trail.dataset.points), sun = trail.querySelector('.sun'), last = points.length - 1;
    const name = words(box.querySelector('[data-read-name]')), figure = words(box.querySelector('[data-read-figure]')), noted = box.querySelector('[data-read-note]'), note = noted && words(noted), dots = trail.querySelectorAll('.weighed');
    const head = box.querySelector('[data-read-name]').parentElement;
    let at = null;
    const read = i => {
      if (i === null) head.style.minHeight = ''; else if (at === null) head.style.minHeight = `${head.offsetHeight}px`;  // so the line stays under the finger
      at = i;
      const [across, down, on, said, weighed] = points[i ?? last];
      sun.setAttribute('cx', `${across}%`); sun.setAttribute('cy', down); sun.classList.toggle('read', i !== null);
      dots.forEach((dot, n) => dot.classList.toggle('read', n === i));
      if (i === null) { name.rest(); figure.rest(); note?.rest(); } else { name.say(on); figure.say(said); note?.say(weighed ?? ''); }
      trail.setAttribute('aria-valuenow', i ?? last); trail.setAttribute('aria-valuetext', `${on}: ${said}${weighed ? `. ${weighed}` : ''}`);
    };
    const near = event => {
      const { left, width } = trail.getBoundingClientRect(), x = (event.clientX - left) / width * 100;
      read(points.reduce((best, point, i) => Math.abs(point[0] - x) < Math.abs(points[best][0] - x) ? i : best, 0));
    };
    trail.tabIndex = 0; trail.setAttribute('role', 'slider'); trail.setAttribute('aria-label', [...trail.querySelectorAll('.water > :is(title, desc)')].map(said => said.textContent).join('. '));
    trail.setAttribute('aria-valuemin', 0); trail.setAttribute('aria-valuemax', last); read(null);
    trail.addEventListener('pointerdown', near); trail.addEventListener('pointermove', near);
    trail.addEventListener('pointerleave', () => read(null)); trail.addEventListener('blur', () => read(null));
    trail.addEventListener('keydown', event => {
      const to = { ArrowLeft: (at ?? last) - 1, ArrowDown: (at ?? last) - 1, ArrowRight: (at ?? last) + 1, ArrowUp: (at ?? last) + 1, Home: 0, End: last }[event.key];
      if (event.key === 'Escape') read(null);
      if (to !== undefined) { event.preventDefault(); read(Math.min(Math.max(to, 0), last)); }
    });
  }

  // Progress: a tap on one of the 7 days reads it, and offers its page. A second tap is back to the average.
  for (const part of document.querySelectorAll('[data-week]')) {
    const name = words(part.querySelector('[data-read-name]')), figure = words(part.querySelector('[data-read-figure]')), note = part.querySelector('[data-read-note]'), link = part.querySelector('[data-day-link]'), days = [...part.querySelectorAll('[data-day]')];
    for (const one of days) one.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      const on = one.classList.toggle('on');
      for (const other of days) if (other !== one) other.classList.remove('on');
      if (on) { name.say(one.dataset.day); figure.say(one.dataset.kcal); link.href = one.href; } else { name.rest(); figure.rest(); }
      note.hidden = on; link.hidden = !on;
    });
  }
};
begin();

// The tabs. A tap answers at once, while its page is on the way. Today's goes to the day itself while it is still that day, one
// trip to the server and not the two that /today takes. Once a page is there its script asks for the other tabs, one after
// another, and a tap on one that has come shows it with no wait (contract signed-in-look.md, decision 22). They are kept in this
// page's memory alone, for a minute, and go when the person leaves for another window or an app, or sends a form: that is when something
// is logged. With none at hand, a tap goes the usual way.
const KEPT = 60_000, SOON = 300, copies = new Map();
let from = Date.now(), held = 0, away = false, soon, road, shown = location.pathname + location.search;
const tabs = () => [...document.querySelectorAll('.tab')], stands = () => document.querySelector('main').dataset;
const sameDay = () => Date.now() - from < stands().todayLasts * 1000;
const address = tab => new URL(tab.matches('.tab-today') && stands().today && sameDay() ? stands().today : tab.href, location).pathname;
const ready = path => { const copy = copies.get(path); return copy && Date.now() - copy.at < KEPT && sameDay() ? copy : undefined; };
const wanted = () => tabs().map(address).filter(path => path !== location.pathname && !ready(path));
// Whose page it is, by its session's own token, and which sheet and scripts it was written for.
const made = page => [page.querySelector('.sign-out input').value, ...[...page.querySelectorAll('link[rel=stylesheet], script[src]')].map(file => file.getAttribute('href') ?? file.getAttribute('src'))].join();
const halt = () => { clearTimeout(soon); road?.abort(); soon = road = undefined; };
const left = () => { away = true; halt(); copies.clear(); }, here = () => { away = false; alive(); };

const ahead = async () => {
  soon = undefined;
  if (road || away || document.hidden) return;
  const mine = road = new AbortController();
  try {
    for (const path of wanted()) {
      const at = Date.now(), answer = await fetch(path, { headers: { 'Spotter-Ahead': '1' }, cache: 'no-store', redirect: 'manual', priority: 'low', signal: mine.signal });
      const page = answer.status === 200 && new DOMParser().parseFromString(await answer.text(), 'text/html');
      if (mine.signal.aborted) return;
      if (!page || !('ahead' in page.body.dataset) || made(page) !== made(document)) throw answer;
      copies.set(path, { at, page });
    }
  } catch { if (!mine.signal.aborted) held = Date.now() + KEPT; }  // refused, moved on or no road: the tabs go the usual way
  if (road === mine) road = undefined;
};
// Asked again at a sign of life, so nothing is fetched for a page that lies there unread.
const alive = () => {
  const line = navigator.connection;
  if (soon || road || away || !sameDay() || Date.now() < held || !('ahead' in document.body.dataset) || line?.saveData || /2g$/.test(line?.effectiveType) || !wanted().length) return;
  soon = setTimeout(ahead, SOON);
};

const show = ({ at, page }, y) => {
  halt(); copies.delete(location.pathname);
  document.title = page.title; document.body = page.body; from = at; shown = location.pathname + location.search;
  begin(); copying(); follow(); scrollTo(0, y);
  const main = document.querySelector('main'); main.tabIndex = -1; main.focus({ preventScroll: true });
  alive();
};
const follow = () => {
  for (const tab of tabs()) tab.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const path = address(tab), copy = path !== location.pathname && ready(path);
    if (copy) {
      event.preventDefault();
      history.replaceState({ y: scrollY }, ''); history.pushState(null, '', path);
      return show(copy, 0);
    }
    left();
    if (tab.matches('.tab-today')) tab.href = path;
    for (const other of tabs()) other.classList.toggle('going', other === tab);
  });
};
follow();

// Back and forward between tabs shown this way. replace, and not reload, which would send a form again if one made this page.
addEventListener('popstate', event => {
  if (location.pathname + location.search === shown) return;
  const copy = !location.search && ready(location.pathname);
  if (copy) show(copy, event.state?.y ?? 0); else { left(); location.replace(location.pathname + location.search); }
});
addEventListener('blur', left); addEventListener('pagehide', left); addEventListener('submit', left);
document.addEventListener('visibilitychange', () => document.hidden ? left() : here());
for (const sign of ['focus', 'pointerdown', 'keydown']) addEventListener(sign, here);
for (const sign of ['pointermove', 'scroll']) addEventListener(sign, alive, { passive: true });
addEventListener('pageshow', () => { for (const tab of tabs()) tab.classList.remove('going'); here(); });
