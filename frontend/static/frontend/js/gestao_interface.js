// Native dialog with a visible form fallback when JavaScript is unavailable.
(function () {
  function init() {
    const dialogs = Array.from(document.querySelectorAll('.sinus-dialog'));
    if (!dialogs.length || typeof dialogs[0].showModal !== 'function') return;
    for (const dialog of dialogs) {
      const key = dialog.id.replace('dialog-', '');
      dialog.close();
      dialog.closest('.sinus-decision').classList.add('sinus-dialog-ready');
      function abrir() { if (!dialog.open) dialog.showModal(); }
      document.querySelectorAll('a[href="#' + key + '"]').forEach(function (link) {
        link.addEventListener('click', function (event) { event.preventDefault(); abrir(); });
      });
      dialog.querySelectorAll('[data-dialog-close]').forEach(function (link) {
        link.addEventListener('click', function (event) { event.preventDefault(); dialog.close(); });
      });
      if (window.location.hash === '#' + key || dialog.dataset.abrir === '1') abrir();
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
