// The body, front and back, which this card alone draws: each muscle in a shade by how much it was trained, and the words of the one
// that is pointed at. The arrows beside the words reach a muscle that is too thin for a finger.
import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { figures, names } from './body';
import { kept } from './card';

export type Muscles = { muscles: Record<string, [says: string, shade: number]>; shades: [shade: number, words: string][] };

const muscleAt = (x: number, y: number) => document.elementFromPoint(x, y)?.closest<SVGElement>('[data-m]')?.dataset.m;
const Shapes = () => useMemo(() => <g dangerouslySetInnerHTML={{ __html: figures }} />, []); // the project's own drawing, and no word that was handed over
export function Figure({ name, muscles, shades }: Muscles & { name: string }) {
  const svg = useRef<SVGSVGElement>(null), press = useRef({ x: -9, y: -9 }), most = Object.keys(muscles)[0];
  const [chosen, choose] = useState<string>(), [passing, pass] = useState<string>(), at = passing ?? chosen, shown = at ?? most, i = names.indexOf(shown), says = muscles[shown][0];
  const step = (by: number) => { pass(undefined); choose(names[(i + by + names.length) % names.length]); };
  useLayoutEffect(() => { for (const g of svg.current!.querySelectorAll<SVGElement>('[data-m]')) g.setAttribute('class', `shade-${muscles[g.dataset.m!][1]}${g.dataset.m === at ? ' chosen' : ''}`); });
  return <>
    <p className="shades">{shades.map(([n, words]) => <span key={n}><i className={`shade-${n}`} />{words}</span>)}</p>
    <svg ref={svg} className="body" viewBox="0 0 640 622" tabIndex={0} role="slider" aria-label={`${name}, front and back`} aria-valuemin={1} aria-valuemax={names.length} aria-valuenow={i + 1} aria-valuetext={says}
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
