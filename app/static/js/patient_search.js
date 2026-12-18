/* Live patient autocomplete shared by the doctor and pharmacy dashboards.
   Server endpoint: GET /api/search/patients?q=...  -> { results: [{id, full_name, email, patient_code}] } */
(function () {
  "use strict";
  var root = document.querySelector("[data-patient-search]");
  if (!root) return;

  var endpoint = root.dataset.endpoint;
  var input = root.querySelector("[data-search-input]");
  var list = root.querySelector("[data-search-results]");
  var status = root.querySelector("[data-search-status]");
  var spinner = root.querySelector("[data-search-spinner]");
  var selectedBox = root.querySelector("[data-selected]");
  var hiddenId = root.querySelector("[data-patient-id]");
  var form = root.querySelector("[data-request-form]");
  var MIN = 2, DELAY = 250;
  var timer = null, controller = null, items = [], active = -1;

  function setStatus(text) { status.textContent = text || ""; status.hidden = !text; }
  function clearList() { list.innerHTML = ""; list.hidden = true; items = []; active = -1; }

  function render(results) {
    clearList();
    if (!results.length) { setStatus("No matching registered patients."); return; }
    setStatus("");
    results.forEach(function (p, i) {
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      li.className = "px-4 py-3 cursor-pointer hover:bg-primary/10 border-b border-slate-100 dark:border-slate-800 last:border-0";
      var name = document.createElement("p");
      name.className = "font-semibold text-sm";
      name.textContent = p.full_name;                      // textContent: never inject HTML
      var meta = document.createElement("p");
      meta.className = "text-xs text-slate-500";
      meta.textContent = p.email + " • " + p.patient_code;
      li.appendChild(name); li.appendChild(meta);
      li.addEventListener("mousedown", function (e) { e.preventDefault(); choose(p); });
      list.appendChild(li); items.push({ el: li, data: p });
    });
    list.hidden = false;
  }

  function highlight(i) {
    items.forEach(function (it, idx) { it.el.classList.toggle("bg-primary/10", idx === i); });
    active = i;
  }

  function choose(p) {
    hiddenId.value = p.id;
    selectedBox.querySelector("[data-sel-name]").textContent = p.full_name;
    selectedBox.querySelector("[data-sel-email]").textContent = p.email;
    selectedBox.querySelector("[data-sel-code]").textContent = p.patient_code;
    selectedBox.hidden = false; form.hidden = false;
    input.value = ""; clearList(); setStatus("");
    form.querySelector("textarea").focus();
  }

  function search(q) {
    if (controller) controller.abort();
    controller = new AbortController();
    spinner.hidden = false;
    fetch(endpoint + "?q=" + encodeURIComponent(q), { credentials: "same-origin", signal: controller.signal,
                                                       headers: { "Accept": "application/json" } })
      .then(function (r) { return r.json().then(function (body) { return { ok: r.ok, body: body }; }); })
      .then(function (res) {
        spinner.hidden = true;
        if (!res.ok) { clearList(); setStatus(res.body.error || "Search failed."); return; }
        render(res.body.results);
      })
      .catch(function (err) {
        if (err.name === "AbortError") return;
        spinner.hidden = true; clearList(); setStatus("Could not reach the server. Please try again.");
      });
  }

  input.addEventListener("input", function () {
    clearTimeout(timer);
    var q = input.value.trim();
    if (q.length < MIN) { if (controller) controller.abort(); spinner.hidden = true; clearList();
      setStatus(q.length ? "Type at least " + MIN + " characters." : ""); return; }
    timer = setTimeout(function () { search(q); }, DELAY);
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown") { e.preventDefault(); if (items.length) highlight((active + 1) % items.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); if (items.length) highlight((active - 1 + items.length) % items.length); }
    else if (e.key === "Enter") { if (active >= 0) { e.preventDefault(); choose(items[active].data); } else { e.preventDefault(); } }
    else if (e.key === "Escape") { clearList(); }
  });

  var clear = root.querySelector("[data-clear-selection]");
  if (clear) clear.addEventListener("click", function () {
    hiddenId.value = ""; selectedBox.hidden = true; form.hidden = true; input.focus();
  });
  form.addEventListener("submit", function (e) {
    if (!hiddenId.value) { e.preventDefault(); setStatus("Please select a patient from the suggestions first."); }
  });
})();
