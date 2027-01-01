const $ = (selector) => document.querySelector(selector);
const form = $("#target-form");
const body = $("#targets-body");
const message = $("#form-message");
const kindSelect = $("#kind-select");
const portField = $("#port-field");
let inventory = [], dependencies = [], role = "viewer";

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
    address.textContent = (target.port ? `${target.address}:${target.port}` : target.address) + (target.group_name ? ` · ${target.group_name}` : "");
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
    const currentStatus = !target.enabled ? "paused" : target.maintenance_until && new Date(target.maintenance_until) > new Date() ? "maintenance" : target.status;
    status.className = `status status-${currentStatus}`;
    status.textContent = currentStatus;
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
    const pause = document.createElement("button");
    pause.className = "small-button";
    pause.textContent = target.enabled ? "Pause" : "Resume";
    pause.addEventListener("click", async () => {
      try { await api(`/api/targets/${target.id}`, {method:"PATCH", body:JSON.stringify({enabled:!target.enabled})}); await load(); }
      catch (error) { showMessage(error.message, "error"); }
    });
    const edit = document.createElement("button");
    edit.className = "small-button";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => openEdit(target));
    group.append(history);
    if (role !== "viewer") group.append(check, pause, edit, remove);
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
    const [results, stats] = await Promise.all([api(`/api/targets/${target.id}/history?limit=50`), api(`/api/targets/${target.id}/statistics?limit=50`)]);
    if (generation !== historyGeneration) return;
    $("#history-stats").textContent = `${stats.samples} retained samples · Measured availability ${stats.availability_percent ?? "—"}% · Mean latency ${stats.mean_latency_ms ?? "—"} ms · P95 ${stats.p95_latency_ms ?? "—"} ms`;
    drawLatency(results);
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
    const [targets, summary, alerts, correlations, topology, me] = await Promise.all([
      api("/api/targets"), api("/api/summary"), api("/api/alerts"), api("/api/incidents"), api("/api/topology"), api("/api/auth/me")
    ]);
    inventory = targets; dependencies = topology.dependencies; role = me.role;
    $(".add-panel").classList.toggle("hidden", role === "viewer");
    $("#metric-total").textContent = summary.total;
    $("#metric-up").textContent = summary.up;
    $("#metric-down").textContent = summary.down;
    $("#metric-unknown").textContent = summary.unknown;
    filterTargets();
    renderRows("#incidents-body", correlations, [item=>item.target_name, item=>item.candidate_root_ids.map(id=>inventory.find(t=>t.id===id)?.name ?? String(id)).join(", "),item=>item.correlated?"Possible upstream dependency":"Unconfirmed root candidate"],"No current failed targets.");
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
  const isTcp = ["tcp","tls","snmp"].includes(kindSelect.value);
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
    group_name: data.get("group_name"),
  };
  if (["tcp","tls","snmp"].includes(payload.kind) && data.get("port")) payload.port = Number(data.get("port"));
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

function filterTargets() {
  const search = $("#target-search").value.toLowerCase(), status = $("#target-filter").value;
  renderTargets(inventory.filter(t => (t.name + " " + t.address + " " + t.group_name).toLowerCase().includes(search)
    && (!status || status === (!t.enabled ? "paused" : t.status))));
}
$("#target-search").addEventListener("input", filterTargets);
$("#target-filter").addEventListener("change", filterTargets);

function openEdit(target) {
  const form = $("#edit-form");
  for (const key of ["id","name","group_name","interval_seconds"]) form.elements[key].value = target[key];
  const local = target.maintenance_until ? new Date(target.maintenance_until) : null;
  form.elements.maintenance_until.value = local ? new Date(local.getTime()-local.getTimezoneOffset()*60000).toISOString().slice(0,16) : "";
  const opts = form.elements.upstream_ids;
  opts.replaceChildren();
  for (const item of inventory.filter(t=>t.id!==target.id)) {
    const option = new Option(item.name, String(item.id));
    option.selected = dependencies.some(edge=>edge.target_id===target.id && edge.upstream_id===item.id);
    opts.append(option);
  }
  $("#edit-error").textContent = "";
  $("#edit-dialog").showModal();
}
$("#close-edit").addEventListener("click", ()=>$("#edit-dialog").close());
$("#edit-form").addEventListener("submit", async event=>{
  event.preventDefault();
  const data = new FormData(event.target);
  const id = Number(data.get("id"));
  try {
    await api(`/api/targets/${id}/dependencies`,{method:"PUT",body:JSON.stringify({upstream_ids:data.getAll("upstream_ids").map(Number)})});
    await api(`/api/targets/${id}`,{method:"PATCH",body:JSON.stringify({name:data.get("name"),group_name:data.get("group_name"),interval_seconds:Number(data.get("interval_seconds")),maintenance_until:data.get("maintenance_until")?new Date(data.get("maintenance_until")).toISOString():null})});
    $("#edit-dialog").close();
    await load();
  } catch(error) { $("#edit-error").textContent = error.message + " (Changes already saved may remain applied; refresh to verify.)"; }
});
function drawLatency(results) {
  const canvas = $("#latency-chart"), context = canvas.getContext("2d");
  const width = Math.max(220, canvas.clientWidth), height = 110;
  canvas.width = width * devicePixelRatio; canvas.height = height * devicePixelRatio;
  context.scale(devicePixelRatio,devicePixelRatio);
  const values = results.slice().reverse().map(v=>v.latency_ms);
  const max = Math.max(1,...values.filter(v=>v!==null));
  context.strokeStyle="#344252";
  context.beginPath(); context.moveTo(0,height-10); context.lineTo(width,height-10); context.stroke();
  context.fillStyle="#a5b6c8"; context.font="11px system-ui"; context.fillText(max.toFixed(1)+" ms",8,12);
  context.strokeStyle="#51c69a"; context.lineWidth=2; context.beginPath();
  let active=false;
  values.forEach((v,i)=>{if(v===null){active=false;return;} const x=8+i*(width-16)/Math.max(1,values.length-1),y=height-10-v/max*(height-32); if(active)context.lineTo(x,y); else context.moveTo(x,y); active=true;});
  context.stroke();
}
$("#logout").addEventListener("click", async()=>{try {await api("/api/auth/logout",{method:"POST"});} finally {location.assign("/login");}});
load();
if (!document.body.dataset.demo) window.setInterval(load, 5000);

const mfaDialog = $("#mfa-dialog");
const mfaForm = $("#mfa-form");
let mfaPhase = "enroll", mfaBusy = false, mfaReauth = false;
function mfaButton(label, disabled = false) {
  $("#mfa-action").textContent = label;
  $("#mfa-action").disabled = disabled;
}
$("#mfa-open").addEventListener("click", async () => {
  mfaForm.reset();
  $("#mfa-error").textContent = "";
  $("#mfa-secret").classList.add("hidden");
  $("#mfa-recovery").classList.add("hidden");
  $("#mfa-status").textContent = "Checking account security…";
  mfaButton("Start setup", true);
  mfaDialog.showModal();
  try {
    const status = await api("/api/auth/mfa");
    mfaPhase = status.enabled ? "disable" : "enroll";
    $("#mfa-status").textContent = !status.available
      ? "Two-factor setup requires authentication and an administrator-configured encryption key."
      : status.enabled ? "Two-factor authentication is enabled." : "Protect your account with an authenticator app.";
    mfaButton(status.enabled ? "Disable MFA" : "Start setup", !status.available);
  } catch (_) {
    $("#mfa-status").textContent = "Sign in to manage account security.";
  }
});
mfaForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (mfaBusy || $("#mfa-action").disabled) return;
  mfaBusy = true;
  $("#mfa-action").disabled = true;
  $("#mfa-error").textContent = "";
  try {
    const result = await api("/api/auth/mfa/" + mfaPhase, {
      method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(mfaForm)))
    });
    if (mfaPhase === "enroll") {
      $("#mfa-setup-key").textContent = result.secret;
      $("#mfa-secret").classList.remove("hidden");
      mfaPhase = "confirm";
      mfaButton("Confirm setup");
    } else {
      mfaReauth = true;
      $("#mfa-secret").classList.add("hidden");
      $("#mfa-setup-key").textContent = "";
      mfaForm.reset();
      if (result.recovery_codes) {
        $("#mfa-codes").textContent = result.recovery_codes.join("\n");
        $("#mfa-recovery").classList.remove("hidden");
        mfaButton("MFA enabled", true);
      } else {
        location.assign("/login");
      }
    }
  } catch (_) {
    $("#mfa-error").textContent = "Request failed. Verify your credentials and retry.";
    $("#mfa-action").disabled = false;
  } finally { mfaBusy = false; }
});
$("#mfa-close").addEventListener("click", () => { if (!mfaBusy) mfaDialog.close(); });
mfaDialog.addEventListener("cancel", event => { if (mfaBusy) event.preventDefault(); });
mfaDialog.addEventListener("close", () => {
  mfaForm.reset();
  $("#mfa-setup-key").textContent = "";
  $("#mfa-codes").textContent = "";
  if (mfaReauth) location.assign("/login");
});
