// The card of an answer by its places (docs/contracts/card-says.md). What a thing looks like is drawn by app/cards/look.js, the same for
// both cards: this file has what only a question's card has, which is several things, less room, and the ways to change it.
import { domMax, LazyMotion } from 'motion/react';
import * as m from 'motion/react-m';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Figure, type Muscles } from './figure';
import { glide, SPRING } from './motion';

export type Card = { parts: Thing[]; title?: string; ask?: { show: string[]; over: string | null } };
/** The chat app around the card, as the card needs it (main.tsx). */
export type Talk = {
  /** The figures of these things once more. Nothing where they did not come. */
  ask(show: string[], over: string | null): Promise<{ card: Card; said: string } | undefined>;
  tell(names: string[], said?: string): void;
  /** What of the person's own look had no room on the card. */
  wore(worn?: Worn): void;
  height(px: number): void;
  /** What the app allows now: asking again, the whole page, how high a card may be, and the way to the other room. */
  now(): { asks: boolean; full: boolean; most?: number; other?: () => void };
  hears(changed: () => void): void;
};
const HOW_YOU_ARE = 'trends'; // the answer whose rows are offered to add: what this person logs most
const OF_NO_THING = 'goal:'; // a row's id where it is a goal and of no 1 thing, so there is nothing to add
const rowsOf = (card?: Card) => (card?.parts ?? []).flatMap(p => p.compared).flatMap(r => r.rows ?? [r]).flatMap(r => r.id && r.name && !r.id.startsWith(OF_NO_THING) ? [[r.id, r.name] as const] : []);

/** One thing, drawn once for what it was handed. Its graphs glide from what they were. */
function Drawn({ part, brief, picture, row }: { part: Thing; brief: boolean; picture: boolean; row?: Element }) {
  const [frame] = useState(() => document.createElement('div')), body = !brief && picture && part.picture?.kind === 'body' ? part.picture as unknown as Muscles : undefined; // the 1 picture that this card alone has
  const at = useRef<HTMLDivElement>(null), stood = useRef<Mark[][]>([]);
  useLayoutEffect(() => {
    const on = document.activeElement as HTMLElement, old = stood.current;
    at.current!.replaceChildren(brief ? places.brief(part) : places.part(part, { picture, row, own: body && frame }));
    if (on.isConnected && on !== document.activeElement) on.focus({ preventScroll: true }); // a button of the row was only moved
    places.fit(at.current!);
    const stops = [...at.current!.querySelectorAll<Plotted>('.plotted')].map((graph, i) => {
      if (!old[i]) return void (stood.current[i] = graph.marks());
      graph.classList.add('glides');
      return glide(old[i], graph.marks(), now => { graph.draw(stood.current[i] = now); });
    });
    stood.current.length = stops.length;
    return () => stops.forEach(stop => stop?.());
  }, [part, brief, picture, row]);
  return <><div ref={at} />{body && createPortal(<Figure name={part.name} {...body} />, frame)}</>;
}
/** How far back the card goes. 1 tap moves every graph on it. The words are cut short where the row has no room for them (the sheet). */
const Periods = ({ of: { list, chosen }, busy, take }: { of: NonNullable<NonNullable<Thing['picture']>['periods']>; busy: string; take: (id: string) => void }) => list.map(([id, name]) =>
  <button type="button" key={id} aria-label={name} aria-pressed={id === chosen} data-busy={busy === id || undefined} onClick={() => { if (id !== chosen || busy) take(id); }}>
    <span className="in-full">{name}</span><span className="cut-short">{id.length < name.length ? id.toUpperCase() : name}</span></button>);

export function Placed({ first, talk }: { first: Card; talk: Talk }) {
  const [card, setCard] = useState(first), [off, setOff] = useState<ReadonlySet<string>>(new Set()), [open, setOpen] = useState(false), [others, setOthers] = useState<(readonly [string, string])[]>();
  const [busy, setBusy] = useState(''), [sorry, setSorry] = useState(''), [now, setNow] = useState(talk.now), [roomy, setRoomy] = useState(true), turn = useRef(0), whole = useRef<HTMLElement>(null);
  const shown = card.parts.filter(p => !off.has(p.id)), { asks, full, most, other } = now, sent = card.ask ?? { show: [], over: null }, can = asks && sent.show.length > 0;
  // In a chat 1 picture is drawn, and what comes after it is a row each. The full page has room for them all.
  const pictured = shown.findIndex(p => p.picture), lead = full || pictured < 0 ? shown.length : pictured, gives = !full && pictured >= 0 && roomy;

  // 1 row of periods, under the first graph that has them. It is 1 element, so a button keeps its place under the hand that tapped it.
  const [row] = useState(() => Object.assign(document.createElement('div'), { className: 'periods', role: 'group', ariaLabel: 'How far back' })), timed = can ? shown.findIndex((p, i) => i <= lead && p.picture?.periods) : -1;

  /** Lays the card out for its width, in the person's look, and looks at what came of it. Once for what is drawn and how wide it is: a card
      that is looked at again stands still (app/cards/look.js), so one that is only told more of the app around it goes on moving. */
  const broad = useRef(0), wear = useCallback(() => {
    if (!(broad.current = whole.current?.clientWidth ?? 0)) return;
    whole.current!.classList.add('is-measured');
    talk.wore(wears.fit(whole.current!.parentElement!));
    whole.current!.classList.remove('is-measured');
  }, [talk]);
  /** The height: what the card is, never what the chat has no room for. Past that the picture gives way to its figure. */
  const fit = useCallback(() => {
    if (!whole.current?.clientWidth) return;
    if (whole.current.clientWidth !== broad.current) wear();
    if (full) return;
    const height = Math.ceil(whole.current.getBoundingClientRect().height);
    if (most && height > most && gives) return setRoomy(false);
    talk.height(height);
  }, [full, most, gives, talk, wear]);
  useLayoutEffect(wear, [wear, card, off, open, others, sorry, roomy, full]);
  useLayoutEffect(fit); // before a frame is drawn, and a chat may draw none while the card is out of sight
  useLayoutEffect(() => { const seen = new ResizeObserver(fit); seen.observe(whole.current!); return () => seen.disconnect(); }, [fit]);
  useLayoutEffect(() => { document.documentElement.dataset.room = full ? 'full' : 'chat'; }, [full]);
  useEffect(() => talk.hears(() => { setNow(talk.now()); setRoomy(true); }), [talk]);

  const names = (of: Card, without = off) => of.parts.filter(p => !without.has(p.id)).map(p => p.name);
  /** Asks for the card once more. The last tap wins; without an answer the card stays as it was. */
  async function again(what: string, show: string[], over: string | null) {
    const mine = ++turn.current;
    setBusy(what); setSorry('');
    const next = await talk.ask(show, over);
    if (mine !== turn.current) return;
    setBusy('');
    if (!next) return setSorry('That did not come through. Ask in the chat');
    setCard(next.card); setRoomy(true);
    talk.tell(names(next.card), next.said);
  }
  function change() {
    setOpen(!open);
    if (!open && !others) talk.ask([HOW_YOU_ARE], null).then(r => setOthers(rowsOf(r?.card)));
  }
  const leave = (next: ReadonlySet<string>) => { setOff(next); talk.tell(names(card, next)); };
  const add = (id: string) => off.has(id) ? leave(new Set([...off].filter(x => x !== id))) : again(id, [...sent.show, id], sent.over);

  const has = new Set(shown.map(p => p.id)), chips = [...new Map([...card.parts.map(p => [p.id, p.name] as const), ...(others ?? [])])].filter(([id]) => !has.has(id));
  const title = shown.length > 1 && card.title && card.title !== shown[0].name && !card.title.startsWith(`${shown[0].name}, with `) && card.title;
  return <LazyMotion features={domMax} strict><article ref={whole} className="places" aria-label="Spotter" aria-busy={!!busy} data-room={full ? 'full' : 'chat'}><div className="panel">
    {title && <h2 className="heading">{title}</h2>}
    <div className="things">{shown.map((p, i) => <m.div key={p.id} layout="position" transition={SPRING} className={open && shown.length > 1 ? 'one-of loose' : 'one-of'}>
      <Drawn part={p} brief={i > lead} picture={full || roomy} row={i === timed ? row : undefined} />
      {open && shown.length > 1 && <button type="button" className="take-off" aria-label={`Take off ${p.name}`} onClick={() => leave(new Set([...off, p.id]))}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17" /></svg></button>}
    </m.div>)}</div>
    {timed >= 0 && createPortal(<Periods of={shown[timed].picture!.periods!} busy={busy} take={id => again(id, sent.show, id)} />, row)}
    {(can || other) && <div className="foot">
      {can && <button type="button" aria-expanded={open} onClick={change}>{open ? 'Done' : 'Change'}</button>}
      {other && <button type="button" aria-label={full ? 'Back to the chat' : 'Open the full page'} onClick={other}><svg viewBox="0 0 24 24" aria-hidden="true"><path d={full ? 'M10 4v6H4M10 10L4 4M14 20v-6h6M14 14l6 6' : 'M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7'} /></svg></button>}
    </div>}
    {open && <div className="to-add"><p>{others ? chips.length ? 'Add to this card' : 'Everything you log most is here' : 'Looking at what you log'}</p><div>{chips.map(([id, name]) => <button type="button" key={id} data-busy={busy === id || undefined} onClick={() => add(id)}>{name}</button>)}</div></div>}
    {sorry && <p className="sorry-for" role="status">{sorry}</p>}
  </div></article></LazyMotion>;
}
