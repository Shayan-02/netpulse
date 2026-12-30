const $ = (selector) => document.querySelector(selector);
const form = $("#target-form");
const body = $("#targets-body");
const message = $("#form-message");
const kindSelect = $("#kind-select");
const portField = $("#port-field");

function showMessage(text, type = "") {
  message.textContent = text;
  message.className = `form-message ${type}`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", "X-NetPulse-Request": "1", ...(options.headers || {}) },
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const payload = await response.json();
      detail = payload.detail || detail;
    } catch (_) { /* Keep the safe generic message. */ }
    throw new Error(detail);
  }
  if (response.status === 204) return null;
  return response.json();
}

function makeCell(row, value, className = "") {
  const cell = document.createElement("td");
  cell.textContent = value ?? "—";
  if (className) cell.className = className;
  row.append(cell);
  return cell;
}

function timeLabel(value) {
  if (!value) return "Awaiting first check";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString();
}

function renderTargets(targets) {
  body.replaceChildren();
  if (!targets.length) {
    const row = document.createElement("tr");
    const cell = makeCell(row, "No monitors yet. Add your first authorized target below.", "empty");
    cell.colSpan = 6;
    body.append(row);
    return;
  }

  for (const target of targets) {
    const row = document.createElement("tr");
    const identity = document.createElement("td");
    const name = document.createElement("span");
    name.className = "target-name";
    name.textContent = target.name;
    const address = document.createElement("span");
    address.className = "target-address";
    address.textContent = target.kind === "tcp" ? `${target.address}:${target.port}` : target.address;
    identity.append(name, address);
    row.append(identity);

    const kind = makeCell(row, target.kind.toUpperCase());
    kind.innerHTML = "";
    const pill = document.createElement("span");
    pill.className = "kind-pill";
    pill.textContent = target.kind.toUpperCase();
    kind.append(pill);

    const statusCell = document.createElement("td");
    const status = document.createElement("span");
    status.className = `status status-${target.status}`;
    status.textContent = target.status;
    statusCell.append(status);
    row.append(statusCell);

    makeCell(row, target.last_latency_ms == null ? "—" : `${target.last_latency_ms.toFixed(1)} ms`, "muted-cell");
    makeCell(row, timeLabel(target.last_checked_at), "muted-cell");

    const actions = document.createElement("td");
    const group = document.createElement("div");
    group.className = "action-group";
    const check = document.createElement("button");
    check.className = "small-button";
    check.textContent = "Check now";
    check.addEventListener("click", async () => {
      check.disabled = true;
      try { await api(`/api/targets/${target.id}/check`, { method: "POST" }); await load(); }
      catch (error) { showMessage(error.message, "error"); }
      finally { check.disabled = false; }
    });
    const remove = document.createElement("button");
    remove.className = "small-button danger";
    remove.textContent = "Remove";
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Remove ${target.name} and its history?`)) return;
      try { await api(`/api/targets/${target.id}`, { method: "DELETE" }); await load(); }
      catch (error) { showMessage(error.message, "error"); }
    });
    const history = document.createElement("button");
    history.className = "small-button";
    history.textContent = "History";
    history.addEventListener("click", async () => {
      selectedTarget = target;
      await loadHistory();
      $("#history-panel").scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    group.append(check, history, remove);
    actions.append(group);
    row.append(actions);
    body.append(row);
  }
}

let selectedTarget = null;
let loading = false;
let historyGeneration = 0;

function renderRows(selector, rows, columns, emptyMessage) {
  const container = $(selector);
  container.replaceChildren();
  if (!rows.length) {
    const row = document.createElement("tr");
    const cell = makeCell(row, emptyMessage, "empty");
    cell.colSpan = columns.length;
    container.append(row);
    return;
  }
  for (const item of rows) {
    const row = document.createElement("tr");
    for (const column of columns) makeCell(row, column(item));
    container.append(row);
  }
}

async function loadHistory() {
  const target = selectedTarget;
  const generation = ++historyGeneration;
  if (!target) return;
  $("#history-panel").classList.remove("hidden");
  $("#history-title").textContent = `Recent checks: ${target.name}`;
  try {
    const results = await api(`/api/targets/${target.id}/history?limit=50`);
    if (generation !== historyGeneration) return;
    renderRows("#history-body", results, [
      item => timeLabel(item.checked_at),
      item => item.status,
      item => item.latency_ms == null ? "—" : `${item.latency_ms.toFixed(1)} ms`,
      item => item.message,
    ], "No checks recorded yet.");
  } catch (error) {
    if (generation === historyGeneration) showMessage(error.message, "error");
  }
}

$("#close-history").addEventListener("click", () => {
  selectedTarget = null;
  historyGeneration++;
  $("#history-panel").classList.add("hidden");
});

async function load() {
  if (loading) return;
  loading = true;
  try {
    const [targets, summary, alerts] = await Promise.all([
      api("/api/targets"), api("/api/summary"), api("/api/alerts"),
    ]);
    $("#metric-total").textContent = summary.total;
    $("#metric-up").textContent = summary.up;
    $("#metric-down").textContent = summary.down;
    $("#metric-unknown").textContent = summary.unknown;
    renderTargets(targets);
    renderRows("#alerts-body", alerts, [
      item => timeLabel(item.created_at),
      item => item.target_name,
      item => item.kind === "outage" ? "Outage" : "Recovered",
      item => item.message,
    ], "No outage or recovery events yet.");
    if (selectedTarget) {
      if (!targets.some(target => target.id === selectedTarget.id)) {
        $("#close-history").click();
      } else {
        await loadHistory();
      }
    }
  } catch (error) {
    showMessage(error.message, "error");
  } finally { loading = false; }
}

kindSelect.addEventListener("change", () => {
  const isTcp = kindSelect.value === "tcp";
  portField.classList.toggle("hidden", !isTcp);
  $("#address-input").placeholder = kindSelect.value === "http"
    ? "https://host.example/health"
    : "192.168.1.1 or server.local";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  const payload = {
    name: data.get("name"),
    kind: data.get("kind"),
    address: data.get("address"),
    interval_seconds: Number(data.get("interval_seconds")),
  };
  if (payload.kind === "tcp") payload.port = Number(data.get("port"));
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/api/targets", { method: "POST", body: JSON.stringify(payload) });
    form.reset();
    portField.classList.add("hidden");
    showMessage("Monitor added. The first check will run shortly.", "success");
    await load();
  } catch (error) {
    showMessage(error.message, "error");
  } finally {
    button.disabled = false;
  }
});

load();
window.setInterval(load, 5000);
