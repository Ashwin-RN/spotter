// The body, front and back, from the shapes that stand in the card's page as data (app/body.json): what the file holds is in
// docs/pages.md, "The body". Both sides of a muscle are 1 region, so a tap always picks the whole muscle.
type View = { at: number; outline: string; head: string; middle: string; lines: string; muscles: Record<string, string> };
const { names, views } = JSON.parse(document.getElementById('body')!.textContent!) as { names: string[]; views: View[] };

/** Half a shape and its mirror, on its side of the frame. */
const both = (path: string, x: number, cls = '') => `<g transform="translate(${x} 0)" class="${cls}"><path d="${path}"/><path transform="scale(-1 1)" d="${path}"/></g>`;
const each = (draw: (view: View) => string) => views.map(draw).join('');

export { names };
export const figures = each(v => both(v.outline, v.at, 'skin') + both(v.head, v.at, 'head') + both(v.middle, v.at, 'head') + both(v.lines, v.at, 'detail')) +
  names.map(name => `<g data-m="${name}">${each(v => v.muscles[name] ? both(v.muscles[name], v.at) : '')}</g>`).join('');
