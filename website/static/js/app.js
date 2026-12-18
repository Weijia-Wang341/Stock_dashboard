function showToast(message, isError) {
  let toast = document.getElementById("toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "toast";
    toast.className = "toast";
    document.body.appendChild(toast);
  }
  toast.textContent = message;
  toast.style.background = isError ? "var(--red)" : "var(--text)";
  toast.classList.add("show");
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => toast.classList.remove("show"), 2200);
}

function ajaxForm(form) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const submitBtn = form.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;
    try {
      const res = await fetch(form.action, { method: "POST", body: fd });
      const data = await res.json();
      if (data.ok) {
        showToast(form.dataset.successMessage || "Saved");
        if (form.dataset.reload !== "false") {
          setTimeout(() => location.reload(), 300);
        } else {
          form.reset();
        }
      } else {
        showToast(data.error || "Something went wrong", true);
      }
    } catch (err) {
      showToast("Network error — is the server running?", true);
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

function ajaxRemoveButton(button) {
  button.addEventListener("click", async () => {
    const fd = new FormData();
    fd.set("symbol", button.dataset.symbol);
    try {
      const res = await fetch(button.dataset.action, { method: "POST", body: fd });
      const data = await res.json();
      if (data.ok) {
        showToast(`${button.dataset.symbol} removed`);
        setTimeout(() => location.reload(), 250);
      } else {
        showToast(data.error || "Could not remove", true);
      }
    } catch (err) {
      showToast("Network error", true);
    }
  });
}

function makeSortable(table) {
  const headers = table.querySelectorAll("th[data-key]");
  headers.forEach((th) => {
    th.classList.add("sortable");
    th.addEventListener("click", () => {
      const key = th.dataset.key;
      const asc = th.dataset.sortDir !== "asc";
      headers.forEach((h) => delete h.dataset.sortDir);
      th.dataset.sortDir = asc ? "asc" : "desc";
      const tbody = table.querySelector("tbody");
      const rows = Array.from(tbody.querySelectorAll("tr"));
      rows.sort((a, b) => {
        const aCell = a.querySelector(`td[data-key="${key}"]`);
        const bCell = b.querySelector(`td[data-key="${key}"]`);
        const av = aCell ? aCell.dataset.value : "";
        const bv = bCell ? bCell.dataset.value : "";
        const an = parseFloat(av);
        const bn = parseFloat(bv);
        let cmp;
        if (!isNaN(an) && !isNaN(bn)) {
          cmp = an - bn;
        } else {
          cmp = (av || "").localeCompare(bv || "");
        }
        return asc ? cmp : -cmp;
      });
      rows.forEach((r) => tbody.appendChild(r));
    });
  });
}

function wireSymbolFilter(inputId, tableId) {
  const input = document.getElementById(inputId);
  const table = document.getElementById(tableId);
  if (!input || !table) return;
  input.addEventListener("input", (e) => {
    const q = e.target.value.trim().toUpperCase();
    table.querySelectorAll("tbody tr").forEach((row) => {
      const symbol = row.dataset.symbol || "";
      row.style.display = symbol.includes(q) ? "" : "none";
    });
  });
}

function wireRefreshButton() {
  const btn = document.getElementById("refresh-btn");
  if (!btn) return;
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    const original = btn.textContent;
    btn.textContent = "Refreshing…";
    try {
      await fetch("/api/scan/refresh", { method: "POST" });
    } finally {
      location.reload();
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form[data-ajax]").forEach(ajaxForm);
  document.querySelectorAll("button[data-ajax-remove]").forEach(ajaxRemoveButton);
  document.querySelectorAll("table[data-sortable]").forEach(makeSortable);
  wireRefreshButton();
});
