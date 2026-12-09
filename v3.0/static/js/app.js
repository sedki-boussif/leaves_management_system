/* ==========================================================================
   Gestion des Congés — the only hand-written JavaScript in the project.
   --------------------------------------------------------------------------
   Three jobs: the confirm dialog, hiding toasts, and the phone user menu.
   Everything is wired by data attributes from markup, so no template needs
   an onclick= or onsubmit= attribute.

   Loaded with `defer`, so the DOM exists by the time this runs.
   ========================================================================== */
(function () {
  'use strict';

  /* ------------------------------------------------------- confirm dialog --
     One <dialog> for the whole application, rendered once by
     components/confirm_dialog.html.

     A control opts in with:

       data-confirm="Supprimer ce jour férié ?"   the question (required)
       data-confirm-detail="…"                    a second line (optional)
       data-confirm-ok="Supprimer"                the confirm button label
       data-confirm-danger="1"                    style the button as danger
       data-confirm-field="Motif du refus"        ask for text, required
       data-confirm-field-name="notes"            the name to post it under

     A <form> carrying these is submitted when confirmed; a link is
     followed. Nothing happens on cancel.                                  */

  var dialog = document.getElementById('app-confirm');
  var pending = null;

  function dialogParts() {
    return {
      title: dialog.querySelector('[data-confirm-title]'),
      detail: dialog.querySelector('[data-confirm-detail]'),
      ok: dialog.querySelector('[data-confirm-accept]'),
      fieldWrap: dialog.querySelector('[data-confirm-field-wrap]'),
      label: dialog.querySelector('[data-confirm-field-label]'),
      input: dialog.querySelector('[data-confirm-field-input]'),
      error: dialog.querySelector('[data-confirm-field-error]')
    };
  }

  function openDialog(source) {
    if (!dialog || typeof dialog.showModal !== 'function') {
      return false;              /* no <dialog> support: let the click through */
    }

    var parts = dialogParts();
    var detail = source.getAttribute('data-confirm-detail');
    var fieldLabel = source.getAttribute('data-confirm-field');

    parts.title.textContent = source.getAttribute('data-confirm') || 'Confirmer ?';

    parts.detail.textContent = detail || '';
    parts.detail.hidden = !detail;

    parts.ok.textContent = source.getAttribute('data-confirm-ok') || 'Confirmer';
    parts.ok.className = source.hasAttribute('data-confirm-danger')
      ? 'btn btn-danger-soft'
      : 'btn btn-primary';

    parts.fieldWrap.hidden = !fieldLabel;
    parts.error.hidden = true;
    parts.input.value = '';
    if (fieldLabel) {
      parts.label.textContent = fieldLabel;
      parts.input.name = source.getAttribute('data-confirm-field-name') || 'notes';
      parts.input.required = true;
    } else {
      parts.input.required = false;
    }

    pending = source;
    dialog.showModal();
    /* Focus the field when there is one, so a refusal can be typed at once. */
    (fieldLabel ? parts.input : parts.ok).focus();
    return true;
  }

  function closeDialog() {
    pending = null;
    if (dialog && dialog.open) {
      dialog.close();
    }
  }

  function accept() {
    if (!pending) {
      return;
    }

    var parts = dialogParts();

    /* A refusal without a reason is refused here as well as on the server. */
    if (parts.input.required && !parts.input.value.trim()) {
      parts.error.hidden = false;
      parts.input.focus();
      return;
    }

    var source = pending;
    var form = source.tagName === 'FORM' ? source : source.closest('form');

    if (form) {
      if (parts.input.required) {
        /* Carry the typed reason into the form being submitted. */
        var carried = form.querySelector('[data-confirm-carried]');
        if (!carried) {
          carried = document.createElement('input');
          carried.type = 'hidden';
          carried.setAttribute('data-confirm-carried', '');
          form.appendChild(carried);
        }
        carried.name = parts.input.name;
        carried.value = parts.input.value.trim();
      }
      closeDialog();
      /* requestSubmit runs the browser's own validation; submit does not. */
      if (typeof form.requestSubmit === 'function') {
        form.requestSubmit();
      } else {
        form.submit();
      }
      return;
    }

    if (source.href) {
      var href = source.href;
      closeDialog();
      window.location.href = href;
      return;
    }

    closeDialog();
  }

  if (dialog) {
    dialog.addEventListener('click', function (event) {
      if (event.target.closest('[data-confirm-accept]')) {
        event.preventDefault();
        accept();
      } else if (event.target.closest('[data-confirm-cancel]')) {
        event.preventDefault();
        closeDialog();
      } else if (event.target === dialog) {
        closeDialog();          /* a click on the backdrop cancels */
      }
    });
    dialog.addEventListener('cancel', function () {
      pending = null;           /* Escape */
    });
  }

  /* Intercept anything that asks to be confirmed. One listener on the
     document, so markup added later by HTMX is covered too. */
  document.addEventListener('click', function (event) {
    var trigger = event.target.closest('[data-confirm]');
    if (!trigger || trigger.closest('dialog')) {
      return;
    }
    /* A submit button inside a form confirms the form, not itself. */
    var source = trigger;
    if (trigger.type === 'submit' && trigger.form &&
        trigger.form.hasAttribute('data-confirm')) {
      source = trigger.form;
    }
    if (openDialog(source)) {
      event.preventDefault();
    }
  });

  document.addEventListener('submit', function (event) {
    var form = event.target;
    if (!form.hasAttribute('data-confirm') || form.dataset.confirmed === '1') {
      return;
    }
    /* requestSubmit() above re-fires submit; let the second one through. */
    if (pending === form) {
      form.dataset.confirmed = '1';
      return;
    }
    if (openDialog(form)) {
      event.preventDefault();
    }
  }, true);

  /* --------------------------------------------------------------- toasts --
     Django messages rendered as toasts. Everything auto-hides after 5 s
     except errors, which stay until closed (brief).                        */

  var TOAST_MS = 5000;

  function dismiss(toast) {
    toast.hidden = true;
    toast.remove();
  }

  function wireToasts(root) {
    var toasts = (root || document).querySelectorAll('[data-toast]:not([data-toast-wired])');
    Array.prototype.forEach.call(toasts, function (toast) {
      toast.setAttribute('data-toast-wired', '');

      var close = toast.querySelector('[data-toast-close]');
      if (close) {
        close.addEventListener('click', function () { dismiss(toast); });
      }

      if (toast.getAttribute('data-toast') !== 'error') {
        var timer = window.setTimeout(function () { dismiss(toast); }, TOAST_MS);
        /* Reading a message should not race a timer away. */
        toast.addEventListener('mouseenter', function () {
          window.clearTimeout(timer);
        });
        toast.addEventListener('focusin', function () {
          window.clearTimeout(timer);
        });
      }
    });
  }

  wireToasts(document);

  /* ----------------------------------------------------- phone user menu --
     Below 768 px the sidebar is gone, so the avatar in the top bar opens
     the user menu. Bootstrap's dropdown JS is already vendored, but this
     menu has to work with the keyboard and close on outside clicks without
     pulling in Popper positioning, so it is a few lines here instead.     */

  var menuToggle = document.querySelector('[data-user-menu-toggle]');
  var menu = document.querySelector('[data-user-menu]');

  function setMenu(open) {
    if (!menu || !menuToggle) {
      return;
    }
    menu.hidden = !open;
    menuToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  if (menuToggle && menu) {
    setMenu(false);

    menuToggle.addEventListener('click', function (event) {
      event.preventDefault();
      setMenu(menu.hidden);
      if (!menu.hidden) {
        var first = menu.querySelector('a, button');
        if (first) {
          first.focus();
        }
      }
    });

    document.addEventListener('click', function (event) {
      if (menu.hidden) {
        return;
      }
      if (!menu.contains(event.target) && !menuToggle.contains(event.target)) {
        setMenu(false);
      }
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && !menu.hidden) {
        setMenu(false);
        menuToggle.focus();
      }
    });
  }

  /* ------------------------------------------------------------ HTMX glue --
     Django rejects an unsafe request without its CSRF token, so every HTMX
     request carries the one Django rendered into the page. Set here rather
     than with hx-headers on each element so no template can forget it.

     Also re-wires toasts in anything HTMX swaps in.                        */

  document.addEventListener('htmx:configRequest', function (event) {
    var token = document.querySelector('meta[name="csrf-token"]');
    if (token) {
      event.detail.headers['X-CSRFToken'] = token.content;
    }
  });

  document.addEventListener('htmx:afterSwap', function (event) {
    wireToasts(event.detail.target);
  });
})();
