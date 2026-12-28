// The 4 signed-in pages: a meal picked out of the day, a day read along a line, a day read off the 7 bars. With scripts off
// every row still opens and every link still leads. No figure is worked out here: each is the server's, already in words.

// An address that points into a fold inside a fold: page.js opens the nearest, this the ones round it.
const unfold = () => { for (let at = location.hash && document.getElementById(location.hash.slice(1)); at; at = at.parentElement) if (at.tagName === 'DETAILS') at.open = true; };
addEventListener('hashchange', unfold); unfold();

// A tab answers the touch at once, while its page is on the way. Today's goes to the day itself while it is still that day,
// one trip to the server and not the two that /today takes.
const tabs = [...document.querySelectorAll('.tab')], { today, todayLasts } = document.querySelector('main').dataset, opened = Date.now();
for (const tab of tabs) tab.addEventListener('click', event => {
  if (event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (tab.matches('.tab-today') && today && Date.now() - opened < todayLasts * 1000) tab.href = today;
  for (const other of tabs) other.classList.toggle('going', other === tab);
});
addEventListener('pageshow', () => { for (const tab of tabs) tab.classList.remove('going'); });

// What a page says at rest, and the way back to it.
const words = place => {
  const kept = [...place.childNodes];
  return { say: text => place.replaceChildren(text), rest: () => place.replaceChildren(...kept) };
};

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
