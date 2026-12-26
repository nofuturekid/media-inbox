"use strict";
const api = globalThis.browser || globalThis.chrome;
const $ = (id) => document.getElementById(id);
const DEFAULT_SERVER = "http://127.0.0.1:8787";

let settingsData = null;
let sitePatterns = [];
let serverUrl = DEFAULT_SERVER;
let pageUrl = "";
let apiToken = "";
let storedPreset = "";
let queueTimer = null;
let infoSeq = 0;
let pollBusy = false;

function serverBase() {
  return (serverUrl || DEFAULT_SERVER).replace(/\/+$/, "");
}

function normalizeServer(value) {
  return (value || "").trim().replace(/\/+$/, "") || DEFAULT_SERVER;
}

function originPattern(value) {
  try {
    const url = new URL(normalizeServer(value));
    if (url.protocol !== "http:" && url.protocol !== "https:") return "";
    return url.protocol + "//" + url.hostname + "/*";
  } catch (error) {
    return "";
  }
}

async function hasServerPermission(value) {
  const pattern = originPattern(value);
  if (!pattern) return false;
  try {
    return await api.permissions.contains({ origins: [pattern] });
  } catch (error) {
    return false;
  }
}

async function requestServerPermission(value) {
  const pattern = originPattern(value);
  if (!pattern) return false;
  try {
    return await api.permissions.request({ origins: [pattern] });
  } catch (error) {
    return false;
  }
}

function persist(values) {
  try {
    const result = api.storage.local.set(values);
    if (result && typeof result.catch === "function") result.catch(() => {});
  } catch (error) {}
}

async function fetchJson(path, options = {}, timeout = 5000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const headers = new Headers(options.headers || {});
    if (apiToken) headers.set("Authorization", "Bearer " + apiToken);
    const response = await fetch(serverBase() + path, {
      ...options,
      headers,
      signal: controller.signal,
    });
    const text = await response.text();
    let data = {};
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (error) {
        throw new Error("Invalid server response.");
      }
    }
    if (response.status === 401) {
      throw new Error("Authentication required (check API token).");
    }
    if (!response.ok) throw new Error(data.error || response.statusText);
    return data;
  } catch (error) {
    if (error && error.name === "AbortError") throw new Error("Request timed out.");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function setStatus(text, kind = "") {
  const element = $("status");
  element.textContent = text;
  element.className = "status-line" + (kind ? " " + kind : "");
}

function setConfigStatus(text, kind = "") {
  const element = $("config-status");
  element.textContent = text;
  element.className = "status-line" + (kind ? " " + kind : "");
}

function setServerState(state, text) {
  $("server-state").className = "status-pill" + (state ? " " + state : "");
  $("server-state-text").textContent = text;
}

function updatePagePreview() {
  const preview = $("page-preview");
  preview.textContent = pageUrl ? pageUrl.replace(/^https?:\/\/(www\.)?/i, "") : "No page URL";
  preview.title = pageUrl || "No page URL";
}

function baseLabel(id) {
  const base = ((settingsData || {}).bases || {})[id];
  return base ? (base.label || id) : (id || "");
}

function presetSummary(preset, data) {
  const kind = preset.kind || (preset.audio_format ? "audio" : "video");
  const type = kind === "gallery"
    ? "Gallery · " + (preset.image_format || "webp")
    : preset.audio_format
      ? "Audio · " + (preset.audio_format === "best" ? "best" : preset.audio_format) +
        (preset.audio_quality ? " @" + preset.audio_quality : "")
      : "Video · " + (preset.merge_output_format || "mp4");
  const parts = [];
  if (preset.base) {
    parts.push(baseLabel(preset.base));
    if (preset.path) parts.push(preset.path);
  } else if (preset.path) {
    parts.push(baseLabel(data.output_base));
    parts.push(preset.path);
  } else {
    const output = [baseLabel(data.output_base), data.output_path].filter(Boolean);
    parts.push(output.join(" / "));
  }
  if (preset.subfolder) parts.push(preset.subfolder);
  return type + " · " + (parts.filter(Boolean).join(" / ") || "default output");
}

function updatePresetMeta() {
  const preset = ((settingsData || {}).presets || {})[$("preset").value];
  if (!preset) {
    $("preset-meta").textContent = settingsData ? "Choose preset and destination in the picker." : "";
    return;
  }
  $("preset-meta").textContent = presetSummary(preset, settingsData);
}

function sitePatternsMatch(patterns, url) {
  for (const pattern of patterns || []) {
    try {
      if (new RegExp(pattern, "i").test(url)) return true;
    } catch (error) {}
  }
  return false;
}

function matchingSite(url) {
  return sitePatterns.find((site) => sitePatternsMatch(site.patterns, url)) || null;
}

function presetGroupForUrl(url) {
  const site = matchingSite(url);
  return site ? (site.preset_group || "ytdlp") : "ytdlp";
}

function isOverviewUrl(url) {
  const site = matchingSite(url);
  if (!site || !site.single_patterns || !site.single_patterns.length) return false;
  return sitePatternsMatch(site.patterns, url) &&
    !sitePatternsMatch(site.single_patterns, url);
}

function compatiblePresetEntries() {
  const entries = Object.entries((settingsData || {}).presets || {});
  const group = presetGroupForUrl(pageUrl);
  const filtered = entries.filter(([, preset]) => {
    const kind = preset.kind || "video";
    return group === "gallery" ? kind === "gallery" : kind !== "gallery";
  });
  return filtered.length ? filtered : entries;
}

function refreshPresetChoices(preferred) {
  const select = $("preset");
  const allEntries = Object.entries((settingsData || {}).presets || {});
  const group = presetGroupForUrl(pageUrl);
  const entries = compatiblePresetEntries();
  const incompatible = allEntries.filter(([id]) => !entries.some(([entryId]) => entryId === id));
  const previous = preferred !== undefined
    ? preferred
    : (select.options.length ? select.value : storedPreset);
  select.replaceChildren();
  const ask = document.createElement("option");
  ask.value = "";
  ask.textContent = "Ask in picker";
  select.append(ask);
  const addGroup = (label, items, disabled) => {
    if (!items.length) return;
    const optgroup = document.createElement("optgroup");
    optgroup.label = label;
    optgroup.disabled = disabled;
    for (const [id, preset] of items) {
      const option = document.createElement("option");
      option.value = id;
      option.textContent = preset.label || id;
      option.disabled = disabled;
      optgroup.append(option);
    }
    select.append(optgroup);
  };
  if (group === "gallery") {
    addGroup("Gallery", entries, false);
    addGroup("Video & Audio (video pages)", incompatible, true);
  } else {
    addGroup("Video & Audio", entries, false);
    addGroup("Gallery (image pages)", incompatible, true);
  }
  if (previous && entries.some(([id]) => id === previous)) {
    select.value = previous;
  } else {
    select.value = "";
  }
  storedPreset = "";
  updatePresetMeta();
}

function clearQueue() {
  $("queue-summary").textContent = "—";
  $("history-summary").textContent = "";
  $("queue-list").replaceChildren();
  $("queue-empty").hidden = true;
}

function renderQueue(data) {
  const total = data.active_total || 0;
  const parts = [];
  if (data.active_running) parts.push(data.active_running + " running");
  if (data.active_queued) parts.push(data.active_queued + " queued");
  if (data.active_paused) parts.push(data.active_paused + " paused");
  $("queue-summary").textContent = total ? parts.join(" · ") : "idle";
  $("history-summary").textContent = "History: " + (data.history_total || 0);
  const list = $("queue-list");
  list.replaceChildren();
  const active = data.active || [];
  $("queue-empty").hidden = total > 0;
  for (const job of active.slice(0, 3)) {
    const row = document.createElement("div");
    row.className = "queue-row";
    const top = document.createElement("div");
    top.className = "queue-row-top";
    const url = document.createElement("span");
    url.className = "queue-url";
    url.textContent = (job.url || "").replace(/^https?:\/\/(www\.)?/i, "");
    url.title = job.url || "";
    const state = document.createElement("span");
    state.className = "queue-state";
    const percent = Math.round((job.progress || 0) * 100);
    state.textContent = job.status === "running" ? "Running " + percent + "%" : job.status;
    top.append(url, state);
    row.append(top);
    if (job.status === "running") {
      const track = document.createElement("div");
      track.className = "track";
      const bar = document.createElement("div");
      bar.className = "bar";
      bar.style.width = percent + "%";
      track.append(bar);
      row.append(track);
    }
    list.append(row);
  }
  if (total > active.length) {
    const more = document.createElement("div");
    more.className = "queue-empty";
    more.textContent = "+" + (total - active.length) + " more in queue";
    list.append(more);
  }
}

async function loadServerInfo(showErrors = true) {
  const seq = ++infoSeq;
  if (showErrors) setServerState("", "Checking…");
  if (!(await hasServerPermission(serverUrl))) {
    if (seq !== infoSeq) return false;
    settingsData = null;
    $("preset").replaceChildren();
    $("preset-meta").textContent = "";
    setServerState("error", "Access needed");
    if (showErrors) {
      setStatus(
        "Allow access to " + serverUrl + " in the configuration (gear icon → Save).",
        "error"
      );
    }
    return false;
  }
  try {
    const [settingsResult, sitesResult] = await Promise.allSettled([
      fetchJson("/api/settings"),
      fetchJson("/api/sites"),
    ]);
    if (seq !== infoSeq) return false;
    if (sitesResult.status === "fulfilled" && Array.isArray(sitesResult.value)) {
      sitePatterns = sitesResult.value;
      persist({ sites: sitePatterns });
    }
    if (settingsResult.status !== "fulfilled") throw settingsResult.reason;
    const data = settingsResult.value;
    settingsData = data;
    refreshPresetChoices();
    $("app-version").hidden = !data.version;
    $("app-version").textContent = data.version ? "v" + data.version : "";
    setServerState("ok", "Connected");
    if (!showErrors) setStatus("", "");
    updatePresetMeta();
    return true;
  } catch (error) {
    if (seq !== infoSeq) return false;
    settingsData = null;
    $("preset").replaceChildren();
    $("preset-meta").textContent = "";
    setServerState("error", "Offline");
    if (showErrors) setStatus("Cannot reach server: " + error.message, "error");
    return false;
  }
}

async function refreshQueue() {
  if (!settingsData) return;
  const base = serverBase();
  try {
    const data = await fetchJson("/api/jobs?active_page=1&history_page=1&page_size=3&q=");
    if (base !== serverBase() || !settingsData) return;
    setServerState("ok", "Connected");
    renderQueue(data);
  } catch (error) {
    if (base === serverBase()) setServerState("error", "Offline");
  }
}

async function refreshAll(showErrors = true) {
  const ok = await loadServerInfo(showErrors);
  if (ok) await refreshQueue();
  else clearQueue();
}

async function poll() {
  if (pollBusy) return;
  pollBusy = true;
  try {
    if (!settingsData) await refreshAll(false);
    else await refreshQueue();
  } finally {
    pollBusy = false;
  }
}

function openConfig() {
  $("config-server").value = serverUrl;
  $("config-token").value = apiToken;
  setConfigStatus("");
  $("config-modal").hidden = false;
  $("config-server").focus();
  $("config-server").select();
}

function closeConfig() {
  $("config-modal").hidden = true;
}

function clearSubfolder() {
  $("subfolder").value = "";
  persist({ subfolder: "" });
}

function openPickerFor(url) {
  const subfolder = $("subfolder").value.trim();
  const preset = $("preset").value || "";
  persist({ server: serverUrl, subfolder: $("subfolder").value, preset });
  const params = new URLSearchParams({ url });
  if (preset) params.set("preset", preset);
  if (subfolder) params.set("subfolder", subfolder);
  clearSubfolder();
  api.tabs.create({ url: serverBase() + "/?" + params.toString() });
  window.close();
}

async function send() {
  const url = pageUrl.trim();
  if (!url) {
    setStatus("Open an http(s) page in this tab first.", "error");
    return;
  }
  const preset = $("preset").value || "";
  if (!preset || isOverviewUrl(url)) {
    openPickerFor(url);
    return;
  }
  persist({ server: serverUrl, subfolder: $("subfolder").value, preset });
  const button = $("send");
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Sending…";
  try {
    if (presetGroupForUrl(url) !== "gallery") {
      setStatus("Checking URL…", "");
      const resolved = await fetchJson("/api/resolve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      }, 40000);
      if (resolved.kind === "list") {
        button.disabled = false;
        button.textContent = label;
        openPickerFor(url);
        return;
      }
    }
    setStatus("Sending…", "");
    const result = await fetchJson("/api/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        subfolder: $("subfolder").value.trim(),
        preset,
      }),
    });
    clearSubfolder();
    setStatus(result && result.id ? "Queued (" + result.id + ")." : "Queued.", "done");
    await refreshQueue();
  } catch (error) {
    setStatus("Error: " + error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

async function openDashboard() {
  persist({ server: serverUrl });
  api.tabs.create({ url: serverBase() + "/" });
  window.close();
}

async function init() {
  let stored = {};
  try {
    stored = await api.storage.local.get(
      ["server", "subfolder", "preset", "sites", "token"]
    ) || {};
  } catch (error) {}
  if (Array.isArray(stored.sites)) sitePatterns = stored.sites;
  apiToken = stored.token || "";
  serverUrl = normalizeServer(stored.server);
  $("subfolder").value = stored.subfolder || "";
  storedPreset = stored.preset || "";
  const tabs = await api.tabs.query({ active: true, currentWindow: true });
  const tab = tabs[0];
  if (tab && tab.url && /^https?:/i.test(tab.url)) pageUrl = tab.url;
  updatePagePreview();

  $("config-open").onclick = openConfig;
  $("config-close").onclick = closeConfig;
  $("config-cancel").onclick = closeConfig;
  $("config-modal").onclick = (event) => {
    if (event.target === $("config-modal")) closeConfig();
  };
  $("config-save").onclick = async () => {
    const newServer = normalizeServer($("config-server").value);
    if (!/^https?:\/\//i.test(newServer)) {
      setConfigStatus("Server URL must start with http:// or https://.", "error");
      return;
    }
    setConfigStatus("Requesting access…", "");
    const granted = await requestServerPermission(newServer);
    if (!granted) {
      setConfigStatus(
        "Access to " + newServer + " was not granted. Allow it to connect.",
        "error"
      );
      return;
    }
    serverUrl = newServer;
    apiToken = $("config-token").value.trim();
    persist({ server: serverUrl, token: apiToken });
    updatePagePreview();
    closeConfig();
    setStatus("", "");
    await refreshAll(true);
  };
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("config-modal").hidden) closeConfig();
  });
  $("preset").addEventListener("change", () => {
    updatePresetMeta();
    persist({ preset: $("preset").value });
  });
  $("subfolder").addEventListener("change", () => persist({ subfolder: $("subfolder").value }));
  $("subfolder").addEventListener("input", () => persist({ subfolder: $("subfolder").value }));
  $("send").onclick = send;
  $("dashboard").onclick = openDashboard;

  await refreshAll(true);
  queueTimer = setInterval(poll, 2000);
  window.addEventListener("unload", () => {
    if (queueTimer) clearInterval(queueTimer);
  });
}

init().catch((error) => setStatus("Extension error: " + error.message, "error"));
