// Small progressive enhancements. Every page works without this file.
(function () {
  "use strict";

  var root = document.documentElement;
  root.classList.add("js");

  // --- Theme ---------------------------------------------------------------
  // The choice is kept in a cookie so the server can render the right theme
  // straight away, with no flash on load.

  function currentTheme() {
    var stored = root.getAttribute("data-theme");
    if (stored === "light" || stored === "dark") return stored;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      var next = currentTheme() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      var secure = location.protocol === "https:" ? "; Secure" : "";
      document.cookie = "theme=" + next + "; Path=/; Max-Age=31536000; SameSite=Lax" + secure;
    });
  });

  // --- Toasts --------------------------------------------------------------

  function dismiss(toast) {
    if (toast.classList.contains("is-leaving")) return;
    toast.classList.add("is-leaving");
    window.setTimeout(function () {
      toast.remove();
    }, 220);
  }

  document.querySelectorAll("[data-toast]").forEach(function (toast) {
    var close = toast.querySelector("[data-toast-close]");
    if (close) {
      close.hidden = false;
      close.addEventListener("click", function () { dismiss(toast); });
    }
    // Errors stay until dismissed; everything else clears itself.
    if (toast.getAttribute("role") !== "alert") {
      window.setTimeout(function () { dismiss(toast); }, 6000);
    }
  });

  // Escape clears the toasts, unless a dialog is open and wants the key.
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;
    document.querySelectorAll("[data-toast]").forEach(dismiss);
  });

  // --- Confirm before destructive submits ------------------------------------

  var dialog = document.getElementById("confirm-dialog");
  if (dialog && typeof dialog.showModal === "function") {
    var pending = null;
    var accept = dialog.querySelector("[data-confirm-accept]");

    document.addEventListener("submit", function (event) {
      var form = event.target;
      if (!form.hasAttribute("data-confirm") || form === pending) return;
      event.preventDefault();
      if (!form.reportValidity()) return;
      pending = form;
      dialog.querySelector("[data-confirm-title]").textContent =
        form.getAttribute("data-confirm-title") || "Are you sure?";
      dialog.querySelector("[data-confirm-message]").textContent = form.getAttribute("data-confirm");
      accept.textContent = form.getAttribute("data-confirm-action") || "Delete";
      dialog.showModal();
    });

    accept.addEventListener("click", function () {
      var form = pending;
      dialog.close();
      if (form) form.submit();
    });
    dialog.querySelector("[data-confirm-cancel]").addEventListener("click", function () {
      dialog.close();
    });
    dialog.addEventListener("close", function () {
      // Cleared on the next tick so the accept handler above can still read it.
      window.setTimeout(function () { pending = null; }, 0);
    });
    dialog.addEventListener("click", function (event) {
      // Only a click outside the box closes it. A click on the dialog's own
      // padding also has the dialog as its target, so compare positions.
      if (event.target !== dialog) return;
      var box = dialog.getBoundingClientRect();
      var outside =
        event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom;
      if (outside) dialog.close();
    });
  }

  // --- Guard against double submits ------------------------------------------

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || form.method !== "post") return;
    if (form.hasAttribute("data-submitting")) {
      event.preventDefault();
      return;
    }
    form.setAttribute("data-submitting", "");
  });
  // A page restored from the back/forward cache must be usable again.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("form[data-submitting]").forEach(function (form) {
      form.removeAttribute("data-submitting");
    });
  });

  // --- Filters submit themselves ---------------------------------------------

  // Only for a choice made with the mouse or by touch. From the keyboard a
  // closed <select> fires "change" on every arrow key and typed letter, and
  // reloading on each one would make the list unusable; the Apply button
  // covers that case.
  document.querySelectorAll("form[data-autosubmit]").forEach(function (form) {
    var byKeyboard = false;
    form.addEventListener("keydown", function (event) {
      if (event.target.tagName === "SELECT") byKeyboard = true;
    });
    form.addEventListener("pointerdown", function () { byKeyboard = false; });
    form.addEventListener("change", function (event) {
      if (event.target.tagName === "SELECT" && !byKeyboard) form.submit();
    });
  });

  // --- Date shortcuts --------------------------------------------------------

  function localDate(offsetDays) {
    var day = new Date();
    day.setDate(day.getDate() + offsetDays);
    var month = String(day.getMonth() + 1).padStart(2, "0");
    var date = String(day.getDate()).padStart(2, "0");
    return day.getFullYear() + "-" + month + "-" + date;
  }

  document.querySelectorAll(".quick-dates").forEach(function (group) {
    group.hidden = false;
  });
  document.querySelectorAll("[data-set-date]").forEach(function (button) {
    button.addEventListener("click", function () {
      var input = document.getElementById(button.getAttribute("data-target"));
      if (!input) return;
      input.value = localDate(Number(button.getAttribute("data-set-date")));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
  });

  // --- Show or hide a password -----------------------------------------------

  document.querySelectorAll("[data-toggle-password]").forEach(function (button) {
    var input = document.getElementById(button.getAttribute("data-toggle-password"));
    if (!input) return;
    button.hidden = false;
    button.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      // The name stays "Show password"; aria-pressed carries the state.
      button.setAttribute("aria-pressed", String(show));
    });
  });

  // --- Keyboard shortcuts: N adds an expense, / focuses search ---------------

  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    var target = event.target;
    var typing =
      target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName);
    if (typing || document.querySelector("dialog[open]")) return;

    var element = document.querySelector('[data-shortcut="' + event.key.toLowerCase() + '"]');
    if (!element) return;
    event.preventDefault();
    if (element.tagName === "A") {
      window.location.assign(element.href);
    } else {
      element.focus();
      if (typeof element.select === "function") element.select();
    }
  });
})();
