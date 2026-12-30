// How things move. One place, so a better move reaches every part.
import { animate } from 'motion/react';

const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
export const SPRING = calm ? { duration: 0 } : { type: 'spring', visualDuration: .42, bounce: .06 } as const;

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
