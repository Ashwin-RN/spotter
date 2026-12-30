// The card for a question's answer: what the answer read, how far back it goes, and the ways to change that. It holds nobody's data:
// what it draws comes beside the answer, and for another time it asks get_figures again through the chat app.
import { AnimatePresence, domMax, LazyMotion } from 'motion/react';
import * as m from 'motion/react-m';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import { bitsOf, kept, things, type Card } from './card';
import { able, connect, notify, request, type Context, type Result } from './host';
import './look.css';
import { SPRING } from './motion';
import { Draw, ReadDay, type Day } from './parts';
import { Placed, type Card as ByPlaces, type Talk } from './placed';

const KEY = 'spotter/card'; // where the figures stand beside the answer
const TIMES = [['1w', '1 week'], ['4w', '4 weeks'], ['12w', '12 weeks'], ['1y', '1 year'], ['all', 'All']] as const; // app/pieces.py, PERIODS
const PICTURES = 1; // in a chat: so many are drawn, and the rest are said in one figure
const HOW_YOU_ARE = 'trends'; // the answer whose parts are offered to add: what this person logs most

let context: Context = {}, tall = 0, put: ((r: Result) => void) | undefined, dress: (() => void) | undefined;
const cardOf = (r: Result) => r._meta?.[KEY] as Card | undefined;
const saidIn = (r: Result) => String(r.structuredContent?.summary ?? '');
const ask = (show: string[], over: string | null) => request<Result>('tools/call', { name: 'get_figures', arguments: { show, ...(over ? { over } : {}) } });

function App({ first }: { first: Result }) {
  const [card, setCard] = useState(cardOf(first)), [words, setWords] = useState(saidIn(first)), [failed, setFailed] = useState(!!first.isError);
  const [off, setOff] = useState<ReadonlySet<string>>(new Set()), [open, setOpen] = useState(false), [others, setOthers] = useState<[string, string][]>(), [busy, setBusy] = useState(''), [sorry, setSorry] = useState('');
  const [full, setFull] = useState(context.displayMode === 'fullscreen'), [pictures, setPictures] = useState(PICTURES), turn = useRef(0), panel = useRef<HTMLElement>(null);
  const [passing, setPassing] = useState<number | null>(null), [stays, setStays] = useState<number | null>(null);
  const day = useMemo<Day>(() => ({ t: passing ?? stays, kept: stays, read(t, keep) { if (keep) setStays(t); setPassing(keep ? null : t); }, leave: () => setPassing(null), free() { setStays(null); setPassing(null); } }), [passing, stays]);
  useLayoutEffect(() => { document.documentElement.dataset.room = full ? 'full' : 'chat'; }, [full]);
  const bits = useMemo(() => card ? bitsOf(card, off, full ? Infinity : pictures) : [], [card, off, full, pictures]);

  /** The height: what the card is, never what the chat has no room for. Past that a picture gives way to its figure. */
  const fit = useCallback(() => {
    if (context.displayMode === 'fullscreen' || !panel.current?.clientWidth) return;
    const height = Math.ceil(panel.current.getBoundingClientRect().height), most = context.containerDimensions?.maxHeight;
    if (most && height > most && pictures > 0 && bits.length > 1) return setPictures(pictures - 1);
    if (height && height !== tall) notify('ui/notifications/size-changed', { height: tall = height });
  }, [pictures, bits.length]);
  // Once the graphs have their widths, and not only when a frame is drawn: a chat may draw none while the card is out of sight.
  useLayoutEffect(() => { queueMicrotask(fit); const seen = new ResizeObserver(fit); seen.observe(panel.current!); return () => seen.disconnect(); }, [fit]);
  useEffect(() => {
    put = r => { turn.current++; setCard(cardOf(r)); setWords(saidIn(r)); setFailed(!!r.isError); setOff(new Set()); setPictures(PICTURES); setBusy(''); setSorry(''); day.free(); };
    dress = () => { tall = 0; setFull(context.displayMode === 'fullscreen'); };
  });

  /** Asks for the card once more. The last tap wins; without an answer the card stays as it was. */
  async function again(what: string, show: string[], over: string | null) {
    const mine = ++turn.current;
    setBusy(what); setSorry('');
    const r = await Promise.race([ask(show, over), new Promise<undefined>(ok => setTimeout(ok, 15_000, undefined))]).catch(() => undefined);
    if (mine !== turn.current) return;
    setBusy('');
    const next = r && !r.isError ? cardOf(r) : undefined;
    if (!next) return setSorry('That did not come through. Ask in the chat');
    setCard(next); setPictures(PICTURES); day.free();
    tell(bitsOf(next, off, 0).map(b => b.name), saidIn(r!));
  }
  /** What stands on the card now, told to the assistant after the person changed it. */
  function tell(names: string[], said = '') {
    if (able('updateModelContext')) request('ui/update-model-context', { content: [{ type: 'text', text: `The person changed the Spotter card. It now shows: ${names.join(', ')}. ${said}`.trim() }] }).catch(() => {});
  }
  function change() {
    setOpen(!open);
    if (open || others || !asks) return;
    ask([HOW_YOU_ARE], null).then(r => setOthers([...things(cardOf(r))]), () => setOthers([]));
  }
  function take(show: string) { const next = new Set([...off, show]); setOff(next); tell(bitsOf(card!, next, 0).map(b => b.name)); }
  function add(show: string) {
    if (off.has(show)) { const next = new Set([...off].filter(s => s !== show)); setOff(next); return tell(bitsOf(card!, next, 0).map(b => b.name)); }
    again(show, [...card!.ask.show, show], card!.ask.over);
  }

  const asks = able('serverTools') && !!card?.ask.show.length, room = full ? 'inline' : 'fullscreen', opens = context.availableDisplayModes?.includes(room);
  if (!card) return <article ref={panel} className="card" aria-label="Spotter"><section className="bit words-bit"><p className="note">{failed ? 'Not read. The chat says why' : kept(words.split(/(?<=\.) /)[0] || 'Nothing to draw. The chat has the answer').replace(/\.$/, '')}</p></section></article>;
  const has = new Set(bits.map(b => b.show)), chips = [...new Map([...[...things(card)].filter(([s]) => off.has(s)), ...(others ?? [])])].filter(([s]) => !has.has(s));
  return <LazyMotion features={domMax} strict><ReadDay value={day}><article ref={panel} className="card" aria-label="Spotter" aria-busy={!!busy} data-room={full ? 'full' : 'chat'}>
    {bits.length > 1 && card.title !== bits[0].name && !card.title.startsWith(`${bits[0].name}, with `) && <h2>{card.title}</h2>}
    <div className="bits"><AnimatePresence initial={false} mode="popLayout">{bits.map(b =>
      <m.section key={b.id} layout="position" className={`bit ${'line' in b ? b.picture ? 'line-bit' : 'number' : b.picture ? `${b.part.kind}-bit` : 'words-bit'}`} data-show={b.show} aria-label={b.name} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ ...SPRING, opacity: { duration: .2 } }}>
        <Draw bit={b} />
        {open && bits.length > 1 && <button type="button" className="off" aria-label={`Take off ${b.name}`} onClick={() => take(b.show)}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17" /></svg></button>}
      </m.section>)}</AnimatePresence></div>
    {(asks || opens) && <div className="bar">
      {asks && card.ask.over && <div className="times" role="group" aria-label="How far back">{TIMES.map(([over, name]) => <button type="button" key={over} aria-label={name} aria-pressed={over === card.ask.over} data-busy={busy === over || undefined} onClick={() => { if (over !== card.ask.over || busy) again(over, card.ask.show, over); }}><span className="long">{name}</span><span className="brief">{over === 'all' ? name : over}</span></button>)}</div>}
      <span className="ends">{asks && <button type="button" aria-expanded={open} onClick={change}>{open ? 'Done' : 'Change'}</button>}
        {opens && <button type="button" aria-label={full ? 'Back to the chat' : 'Open the full page'} onClick={() => request<{ mode: Context['displayMode'] }>('ui/request-display-mode', { mode: room }).then(r => { context = { ...context, displayMode: r.mode }; dress?.(); }, () => {})}><svg viewBox="0 0 24 24" aria-hidden="true"><path d={full ? 'M10 4v6H4M10 10L4 4M14 20v-6h6M14 14l6 6' : 'M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7'} /></svg></button>}</span>
    </div>}
    {open && <div className="more"><p>{others ? chips.length ? 'Add to this card' : 'Everything you log most is here' : 'Looking at what you log'}</p><div>{chips.map(([show, name]) => <button type="button" key={show} data-busy={busy === show || undefined} onClick={() => add(show)}>{name}</button>)}</div></div>}
    {sorry && <p className="sorry" role="status">{sorry}</p>}
  </article></ReadDay></LazyMotion>;
}

/** The seal round a card lets no font file in. One handed over as bytes is not a file. */
const type = Promise.all((JSON.parse(document.getElementById('fonts')!.textContent!) as { name: string; weight: string; data: string }[]).map(({ name, weight, data }) => {
  const f = new FontFace(name, Uint8Array.from(atob(data), c => c.charCodeAt(0)), { weight });
  document.fonts.add(f);
  return f.load();
})).catch(() => {});

/** The card by its places, which stands beside what the old drawing takes. */
const placesOf = (r: Result) => (r._meta?.[KEY] as { card?: ByPlaces } | undefined)?.card;
const talk: Talk = {
  async ask(show, over) {
    const r = await Promise.race([ask(show, over), new Promise<undefined>(ok => setTimeout(ok, 15_000, undefined))]).catch(() => undefined), card = r && !r.isError ? placesOf(r) : undefined;
    return card?.parts && { card, said: saidIn(r!) };
  },
  tell(names, said = '') {
    if (able('updateModelContext')) request('ui/update-model-context', { content: [{ type: 'text', text: `The person changed the Spotter card. It now shows: ${names.join(', ')}. ${said}`.trim() }] }).catch(() => {});
  },
  height(px) { if (px && px !== tall) notify('ui/notifications/size-changed', { height: tall = px }); },
  now() {
    const full = context.displayMode === 'fullscreen', room = full ? 'inline' : 'fullscreen';
    const other = () => { request<{ mode: Context['displayMode'] }>('ui/request-display-mode', { mode: room }).then(r => { context = { ...context, displayMode: r.mode }; dress?.(); }, () => {}); };
    return { asks: able('serverTools'), full, most: context.containerDimensions?.maxHeight, other: context.availableDisplayModes?.includes(room) ? other : undefined };
  },
  hears(changed) { dress = () => { tall = 0; changed(); }; }
};

let root: ReturnType<typeof createRoot> | undefined, count = 0;
async function show(result: Result) {
  await Promise.race([type, new Promise(ok => setTimeout(ok, 1500))]); // widths are measured in the card's own letters
  const card = placesOf(result);
  if (!card && put) return put(result);
  root ??= createRoot(document.getElementById('root')!);
  flushSync(() => root!.render(card ? <Placed key={++count} first={card} talk={talk} /> : <App first={result} />));
}
connect({ result: show, context: next => {
  context = { ...context, ...next };
  for (const [side, px] of Object.entries(next.safeAreaInsets ?? {})) document.documentElement.style.setProperty(`--safe-${side}`, `${Number(px)}px`);
  dress?.();
} }).catch(() => {});
