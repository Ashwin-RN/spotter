// The card for a question's answer: its talk with the chat app around it. It holds nobody's data: what it draws comes beside the answer,
// and for another time it asks get_figures again through the chat app.
import { useLayoutEffect, useRef } from 'react';
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import { able, connect, notify, request, type Context, type Result } from './host';
import './look.css';
import { Placed, type Card, type Talk } from './placed';

const KEY = 'spotter/card'; // where the figures stand beside the answer

let context: Context = {}, tall = 0, dress: (() => void) | undefined, changed = '', worn = '';
/** An app keeps only the last word that a card gave it, so both things there are to say go together. */
const tell = () => { if (able('updateModelContext')) request('ui/update-model-context', { content: [{ type: 'text', text: [changed, worn].filter(Boolean).join(' ') }] }).catch(() => {}); };
const cardOf = (r: Result) => { const card = (r._meta?.[KEY] as { card?: Card } | undefined)?.card; return card?.parts && card; };
const saidIn = (r: Result) => String(r.structuredContent?.summary ?? '');
const ask = (show: string[], over: string | null) => request<Result>('tools/call', { name: 'get_figures', arguments: { show, ...(over ? { over } : {}) } });

/** The seal round a card lets no font file in. One handed over as bytes is not a file. */
const type = Promise.all((JSON.parse(document.getElementById('fonts')!.textContent!) as { name: string; weight: string; data: string }[]).map(({ name, weight, data }) => {
  const f = new FontFace(name, Uint8Array.from(atob(data), c => c.charCodeAt(0)), { weight });
  document.fonts.add(f);
  return f.load();
})).catch(() => {});

const talk: Talk = {
  async ask(show, over) {
    const r = await Promise.race([ask(show, over), new Promise<undefined>(ok => setTimeout(ok, 15_000, undefined))]).catch(() => undefined), card = r && !r.isError ? cardOf(r) : undefined;
    return card && { card, said: saidIn(r!) };
  },
  tell(names, said = '') {
    changed = `The person changed the Spotter card. It now shows: ${names.join(', ')}. ${said}`.trim();
    tell();
  },
  wore(out) {
    const words = wears.words(out);
    if (words === worn) return;
    worn = words;
    if (words || changed) tell();
  },
  height(px) { if (px && px !== tall && context.displayMode !== 'fullscreen') notify('ui/notifications/size-changed', { height: tall = px }); },
  now() {
    const full = context.displayMode === 'fullscreen', room = full ? 'inline' : 'fullscreen';
    const other = () => { request<{ mode: Context['displayMode'] }>('ui/request-display-mode', { mode: room }).then(r => { context = { ...context, displayMode: r.mode }; dress?.(); }, () => {}); };
    return { asks: able('serverTools'), full, most: context.containerDimensions?.maxHeight, other: context.availableDisplayModes?.includes(room) ? other : undefined };
  },
  hears(changed) { dress = () => { tall = 0; changed(); }; }
};

/** An answer whose card did not come, as in an old chat, or that has none: its own first sentence, so no card is ever empty. */
function Said({ words }: { words: string }) {
  const at = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const fit = () => talk.height(Math.ceil(at.current!.getBoundingClientRect().height)), seen = new ResizeObserver(fit);
    at.current!.replaceChildren(places.card({ parts: [], lines: [{ name: words }] }));
    fit(); seen.observe(at.current!);
    return () => seen.disconnect();
  }, [words]);
  return <div ref={at} />;
}

let root: ReturnType<typeof createRoot> | undefined, count = 0;
async function show(result: Result) {
  await Promise.race([type, new Promise(ok => setTimeout(ok, 1500))]); // widths are measured in the card's own letters
  const card = cardOf(result), words = result.isError ? 'Not read. The chat says why' : (saidIn(result).split(/(?<=\.) /)[0] || 'Nothing to draw. The chat has the answer').replace(/\.$/, '');
  root ??= createRoot(document.getElementById('root')!);
  flushSync(() => root!.render(card ? <Placed key={++count} first={card} talk={talk} /> : <Said words={words} />));
}
connect({ result: show, context: next => {
  context = { ...context, ...next };
  for (const [side, px] of Object.entries(next.safeAreaInsets ?? {})) document.documentElement.style.setProperty(`--safe-${side}`, `${Number(px)}px`);
  dress?.();
} }).catch(() => {});
