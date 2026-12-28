// The public pages' one script: copy buttons, and opening the fold an address points into. The browser does the scrolling.
const copying = () => { for (const button of document.querySelectorAll('[data-copy-for]')) {
  const code = document.getElementById(button.dataset.copyFor), label = button.getAttribute('aria-label').replace('Copy ', '');
  let timer;
  const say = word => { button.textContent = word; button.setAttribute('aria-label', `${word} ${label}`); };
  button.hidden = false;
  button.addEventListener('click', async () => {
    clearTimeout(timer);
    try { await navigator.clipboard.writeText(code.textContent); say('Copied'); }
    catch { getSelection().selectAllChildren(code); say('Selected'); }
    timer = setTimeout(say, 2000, 'Copy');
  });
} };
copying();
const open = () => { const fold = location.hash && document.getElementById(location.hash.slice(1))?.closest('details'); if (fold) fold.open = true; };
addEventListener('hashchange', open); open();
