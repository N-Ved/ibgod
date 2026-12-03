// Applies the saved light/dark choice and colour palette before the first paint, so the page does not flash the default.
(function () {
  try {
    var look = JSON.parse(localStorage.getItem('ibgod-look') || '{}'), root = document.documentElement;
    if (look.theme === 'light' || look.theme === 'dark') root.dataset.theme = look.theme;
    if (look.palette && look.palette !== 'ink') root.dataset.palette = look.palette;
  } catch (e) { /* no storage */ }
})();
