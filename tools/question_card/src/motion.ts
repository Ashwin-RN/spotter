// How things move. One place, so a better move reaches every part.
import { animate } from 'motion/react';
import { useLayoutEffect, useRef } from 'react';

export const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
export const SPRING = calm ? { duration: 0 } : { type: 'spring', visualDuration: .42, bounce: .06 } as const;
const GROW = { duration: .62, ease: [.2, .8, .2, 1] } as const;

/** A mark on a graph: the moment it stands for, and its numbers. The first number is how far across it is. */
export type Mark = { t: number; v: number[] };
const nearest = (marks: Mark[], t: number) => marks.reduce((a, b) => Math.abs(b.t - t) < Math.abs(a.t - t) ? b : a);
/** Where a moment sits on the scale these marks were drawn on, before the first one and after the last too. */
function across(marks: Mark[]) {
  const a = marks[0], b = marks.at(-1)!, run = b.t - a.t;
  return (t: number) => run ? a.v[0] + (b.v[0] - a.v[0]) * (t - a.t) / run : a.v[0];
}
const between = (a: number[], b: number[], p: number) => b.map((n, k) => a[k] + (n - a[k]) * p);

/** Marks from where they are to where they belong. Another period is a zoom in time: marks that stay slide along, older ones run in
    from the side or out of it. */
function pairs(old: Mark[], to: Mark[]) {
  const before = across(old), after = across(to), held = new Map(old.map(m => [m.t, m.v])), first = old[0].t, end = old.at(-1)!.t;
  return [
    ...old.filter(m => m.t < to[0].t).map(m => ({ t: m.t, a: m.v, b: [after(m.t), ...m.v.slice(1)] })),
    ...to.map(m => ({ t: m.t, a: held.get(m.t) ?? [before(m.t), ...(m.t < first || m.t > end ? m : nearest(old, m.t)).v.slice(1)], b: m.v }))
  ];
}
/** Glides marks to new places, and gives what stops it. put: draws them where they are. A graph that has not changed stays still. */
export function glide(old: Mark[], to: Mark[], put: (now: Mark[]) => void) {
  if (calm || !old.length || !to.length || JSON.stringify(old) === JSON.stringify(to)) return put(to);
  const of = pairs(old, to), at = (p: number) => put(of.map(({ t, a, b }) => ({ t, v: between(a, b, p) })));
  at(0);
  const run = animate(0, 1, { ...SPRING, onUpdate: at, onComplete: () => put(to) });
  return () => run.stop();
}

/** Draws marks and glides them to new numbers from wherever they are now, a move cut short included. Another period is a zoom in
    time: marks that stay slide along, older ones run in from the side or out of it. at: what the graph is drawn in, its width. When
    that changes the marks follow at once. */
export function useGlide(to: Mark[], at: number, enter: (m: Mark) => number[], draw: (now: Mark[]) => void) {
  const now = useRef<Mark[] | null>(null), latest = useRef(draw), was = useRef(at);
  useLayoutEffect(() => { latest.current = draw; if (now.current) draw(now.current); });
  useLayoutEffect(() => {
    const put = (marks: Mark[]) => { now.current = marks; latest.current(marks); }, old = now.current, wider = was.current !== at;
    was.current = at;
    if (calm || !to.length || (old && wider)) return put(to);
    if (!old?.length) {
      const start = to.map(enter), last = to.length - 1 || 1;
      put(to.map((m, i) => ({ ...m, v: start[i] })));
      const run = animate(0, 1.3, { ...GROW, onUpdate: p => put(to.map((m, i) => ({ ...m, v: between(start[i], m.v, Math.max(0, Math.min(1, p - .3 * i / last))) }))), onComplete: () => put(to) });
      return () => run.stop();
    }
    const of = pairs(old, to);
    const run = animate(0, 1, { ...SPRING, onUpdate: p => put(of.map(({ t, a, b }) => ({ t, v: between(a, b, p) }))), onComplete: () => put(to) });
    return () => run.stop();
  }, [at, to.map(m => `${m.t}:${m.v.map(n => n.toFixed(1))}`).join()]);
}
