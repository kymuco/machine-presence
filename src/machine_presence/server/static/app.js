(() => {
  const AUTO_REFRESH_MS = 15000;

  let sessionToken = "";
  let sessionExpiresAtMs = 0;
  let autoRefreshTimer = null;
  let authEnabled = false;
  const machinesById = new Map();
  let presenceObservationId = 0;
  const latestPresenceObservation = new Map();
  let latestPresenceCycle = 0;

  const elements = {
    agentDetails: document.querySelector("#agentDetails"),
    agentSummary: document.querySelector("#agentSummary"),
    auditList: document.querySelector("#auditList"),
    auditUpdated: document.querySelector("#auditUpdated"),
    autoRefreshToggle: document.querySelector("#autoRefreshToggle"),
    bestConnectionPath: document.querySelector("#bestConnectionPath"),
    clearTokenButton: document.querySelector("#clearTokenButton"),
    connectionDetails: document.querySelector("#connectionDetails"),
    connectionStatus: document.querySelector("#connectionStatus"),
    connectionSummary: document.querySelector("#connectionSummary"),
    copyPanelUrlButton: document.querySelector("#copyPanelUrlButton"),
    copyPhoneUrlButton: document.querySelector("#copyPhoneUrlButton"),
    errorBox: document.querySelector("#errorBox"),
    lastUpdated: document.querySelector("#lastUpdated"),
    machineCount: document.querySelector("#machineCount"),
    machines: document.querySelector("#machines"),
    panelUrl: document.querySelector("#panelUrl"),
    phoneQr: document.querySelector("#phoneQr"),
    phoneUrl: document.querySelector("#phoneUrl"),
    pendingActions: document.querySelector("#pendingActions"),
    pendingCount: document.querySelector("#pendingCount"),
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

  let currentPhoneUrl = "";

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

  elements.panelUrl.textContent = window.location.href;
  elements.applyTokenButton.addEventListener("click", applyToken);
  elements.clearTokenButton.addEventListener("click", clearToken);
  elements.copyPanelUrlButton.addEventListener("click", copyPanelUrl);
  elements.copyPhoneUrlButton.addEventListener("click", copyPhoneUrl);
  elements.refreshAllButton.addEventListener("click", () =>
    withBusy(elements.refreshAllButton, "Refreshing", () => loadAll())
  );
  elements.refreshAuditButton.addEventListener("click", () =>
    withBusy(elements.refreshAuditButton, "Refreshing", () => loadAudit())
  );
  elements.refreshPendingButton.addEventListener("click", () =>
    withBusy(elements.refreshPendingButton, "Refreshing", () => loadPendingActions())
  );
  elements.autoRefreshToggle.addEventListener("change", () => configureAutoRefresh());
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && elements.autoRefreshToggle.checked) {
      refreshDynamicData({ silent: true });
    }
  });

  async function applyToken() {
    const controlToken = elements.tokenInput.value.trim();
    elements.tokenInput.value = "";
    if (!authEnabled) {
      clearSessionToken();
      showResult("Token auth is disabled on this server.");
      await loadAll();
      return;
    }
    if (!controlToken) {
      clearSessionToken();
      showResult("Session token cleared.");
      await loadAll();
      return;
    }

    try {
      clearError();
      const session = await apiRequest("/api/auth/session", {
        method: "POST",
        body: { control_token: controlToken },
        omitAuth: true,
      });
      applySessionToken(session);
      showResult(`Session token issued. Expires ${sessionExpiryText()}.`);
      await loadAll();
    } catch (error) {
      clearSessionToken();
      showError(error.message);
    }
  }

  function clearToken() {
    clearSessionToken();
    elements.tokenInput.value = "";
    showResult("Session token cleared.");
  }

  async function copyPanelUrl() {
    const url = window.location.href;
    try {
      if (!navigator.clipboard || !navigator.clipboard.writeText) {
        throw new Error("Clipboard API is unavailable.");
      }
      await navigator.clipboard.writeText(url);
      showResult("Panel URL copied.");
    } catch {
      showResult(`Panel URL: ${url}`);
    }
  }

  async function copyPhoneUrl() {
    if (!currentPhoneUrl) {
      showResult("No phone URL available.");
      return;
    }
    try {
      if (!navigator.clipboard || !navigator.clipboard.writeText) {
        throw new Error("Clipboard API is unavailable.");
      }
      await navigator.clipboard.writeText(currentPhoneUrl);
      showResult("Phone URL copied.");
    } catch {
      showResult(`Phone URL: ${currentPhoneUrl}`);
    }
  }

  async function loadAll() {
    const cycle = latestPresenceCycle = ++presenceObservationId;
    let observing = false;
    clearError();
    try {
      await loadPhoneConnection();
      await loadSecurityStatus();
      if (authEnabled && !hasActiveSessionToken()) {
        renderAgentUnavailable("Enter a control token to issue a session token.");
        renderMachines([]);
        renderPendingActions([]);
        renderAudit([]);
        showResult("Enter the control token to start a 30-minute UI session.");
        markRefreshed("Waiting for session token");
        return;
      }
      await loadAgentHeartbeat({ allowAuthError: true });
      const machines = await apiRequest("/api/machines");
      if (cycle !== latestPresenceCycle) return;
      renderMachines(machines);
      observing = true;
      await Promise.all([
        ...machines.map((machine) => refreshPresence(machine.id, cycle)),
        ...machines.map((machine) => loadSessions(machine.id)),
      ]);
      await loadPendingActions();
      await loadAudit();
      if (cycle === latestPresenceCycle) markRefreshed("All data refreshed");
    } catch (error) {
      if (cycle !== latestPresenceCycle) return;
      if (!observing) invalidatePresenceCycle(cycle);
      showError(error.message);
    }
  }

  async function refreshDynamicData({ silent = false } = {}) {
    if (document.hidden) {
      return;
    }
    const cycle = latestPresenceCycle = ++presenceObservationId;
    let observing = false;
    try {
      await loadPhoneConnection();
      await loadSecurityStatus();
      if (authEnabled && !hasActiveSessionToken()) {
        invalidatePresenceCycle(cycle);
        renderAgentUnavailable("Enter a control token to issue a session token.");
        return;
      }
      await loadAgentHeartbeat({ allowAuthError: true });
      if (cycle !== latestPresenceCycle) return;
      observing = true;
      await Promise.all([...machinesById.keys()].map((machineId) => refreshPresence(machineId, cycle)));
      await loadPendingActions();
      await loadAudit();
      if (cycle === latestPresenceCycle) markRefreshed("Auto-refreshed");
    } catch (error) {
      if (cycle !== latestPresenceCycle) return;
      if (!observing) invalidatePresenceCycle(cycle);
      if (!silent) {
        showError(error.message);
      }
    }
  }

  async function loadSecurityStatus() {
    const status = await apiRequest("/api/security/status", { omitAuth: true });
    renderSecurityStatus(status);
  }

  async function loadPhoneConnection() {
    try {
      await apiRequest("/api/health", { omitAuth: true });
      const connection = await apiRequest("/api/phone/connection", { omitAuth: true });
      renderPhoneConnection(connection);
    } catch (error) {
      renderPhoneConnectionUnavailable(error.message);
      throw error;
    }
  }

  async function loadAgentHeartbeat({ allowAuthError = false } = {}) {
    try {
      const heartbeat = await apiRequest("/api/agent/heartbeat");
      renderAgentHeartbeat(heartbeat);
    } catch (error) {
      if (allowAuthError && error.status === 401) {
        renderAgentUnavailable("Enter a control token to issue a session token.");
        return;
      }
      renderAgentUnavailable(error.message);
      throw error;
    }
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

  function renderPhoneConnection(connection) {
    currentPhoneUrl = connection.best_url || "";
    elements.connectionStatus.textContent = "online";
    elements.connectionStatus.classList.remove("offline");
    elements.connectionStatus.classList.toggle("warning", !connection.phone_ready);
    elements.connectionSummary.textContent = connection.summary;
    elements.bestConnectionPath.textContent = connection.phone_ready
      ? `${connection.best_path_label}: ${connection.best_url}`
      : "No phone-ready URL";
    elements.phoneUrl.textContent = connection.best_url || "Start serve on a private IP.";
    renderChips(
      elements.connectionDetails,
      [
        `path=${connection.best_path}`,
        `bind=${connection.bind_host}:${connection.port}`,
        `phone_ready=${connection.phone_ready ? "yes" : "no"}`,
        `candidates=${connection.candidates.length}`,
      ],
      "security-chip"
    );

    if (connection.qr_svg) {
      elements.phoneQr.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(
        connection.qr_svg
      )}`;
      elements.phoneQr.classList.remove("hidden");
    } else {
      elements.phoneQr.removeAttribute("src");
      elements.phoneQr.classList.add("hidden");
    }
  }

  function renderPhoneConnectionUnavailable(message) {
    currentPhoneUrl = "";
    elements.connectionStatus.textContent = "offline";
    elements.connectionStatus.classList.remove("warning");
    elements.connectionStatus.classList.add("offline");
    elements.connectionSummary.textContent = `API connection check failed: ${message}`;
    elements.bestConnectionPath.textContent = "Connection unavailable";
    elements.phoneUrl.textContent = "No phone URL";
    elements.phoneQr.removeAttribute("src");
    elements.phoneQr.classList.add("hidden");
    elements.connectionDetails.replaceChildren();
  }

  function renderSecurityStatus(status) {
    authEnabled = Boolean(status.auth_enabled);
    const authText = status.auth_enabled ? "token auth enabled" : "token auth disabled";
    const bindLabel = status.wildcard_bind
      ? "wildcard bind"
      : status.public_bind
        ? "public bind"
        : "local bind";
    const bindText = `${status.bind_host} ${bindLabel}`;
    const auditText = status.audit_enabled ? "audit enabled" : "audit disabled";

    elements.securitySummary.textContent = `${bindText} - ${authText} - ${auditText}`;
    const sessionText = status.session_tokens_enabled
      ? `session_ttl=${Math.round(status.session_ttl_seconds / 60)}m`
      : "session_tokens=disabled";
    renderChips(
      elements.securityDetails,
      [
        `bind=${status.bind_host}`,
        `auth=${status.auth_enabled ? "enabled" : "disabled"}`,
        `token_required=${status.token_required ? "yes" : "no"}`,
        `wildcard=${status.wildcard_bind ? "yes" : "no"}`,
        sessionText,
        `audit=${status.audit_enabled ? "enabled" : "disabled"}`,
      ],
      "security-chip"
    );

    elements.securityBanner.classList.remove("critical");
    if (status.wildcard_bind || status.bind_host === "0.0.0.0") {
      elements.securityBanner.textContent =
        "High-risk open bind: server is listening on every network interface. Prefer a specific Tailscale/LAN IP, keep the control token private, and never expose this port directly to the internet.";
      elements.securityBanner.classList.add("critical");
      elements.securityBanner.classList.remove("hidden");
    } else if (status.public_bind) {
      elements.securityBanner.textContent =
        "Security warning: server is reachable beyond 127.0.0.1. Use only a private network such as Tailscale/LAN and do not expose this port directly to the internet.";
      elements.securityBanner.classList.remove("hidden");
    } else {
      elements.securityBanner.textContent = "";
      elements.securityBanner.classList.add("hidden");
    }
  }

  function renderAgentHeartbeat(heartbeat) {
    elements.agentSummary.textContent = `${heartbeat.status}: ${heartbeat.summary}`;
    const details = [
      `path=${heartbeat.path}`,
      `age=${heartbeat.age_seconds ?? "unknown"}s`,
    ];
    if (heartbeat.heartbeat) {
      details.push(
        `host=${heartbeat.heartbeat.hostname}`,
        `pid=${heartbeat.heartbeat.process_id}`,
        `bind=${heartbeat.heartbeat.bind_host}:${heartbeat.heartbeat.port}`,
        `uptime=${Math.round(heartbeat.heartbeat.uptime_seconds)}s`
      );
    }
    renderChips(elements.agentDetails, details, "security-chip");
  }

  function renderAgentUnavailable(message) {
    elements.agentSummary.textContent = message;
    elements.agentDetails.replaceChildren();
  }

  function renderMachines(machines) {
    elements.machines.replaceChildren();
    elements.machineCount.textContent = String(machines.length);
    machinesById.clear();
    latestPresenceObservation.clear();

    for (const machine of machines) {
      machinesById.set(machine.id, machine);
      const card = elements.template.content.firstElementChild.cloneNode(true);
      card.dataset.machineId = machine.id;
      card.querySelector('[data-field="name"]').textContent = machine.name;
      card.querySelector('[data-field="id"]').textContent = machine.id;
      renderChips(card.querySelector('[data-field="tags"]'), machine.tags, "chip");
      renderCapabilities(card.querySelector('[data-field="capabilities"]'), machine.capabilities);
      card.querySelector('[data-field="presence-summary"]').textContent =
        "Presence not checked yet";
      card.querySelector('[data-field="sessions"]').textContent = "No session profiles";

      for (const button of card.querySelectorAll("[data-action]")) {
        button.addEventListener("click", () =>
          withBusy(button, "Working", () => runAction(machine.id, button.dataset.action))
        );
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

  function invalidatePresenceCycle(cycle) {
    if (cycle !== latestPresenceCycle) return;
    for (const machineId of machinesById.keys()) {
      if ((latestPresenceObservation.get(machineId) || 0) > cycle) continue;
      latestPresenceObservation.set(machineId, cycle);
      renderPresenceUnavailable(machineId);
    }
  }

  async function refreshPresence(machineId, observationId = ++presenceObservationId) {
    if ((latestPresenceObservation.get(machineId) || 0) > observationId) return;
    latestPresenceObservation.set(machineId, observationId);
    try {
      const presence = await apiRequest(`/api/machines/${machineId}/presence`);
      if (latestPresenceObservation.get(machineId) !== observationId) {
        return;
      }
      renderPresence(machineId, presence);
      return presence;
    } catch (error) {
      if (latestPresenceObservation.get(machineId) === observationId) {
        renderPresenceUnavailable(machineId);
        throw error;
      }
    }
  }

  function renderPresenceUnavailable(machineId) {
    const card = elements.machines.querySelector(`[data-machine-id="${machineId}"]`);
    if (!card) return;
    updateState(machineId, "unknown");
    card.querySelector('[data-field="presence-summary"]').textContent =
      "Presence unavailable — current state unverified";
    renderChips(card.querySelector('[data-field="presence"]'), [], "presence-chip");
  }

  function renderPresence(machineId, presence) {
    const card = elements.machines.querySelector(`[data-machine-id="${machineId}"]`);
    if (!card) {
      return;
    }

    updateState(machineId, presence.status);
    const summary = card.querySelector('[data-field="presence-summary"]');
    summary.textContent = `${Math.round(presence.confidence * 100)}% confidence - ${
      presence.summary
    }`;

    const details = [
      `evidence=${presence.evidence.length}`,
      `checked=${formatTime(new Date(presence.checked_at))}`,
      presence.last_seen ? `last_seen=${formatTime(new Date(presence.last_seen))}` : "last_seen=-",
      ...presence.evidence.slice(0, 3).map((item) => `${item.source}:${item.status}`),
    ];
    renderChips(card.querySelector('[data-field="presence"]'), details, "presence-chip");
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

    const list = document.createElement("div");
    list.className = "session-list";
    for (const profile of profiles) {
      const item = document.createElement("article");
      item.className = "session-profile";

      const details = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = profile.label;
      const meta = document.createElement("p");
      meta.textContent = `${profile.id} - ${profile.type}`;
      const target = document.createElement("p");
      target.textContent = sessionTarget(profile);
      details.append(title, meta, target);

      const button = document.createElement("button");
      button.type = "button";
      button.className = "session-button";
      button.textContent = sessionButtonLabel(profile);
      button.addEventListener("click", () =>
        withBusy(button, "Opening", () => openSessionProfile(machineId, profile.id))
      );

      item.append(details, button);
      list.append(item);
    }
    container.append(list);
  }

  function sessionTarget(profile) {
    return profile.url || profile.target || profile.host || profile.instruction || "Configured";
  }

  function sessionButtonLabel(profile) {
    if (profile.type === "instruction") {
      return "Show";
    }
    return "Open";
  }

  async function runAction(machineId, actionName) {
    const config = actionMap[actionName];
    if (!config) {
      showError(`Unknown action: ${actionName}`);
      return;
    }

    const machine = machinesById.get(machineId);
    if (config.dangerous && !confirmDangerousAction(machine, actionName, config.risk)) {
      showResult("Dangerous action request cancelled.");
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
      openActionTarget(action);
      await refreshPresence(machineId);
      await loadPendingActions();
      await loadAudit();
    } catch (error) {
      showError(error.message);
    }
  }

  function confirmDangerousAction(machine, actionName, risk) {
    const label = machine ? machine.name : "this machine";
    return window.confirm(
      `${label}: request ${actionName} (${risk} risk)? The action will still require pending confirmation before execution.`
    );
  }

  async function openSessionProfile(machineId, profileId) {
    try {
      clearError();
      const action = await apiRequest(
        `/api/machines/${machineId}/sessions/${profileId}/open`,
        { method: "POST" }
      );
      showAction(action);
      openActionTarget(action);
      await loadAudit();
    } catch (error) {
      showError(error.message);
    }
  }

  function openActionTarget(action) {
    if (action.action_type !== "open_remote_session") {
      return;
    }
    const target = action.result?.url || action.result?.deep_link;
    if (target) {
      window.open(target, "_blank", "noopener,noreferrer");
    }
  }

  async function apiRequest(path, options = {}) {
    const headers = { Accept: "application/json" };
    if (hasActiveSessionToken()) {
      headers.Authorization = `Bearer ${sessionToken}`;
    }
    if (options.omitAuth) {
      delete headers.Authorization;
    }
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }

    let response;
    try {
      response = await fetch(path, {
        method: options.method || "GET",
        headers,
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
      });
    } catch {
      throw new Error("Cannot reach Machine Presence API from this browser tab.");
    }

    const text = await response.text();
    const data = parseJsonResponse(text);
    if (!response.ok) {
      const detail = data && data.detail ? data.detail : response.statusText;
      const error = new Error(friendlyHttpError(response.status, detail));
      error.status = response.status;
      throw error;
    }
    return data;
  }

  function parseJsonResponse(text) {
    if (!text) {
      return null;
    }
    try {
      return JSON.parse(text);
    } catch {
      return { detail: text };
    }
  }

  function friendlyHttpError(status, detail) {
    if (status === 401) {
      clearSessionToken();
      return "Authentication failed or the session expired. Enter the control token again.";
    }
    if (status === 429) {
      return "Too many failed token attempts. Wait a moment and try again.";
    }
    if (status === 404) {
      return `Not found: ${detail}`;
    }
    return `${status}: ${detail}`;
  }

  function updateState(machineId, state) {
    const card = elements.machines.querySelector(`[data-machine-id="${machineId}"]`);
    if (card) {
      const statePill = card.querySelector('[data-field="state"]');
      statePill.textContent = state || "unknown";
      statePill.dataset.state = state || "unknown";
    }
  }

  function showAction(action) {
    const lines = [
      `${action.status} - ${action.action_type} - ${action.risk_level} risk`,
      action.summary,
      action.requires_confirmation ? "Confirmation required." : "",
      action.result?.request_id ? `Request ID: ${action.result.request_id}` : "",
      action.result?.instruction ? `Instruction: ${action.result.instruction}` : "",
      action.result?.url ? `URL: ${action.result.url}` : "",
      action.result?.deep_link ? `Deep link: ${action.result.deep_link}` : "",
      action.result ? JSON.stringify(action.result, null, 2) : "",
    ].filter(Boolean);
    showResult(lines.join("\n"));
  }

  function renderAudit(events) {
    elements.auditList.replaceChildren();
    elements.auditUpdated.textContent = `Updated ${formatTime(new Date())} - ${events.length} shown`;
    if (!events.length) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No audit events yet";
      elements.auditList.append(empty);
      return;
    }

    for (const event of events) {
      const item = document.createElement("article");
      item.className = "audit-item";
      const title = document.createElement("strong");
      title.textContent = `${event.machine_id} - ${event.action_type} - ${event.result_status}`;
      const timestamp = document.createElement("p");
      timestamp.textContent = event.timestamp;
      const summary = document.createElement("p");
      summary.textContent = event.summary;
      item.append(title, timestamp, summary);
      elements.auditList.append(item);
    }
  }

  function renderPendingActions(actions) {
    elements.pendingActions.replaceChildren();
    elements.pendingCount.textContent = `${actions.length} pending`;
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
      title.textContent = `${action.machine_id} - ${action.action_type} - ${action.risk_level}`;
      const summary = document.createElement("p");
      summary.textContent = action.summary;
      const requestId = document.createElement("p");
      requestId.textContent = `Request ${action.request_id}`;
      const expires = document.createElement("p");
      expires.textContent = `Expires ${action.expires_at}`;
      details.append(title, summary, requestId, expires);

      const controls = document.createElement("div");
      controls.className = "pending-controls";
      const confirmButton = document.createElement("button");
      confirmButton.type = "button";
      confirmButton.className = "danger";
      confirmButton.textContent = "Confirm";
      confirmButton.addEventListener("click", () =>
        withBusy(confirmButton, "Confirming", () => confirmPendingAction(action))
      );
      const denyButton = document.createElement("button");
      denyButton.type = "button";
      denyButton.textContent = "Deny";
      denyButton.addEventListener("click", () =>
        withBusy(denyButton, "Denying", () => denyPendingAction(action.request_id))
      );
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

  async function withBusy(button, busyText, callback) {
    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = busyText;
    try {
      await callback();
    } finally {
      button.disabled = false;
      button.textContent = originalText;
    }
  }

  function configureAutoRefresh({ announce = true } = {}) {
    if (autoRefreshTimer !== null) {
      window.clearInterval(autoRefreshTimer);
      autoRefreshTimer = null;
    }
    if (!elements.autoRefreshToggle.checked) {
      if (announce) {
        showResult("Auto refresh disabled.");
      }
      return;
    }
    autoRefreshTimer = window.setInterval(
      () => refreshDynamicData({ silent: true }),
      AUTO_REFRESH_MS
    );
    if (announce) {
      showResult(`Auto refresh enabled every ${AUTO_REFRESH_MS / 1000}s.`);
    }
  }

  function markRefreshed(prefix) {
    elements.lastUpdated.textContent = `${prefix} at ${formatTime(new Date())}`;
  }

  function formatTime(value) {
    return value.toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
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

  function applySessionToken(session) {
    sessionToken = session.session_token || "";
    sessionExpiresAtMs = Date.now() + Number(session.expires_in_seconds || 0) * 1000;
    if (!sessionToken || sessionExpiresAtMs <= Date.now()) {
      clearSessionToken();
      throw new Error("Server did not issue a usable session token.");
    }
  }

  function hasActiveSessionToken() {
    if (!sessionToken) {
      return false;
    }
    if (sessionExpiresAtMs <= Date.now()) {
      clearSessionToken();
      return false;
    }
    return true;
  }

  function clearSessionToken() {
    sessionToken = "";
    sessionExpiresAtMs = 0;
  }

  function sessionExpiryText() {
    if (!sessionExpiresAtMs) {
      return "unknown";
    }
    return new Date(sessionExpiresAtMs).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  configureAutoRefresh({ announce: false });
  loadAll();
})();
