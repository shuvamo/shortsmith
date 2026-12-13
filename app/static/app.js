const refresh = document.querySelector("[data-refresh]");
if (refresh) setTimeout(() => location.reload(), refresh.dataset.refresh * 1000);

document.querySelectorAll("form[data-confirm]").forEach(f =>
  f.addEventListener("submit", e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));

const mode = document.getElementById("mode");
if (mode) {
  const local = document.getElementById("local");
  mode.addEventListener("change", () => {
    const scheduled = mode.value === "schedule";
    document.getElementById("when").hidden = !scheduled;
    local.required = scheduled;
  });
  mode.form.addEventListener("submit", () => {
    document.getElementById("publish_at").value = local.value ? new Date(local.value).toISOString() : "";
  });
}

document.querySelectorAll("time[datetime]").forEach(t =>
  t.textContent = new Date(t.dateTime).toLocaleString());
