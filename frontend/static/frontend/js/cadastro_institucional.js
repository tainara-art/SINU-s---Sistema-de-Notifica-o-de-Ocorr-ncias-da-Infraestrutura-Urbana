(function () {
  'use strict';
  document.querySelectorAll('[data-sinus-dialog]').forEach(function (link) {
    link.addEventListener('click', function (event) {
      const dialog = document.getElementById(link.dataset.sinusDialog);
      if (dialog && typeof dialog.showModal === 'function') {
        event.preventDefault();
        if (!dialog.open) dialog.showModal();
      }
    });
  });
  document.querySelectorAll('.sinus-cadastro-dialog').forEach(function (dialog) {
    dialog.querySelectorAll('[data-sinus-close]').forEach(function (button) {
      button.addEventListener('click', function () { dialog.close(); });
    });
    dialog.addEventListener('close', function () {
      if (dialog.id === 'sinus-modal-credencial') dialog.remove();
    });
    if (dialog.hasAttribute('data-sinus-open') && typeof dialog.showModal === 'function' && !dialog.open) dialog.showModal();
  });
})();
