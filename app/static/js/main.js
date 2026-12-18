/* Shared behaviour: dashboard tabs, confirm dialogs, loading buttons, scope selector, toasts. */
(function () {
  "use strict";

  // ---- Tabs -------------------------------------------------------------
  var tabs = document.querySelectorAll("[data-tab]");
  var buttons = document.querySelectorAll("[data-tab-target]");
  function showTab(name) {
    var found = false;
    tabs.forEach(function (t) { if (t.dataset.tab === name) found = true; });
    if (!found) return;
    tabs.forEach(function (t) { t.classList.toggle("is-active", t.dataset.tab === name); });
    buttons.forEach(function (b) { b.classList.toggle("is-active", b.dataset.tabTarget === name); });
  }
  if (tabs.length) {
    var holder = document.querySelector("[data-initial-tab]");
    var initial = (location.hash || "").replace("#", "") || (holder && holder.dataset.initialTab) || tabs[0].dataset.tab;
    showTab(initial);
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        showTab(b.dataset.tabTarget);
        history.replaceState(null, "", "#" + b.dataset.tabTarget);
        window.scrollTo({ top: 0 });
      });
    });
  }

  // ---- Forms: confirm + loading state -----------------------------------
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var message = form.dataset.confirm;
      if (message && !window.confirm(message)) { event.preventDefault(); return; }
      var btn = form.querySelector("button[type=submit]");
      if (btn && !btn.disabled) {
        // Delay so the browser still submits the button's own value / form data first.
        setTimeout(function () {
          btn.disabled = true;
          btn.dataset.label = btn.innerHTML;
          btn.innerHTML = '<span class="spinner"></span> Working…';
        }, 0);
      }
    });
  });

  // ---- Approve form: only show the record picker for "specific record" ----
  document.querySelectorAll("[data-scope-select]").forEach(function (select) {
    var target = select.closest("form").querySelector("[data-record-select]");
    function sync() { if (target) target.hidden = select.value !== "specific_record"; }
    select.addEventListener("change", sync);
    sync();
  });

  // ---- Flash messages fade out -------------------------------------------
  document.querySelectorAll("[data-flash]").forEach(function (el) {
    setTimeout(function () { el.style.transition = "opacity .5s"; el.style.opacity = "0";
      setTimeout(function () { el.remove(); }, 600); }, 6000);
  });
})();
