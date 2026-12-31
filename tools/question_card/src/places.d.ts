// What both cards draw the same (app/cards/look.js), which stands in the page before this card's own script.
/** What went of a look in the person's own words, once it was looked at as it was drawn. Nothing for a card with no such look. */
type Worn = { left: string[]; why: string[] };
declare const wears: {
  /** What places.fit does, and the look at the card: what it broke is off when this returns. */
  fit(root: Element): Worn | undefined;
  /** What the assistant is told of it. "" where nothing went. */
  words(worn?: Worn): string;
};
/** A mark on a graph: the moment it stands for, and its numbers. The first number is how far across it is. */
type Mark = { t: number; v: number[] };
type Thing = { id: string; name: string; note?: string; best?: true; picture?: { kind: string; periods?: { list: [id: string, words: string][]; chosen: string | null } };
  compared: { id?: string; name?: string; rows?: { id?: string; name?: string }[] }[] };
/** A graph of a thing: where its marks stand, and a way to draw it with them somewhere else. */
type Plotted = HTMLElement & { marks(): Mark[]; draw(at?: Mark[]): void };
declare const places: {
  /** One thing in its 5 places. picture: whether its picture has room. row: what stands under it. own: a picture that
      the card draws itself. */
  part(p: Thing, how?: { picture?: boolean; row?: Element; own?: Element }): HTMLElement;
  /** The same in 1 row: its name, its figure, and small words. */
  brief(p: Thing): HTMLElement;
  /** A whole card. lines: what stands in words alone. */
  card(of: { parts: Thing[]; lines: { name: string }[] }): HTMLElement;
  /** Words with no number parted from what comes after it. */
  kept(text: string): string;
  /** What only the drawn card can tell: how large an answer is, and how wide a graph. */
  fit(root: Element): void;
};
