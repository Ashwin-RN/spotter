// Light or dark, the same for both cards: the page takes the chat app's own (MCP Apps, hostContext.theme), when the app first
// answers and each time the app changes it. A page that is not as its frame is gets a ground it cannot see through, and that
// ground shows round a card's corners. Until the app has said which, the page is as the device is (the page's head).
{
  const wear = context => { if (['light', 'dark'].includes(context?.theme)) document.documentElement.style.colorScheme = context.theme; };
  addEventListener('message', ({ source, data }) => {
    if (source !== parent || data?.jsonrpc !== '2.0') return;
    wear(data.method === 'ui/notifications/host-context-changed' ? data.params : data.result?.hostContext);
  });
}
