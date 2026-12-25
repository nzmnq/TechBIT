// Runs before everything else, so the page never flashes in the wrong colours. Dark is the default.
(() => {
  let saved = null;
  try {
    saved = localStorage.getItem("wheelguard_theme");
  } catch (_e) {
    // Private mode: the choice lives until the page is closed
  }
  document.documentElement.dataset.theme = saved === "day" ? "day" : "night";

  // A weak connection can lose one of the files, and the page would stay empty. It opens again by itself.
  addEventListener("error", (e) => {
    if (e.target.matches?.('script, [rel="stylesheet"]')) setTimeout(() => location.reload(), 5000);
  }, true);
})();
