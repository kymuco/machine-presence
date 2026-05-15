(() => {
  let controlToken = "";
  const machinesById = new Map();

  const elements = {
    auditList: document.querySelector("#auditList"),
    clearTokenButton: document.querySelector("#clearTokenButton"),
    errorBox: document.querySelector("#errorBox"),
    machineCount: document.querySelector("#machineCount"),
    machines: document.querySelector("#machines"),
    pendingActions: document.querySelector("#pendingActions"),
    refreshAllButton: document.querySelector("#refreshAllButton"),
    refreshAuditButton: document.querySelector("#refreshAuditButton"),
    refreshPendingButton: document.querySelector("#refreshPendingButton"),
    resultBox: document.querySelector("#resultBox"),
    securityBanner: document.querySelector("#securityBanner"),
    securityDetails: document.querySelector("#securityDetails"),
    securitySummary: document.querySelector("#securitySummary"),
    tokenInput: document.querySelector("#tokenInput"),
    applyTokenButton: document.querySelector("#applyTokenButton"),
    template: document.querySelector("#machineCardTemplate"),
  };

  const actionMap = {
    status: { method: "GET", path: (id) => `/api/machines/${id}/status` },
    probe: { method: "POST", path: (id) => `/api/machines/${id}/probe` },
    "tailscale-status": {
      method: "POST",
      path: (id) => `/api/machines/${id}/tailscale-status`,
    },
    "power-on": { method: "POST", path: (id) => `/api/machines/${id}/power-on` },
    "power-off": {
      method: "POST",
      path: (id) => `/api/machines/${id}/power-off`,
      dangerous: true,
      risk: "high",
    },
    reboot: {
      method: "POST",
      path: (id) => `/api/machines/${id}/reboot`,
      dangerous: true,
      risk: "high",
    },
    "remote-session": {
      method: "POST",
      path: (id) => `/api/machines/${id}/remote-session`,
    },
    screenshot: { method: "POST", path: (id) => `/api/machines/${id}/screenshot` },
  };

  elements.applyTokenButton.addEventListener("click", () => {
    controlToken = elements.tokenInput.value.trim();
    elements.tokenInput.value = "";
    showResult(controlToken ? "Control token applied for this tab." : "Control token cleared.");
    loadAll();
  });

  elements.clearTokenButton.addEventListener("click", () => {
    controlToken = "";
    elements.tokenInput.value = "";
    showResult("Control token cleared.");
  });

  elements.refreshAllButton.addEventListener("click", loadAll);
  elements.refreshAuditButton.addEventListener("click", loadAudit);
  elements.refreshPendingButton.addEventListener("click", loadPendingActions);

  async function loadAll() {
    clearError();
    try {
      await loadSecurityStatus();
      const machines = await apiRequest("/api/machines");
      renderMachines(machines);
      await Promise.all([
        ...machines.map((machine) => refreshStatus(machine.id)),
        ...machines.map((machine) => loadSessions(machine.id)),
      ]);
      await loadPendingActions();
      await loadAudit();
    } catch (error) {
      showError(error.message);
    }
  }

  async function loadSecurityStatus() {
    const status = await apiRequest("/api/security/status", { omitAuth: true });
    renderSecurityStatus(status);
  }

  async function loadAudit() {
    try {
      const events = await apiRequest("/api/audit?limit=10");
      renderAudit(events);
    } catch (error) {
      showError(error.message);
    }
  }

  async function loadPendingActions() {
    try {
      const pending = await apiRequest("/api/actions/pending");
      renderPendingActions(pending);
    } catch (error) {
      showError(error.message);
    }
  }

  function renderSecurityStatus(status) {
    const authText = status.auth_enabled ? "token auth enabled" : "token auth disabled";
    const bindText = `${status.bind_host}${status.public_bind ? " public bind" : " local bind"}`;
    const auditText = status.audit_enabled ? "audit enabled" : "audit disabled";

    elements.securitySummary.textContent = `${bindText} · ${authText} · ${auditText}`;
    renderChips(
      elements.securityDetails,
      [
        `bind=${status.bind_host}`,
        `auth=${status.auth_enabled ? "enabled" : "disabled"}`,
        `token_required=${status.token_required ? "yes" : "no"}`,
        `audit=${status.audit_enabled ? "enabled" : "disabled"}`,
      ],
      "security-chip"
    );

    if (status.public_bind || status.bind_host === "0.0.0.0") {
      elements.securityBanner.textContent =
        "Security warning: server is reachable beyond 127.0.0.1. Use a control token and a private network such as Tailscale; do not expose this port directly to the internet.";
      elements.securityBanner.classList.remove("hidden");
    } else {
      elements.securityBanner.textContent = "";
      elements.securityBanner.classList.add("hidden");
    }
  }

  function renderMachines(machines) {
    elements.machines.replaceChildren();
    elements.machineCount.textContent = String(machines.length);
    machinesById.clear();

    for (const machine of machines) {
      machinesById.set(machine.id, machine);
      const card = elements.template.content.firstElementChild.cloneNode(true);
      card.dataset.machineId = machine.id;
      card.querySelector('[data-field="name"]').textContent = machine.name;
      card.querySelector('[data-field="id"]').textContent = machine.id;
      renderChips(card.querySelector('[data-field="tags"]'), machine.tags, "chip");
      renderCapabilities(card.querySelector('[data-field="capabilities"]'), machine.capabilities);
      card.querySelector('[data-field="sessions"]').textContent = "No session profiles";

      for (const button of card.querySelectorAll("[data-action]")) {
        button.addEventListener("click", () => runAction(machine.id, button.dataset.action));
      }
      elements.machines.append(card);
    }
  }

  function renderChips(container, values, className) {
    container.replaceChildren();
    for (const value of values || []) {
      const chip = document.createElement("span");
      chip.className = className;
      chip.textContent = value;
      container.append(chip);
    }
  }

  function renderCapabilities(container, capabilities) {
    const enabled = Object.entries(capabilities)
      .filter(([, value]) => value)
      .map(([key]) => key);
    renderChips(container, enabled, "capability");
  }

  async function refreshStatus(machineId) {
    const action = await apiRequest(`/api/machines/${machineId}/status`);
    updateState(machineId, action.result?.state || action.status);
    return action;
  }

  async function loadSessions(machineId) {
    const profiles = await apiRequest(`/api/machines/${machineId}/sessions`);
    renderSessionProfiles(machineId, profiles);
  }

  function renderSessionProfiles(machineId, profiles) {
    const card = elements.machines.querySelector(`[data-machine-id="${machineId}"]`);
    if (!card) {
      return;
    }
    const container = card.querySelector('[data-field="sessions"]');
    container.replaceChildren();

    if (!profiles.length) {
      container.textContent = "No session profiles";
      return;
    }

    const label = document.createElement("p");
    label.className = "sessions-title";
    label.textContent = "Remote sessions";
    container.append(label);

    const buttons = document.createElement("div");
    buttons.className = "session-buttons";
    for (const profile of profiles) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "session-button";
      button.textContent = `${profile.label} (${profile.type})`;
      button.addEventListener("click", () => openSessionProfile(machineId, profile.id));
      buttons.append(button);
    }
    container.append(buttons);
  }

  async function runAction(machineId, actionName) {
    const config = actionMap[actionName];
    if (!config) {
      showError(`Unknown action: ${actionName}`);
      return;
    }

    try {
      clearError();
      const action = await apiRequest(config.path(machineId), {
        method: config.method,
      });
      showAction(action);
      if (action.result?.state) {
        updateState(machineId, action.result.state);
      }
      if (
        action.action_type === "open_remote_session" &&
        action.result?.url &&
        !action.result?.profile_id
      ) {
        window.open(action.result.url, "_blank", "noopener,noreferrer");
      }
      await loadPendingActions();
      await loadAudit();
    } catch (error) {
      showError(error.message);
    }
  }

  async function openSessionProfile(machineId, profileId) {
    try {
      clearError();
      const action = await apiRequest(
        `/api/machines/${machineId}/sessions/${profileId}/open`,
        { method: "POST" }
      );
      showAction(action);
      await loadAudit();
    } catch (error) {
      showError(error.message);
    }
  }

  async function apiRequest(path, options = {}) {
    const headers = { Accept: "application/json" };
    if (controlToken) {
      headers.Authorization = `Bearer ${controlToken}`;
    }
    if (options.omitAuth) {
      delete headers.Authorization;
    }
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }

    const response = await fetch(path, {
      method: options.method || "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    const text = await response.text();
    const data = text ? JSON.parse(text) : null;
    if (!response.ok) {
      const detail = data && data.detail ? data.detail : response.statusText;
      throw new Error(`${response.status}: ${detail}`);
    }
    return data;
  }

  function updateState(machineId, state) {
    const card = elements.machines.querySelector(`[data-machine-id="${machineId}"]`);
    if (card) {
      card.querySelector('[data-field="state"]').textContent = state || "unknown";
    }
  }

  function showAction(action) {
    const lines = [
      `${action.status} · ${action.action_type}`,
      action.summary,
      action.requires_confirmation ? "Confirmation required." : "",
      action.result ? JSON.stringify(action.result, null, 2) : "",
    ].filter(Boolean);
    showResult(lines.join("\n"));
  }

  function renderAudit(events) {
    elements.auditList.replaceChildren();
    for (const event of events) {
      const item = document.createElement("article");
      item.className = "audit-item";
      item.innerHTML = `
        <strong>${event.machine_id} · ${event.action_type} · ${event.result_status}</strong>
        <p>${event.timestamp}</p>
        <p>${event.summary}</p>
      `;
      elements.auditList.append(item);
    }
  }

  function renderPendingActions(actions) {
    elements.pendingActions.replaceChildren();
    if (!actions.length) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No pending actions";
      elements.pendingActions.append(empty);
      return;
    }

    for (const action of actions) {
      const item = document.createElement("article");
      item.className = "pending-item";

      const details = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = `${action.machine_id} · ${action.action_type} · ${action.risk_level}`;
      const summary = document.createElement("p");
      summary.textContent = action.summary;
      const expires = document.createElement("p");
      expires.textContent = `Expires ${action.expires_at}`;
      details.append(title, summary, expires);

      const controls = document.createElement("div");
      controls.className = "pending-controls";
      const confirmButton = document.createElement("button");
      confirmButton.type = "button";
      confirmButton.className = "danger";
      confirmButton.textContent = "Confirm";
      confirmButton.addEventListener("click", () => confirmPendingAction(action));
      const denyButton = document.createElement("button");
      denyButton.type = "button";
      denyButton.textContent = "Deny";
      denyButton.addEventListener("click", () => denyPendingAction(action.request_id));
      controls.append(confirmButton, denyButton);

      item.append(details, controls);
      elements.pendingActions.append(item);
    }
  }

  async function confirmPendingAction(action) {
    const accepted = window.confirm(
      `${action.machine_id}: confirm ${action.action_type} (${action.risk_level} risk)?`
    );
    if (!accepted) {
      showResult("Confirmation cancelled.");
      return;
    }
    await decidePendingAction(action.request_id, "confirm");
  }

  async function denyPendingAction(requestId) {
    await decidePendingAction(requestId, "deny");
  }

  async function decidePendingAction(requestId, decision) {
    try {
      clearError();
      const action = await apiRequest(`/api/actions/${requestId}/${decision}`, {
        method: "POST",
      });
      showAction(action);
      if (action.result?.state) {
        updateState(action.machine_id, action.result.state);
      }
      await loadPendingActions();
      await loadAudit();
    } catch (error) {
      showError(error.message);
    }
  }

  function showResult(message) {
    elements.resultBox.textContent = message;
    elements.resultBox.classList.remove("hidden");
  }

  function showError(message) {
    elements.errorBox.textContent = message;
    elements.errorBox.classList.remove("hidden");
  }

  function clearError() {
    elements.errorBox.textContent = "";
    elements.errorBox.classList.add("hidden");
  }

  loadAll();
})();
