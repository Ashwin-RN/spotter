// Before either card's own script, and heard before it: the person's colours, and an answer that draws nothing (app/look.py).
{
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
      return parent.postMessage({ jsonrpc: '2.0', method: 'ui/notifications/size-changed', params: { height: 0 } }, '*');
    }
    for (const name of worn) root.removeProperty(name);
    worn = Object.keys(card.look?.names ?? {});
    for (const name of worn) root.setProperty(name, card.look.names[name]);
  });
}
