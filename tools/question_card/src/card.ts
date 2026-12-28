// What the card is handed (app/services/question_card.py). Every figure comes with its words, and the card works none out.
export type Point = [day: string, number: number | null, words: string, when: string];
export type Line = { show: string; name: string; note: string; says: string[]; of: string; adds: boolean; by?: string | null; latest?: [words: string, when: string] | null; points: Point[]; breaks: { after: number; says: string }[]; low: number; high: number; plans: { label: string; points: Point[] }[] };
type Named = { id: string; show: string; name: string; says: string[] };
export type Part = Named & (
  | { kind: 'line'; lines: Line[] }
  | { kind: 'body'; muscles: Record<string, [says: string, shade: number]>; shades: [shade: number, words: string][] }
  | { kind: 'bars'; rows: { name: string; number: number | null; words: string }[] }
  | { kind: 'list'; rows: string[] }
  | { kind: 'words' });
export type Card = { title: string; lead: string; view: string; ask: { show: string[]; over: string | null }; parts: Part[] };

export const time = (p: Point) => Date.parse(p[0]);
/** The figure and its unit, from the words of it: what comes after the last digit is the unit. */
export function split(words: string): [figure: string, unit: string] {
  const [, figure, unit] = /^(.*\d%?)\s*(\D*)$/.exec(words) ?? [, words, ''];
  return [figure!, unit!];
}
/** A number is never parted from its unit at the end of a line. */
export const kept = (text: string) => text.replace(/(\d) (kg|lb|km|mi|kcal|g|ml|cm|h|s|min|reps?|sets?)\b/g, '$1\u00a0$2');

/** One thing on the card: a line by itself, or a whole part. picture: whether it is drawn, or said in one figure. */
export type Bit = { id: string; show: string; name: string; picture: boolean } & ({ line: Line; lead: boolean } | { part: Exclude<Part, { kind: 'line' }> });
/** What stands on the card, in the answer's order. In a chat there is room for so many pictures: a line past them is one figure, and a
    body past them is its sentence. */
export function bitsOf(card: Card, off: ReadonlySet<string>, pictures: number): Bit[] {
  const out: Bit[] = [];
  let left = pictures;
  for (const part of card.parts) {
    if (part.kind === 'line') {
      for (const line of part.lines) out.push({ id: `${line.show} ${line.name}`, show: line.show, name: line.name, line, lead: !out.length, picture: left-- > 0 });
      if (part.says.length) out.push({ id: `${part.id} words`, show: part.show, name: part.name, part: { ...part, kind: 'words' }, picture: true });
    } else out.push({ id: `${part.id} ${part.kind}`, show: part.show, name: part.name, part, picture: part.kind === 'body' ? left-- > 0 : true });
  }
  return out.filter(b => !off.has(b.show));
}
