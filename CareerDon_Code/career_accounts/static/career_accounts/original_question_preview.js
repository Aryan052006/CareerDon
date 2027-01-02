/* Local reviewer preview only: no network requests, no storage and no scoring. */
(() => {
  "use strict";
  const root = document.getElementById("oqp");
  if (!root) return;
  const questions = [...root.querySelectorAll(".oqp-question")];
  if (!questions.length) return;
  const status = root.querySelector("#oqp-status"), controls = root.querySelector("#oqp-controls");
  const end = root.querySelector("#oqp-end"), position = root.querySelector("#oqp-position");
  const count = root.querySelector("#oqp-count"), progress = root.querySelector("#oqp-progress");
  const prev = root.querySelector("#oqp-prev"), next = root.querySelector("#oqp-next");
  const clear = root.querySelector("#oqp-clear"), reset = root.querySelector("#oqp-reset");
  let index = 0;
  function clearAll() { root.querySelectorAll('input[type="radio"]').forEach(el => { el.checked = false; }); }
  function show(focus = false) {
    questions.forEach((q, i) => { q.hidden = i !== index; });
    end.hidden = index !== questions.length;
    prev.disabled = index === 0;
    next.disabled = index === questions.length;
    clear.disabled = index === questions.length;
    next.textContent = index === questions.length-1 ? "Finish review" : "Next question";
    position.textContent = index === questions.length ? "Review complete" : "Question " + (index+1) + " of " + questions.length;
    const selected = root.querySelectorAll('input[type="radio"]:checked').length;
    count.textContent = selected + " temporary selections";
    progress.value = selected;
    if (focus) {
      const heading = index === questions.length ? end.querySelector("h2") : questions[index].querySelector("legend");
      heading.focus();
    }
  }
  clearAll(); status.hidden = false; controls.hidden = false;
  prev.addEventListener("click", () => { if (index > 0) { index--; show(true); } });
  next.addEventListener("click", () => { if (index < questions.length) { index++; show(true); } });
  clear.addEventListener("click", () => {
    if (index < questions.length) { questions[index].querySelectorAll('input[type="radio"]').forEach(el => { el.checked=false; }); show(); }
  });
  reset.addEventListener("click", () => { clearAll(); index=0; show(true); });
  root.addEventListener("change", () => show());
  // Clear selection on history restoration, so no completed preview state persists.
  window.addEventListener("pageshow", e => { if (e.persisted) { clearAll(); index=0; show(); } });
  show();
})();
