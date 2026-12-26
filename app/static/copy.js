// The copy buttons: one a [data-copy-for], the id of the element whose text it copies. data-copy-said names the line that
// says what became of it. A button stays hidden until this has run, so with no script there is none, and the text is
// selected with a tap. When the browser refuses the copy, the text is selected and the line says so.
(function () {
  "use strict";
  function select(node) {
    var range = document.createRange();
    range.selectNodeContents(node);
    var chosen = window.getSelection();
    chosen.removeAllRanges();
    chosen.addRange(range);
  }
  document.querySelectorAll("[data-copy-for]").forEach(function (button) {
    var from = document.getElementById(button.getAttribute("data-copy-for"));
    var said = document.getElementById(button.getAttribute("data-copy-said"));
    if (!from || !said) return;
    function failed() {
      select(from);
      said.textContent = "Your browser did not copy it. The text is selected: copy it yourself.";
    }
    button.hidden = false;
    button.addEventListener("click", function () {
      said.textContent = "";
      if (!navigator.clipboard) return failed();
      navigator.clipboard.writeText(from.textContent).then(function () { said.textContent = "Copied."; }, failed);
    });
  });
})();
