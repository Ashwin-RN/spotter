// Before either card's own script, and heard before it: the person's colours, and an answer that draws nothing (app/look.py).
{
  const CLOSED = [1, 0], APART = 100; // the heights an empty card asks for, and the milliseconds between: an app may close at 1 and leave a gap at 0, or leave a line at 1 and close at 0
  const own = result => result?._meta?.['spotter/card'], root = document.documentElement.style;
  let worn = [];
  addEventListener('message', e => {
    if (e.source !== parent || e.data?.jsonrpc !== '2.0') return;
    const { method, params, result } = e.data, card = own(params) ?? own(result);
    if (!card) return;
    if (card.nothing) {
      // A card that is up asked for more, and cards were turned off since: it hears of no figures and stays as it is.
      if (method !== 'ui/notifications/tool-result') return void delete result?._meta;
      e.stopImmediatePropagation();
      // By a clock, not by a drawn frame: a page that is off the screen draws none.
      return CLOSED.forEach((height, i) => setTimeout(() => parent.postMessage({ jsonrpc: '2.0', method: 'ui/notifications/size-changed', params: { height } }, '*'), i * APART));
    }
    for (const name of worn) root.removeProperty(name);
    const names = card.look?.names ?? {}, all = names['--field'] ? { ...names, '--before': names['--field'] } : names; // 1 colour by its 2 names, one in each drawing
    worn = Object.keys(all);
    for (const name of worn) root.setProperty(name, all[name]);
  });
}
