/* Progressive enhancement. The menu works without JS; printing remains Ctrl+P. */
(() => {
  const navigation = document.getElementById("workspace-navigation");
  if (navigation && typeof window.matchMedia === "function") {
    const narrow = window.matchMedia("(max-width: 850px)");
    const sync = () => { navigation.open = !narrow.matches; };
    sync();
    if (narrow.addEventListener) narrow.addEventListener("change", sync);
    else if (narrow.addListener) narrow.addListener(sync);
  }
  for (const button of document.querySelectorAll("[data-print-report]")) {
    button.hidden = false;
    button.addEventListener("click", () => window.print());
  }
})();
