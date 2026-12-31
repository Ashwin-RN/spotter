// The card for something just logged: the talk with the chat app around it. What it is handed (app/services/cards.py) is drawn by look.js,
// which stands before it in the page. Nothing is loaded from anywhere.
'use strict';

const KEY = 'spotter/card'; // where the figures stand beside the answer
const root = document.getElementById('root');

// ---------------------------------------------------------------- the talk with the chat app: MCP Apps, 2026-01-26

const waiting = new Map();
let count = 0;
// The card cannot know the app's address. It says that it is there, how tall it is, and what of a person's own look had no room on it.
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

// ---------------------------------------------------------------- the card

/** The card that came beside the answer. An app may keep it back, and an answer may have none that is drawn today, as in an old chat:
    then the answer's own first sentence, with the one after it where the first is only its day, so no card is ever empty. */
function cardOf({ _meta, structuredContent, isError }) {
  const card = _meta?.[KEY]?.card;
  if (card?.parts) return card;
  const summary = String(structuredContent?.summary ?? ''), said = (/^.{16,}?(?=\.(?: |$))/.exec(summary)?.[0] ?? summary).replace(/\.$/, '');  // "Thu 17 Dec." says nothing by itself
  return { parts: [], lines: [isError || structuredContent?.error ? { mark: 'none', name: 'One try did not go in', words: 'Nothing from that try was saved' } : { mark: 'new', name: 'Logged', words: said }] };
}

/** The seal round a card lets no font file in. One handed over as bytes is not a file. */
const type = Promise.all(JSON.parse(document.getElementById('fonts').textContent).map(({ name, weight, data }) => {
  const f = new FontFace(name, Uint8Array.from(atob(data), c => c.charCodeAt(0)), { weight });
  document.fonts.add(f);
  return f.load();
})).catch(() => {});

async function show(result) {
  await Promise.race([type, new Promise(ok => setTimeout(ok, 1500))]);
  const card = cardOf(result);
  root.replaceChildren(places.card(card), ...(card.steps ? [steps(card)] : []));
  broad = tall = 0;
  size();
}

/** The names of the other cards that an example of a look can be seen on, a line under the one that is drawn. */
function steps(card) {
  const row = document.createElement('div');
  row.className = 'steps';
  row.append(...card.steps.map(({ name, parts }, i) => {
    const b = document.createElement('button'), words = document.createElement('span');
    Object.assign(b, { type: 'button', ariaPressed: String(!i) }).append(words);
    words.textContent = name;
    b.onclick = () => {
      for (const e of row.children) e.ariaPressed = String(e === b);
      root.firstChild.replaceWith(places.card({ ...card, parts }));
      broad = 0;
      size();
    };
    return b;
  }));
  return row;
}

let tall = 0, broad = 0;
/** Fits the card to its width and asks for its height. Called on a draw too: a frame that is off the screen is told of no change. */
function size() {
  const { width } = root.getBoundingClientRect();
  if (width !== broad) { broad = width; tell(wears.fit(root)); }
  const height = Math.ceil(root.getBoundingClientRect().height);
  if (height && height !== tall) notify('ui/notifications/size-changed', { height: tall = height });
}

let hears = false, told = '';
/** Tells the assistant what went of the person's own look, so that it can mend the look: it sees no card. */
function tell({ left, why } = { left: [] }) {
  const words = left.length ? `The person's own look was not drawn whole on this card. Left off: ${left.join(', ')}. Why: ${why.slice(0, 4).join('. ')}.` : '';
  if (hears && words && words !== told) request('ui/update-model-context', { content: [{ type: 'text', text: words }] }).catch(() => {});
  told = words;
}
new ResizeObserver(size).observe(root);
addEventListener('message', hear);
request('ui/initialize', { appInfo: { name: 'Spotter', version: '1' }, appCapabilities: { availableDisplayModes: ['inline'] }, protocolVersion: '2026-01-26' })
  .then(app => { hears = !!app?.hostCapabilities?.updateModelContext; notify('ui/notifications/initialized'); }, () => {});
