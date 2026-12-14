// Keep field names in the same order as the visible steps.
const editor = document.querySelector("[data-steps-form]");
if (editor) {
  const list = document.querySelector("#steps");
  const add = document.querySelector("#add-step");
  const prototype = document.querySelector("#step-prototype");
  const total = editor.elements["steps-TOTAL_FORMS"];

  function numberSteps() {
    const rows = Array.from(list.children);
    total.value = rows.length;
    rows.forEach((row, index) => {
      row.querySelector("[data-number]").textContent = "Step " + (index + 1);
      row.querySelector("[data-move=up]").disabled = index === 0;
      row.querySelector("[data-move=down]").disabled = index === rows.length - 1;
      row.querySelector("[data-remove]").disabled = rows.length === 1;
      row.querySelectorAll("input, label, [id]").forEach(element => {
        if (element.matches("input")) element.required = true;
        for (const attr of ["name", "id", "for", "aria-describedby"]) {
          if (element.hasAttribute(attr)) {
            const value = element.getAttribute(attr).replace(/steps-(?:\d+|__prefix__)-/, "steps-" + index + "-");
            element.setAttribute(attr, value);
          }
        }
      });
    });
    add.disabled = rows.length >= Number(editor.elements["steps-MAX_NUM_FORMS"].value);
  }

  add.addEventListener("click", () => {
    list.append(prototype.content.cloneNode(true));
    numberSteps();
    list.lastElementChild.querySelector("input").focus();
  });
  list.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    const row = button.closest(".step-editor");
    if (button.hasAttribute("data-remove")) row.remove();
    if (button.dataset.move === "up" && row.previousElementSibling) list.insertBefore(row, row.previousElementSibling);
    if (button.dataset.move === "down" && row.nextElementSibling) list.insertBefore(row.nextElementSibling, row);
    numberSteps();
  });
  numberSteps();
}

function setupBoard(root) {
  const select = root.querySelector("[data-board-filter]");
  const empty = root.querySelector(".no-matches");
  if (!select || !empty) return;
  select.parentElement.hidden = false;
  function filterRows() {
    let matches = 0;
    root.querySelectorAll(".lane").forEach(section => {
      section.hidden = !!select.value && section.getAttribute("aria-label") !== select.value;
      if (!section.hidden) matches++;
    });
    empty.hidden = matches > 0;
  }
  select.addEventListener("change", filterRows);
  filterRows();
}

// A saved run can change the board, a requirement and filtered search results.
const live = document.querySelector("[data-live]");
if (live) {
  let loading = false;
  let pending = false;
  let previous = live.innerHTML.trim();
  setupBoard(live);
  const indicator = document.querySelector(".live-status");
  function connection(ok) {
    if (!indicator) return;
    indicator.hidden = false;
    indicator.classList.toggle("paused", !ok);
    indicator.textContent = ok ? "Live updates" : "Reconnecting";
  }
  async function refresh() {
    if (loading) {
      pending = true;
      return;
    }
    loading = true;
    try {
      const response = await fetch(live.dataset.source, {cache: "no-store", mode: "same-origin"});
      if (response.status === 404 && live.dataset.missing) {
        window.location.replace(live.dataset.missing);
        return;
      }
      if (!response.ok || response.redirected) return connection(false);
      const next = document.createElement("template");
      next.innerHTML = (await response.text()).trim();
      connection(true);
      // Compare snapshots from the server, ignoring details opened by the reader.
      if (next.innerHTML !== previous) {
        previous = next.innerHTML;
        const openRuns = [...live.querySelectorAll(".run-row[open]")].map(row => row.id);
        const summaryId = document.activeElement.closest(".run-row")?.id;
        const focus = live.contains(document.activeElement) ? document.activeElement.href : null;
        const filter = live.querySelector("[data-board-filter]");
        const restoreFilterFocus = filter && filter === document.activeElement;
        live.replaceChildren(next.content);
        const newFilter = live.querySelector("[data-board-filter]");
        if (newFilter && filter) newFilter.value = filter.value;
        setupBoard(live);
        if (restoreFilterFocus) newFilter?.focus({preventScroll:true});
        openRuns.forEach(id => {
          const row = document.getElementById(id);
          if (row) row.open = true;
        });
        if (summaryId && !focus) {
          document.getElementById(summaryId)?.querySelector("summary")?.focus({preventScroll:true});
        }
        if (focus) {
          const link = Array.from(live.querySelectorAll("a")).find(item => item.href === focus);
          if (link) link.focus({preventScroll: true});
        }
      }
    } catch {
      connection(false);
    } finally {
      loading = false;
      if (pending) {
        pending = false;
        refresh();
      }
    }
  }
  function refreshVisible() {
    if (!document.hidden) refresh();
  }
  refreshVisible();
  window.setInterval(refreshVisible, 3000);
  window.addEventListener("focus", refreshVisible);
  document.addEventListener("visibilitychange", refreshVisible);
  if ("BroadcastChannel" in window) new BroadcastChannel("tracker-runs").onmessage = refresh;
}
if (document.querySelector("[data-message~=board-updated]") && "BroadcastChannel" in window) {
  const channel = new BroadcastChannel("tracker-runs");
  channel.postMessage("saved");
  channel.close();
}

// Mobile navigation and compact action menus.
document.documentElement.classList.add("js");
const menuButton = document.querySelector(".menu-toggle");
if (menuButton) {
  menuButton.addEventListener("click", () => {
    const open = menuButton.closest(".masthead").classList.toggle("expanded");
    menuButton.setAttribute("aria-expanded", String(open));
  });
}
function closeMenus(except) {
  document.querySelectorAll(".more[open]").forEach(menu => {
    if (!menu.contains(except)) menu.open = false;
  });
}
document.addEventListener("click", event => closeMenus(event.target));
document.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    document.querySelector(".more[open] summary")?.focus();
    closeMenus(null);
    if (menuButton?.getAttribute("aria-expanded") === "true") menuButton.click();
  }
});

const runForm = document.querySelector("[data-run]");
if (runForm) {
  const steps = runForm.querySelectorAll(".run-step").length;
  function showAnswered() {
    const answered = runForm.querySelectorAll("input[type=radio]:checked").length;
    runForm.querySelector(".step-count").textContent = answered + " of " + steps + " steps marked";
  }
  runForm.addEventListener("change", showAnswered);
  showAnswered();
}

function showSelectedRun() {
  if (!/^#run-\d+$/.test(location.hash)) return;
  const row = document.getElementById(location.hash.slice(1));
  if (row) {
    row.open = true;
    row.scrollIntoView({block: "nearest"});
  }
}
window.addEventListener("hashchange", showSelectedRun);
showSelectedRun();
