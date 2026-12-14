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

// A saved run can change the board, a requirement and filtered search results.
const live = document.querySelector("[data-live]");
if (live) {
  let loading = false;
  let pending = false;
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
      if (!response.ok || response.redirected) return;
      const next = document.createElement("template");
      next.innerHTML = (await response.text()).trim();
      if (next.innerHTML !== live.innerHTML.trim()) {
        const focus = live.contains(document.activeElement) ? document.activeElement.href : null;
        live.replaceChildren(next.content);
        if (focus) {
          const link = Array.from(live.querySelectorAll("a")).find(item => item.href === focus);
          if (link) link.focus({preventScroll: true});
        }
      }
    } catch {
      // Leave the last results on screen while the connection recovers.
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
