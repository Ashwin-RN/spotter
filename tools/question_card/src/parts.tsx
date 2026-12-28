// The parts of the card, one way of drawing for each kind of thing. A graph takes its places from the numbers it is handed, and every
// figure it says is the answer's own words.
import { createContext, useContext, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react';
import { figures, names } from './body';
import { kept, split, time, type Bit, type Line, type Part, type Point, type Sets } from './card';
import { useGlide } from './motion';

/** The day being read, and the one kept by a tap. Every graph on the card reads the same one, and says its figure by the point: the
    large figure is the latest, and stays. */
export type Day = { t: number | null; kept: number | null; read: (t: number, keep: boolean) => void; leave: () => void; free: () => void };
export const ReadDay = createContext<Day>({ t: null, kept: null, read() {}, leave() {}, free() {} });

const pen = document.createElement('canvas').getContext('2d')!;
const wide = (text: string) => { pen.font = '16px "Bebas Neue", system-ui, sans-serif'; return pen.measureText(text).width + text.length * .32; };  // as `svg text` in the sheet
const scale = (a: number, b: number, p: number, q: number) => (v: number) => b === a ? (p + q) / 2 : p + (v - a) / (b - a) * (q - p);
const closest = (of: number[], to: number) => of.reduce((a, v, i) => Math.abs(v - to) < Math.abs(of[a] - to) ? i : a, 0);

function useWidth() {
  const box = useRef<HTMLDivElement>(null), [w, set] = useState(0);
  useLayoutEffect(() => {
    const read = () => set(box.current?.clientWidth ?? 0), seen = new ResizeObserver(read);
    read();
    if (box.current) seen.observe(box.current);  // a thing with no line has no graph to fit
    return () => seen.disconnect();
  }, []);
  return [box, w] as const;
}

/** A graph read by hand, the same on every graph: a mouse reads by passing over it, a finger as soon as it lands, the arrow keys one by
    one. Letting go or clicking keeps what is read; the same again, or Escape, lets it go. A finger that moves up or down still
    scrolls the chat (touch-action in the sheet). */
function Plot({ label, says, w, h, xs, days, at, children }: { label: string; says: string; w: number; h: number; xs: number[]; days: number[]; at: number; children: ReactNode }) {
  const day = useContext(ReadDay), held = useRef<number | undefined>(undefined), met = useRef<number | undefined>(undefined), again = useRef(-1);
  const stays = day.kept === null ? -1 : closest(days, day.kept);
  const where = (e: MouseEvent<SVGSVGElement>) => { const box = e.currentTarget.getBoundingClientRect(); return closest(xs, (e.clientX - box.left) * w / box.width); };
  const go = (i: number, keep: boolean) => { if (keep || day.t !== days[i]) day.read(days[i], keep); };
  const keys = (e: KeyboardEvent) => {
    if (e.key === 'Escape' && day.kept !== null) { e.preventDefault(); return day.free(); }
    const to = ({ ArrowLeft: at - 1, ArrowDown: at - 1, ArrowRight: at + 1, ArrowUp: at + 1, Home: 0, End: days.length - 1 } as Record<string, number>)[e.key];
    if (to !== undefined) { e.preventDefault(); go(Math.max(0, Math.min(days.length - 1, to)), true); }
  };
  return <svg className="chart" width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="slider" tabIndex={0} aria-label={label} aria-valuemin={1} aria-valuemax={days.length} aria-valuenow={at + 1} aria-valuetext={says} onKeyDown={keys}
    onPointerDown={e => { if (e.button || held.current !== undefined) return; held.current = e.pointerId; met.current = where(e); again.current = met.current === stays ? stays : -1; if (e.isTrusted) e.currentTarget.setPointerCapture(e.pointerId); go(met.current, false); }}
    onPointerMove={e => { if (held.current === e.pointerId || (held.current === undefined && e.pointerType !== 'touch')) go(where(e), false); }}
    onPointerUp={e => { if (held.current !== e.pointerId) return; held.current = undefined; met.current = where(e); go(met.current, true); }}
    onPointerCancel={() => { held.current = undefined; day.leave(); }}
    onClick={e => { const i = met.current ?? where(e); if (i === again.current) day.free(); else go(i, true); again.current = -1; met.current = undefined; }} // a browser may cancel the press of a plain tap and send only the click
    onPointerLeave={() => { if (held.current === undefined) day.leave(); }}>{children}</svg>;
}

const WATER = [['field', 0], ['field-2', 13], ['field-3', 30]] as const; // 3 flat blocks that take the line's own shape, like a wave cut in wood
const APART = 9; // px between the points of a line, on average, for each to have its dot: closer, the dots would run together
const UNDER = 24, TOP = 14, DEEP = 30; // the room for the days, over the highest mark, and for the water under the lowest

function Graph({ line, w, h, points, at, resting, says }: { line: Line; w: number; h: number; points: Point[]; at: number; resting: boolean; says: string }) {
  const id = useId(), days = points.map(time), base = h - UNDER, known = points.filter(p => p[1] !== null), marks = [...known, ...line.plans.flatMap(p => p.points.filter(q => q[2]))];
  const most = marks.reduce((a, p) => p[1]! > a[1]! ? p : a), least = marks.reduce((a, p) => p[1]! < a[1]! ? p : a);
  const Y = scale(line.low, line.high, line.adds ? base : base - DEEP, TOP), sides = line.adds || most[2] === least[2] ? [most] : [most, least];
  const left = Math.ceil(Math.max(...sides.map(p => wide(split(p[2])[0])))) + 10, ends = [...days, ...line.plans.flatMap(p => p.points.map(time))], from = Math.min(...ends), end = Math.max(...ends);
  // Bars stand as far apart as their days, each as wide as the closest 2 let it be.
  const near = days.slice(1).reduce((a, t, i) => Math.min(a, t - days[i]), Infinity), step = line.adds ? (w - left) / ((end - from) / near + 1 || 1) : 0, bar = Math.min(36, step * .66);
  const X = scale(from, end, left + (line.adds ? step / 2 : 4), w - (line.adds ? step / 2 : 10)), xs = days.map(X), told = known.map(p => ({ t: time(p), v: [X(time(p)), Y(p[1]!)] })), now = days[at];
  const cuts = new Set(line.breaks.map(b => days[b.after])), ink = useRef<SVGPathElement>(null), soft = useRef<SVGPathElement>(null), fill = useRef<SVGPathElement>(null), dots = useRef<SVGPathElement>(null);
  const dotted = xs.at(-1)! - xs[0] >= APART * (xs.length - 1);
  useGlide(told, w, m => [m.v[0], base], drawn => {
    if (line.adds) {
      const block = (x: number, y: number) => base - y < .4 ? '' : `M${(x - bar / 2).toFixed(1)} ${base}V${y.toFixed(1)}h${bar.toFixed(1)}V${base}Z`;
      const of = (chosen: boolean) => drawn.filter(m => (resting || m.t === now) === chosen).map(m => block(m.v[0], m.v[1])).join('');
      ink.current!.setAttribute('d', of(true)); soft.current!.setAttribute('d', of(false));
      return;
    }
    dots.current!.setAttribute('d', dotted ? drawn.map(m => `M${m.v[0].toFixed(1)} ${m.v[1].toFixed(1)}h0`).join('') : '');
    // Where the record breaks off the pen is lifted: nobody knows what was between.
    const runs: string[][] = [[]], sides: number[][] = [[]];
    for (const { t, v: [x, y] } of drawn) { runs.at(-1)!.push(`${x.toFixed(1)} ${y.toFixed(1)}`); sides.at(-1)!.push(x); if (cuts.has(t)) { runs.push([]); sides.push([]); } }
    const held = runs.map((r, i) => [r, sides[i]] as const).filter(([r]) => r.length);
    ink.current!.setAttribute('d', held.map(([r]) => `M${r.join('L')}${r.length > 1 ? '' : 'h0'}`).join(''));
    fill.current!.setAttribute('d', held.map(([r, s]) => r.length > 1 ? `M${r.join('L')}V${base}H${s[0].toFixed(1)}Z` : `M${s[0] - 3} ${r[0].split(' ')[1]}h6V${base}h-6Z`).join(''));
  });
  const p = points[at], y = p[1] === null ? base : Y(p[1]), heights = sides.map(q => Y(q[1]!));
  if (heights.length > 1 && heights[1] - heights[0] < 18) { const middle = (heights[0] + heights[1]) / 2; heights[0] = middle - 9; heights[1] = middle + 9; }
  const [first, last] = [points[0][3], points.at(-1)![3]], both = wide(first) + wide(last) + 16 < w - left;
  return <Plot {...{ label: line.name, says, w, h, xs, days, at }}>
    {!line.adds && <><defs><path ref={fill} id={`${id}f`} /><clipPath id={`${id}w`}><use href={`#${id}f`} /></clipPath></defs>
      <g clipPath={`url(#${id}w)`}>{WATER.map(([c, down]) => <use key={c} href={`#${id}f`} y={down} className={c} />)}</g></>}
    <path className="axis" d={`M${left} ${base}H${w}`} />
    {sides.map((q, i) => <text key={i} x="0" y={heights[i] + 5.5}>{split(q[2])[0]}</text>)}
    {(both || points.length < 2) && points.length > 1 && <text x={left} y={h - 4}>{first}</text>}<text x={w} y={h - 4} textAnchor="end">{last}</text>
    {line.adds && points.map((q, i) => q[1] === null && points.length < 60 && <circle key={q[0]} className="unknown" cx={xs[i]} cy={base - 6} r={Math.min(3, step / 3)} />)}
    <path ref={soft} className="bars soft" /><path ref={ink} className={line.adds ? 'bars' : 'line'} />{!line.adds && <path ref={dots} className="dots" />}
    {line.plans.map(q => <path key={q.label} className="goal" d={`M${q.points.map(r => `${X(time(r)).toFixed(1)} ${Y(r[1]!).toFixed(1)}`).join('L')}`} />)}
    {line.adds ? !resting && <path className="under" d={`M${xs[at] - bar / 2} ${base + 3}h${bar}`} /> : <>{!resting && <path className="hair" d={`M${xs[at]} ${TOP - 6}V${base}`} />}<circle className="sun" cx={xs[at]} cy={y} r={resting ? 8 : 6} /></>}
    {!resting && <Here x={xs[at]} y={y} w={w} words={p[2]} when={p[3]} />}
  </Plot>;
}

/** The day and the figure of the point being read, over it, and inside the graph's own width. */
function Here({ x, y, w, words, when }: { x: number; y: number; w: number; words: string; when: string }) {
  const figure = wide(words), broad = figure + wide(when) + 32, left = Math.max(0, Math.min(w - broad, x - broad / 2)), top = y - 46;
  return <g className="here"><rect x={left} y={top} width={broad} height={30} rx={10} /><text x={left + 12} y={top + 20}><tspan>{words}</tspan><tspan dx={8}>{when}</tspan></text></g>;
}

/** The latest that has a figure, the one that stands large, and the one being read. */
function useRead(line: Line) {
  const day = useContext(ReadDay), points = useMemo(() => line.adds ? line.points : line.points.filter(p => p[1] !== null), [line]);
  const rest = points.findLastIndex(p => p[1] !== null), days = useMemo(() => points.map(time), [points]);
  const resting = day.t === null, at = resting ? rest : closest(days, day.t!), p = points[rest];
  // A line of averages has the latest figure itself over it, which is on no point of it, and a thing with no line has that alone.
  return { points, at, resting, reads: line.latest ?? [p[2], p[3]] as const };
}
/** The answer: the figure as it stands now, and how it went. The sign of a new best is a small peak. */
function Answer({ line, reads: [words, when] }: { line: Line; reads: readonly [string, string] }) {
  const [figure, unit] = split(words);
  return <>
    <div className="top"><h3>{line.name}</h3>{!line.sets?.length && <p className="when">{when}</p>}</div>
    <p className="big"><span>{figure}{unit && ` ${unit}`}</span>{line.of && <small>{line.of}</small>}</p>
    {(line.best || line.note) && <p className="went">{line.best && <span className="new-best"><svg className="peak" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1L11.5 11H.5Z" /></svg>New best</span>}{kept(line.note)}</p>}
  </>;
}
/** A session a row: its day, its weight, and its sets as the logging card has them (app/cards/log.js). */
const Sessions = ({ of }: { of: Sets[] }) => <ul className="sessions">{of.map(({ when, figure, text, blocks, under }, n) => <li key={n}><span>{when}</span><b>{kept(figure)}</b>
  <span className="blocks" role="img" aria-label={text} data-under={under.flat().some(Boolean) || undefined}>{blocks.map((one, i) => {
    const parts = typeof one === 'string' ? [[one, 0] as const] : one.parts, top = Math.max(...parts.map(p => p[1]));
    return <span key={i} className={parts.length > 1 ? 'set steps' : 'set'}>{parts.map(([word, weight], k) => <span key={k} className="part"><i style={{ '--share': 1 - (top - weight) / (Math.abs(top) || 1) } as object}>{word}</i>{under[i][k] && <em>{kept(under[i][k])}</em>}</span>)}</span>;
  })}</span></li>)}</ul>;

function Drawn({ line, lead }: { line: Line; lead: boolean }) {
  const [box, w] = useWidth(), { points, at, resting, reads } = useRead(line), p = points[at], broken = line.breaks.slice(-2), more = line.breaks.length - broken.length;
  return <>
    <Answer {...{ line, reads }} />
    {!!line.sets?.length && <Sessions of={line.sets} />}
    {points.length > 0 && <div className="plot" ref={box}>{w > 0 && <Graph {...{ line, w, points, at, resting }} h={lead ? 178 : 156} says={`${p[2]}, ${p[3]}`} />}</div>}
    {line.by && <p className="by">{line.by}</p>}
    {line.plans.map(q => <p className="key" key={q.label}>{q.label}</p>)}
    {broken.map(b => <p className="gone" key={b.after}>{kept(b.says)}</p>)}{more > 0 && <p className="gone">{more} more {more > 1 ? 'breaks' : 'break'} before that</p>}
    {points.some(q => q[1] === null) && <p className="unsaid">An empty ring is a day with nothing logged</p>}
    <Says of={line.says} />
  </>;
}
const Says = ({ of }: { of: string[] }) => <>{of.slice(0, 2).map(s => <p className="note" key={s}>{kept(s)}</p>)}</>;

/** A thing in one figure, where there is no room for its graph. */
function Figure({ line }: { line: Line }) {
  return <Answer {...{ line, reads: useRead(line).reads }} />;
}

const muscleAt = (x: number, y: number) => document.elementFromPoint(x, y)?.closest<SVGElement>('[data-m]')?.dataset.m;
const Shapes = () => useMemo(() => <g dangerouslySetInnerHTML={{ __html: figures }} />, []); // the project's own drawing, and no word that was handed over
function Body({ part }: { part: Extract<Part, { kind: 'body' }> }) {
  const svg = useRef<SVGSVGElement>(null), press = useRef({ x: -9, y: -9 }), most = Object.keys(part.muscles)[0];
  const [chosen, choose] = useState<string>(), [passing, pass] = useState<string>(), at = passing ?? chosen, shown = at ?? most, i = names.indexOf(shown), says = part.muscles[shown][0];
  const step = (by: number) => { pass(undefined); choose(names[(i + by + names.length) % names.length]); };
  useLayoutEffect(() => { for (const g of svg.current!.querySelectorAll<SVGElement>('[data-m]')) g.setAttribute('class', `shade-${part.muscles[g.dataset.m!][1]}${g.dataset.m === at ? ' chosen' : ''}`); });
  return <>
    <div className="top"><h3>{part.name}</h3></div>
    <p className="shades">{part.shades.map(([n, words]) => <span key={n}><i className={`shade-${n}`} />{words}</span>)}</p>
    <svg ref={svg} className="body" viewBox="0 0 640 622" tabIndex={0} role="slider" aria-label={`${part.name}, front and back`} aria-valuemin={1} aria-valuemax={names.length} aria-valuenow={i + 1} aria-valuetext={says}
      onKeyDown={e => { const by = ({ ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 } as Record<string, number>)[e.key]; if (by) { e.preventDefault(); step(by); } else if (e.key === 'Home' || e.key === 'End') { e.preventDefault(); choose(names.at(e.key === 'Home' ? 0 : -1)); } else if (e.key === 'Escape' && chosen) { e.preventDefault(); choose(undefined); } }}
      onPointerMove={e => { if (e.pointerType !== 'touch') pass((e.target as Element).closest<SVGElement>('[data-m]')?.dataset.m); }} onPointerLeave={() => pass(undefined)}
      onPointerDown={e => { press.current = { x: e.clientX, y: e.clientY }; }}
      onClick={e => { // a click is told in whole pixels, enough to miss a thin muscle on a phone, so the press keeps the exact place
        const p = Math.hypot(press.current.x - e.clientX, press.current.y - e.clientY) < 2 ? press.current : { x: e.clientX, y: e.clientY };
        let m = muscleAt(p.x, p.y); // a tap in a seam finds the nearest muscle, and a direct hit always wins
        for (let far = 2; !m && far <= 10; far += 2) for (let j = 0; !m && j < 8; j++) m = muscleAt(p.x + far * Math.cos(Math.PI / 4 * j), p.y + far * Math.sin(Math.PI / 4 * j));
        if (m) { pass(undefined); choose(m === chosen ? undefined : m); }
      }}><Shapes /></svg>
    <div className="pick"><Arrow name="Previous muscle" d="M15 5l-7 7 7 7" go={() => step(-1)} /><p aria-live="polite">{kept(says)}</p><Arrow name="Next muscle" d="M9 5l7 7-7 7" go={() => step(1)} /></div>
  </>;
}
const Arrow = ({ name, d, go }: { name: string; d: string; go: () => void }) => <button type="button" aria-label={name} onClick={go}><svg viewBox="0 0 24 24" aria-hidden="true"><path d={d} /></svg></button>;

/** Groups of a thing, a row each, in the answer's order. Every row says its figure, so there is nothing to touch. */
function Rows({ part }: { part: Extract<Part, { kind: 'bars' }> }) {
  const top = Math.max(...part.rows.map(r => r.number ?? 0)) || 1;
  return <><div className="top"><h3>{part.name}</h3></div><ul className="rows">{part.rows.map((r, i) =>
    <li key={i}><span>{r.name}</span><b>{kept(r.words)}</b><i style={{ '--is': Math.max(0, r.number ?? 0) / top } as object} /></li>)}</ul><Says of={part.says} /></>;
}
const List = ({ part }: { part: Extract<Part, { kind: 'list' }> }) => <><div className="top"><h3>{part.name}</h3></div><ul className="list">{part.rows.map((r, i) => <li key={i}>{kept(r)}</li>)}</ul><Says of={part.says} /></>;

export function Draw({ bit }: { bit: Bit }) {
  if ('line' in bit) return bit.picture ? <Drawn line={bit.line} lead={bit.lead} /> : <Figure line={bit.line} />;
  const { part } = bit;
  if (part.kind === 'body' && !bit.picture) return <Says of={[Object.values(part.muscles)[0][0]]} />;
  return part.kind === 'body' ? <Body part={part} /> : part.kind === 'bars' ? <Rows part={part} /> : part.kind === 'list' ? <List part={part} /> : part.says.length > 1 ? <><h3>{part.says[0]}</h3><Says of={part.says.slice(1)} /></> : <Says of={part.says} />;  // a goal, and where it stands
}
