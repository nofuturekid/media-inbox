"use strict";
const $ = (id) => document.getElementById(id);
const THEME_KEY = "media-inbox-theme";
const themeToggle = $("theme-toggle");
const themePopout = $("theme-popout");
const themeButtons = [...themePopout.querySelectorAll("button")];
const darkMedia = window.matchMedia("(prefers-color-scheme: dark)");
let themePreference = "auto";
try {
  const stored = localStorage.getItem(THEME_KEY) || "auto";
  if (["auto", "light", "dark"].includes(stored)) themePreference = stored;
} catch (error) { /* ignore */ }
function closeThemePopout() {
  themePopout.hidden = true;
  themeToggle.setAttribute("aria-expanded", "false");
}
function applyTheme() {
  try {
    localStorage.setItem(THEME_KEY, themePreference);
  } catch (error) { /* ignore */ }
  const dark = themePreference === "dark" ||
    (themePreference === "auto" && darkMedia.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const use = $("theme-trigger-icon").querySelector("use");
  if (use) use.setAttribute("href", "#icon-" + themePreference);
  for (const button of themeButtons) {
    const active = button.dataset.themeValue === themePreference;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
}
themeToggle.onclick = (event) => {
  event.stopPropagation();
  const open = themePopout.hidden;
  themePopout.hidden = !open;
  themeToggle.setAttribute("aria-expanded", open ? "true" : "false");
};
for (const button of themeButtons) {
  button.onclick = () => {
    themePreference = button.dataset.themeValue;
    applyTheme();
    closeThemePopout();
  };
}
document.addEventListener("click", (event) => {
  if (!themePopout.hidden && !event.target.closest(".theme-menu")) {
    closeThemePopout();
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !themePopout.hidden) closeThemePopout();
});
darkMedia.addEventListener("change", () => {
  if (themePreference === "auto") applyTheme();
});
applyTheme();
function authInitials(value) {
  const parts = String(value || "").trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return "?";
}
function authTone(value) {
  let hash = 2166136261;
  for (const char of String(value || "")) {
    hash ^= char.codePointAt(0);
    hash = Math.imul(hash, 16777619) >>> 0;
  }
  return ["accent", "ok", "warn", "danger", "neutral"][hash % 5];
}
if (window.__AUTH__ && window.__AUTH__.enabled) {
  const logoutButton = $("logout-open");
  const username = window.__AUTH__.username || "";
  const fullName = window.__AUTH__.name || username || "Account";
  const avatar = $("logout-avatar");
  avatar.textContent = authInitials(fullName);
  avatar.classList.add("tone-" + authTone(username || fullName));
  $("logout-name").textContent = "Logout";
  logoutButton.hidden = false;
  logoutButton.title = "Sign out " + fullName;
  logoutButton.onclick = () => {
    const logoutForm = document.createElement("form");
    logoutForm.method = "POST";
    logoutForm.action = "/auth/logout";
    logoutForm.hidden = true;
    document.body.append(logoutForm);
    logoutForm.submit();
  };
}
const form = $("form"), input = $("url"), statusEl = $("status");
const subfolderInput = $("subfolder");
const presetSelect = $("preset");
const presetLabels = {};
function sitePatternsMatch(patterns, url) {
  for (const pattern of patterns || []) {
    try {
      if (new RegExp(pattern, "i").test(url)) return true;
    } catch (error) {
      // Ignore malformed server patterns.
    }
  }
  return false;
}
function matchingSite(url) {
  return (window.__SITES__ || []).find((site) =>
    sitePatternsMatch(site.patterns, url)) || null;
}
function presetGroupForUrl(url) {
  if (!url || !/^https?:\/\//i.test(url)) return "";
  const site = matchingSite(url);
  return site ? (site.preset_group || "ytdlp") : "ytdlp";
}
function compatiblePresets(presets, group) {
  if (!group) return presets;
  return presets.filter((preset) =>
    group === "gallery" ? preset.kind === "gallery" : preset.kind !== "gallery");
}
function availablePresetsForUrl(url) {
  const presets = window.__PRESETS__ || [];
  const filtered = compatiblePresets(presets, presetGroupForUrl(url));
  return filtered.length ? filtered : presets;
}
function defaultPresetForGroup(group) {
  const presets = window.__PRESETS__ || [];
  const defaults = window.__DEFAULT_PRESETS__ || {};
  const kinds = group === "gallery" ? ["gallery"] : ["video", "audio"];
  for (const kind of kinds) {
    const id = defaults[kind];
    if (id && presets.some((preset) => preset.id === id &&
        (group === "gallery" ? preset.kind === "gallery" : preset.kind !== "gallery"))) {
      return id;
    }
  }
  const candidates = compatiblePresets(presets, group);
  return candidates.length ? candidates[0].id : "";
}
function renderPresets() {
  const previous = presetSelect.value;
  const presets = window.__PRESETS__ || [];
  const available = availablePresetsForUrl(input.value.trim());
  for (const key of Object.keys(presetLabels)) delete presetLabels[key];
  for (const preset of presets) presetLabels[preset.id] = preset.label;
  presetSelect.replaceChildren();
  const askOption = document.createElement("option");
  askOption.value = "";
  askOption.textContent = "Ask in picker";
  presetSelect.append(askOption);
  for (const preset of available) {
    const option = document.createElement("option");
    option.value = preset.id;
    option.textContent = preset.label;
    presetSelect.append(option);
  }
  if (previous === "" || available.some((preset) => preset.id === previous)) {
    presetSelect.value = previous;
  } else {
    presetSelect.value = "";
  }
  const row = $("bookmark-row");
  row.replaceChildren();
  const base = JSON.stringify(location.origin + "/?url=");
  const addIcon = (link, icon) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#icon-" + icon);
    svg.append(use);
    link.append(svg);
  };
  const pickerCard = document.createElement("div");
  pickerCard.className = "bookmark-preset";
  const pickerInfo = document.createElement("div");
  pickerInfo.className = "bookmark-preset-info";
  const pickerName = document.createElement("span");
  pickerName.className = "bookmark-preset-name";
  pickerName.textContent = "Ask in picker";
  pickerName.title = "Open the picker without a preset";
  const pickerId = document.createElement("span");
  pickerId.className = "bookmark-preset-id";
  pickerId.textContent = "No preset";
  pickerInfo.append(pickerName, pickerId);
  const pickerVariants = document.createElement("div");
  pickerVariants.className = "bookmark-variants";
  const askExpr = base + "+encodeURIComponent(location.href)";
  const makeAskBookmark = (mode, icon, title, href) => {
    const link = document.createElement("a");
    link.className = "bookmark bookmark-" + mode.toLowerCase();
    link.title = title;
    link.href = href;
    addIcon(link, icon);
    const hidden = document.createElement("span");
    hidden.className = "sr-only";
    hidden.textContent = "Ask in picker · ";
    link.append(hidden, mode);
    return link;
  };
  pickerVariants.append(
    makeAskBookmark(
      "Tab", "tab",
      "Bookmarklet: open current page in a new tab without a preset",
      "javascript:(function(){var a=document.createElement(\"a\");a.href=" +
        askExpr +
        ";a.target=\"_blank\";a.rel=\"noopener\";document.body.appendChild(a);" +
        "a.click();a.remove();})()",
    ),
    makeAskBookmark(
      "Window", "window",
      "Bookmarklet: open current page in a compact window without a preset",
      "javascript:void window.open(" + askExpr +
        ",\"_blank\",\"width=560,height=700\")",
    ),
  );
  pickerCard.append(pickerInfo, pickerVariants);
  row.append(pickerCard);
  for (const preset of presets) {
    const urlExpr = base +
      "+encodeURIComponent(location.href)+\"&preset=\"+encodeURIComponent(" +
      JSON.stringify(preset.id) + ")";
    const card = document.createElement("div");
    card.className = "bookmark-preset";
    const info = document.createElement("div");
    info.className = "bookmark-preset-info";
    const name = document.createElement("span");
    name.className = "bookmark-preset-name";
    name.textContent = preset.label;
    name.title = preset.label;
    const id = document.createElement("span");
    id.className = "bookmark-preset-id";
    id.textContent = "ID: " + preset.id;
    info.append(name, id);
    const variants = document.createElement("div");
    variants.className = "bookmark-variants";
    const makeBookmark = (mode, icon, title, href) => {
      const link = document.createElement("a");
      link.className = "bookmark bookmark-" + mode.toLowerCase();
      link.title = title;
      link.href = href;
      addIcon(link, icon);
      const hidden = document.createElement("span");
      hidden.className = "sr-only";
      hidden.textContent = preset.label + " · ";
      link.append(hidden, mode);
      return link;
    };
    const tab = makeBookmark(
      "Tab", "tab",
      "Bookmarklet: open current page in a new tab with preset " + preset.label,
      "javascript:(function(){var a=document.createElement(\"a\");a.href=" +
        urlExpr +
        ";a.target=\"_blank\";a.rel=\"noopener\";document.body.appendChild(a);" +
        "a.click();a.remove();})()",
    );
    const win = makeBookmark(
      "Window", "window",
      "Bookmarklet: open current page in a compact window with preset " + preset.label,
      "javascript:void window.open(" + urlExpr +
        ",\"_blank\",\"width=560,height=700\")",
    );
    variants.append(tab, win);
    card.append(info, variants);
    row.append(card);
  }
}
renderPresets();
const picker = $("picker");
function pagerJump(page, pages, onPage, total) {
  const wrap = document.createElement("span");
  wrap.className = "pager-jump";
  const label = document.createElement("span");
  label.className = "hint";
  label.textContent = "Page";
  const input = document.createElement("input");
  input.type = "number";
  input.min = 1;
  input.max = pages;
  input.value = page;
  input.setAttribute("aria-label", "Page");
  const jump = () => {
    const target = Math.min(pages, Math.max(1, Math.round(Number(input.value) || 1)));
    input.value = target;
    onPage(target);
  };
  input.onkeydown = (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      jump();
    }
  };
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Jump";
  button.onclick = jump;
  const of = document.createElement("span");
  of.className = "hint";
  of.textContent = "of " + pages + (total != null ? " (" + total + ")" : "");
  wrap.append(label, input, of, button);
  return wrap;
}

const ALLOWED_PAGE_SIZES = [0, 10, 25, 50, 100];
function pageSizeValue(value) {
  const number = Number(value);
  return ALLOWED_PAGE_SIZES.includes(number) ? number : 10;
}

let pickerUrl = "";
let pickerBaseData = null;
let pickerAllData = null;
let pickerFilterSeq = 0;
let pickerListSeq = 0;
let pickerAllSeq = 0;
let pickerResolveSeq = 0;
let pickerContext = 0;
let pickerFilteredState = null;
let pickerFilterTimer = null;
let pickerSingle = false;
let currentPageSize = pageSizeValue(window.__PAGE_SIZE__);
const selectedUrls = new Set();

function invalidatePickerAsync() {
  pickerContext += 1;
  pickerListSeq += 1;
  pickerAllSeq += 1;
  pickerFilterSeq += 1;
  pickerResolveSeq += 1;
  clearTimeout(pickerFilterTimer);
  pickerFilterTimer = null;
  pickerFilteredState = null;
  picker.classList.remove("filtering");
}

function closePicker() {
  picker.hidden = true;
  picker.classList.remove("loading", "filtering");
  invalidatePickerAsync();
}

function showError(error) {
  statusEl.textContent = "Error: " + error.message;
  statusEl.className = "hint error";
}

function isOverview(url) {
  const site = matchingSite(url);
  if (!site || !site.single_patterns || !site.single_patterns.length) return false;
  return sitePatternsMatch(site.patterns, url) &&
    !sitePatternsMatch(site.single_patterns, url);
}

async function add(
  url,
  subfolder = subfolderInput.value.trim(),
  preset = presetSelect.value
) {
  statusEl.textContent = "";
  statusEl.className = "hint";
  try {
    const response = await fetch("/api/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        subfolder,
        preset,
      }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || response.statusText);
    refresh();
    return true;
  } catch (error) {
    showError(error);
    return false;
  }
}

function initPickerControls(url, preferredPreset, preferredSubfolder) {
  const select = $("pick-preset");
  const available = availablePresetsForUrl(url);
  select.replaceChildren();
  for (const preset of available) {
    const option = document.createElement("option");
    option.value = preset.id;
    option.textContent = preset.label;
    select.append(option);
  }
  const group = presetGroupForUrl(url) || "ytdlp";
  const candidates = [preferredPreset, defaultPresetForGroup(group)];
  const choice = candidates.find(
    (id) => id && available.some((preset) => preset.id === id)
  );
  select.value = choice || (available.length ? available[0].id : "");
  $("pick-subfolder").value = preferredSubfolder || "";
}

async function listSxypix(url, page) {
  if (url) {
    invalidatePickerAsync();
    pickerUrl = url;
    selectedUrls.clear();
    pickerBaseData = null;
    pickerAllData = null;
    $("pick-filter").value = "";
    initPickerControls(url, presetSelect.value, subfolderInput.value.trim());
  } else {
    pickerFilteredState = null;
  }
  const context = pickerContext;
  const requestedUrl = pickerUrl;
  const seq = ++pickerListSeq;
  const firstLoad = picker.hidden;
  if (firstLoad) {
    statusEl.textContent = "Loading gallery list ...";
    statusEl.className = "hint";
  } else {
    picker.classList.add("loading");
    $("pick-status").textContent = page ? "Loading page " + page + " ..." : "Loading ...";
  }
  try {
    const body = { url: requestedUrl };
    if (page) body.page = page;
    if (currentPageSize !== null && currentPageSize !== undefined) {
      body.page_size = currentPageSize;
    }
    const response = await fetch("/api/list", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json();
    if (context !== pickerContext || seq !== pickerListSeq ||
        requestedUrl !== pickerUrl) return;
    if (!response.ok) throw new Error(data.error || response.statusText);
    statusEl.textContent = "";
    picker.classList.remove("loading");
    pickerBaseData = data;
    renderPicker(data);
    $("picker-entries").scrollTop = 0;
  } catch (error) {
    if (context !== pickerContext || seq !== pickerListSeq) return;
    picker.classList.remove("loading");
    if (firstLoad) statusEl.textContent = "";
    $("pick-status").textContent = "";
    showError(error);
  }
}

function renderPicker(data) {
  picker.hidden = false;
  const single = Boolean(data.single);
  pickerSingle = single;
  picker.classList.toggle("single", single);
  $("pick-status").textContent = "";
  $("picker-title").textContent = (data.title || "Overview")
    .replace(/\s*-\s*SxyPix\.com\s*$/i, "");
  const itemLabel = single ? "item" : (data.item_label || "galleries");
  $("picker-sub").textContent = single
    ? " · 1 item"
    : data.filtered_query
      ? ` · ${data.total} of ${data.filtered_total} ${itemLabel} matching "${data.filtered_query}"`
      : " · " + data.total + " " + itemLabel;
  $("picker-info-label").textContent = single ? "" : (itemLabel === "videos" ? "Video" : "Images");
  const sizeSelect = $("pick-page-size");
  const size = String(data.page_size != null ? data.page_size : 10);
  if (![...sizeSelect.options].some((option) => option.value === size)) {
    const extra = document.createElement("option");
    extra.value = size;
    extra.textContent = size;
    sizeSelect.append(extra);
  }
  sizeSelect.value = size;
  sizeSelect.onchange = () => {
    currentPageSize = Number(sizeSelect.value);
    if (pickerFilteredState) renderFilteredPage(1);
    else listSxypix(null, 1);
  };

  const buildPager = () => {
    const nav = document.createElement("div");
    nav.className = "pager";
    const goToPage = (page) => {
      if (pickerFilteredState) renderFilteredPage(page);
      else listSxypix(null, page);
    };
    const navButton = (text, disabled, target) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = text;
      button.disabled = disabled;
      button.onclick = () => goToPage(target);
      return button;
    };
    nav.append(
      navButton("«", data.page <= 1, 1),
      navButton("‹", data.page <= 1, data.page - 1),
      pagerJump(data.page, data.pages, goToPage),
      navButton("›", data.page >= data.pages, data.page + 1),
      navButton("»", data.page >= data.pages, data.pages));
    return nav;
  };
  $("picker-nav").replaceChildren(buildPager());

  const entries = $("picker-entries");
  entries.classList.toggle("scrollable", data.entries.length > 10);
  entries.replaceChildren();
  if (!data.entries.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "No galleries on this page.";
    entries.append(empty);
  }
  for (const entry of data.entries) {
    const match = single ? null : entry.title.match(/^(.*)\s*\[(\d+)\s*pix\]$/);
    const label = document.createElement("label");
    label.className = "table-row gallery-row";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = entry.url;
    box.checked = selectedUrls.has(entry.url);
    box.onchange = () => {
      if (box.checked) selectedUrls.add(box.value);
      else selectedUrls.delete(box.value);
      updateSelection();
    };
    const name = document.createElement("span");
    name.className = "name";
    if (entry.thumb) {
      const img = document.createElement("img");
      img.className = "thumb";
      img.src = entry.thumb;
      img.loading = "lazy";
      img.alt = "";
      img.referrerPolicy = "no-referrer";
      name.append(img);
    }
    const nameText = document.createElement("span");
    nameText.className = "name-text";
    nameText.textContent = match ? match[1] : entry.title;
    name.title = nameText.textContent;
    name.append(nameText);
    label.append(box, name);
    const info = single ? ""
      : match ? match[2] + " pics"
        : (itemLabel === "videos" ? "video" : "");
    if (info) {
      const pics = document.createElement("span");
      pics.className = "pics";
      pics.textContent = info;
      label.append(pics);
    }
    entries.append(label);
  }

  $("pick-page").onclick = () => {
    for (const box of entries.querySelectorAll(".gallery-row:not([hidden]) input")) {
      box.checked = true;
      selectedUrls.add(box.value);
    }
    updateSelection();
  };
  $("pick-none").onclick = () => {
    selectedUrls.clear();
    for (const box of entries.querySelectorAll(".gallery-row input")) {
      box.checked = false;
    }
    $("pick-status").textContent = "";
    updateSelection();
  };
  $("pick-everything").onclick = async () => {
    if (pickerFilteredState) {
      for (const entry of pickerFilteredState.matches) {
        selectedUrls.add(entry.url);
      }
      for (const box of entries.querySelectorAll(".gallery-row input")) {
        if (selectedUrls.has(box.value)) box.checked = true;
      }
      $("pick-status").textContent =
        "Selected " + pickerFilteredState.matches.length +
        " matching galleries.";
      updateSelection();
      return;
    }
    const context = pickerContext;
    const requestedUrl = pickerUrl;
    const seq = ++pickerAllSeq;
    picker.classList.add("loading");
    $("pick-status").textContent = "Loading all galleries ...";
    try {
      const response = await fetch("/api/list-all", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: requestedUrl }),
      });
      const result = await response.json();
      if (context !== pickerContext || seq !== pickerAllSeq ||
          requestedUrl !== pickerUrl || picker.hidden) return;
      if (!response.ok) throw new Error(result.error || response.statusText);
      for (const entry of result.entries) selectedUrls.add(entry.url);
      for (const box of entries.querySelectorAll(".gallery-row input")) {
        if (selectedUrls.has(box.value)) box.checked = true;
      }
      $("pick-status").textContent =
        "Selected " + selectedUrls.size + " galleries across " + result.pages + " page(s).";
    } catch (error) {
      if (context !== pickerContext || seq !== pickerAllSeq) return;
      $("pick-status").textContent = "";
      showError(error);
    } finally {
      if (context === pickerContext && seq === pickerAllSeq) {
        picker.classList.remove("loading");
        updateSelection();
      }
    }
  };
  $("pick-clear").onclick = closePicker;
  $("pick-download").onclick = async () => {
    const urls = [...selectedUrls];
    if (!urls.length) return;
    const subfolder = $("pick-subfolder").value.trim();
    const preset = $("pick-preset").value;
    closePicker();
    let queued = 0, skipped = 0;
    for (const url of urls) {
      if (await add(url, subfolder, preset)) queued += 1;
      else skipped += 1;
    }
    selectedUrls.clear();
    statusEl.textContent = "Queued " + queued +
      (skipped ? " · skipped " + skipped : "");
    statusEl.className = "hint";
  };
  updateSelection();
}

function onPickerFilterInput() {
  const query = $("pick-filter").value.trim();
  clearTimeout(pickerFilterTimer);
  pickerFilterTimer = setTimeout(() => applyPickerFilter(query), 250);
}

function renderFilteredPage(page) {
  const state = pickerFilteredState;
  if (!state || picker.hidden || pickerSingle) return;
  const totalMatches = state.matches.length;
  const pageSize = currentPageSize && currentPageSize > 0
    ? currentPageSize
    : Math.max(totalMatches, 1);
  const pages = Math.max(1, Math.ceil(totalMatches / pageSize));
  const clamped = Math.max(1, Math.min(page, pages));
  const start = (clamped - 1) * pageSize;
  const entries = state.matches.slice(start, start + pageSize);
  const base = state.base || pickerBaseData || pickerAllData;
  renderPicker({
    ...base,
    entries,
    page: clamped,
    pages,
    page_size: currentPageSize,
    total: totalMatches,
    filtered_total: state.allCount,
    filtered_query: state.query,
  });
  $("picker-entries").scrollTop = 0;
}

function parseFilterQuery(query) {
  const groups = [];
  let group = [];
  let token = "";
  let exclude = false;
  let quote = null;
  let started = false;
  const pushToken = () => {
    const term = token.trim().toLowerCase();
    if (started && term) group.push({ exclude, term });
    token = "";
    exclude = false;
    started = false;
  };
  const pushGroup = () => {
    pushToken();
    if (group.length) groups.push(group);
    group = [];
  };
  for (const char of query) {
    if (quote) {
      if (char === quote) quote = null;
      else token += char;
      continue;
    }
    if (char === '"' || char === "'") {
      quote = char;
      started = true;
      continue;
    }
    if (char === "|") {
      pushGroup();
      continue;
    }
    if (/\s/.test(char)) {
      pushToken();
      continue;
    }
    if (!started && (char === "-" || char === "!")) {
      exclude = true;
      started = true;
      continue;
    }
    token += char;
    started = true;
  }
  pushGroup();
  return groups;
}

function filterEntryMatches(entry, query) {
  const hay = (entry.title + " " + entry.url).toLowerCase()
    .replace(/\s+/g, " ");
  const groups = parseFilterQuery(query);
  if (!groups.length) return true;
  return groups.some((group) => group.every(({ exclude, term }) => {
    const termText = term.replace(/\s+/g, " ");
    const match = hay.includes(termText);
    return exclude ? !match : match;
  }));
}

function setPickerFilterStatus(text, active) {
  const status = $("pick-status");
  status.textContent = text;
  status.classList.toggle("loading", Boolean(active));
}

async function applyPickerFilter(query) {
  if (!pickerUrl || picker.hidden) return;
  const context = pickerContext;
  const requestedUrl = pickerUrl;
  const seq = ++pickerFilterSeq;
  if (!query) {
    if (context !== pickerContext) return;
    pickerFilteredState = null;
    picker.classList.remove("filtering");
    setPickerFilterStatus("", false);
    if (pickerBaseData) listSxypix(null, pickerBaseData.page || 1);
    return;
  }
  const needsLoad = !pickerAllData || pickerAllData.url !== requestedUrl;
  if (needsLoad) {
    picker.classList.add("filtering");
    setPickerFilterStatus("Loading all entries for filtering ...", true);
  }
  try {
    if (needsLoad) {
      const response = await fetch("/api/list-all", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: requestedUrl }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || response.statusText);
      if (seq !== pickerFilterSeq || context !== pickerContext ||
          requestedUrl !== pickerUrl || picker.hidden) return;
      pickerAllData = { ...result, url: requestedUrl };
    }
    if (!pickerAllData || pickerAllData.url !== requestedUrl) return;
    const allEntries = pickerAllData.entries || [];
    const matches = allEntries.filter((entry) => filterEntryMatches(entry, query));
    if (seq !== pickerFilterSeq || context !== pickerContext ||
        requestedUrl !== pickerUrl || picker.hidden) return;
    pickerFilteredState = {
      query,
      matches,
      allCount: allEntries.length,
      base: pickerBaseData || pickerAllData,
    };
    setPickerFilterStatus("", false);
    renderFilteredPage(1);
  } catch (error) {
    if (seq === pickerFilterSeq && context === pickerContext &&
        requestedUrl === pickerUrl) {
      setPickerFilterStatus("", false);
      showError(error);
    }
  } finally {
    if (seq === pickerFilterSeq && context === pickerContext) {
      picker.classList.remove("filtering");
    }
  }
}

function updateSelection() {
  const boxes = [...$("picker-entries").querySelectorAll(".gallery-row:not([hidden]) input")];
  $("pick-count").textContent = selectedUrls.size + " selected";
  $("pick-download").textContent = pickerSingle
    ? "Download"
    : "Download selected (" + selectedUrls.size + ")";
  $("pick-download").disabled = selectedUrls.size === 0;
}

function openSinglePicker(url, presetGroup) {
  invalidatePickerAsync();
  pickerUrl = url;
  selectedUrls.clear();
  selectedUrls.add(url);
  pickerBaseData = null;
  pickerAllData = null;
  $("pick-filter").value = "";
  initPickerControls(url, "", subfolderInput.value.trim());
  picker.classList.remove("loading");
  renderPicker({
    single: true,
    url,
    title: url,
    page: 1,
    pages: 1,
    page_size: 0,
    total: 1,
    item_label: presetGroup === "gallery" ? "galleries" : "videos",
    entries: [{ id: "1", title: url, url }],
  });
  $("picker-entries").scrollTop = 0;
  return true;
}

async function resolveUrl(url) {
  invalidatePickerAsync();
  const seq = ++pickerResolveSeq;
  const context = pickerContext;
  statusEl.textContent = "Checking URL ...";
  statusEl.className = "hint";
  try {
    const response = await fetch("/api/resolve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, page_size: currentPageSize }),
    });
    const data = await response.json();
    if (seq !== pickerResolveSeq || context !== pickerContext) return false;
    if (!response.ok) throw new Error(data.error || response.statusText);
    statusEl.textContent = "";
    if (data.kind === "list") {
      invalidatePickerAsync();
      pickerUrl = url;
      selectedUrls.clear();
      pickerBaseData = data;
      pickerAllData = null;
      pickerFilteredState = null;
      $("pick-filter").value = "";
      initPickerControls(url, presetSelect.value, subfolderInput.value.trim());
      picker.classList.remove("loading");
      renderPicker(data);
      $("picker-entries").scrollTop = 0;
      return true;
    }
    if (!presetSelect.value) return openSinglePicker(url, "ytdlp");
    return add(url);
  } catch (error) {
    if (seq !== pickerResolveSeq || context !== pickerContext) return false;
    statusEl.textContent = "";
    showError(error);
    return false;
  }
}

function submitUrl(url) {
  if (isOverview(url)) return listSxypix(url);
  if (presetGroupForUrl(url) === "gallery") {
    if (!presetSelect.value) return openSinglePicker(url, "gallery");
    return add(url);
  }
  return resolveUrl(url);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = input.value.trim();
  if (!value) return;
  input.value = "";
  renderPresets();
  submitUrl(value);
});
input.addEventListener("input", renderPresets);

const jobRows = { active: new Map(), history: new Map() };
const selectedJobs = new Set();
let lastActivePageIds = [];
let allActiveIds = [];
let filteredActiveIds = [];

async function historyAction(id, action) {
  if (action === "delete") {
    const ok = await askConfirm({
      title: "Remove history entry",
      message: "Remove this entry from history? Downloaded files stay on disk.",
      confirmLabel: "Remove",
    });
    if (!ok) return;
  } else if (action === "delete-files") {
    const ok = await askConfirm({
      title: "Delete files",
      message: "Delete the downloaded files for this entry from disk? The history entry is kept. This cannot be undone.",
      confirmLabel: "Delete files",
      danger: true,
    });
    if (!ok) return;
  }
  const route = "/api/history/" + (action === "retry" ? "retry" : "delete");
  const body = { id };
  if (action === "delete-files") body.delete_files = true;
  try {
    const response = await fetch(route, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || response.statusText);
    if (action === "retry") {
      statusEl.textContent = "Queued retry.";
      statusEl.className = "hint";
    }
    refresh();
  } catch (error) {
    statusEl.textContent = "Error: " + error.message;
    statusEl.className = "hint error";
  }
}

function toggleLog(div) {
  const existing = div.querySelector(".job-log");
  if (existing) {
    existing.remove();
    return;
  }
  const pre = document.createElement("pre");
  pre.className = "job-log";
  const log = (div._job && div._job.log) || [];
  pre.textContent = log.length ? log.join("\n") : "No log available.";
  div.append(pre);
}

function createJobRow(isActive) {
  const div = document.createElement("div");
  div.className = "table-row job";
  let select = null;
  if (isActive) {
    select = document.createElement("input");
    select.type = "checkbox";
    select.className = "job-select";
    select.onchange = () => {
      const id = div.dataset.id;
      if (select.checked) selectedJobs.add(id);
      else selectedJobs.delete(id);
      updateJobSelection();
    };
  } else {
    div.append(document.createElement("span"));
  }
  const main = document.createElement("div");
  main.className = "job-main";
  const title = document.createElement("div");
  title.className = "job-title";
  const kind = document.createElement("span");
  kind.className = "kind";
  const url = document.createElement("a");
  url.className = "url";
  url.target = "_blank";
  url.rel = "noreferrer";
  const presetBadge = document.createElement("span");
  presetBadge.className = "badge";
  presetBadge.hidden = true;
  const sub = document.createElement("span");
  sub.className = "badge";
  sub.hidden = true;
  title.append(kind, url, presetBadge, sub);
  const meta = document.createElement("div");
  meta.className = "job-meta";
  const status = document.createElement("span");
  status.className = "status";
  const message = document.createElement("span");
  message.className = "message";
  meta.append(status, message);
  main.append(title, meta);
  let track = null, bar = null, actions = null, time = null;
  if (isActive) {
    track = document.createElement("div");
    track.className = "track";
    bar = document.createElement("div");
    bar.className = "bar";
    track.append(bar);
    main.append(track);
  }
  if (isActive) div.append(select);
  div.append(main);
  let timeText = null;
  if (isActive) {
    actions = document.createElement("div");
    actions.className = "job-actions";
    div.append(actions);
  } else {
    time = document.createElement("div");
    time.className = "job-history-side";
    timeText = document.createElement("span");
    timeText.className = "job-time";
    const makeBtn = (label, title, cls, action) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.title = title;
      if (cls) button.className = cls;
      button.onclick = () => historyAction(div.dataset.id, action);
      return button;
    };
    const logBtn = document.createElement("button");
    logBtn.type = "button";
    logBtn.textContent = "Log";
    logBtn.title = "Show job log";
    logBtn.onclick = () => toggleLog(div);
    const deleteFilesBtn = makeBtn(
      "Delete files", "Delete downloaded files (history entry is kept)",
      "danger", "delete-files",
    );
    time.append(
      timeText,
      makeBtn("Retry", "Retry this download", "", "retry"),
      logBtn,
      makeBtn("Remove", "Remove history entry", "", "delete"),
      deleteFilesBtn,
    );
    div.append(time);
    div._deleteFilesBtn = deleteFilesBtn;
  }
  div._parts = { select, kind, url, preset: presetBadge, sub, status,
                 message, track, bar, actions, time, timeText };
  return div;
}

function updateJobRow(div, job, isActive) {
  const p = div._parts;
  div.dataset.id = job.id;
  p.kind.textContent = job.kind;
  p.url.href = job.url;
  p.url.title = job.url;
  p.url.textContent = job.url.replace(/^https?:\/\/(www\.)?/i, "");
  if (job.preset) {
    p.preset.hidden = false;
    p.preset.textContent = presetLabels[job.preset] || job.preset;
  } else {
    p.preset.hidden = true;
  }
  if (job.subfolder) {
    p.sub.hidden = false;
    p.sub.textContent = job.subfolder;
  } else {
    p.sub.hidden = true;
  }
  const pct = Math.round((job.progress || 0) * 100);
  const state = job.status === "running" ? "running " + pct + "%" : job.status;
  p.status.textContent = state;
  let msg = job.message || "";
  div._job = job;
  if (!isActive) {
    p.timeText.textContent = job.finished
      ? new Date(job.finished * 1000).toLocaleString() : "";
    const hasFiles = Boolean(job.path) || (job.files || []).length > 0;
    if (div._deleteFilesBtn) div._deleteFilesBtn.disabled = !hasFiles;
    const pre = div.querySelector(".job-log");
    if (pre) {
      const log = job.log || [];
      pre.textContent = log.length ? log.join("\n") : "No log available.";
    }
  }
  p.message.textContent = msg;
  p.message.title = msg;
  const cls = job.status === "error" ? "error"
    : job.status === "done" ? "done"
    : job.status === "canceled" ? "canceled" : "";
  p.status.className = "status " + cls;
  p.message.className = "message " + cls;
  if (isActive) {
    p.select.checked = selectedJobs.has(job.id);
    p.bar.style.width = Math.min(100, Math.max(0, pct)) + "%";
    p.bar.style.background = job.status === "paused" ? "#f59e0b" : "";
    p.track.style.visibility = job.status === "queued" ? "hidden" : "visible";
    if (div.dataset.status !== job.status) {
      div.dataset.status = job.status;
      p.actions.replaceChildren();
      const actionButton = (text, action, danger) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = text;
        if (danger) button.className = "danger";
        button.onclick = () => jobAction(job.id, action);
        return button;
      };
      if (job.status === "paused") {
        p.actions.append(
          actionButton("Resume", "resume"),
          actionButton("Cancel", "cancel", true),
        );
      } else if (job.status === "queued") {
        const up = actionButton("↑", "move-up");
        up.title = "Move up";
        const down = actionButton("↓", "move-down");
        down.title = "Move down";
        p.actions.append(up, down,
          actionButton("Pause", "pause"),
          actionButton("Cancel", "cancel", true));
      } else if (job.status === "running") {
        p.actions.append(
          actionButton("Pause", "pause"),
          actionButton("Cancel", "cancel", true),
        );
      }
    }
  }
}

function renderJobs(container, jobs, isActive) {
  const map = isActive ? jobRows.active : jobRows.history;
  if (!jobs.length) {
    container.classList.remove("scrollable");
    for (const row of map.values()) row.remove();
    map.clear();
    let empty = container.querySelector(".empty");
    if (!empty) {
      empty = document.createElement("div");
      empty.className = "empty";
      container.replaceChildren(empty);
    }
    empty.textContent = isActive ? "No active jobs." : "No history.";
    return;
  }
  const placeholder = container.querySelector(".empty");
  if (placeholder) placeholder.remove();
  const desired = [];
  for (const job of jobs) {
    let row = map.get(job.id);
    if (!row) {
      row = createJobRow(isActive);
      map.set(job.id, row);
    }
    updateJobRow(row, job, isActive);
    desired.push(row);
  }
  const seen = new Set(jobs.map((job) => job.id));
  for (const [id, row] of [...map]) {
    if (!seen.has(id)) {
      row.remove();
      map.delete(id);
    }
  }
  container.classList.toggle("scrollable", desired.length > 10);
  const current = [...container.children];
  const sameOrder = desired.length === current.length &&
    desired.every((row, index) => row === current[index]);
  if (!sameOrder) container.replaceChildren(...desired);
}

async function jobAction(id, action) {
  try {
    const response = await fetch("/api/job/" + action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || response.statusText);
    refresh();
  } catch (error) {
    statusEl.textContent = "Error: " + error.message;
    statusEl.className = "hint error";
  }
}

function syncJobCheckboxes() {
  for (const [id, row] of jobRows.active) {
    if (row._parts.select) row._parts.select.checked = selectedJobs.has(id);
  }
}

function updateJobSelection() {
  const count = selectedJobs.size;
  $("job-selection-count").textContent = count + " selected";
  $("job-selection-count").hidden = count === 0;
  for (const id of ["job-pause-selected", "job-resume-selected",
                    "job-cancel-selected"]) {
    $(id).hidden = count === 0;
  }
  for (const id of ["job-pause-all", "job-resume-all", "job-cancel-all"]) {
    $(id).hidden = count > 0;
  }
  const master = $("job-master");
  const pageIds = lastActivePageIds;
  const selectedOnPage = pageIds.filter((id) => selectedJobs.has(id)).length;
  master.disabled = pageIds.length === 0;
  master.checked = pageIds.length > 0 && selectedOnPage === pageIds.length;
  master.indeterminate = selectedOnPage > 0 && selectedOnPage < pageIds.length;
}

async function jobsActionSelected(action) {
  const ids = [...selectedJobs];
  if (!ids.length) return;
  try {
    const response = await fetch("/api/jobs/" + action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    });
    if (!response.ok) throw new Error(response.statusText);
    refresh();
  } catch (error) {
    statusEl.textContent = "Error: " + error.message;
    statusEl.className = "hint error";
  }
}

$("job-master").onchange = () => {
  for (const id of lastActivePageIds) {
    if ($("job-master").checked) selectedJobs.add(id);
    else selectedJobs.delete(id);
  }
  syncJobCheckboxes();
  updateJobSelection();
};
$("job-select-page").onclick = () => {
  for (const id of lastActivePageIds) selectedJobs.add(id);
  syncJobCheckboxes();
  updateJobSelection();
};
$("job-select-all").onclick = () => {
  for (const id of filteredActiveIds) selectedJobs.add(id);
  syncJobCheckboxes();
  updateJobSelection();
};
$("job-clear-selection").onclick = () => {
  selectedJobs.clear();
  syncJobCheckboxes();
  updateJobSelection();
};
$("job-pause-selected").onclick = () => jobsActionSelected("pause");
$("job-resume-selected").onclick = () => jobsActionSelected("resume");
$("job-cancel-selected").onclick = () => jobsActionSelected("cancel");

async function jobsActionAll(action) {
  try {
    const response = await fetch("/api/jobs/" + action + "-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    if (!response.ok) throw new Error(response.statusText);
    refresh();
  } catch (error) {
    statusEl.textContent = "Error: " + error.message;
    statusEl.className = "hint error";
  }
}

$("job-pause-all").onclick = () => jobsActionAll("pause");
$("job-resume-all").onclick = () => jobsActionAll("resume");
$("job-cancel-all").onclick = () => jobsActionAll("cancel");

let activePage = 1;
let historyPage = 1;
const HISTORY_STORAGE_KEY = "media-inbox-history-open";
let historyOpen = document.documentElement.dataset.historyOpen === "true";
let jobFilter = "";
let jobFilterTimer = null;
$("job-filter").addEventListener("input", () => {
  jobFilter = $("job-filter").value.trim();
  clearTimeout(jobFilterTimer);
  jobFilterTimer = setTimeout(() => {
    activePage = 1;
    historyPage = 1;
    refresh();
  }, 250);
});
let jobsPageSize = pageSizeValue(window.__JOBS_PAGE_SIZE__);
$("jobs-page-size").value = String(jobsPageSize);
$("jobs-page-size").onchange = () => {
  jobsPageSize = pageSizeValue($("jobs-page-size").value);
  activePage = 1;
  historyPage = 1;
  refresh();
};

function applyHistoryVisibility() {
  document.documentElement.dataset.historyOpen = historyOpen ? "true" : "false";
  $("history-wrap").hidden = !historyOpen;
  $("history-tools").hidden = !historyOpen;
  document.querySelector(".history-card").classList.toggle("open", historyOpen);
  $("history-arrow").textContent = historyOpen ? "▾" : "▸";
  $("history-toggle").setAttribute("aria-expanded", historyOpen ? "true" : "false");
}
$("history-toggle").onclick = () => {
  historyOpen = !historyOpen;
  try {
    localStorage.setItem(HISTORY_STORAGE_KEY, historyOpen ? "open" : "closed");
  } catch (error) {}
  applyHistoryVisibility();
};
window.addEventListener("storage", (event) => {
  if (event.key !== HISTORY_STORAGE_KEY) return;
  historyOpen = event.newValue === "open";
  applyHistoryVisibility();
});
applyHistoryVisibility();

function renderListPager(container, data, pageKey, onPage) {
  const pages = data[pageKey + "_pages"] || 1;
  const page = data[pageKey + "_page"] || 1;
  const total = data[pageKey + "_total"] || 0;
  const sig = page + "/" + pages + "/" + total;
  if (container.dataset.sig === sig) return;
  const active = document.activeElement;
  if (container.contains(active) && active && active.tagName === "INPUT") return;
  container.dataset.sig = sig;
  container.replaceChildren();
  if (pages <= 1) return;
  const navButton = (text, target, disabled) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.disabled = disabled;
    button.onclick = () => onPage(target);
    return button;
  };
  container.append(
    navButton("«", 1, page <= 1),
    navButton("‹", page - 1, page <= 1),
    pagerJump(page, pages, onPage, total),
    navButton("›", page + 1, page >= pages),
    navButton("»", pages, page >= pages),
  );
}

let refreshSeq = 0;

async function refresh() {
  const seq = ++refreshSeq;
  try {
    const query = "active_page=" + activePage + "&history_page=" + historyPage +
      "&page_size=" + jobsPageSize + "&q=" + encodeURIComponent(jobFilter);
    const response = await fetch("/api/jobs?" + query);
    if (seq !== refreshSeq) return;
    if (response.status === 401) {
      window.location.href = "/auth/login?next=" +
        encodeURIComponent(location.pathname + location.search);
      return;
    }
    const data = await response.json();
    if (seq !== refreshSeq) return;
    activePage = data.active_page || 1;
    historyPage = data.history_page || 1;
    if (data.page_size != null && data.page_size !== jobsPageSize) {
      jobsPageSize = data.page_size;
      $("jobs-page-size").value = String(jobsPageSize);
    }
    const queueParts = [];
    if (data.active_running) queueParts.push(data.active_running + " running");
    if (data.active_queued) queueParts.push(data.active_queued + " queued");
    if (data.active_paused) queueParts.push(data.active_paused + " paused");
    const queueEmpty = (data.active_total || 0) === 0 && !jobFilter;
    document.querySelector(".queue-card").classList.toggle("is-empty", queueEmpty);
    $("queue-empty").hidden = !queueEmpty;
    $("queue-sub").textContent = (data.active_total || 0) > 0
      ? data.active_total + " jobs · " + queueParts.join(" · ")
      : (jobFilter ? "0 jobs" : "");
    $("job-pause-all").disabled =
      ((data.active_queued || 0) + (data.active_running || 0)) === 0;
    $("job-resume-all").disabled = (data.active_paused || 0) === 0;
    $("job-cancel-all").disabled = (data.active_total || 0) === 0;
    const historyCount = "(" + (data.history_total || 0) + ")";
    if ($("history-count").textContent !== historyCount) {
      $("history-count").textContent = historyCount;
    }
    allActiveIds = data.active_ids || [];
    filteredActiveIds = data.active_filtered_ids || allActiveIds;
    lastActivePageIds = (data.active || []).map((job) => job.id);
    const activeSet = new Set(allActiveIds);
    for (const id of [...selectedJobs]) {
      if (!activeSet.has(id)) selectedJobs.delete(id);
    }
    renderJobs($("active"), data.active || [], true);
    renderJobs($("history"), data.history || [], false);
    updateJobSelection();
    renderListPager($("active-pager"), data, "active", (page) => {
      activePage = page;
      refresh();
    });
    renderListPager($("history-pager"), data, "history", (page) => {
      historyPage = page;
      refresh();
    });
  } catch (error) {
    if (seq === refreshSeq) {
      statusEl.textContent = "Server unreachable: " + error.message;
    }
  }
}

let currentBases = {};
let currentOutputBase = "";
let browseBase = "";
let browsePath = "";
let browseRelative = "";
let browseParent = null;
let dirTarget = null;
const dirPicker = $("dir-picker");

function populateDirBases(bases, selected) {
  const select = $("dir-base");
  select.replaceChildren(...(bases || []).map((base) => {
    const option = document.createElement("option");
    option.value = base.id;
    option.textContent = (base.label || base.id) + " — " + base.path;
    return option;
  }));
  if (selected && [...select.options].some((option) => option.value === selected)) {
    select.value = selected;
  }
}

function renderCrumbs(relative, baseLabel) {
  const crumbs = $("dir-crumbs");
  crumbs.replaceChildren();
  const addCrumb = (label, target) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "crumb";
    button.textContent = label;
    button.onclick = () => browse(browseBase, target);
    crumbs.append(button);
  };
  const addSep = () => {
    const sep = document.createElement("span");
    sep.className = "crumb-sep";
    sep.textContent = "›";
    crumbs.append(sep);
  };
  addCrumb(baseLabel || "Base", "");
  const parts = (relative || "").split("/").filter(Boolean);
  const compact = parts.length > 4;
  const visibleParts = compact ? parts.slice(-3) : parts;
  const prefix = compact ? parts.slice(0, -3).join("/") : "";
  if (compact) {
    addSep();
    const dots = document.createElement("span");
    dots.className = "crumb-sep";
    dots.textContent = "…";
    crumbs.append(dots);
  }
  let relTarget = prefix;
  for (const part of visibleParts) {
    relTarget = relTarget ? relTarget + "/" + part : part;
    addSep();
    addCrumb(part, relTarget);
  }
}

async function browse(base, path) {
  $("dir-status").textContent = "";
  $("dir-status").className = "hint";
  try {
    const response = await fetch("/api/browse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ base: base || "", path: path || "" }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    browseBase = data.base;
    browsePath = data.path;
    browseRelative = data.relative || "";
    browseParent = data.parent;
    populateDirBases(data.bases, data.base);
    const baseInfo = (data.bases || []).find((item) => item.id === data.base);
    const baseLabel = baseInfo ? baseInfo.label : data.base;
    $("dir-up").disabled = !data.parent;
    $("dir-path-input").value = browseRelative;
    $("dir-current-path").textContent =
      baseLabel + (browseRelative ? " / " + browseRelative : "");
    renderCrumbs(browseRelative, baseLabel);
    const list = $("dir-list");
    list.replaceChildren();
    if (!data.dirs.length) {
      const empty = document.createElement("div");
      empty.className = "dir-empty";
      empty.textContent = "No subfolders.";
      list.append(empty);
    }
    for (const dir of data.dirs) {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "dir-row";
      const name = document.createElement("span");
      name.className = "dir-name";
      name.textContent = "📁 " + dir.name;
      const arrow = document.createElement("span");
      arrow.className = "dir-arrow";
      arrow.textContent = "›";
      row.append(name, arrow);
      row.onclick = () => browse(browseBase, dir.relative);
      list.append(row);
    }
    list.scrollTop = 0;
  } catch (error) {
    $("dir-status").textContent = "Error: " + error.message;
    $("dir-status").className = "hint error";
  }
}

function savedBaseId(preferred) {
  if (preferred && currentBases[preferred]) return preferred;
  if (currentOutputBase && currentBases[currentOutputBase]) return currentOutputBase;
  return Object.keys(currentBases)[0] || "";
}

function openDirPickerFor(target, base, path) {
  dirTarget = target;
  dirPicker.hidden = false;
  $("dir-new-form").hidden = true;
  syncModalScrollLock();
  browse(savedBaseId(base), path || "");
}
function closeDirPicker() {
  dirPicker.hidden = true;
  $("dir-new-form").hidden = true;
  dirTarget = null;
  syncModalScrollLock();
}
$("out-edit").onclick = () => {
  openDirPickerFor(
    { kind: "output" },
    $("set-output-base").value,
    $("set-output-path").value.trim(),
  );
};
$("dir-close").onclick = closeDirPicker;
$("dir-cancel").onclick = closeDirPicker;
$("dir-base").onchange = () => browse($("dir-base").value, "");
$("dir-up").onclick = () => { if (browseParent) browse(browseBase, browseParent); };
$("dir-path-form").onsubmit = (event) => {
  event.preventDefault();
  browse(browseBase, $("dir-path-input").value.trim());
};
$("dir-new").onclick = () => {
  $("dir-new-form").hidden = false;
  $("dir-new-name").value = "";
  $("dir-new-name").focus();
};
$("dir-new-cancel").onclick = () => { $("dir-new-form").hidden = true; };
$("dir-new-form").onsubmit = async (event) => {
  event.preventDefault();
  const name = $("dir-new-name").value.trim();
  if (!name) return;
  try {
    const response = await fetch("/api/mkdir", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ base: browseBase, path: browsePath, name }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || response.statusText);
    $("dir-new-form").hidden = true;
    $("dir-status").textContent = "";
    browse(browseBase, result.relative);
  } catch (error) {
    $("dir-status").textContent = "Error: " + error.message;
    $("dir-status").className = "hint error";
  }
};
$("dir-use").onclick = () => {
  if (!browsePath) return;
  if (dirTarget && dirTarget.kind === "preset") {
    const baseSelect = dirTarget.baseSelect;
    baseSelect.value = browseBase;
    if (baseSelect.value !== browseBase) {
      const option = document.createElement("option");
      option.value = browseBase;
      option.textContent = browseBase;
      baseSelect.append(option);
      baseSelect.value = browseBase;
    }
    dirTarget.pathInput.value = browseRelative;
    refreshPresetTabs();
    closeDirPicker();
    return;
  }
  if (dirTarget && dirTarget.kind === "output") {
    const outBase = $("set-output-base");
    outBase.value = browseBase;
    if (outBase.value !== browseBase) {
      const option = document.createElement("option");
      option.value = browseBase;
      option.textContent = browseBase;
      outBase.append(option);
      outBase.value = browseBase;
    }
    $("set-output-path").value = browseRelative;
    closeDirPicker();
    return;
  }
  closeDirPicker();
};

$("clear-history").onclick = async () => {
  const ok = await askConfirm({
    title: "Clear history",
    message: "Remove all entries from download history? Downloaded files stay on disk.",
    confirmLabel: "Clear history",
    danger: true,
  });
  if (!ok) return;
  try {
    const response = await fetch("/api/history/clear", { method: "POST" });
    if (!response.ok) throw new Error(response.statusText);
    historyPage = 1;
    refresh();
  } catch (error) {
    showError(error);
  }
};

function selectSettingsPage(page) {
  for (const tab of document.querySelectorAll(".settings-tab")) {
    const active = tab.dataset.settingsPage === page;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", active ? "true" : "false");
  }
  for (const panel of document.querySelectorAll(".settings-page")) {
    panel.hidden = panel.dataset.settingsPagePanel !== page;
  }
}
for (const tab of document.querySelectorAll(".settings-tab")) {
  tab.onclick = () => selectSettingsPage(tab.dataset.settingsPage);
}

let settingsLoaded = false;
let savedSettings = null;
let baselinePresets = "";
let baselineSettings = "";
let defaultPresetIds = { ...(window.__DEFAULT_PRESETS__ || {}) };
const selectedPresetIds = new Set();
const settingsModal = $("settings-modal");
const presetsModal = $("presets-modal");
const bookmarkletsModal = $("bookmarklets-modal");
const confirmModal = $("confirm-modal");
let confirmResolver = null;
function captureBaselines() {
  try {
    baselinePresets = JSON.stringify(collectPresets());
  } catch (error) {
    baselinePresets = "";
  }
  try {
    baselineSettings = JSON.stringify(collectGeneralSettings());
  } catch (error) {
    baselineSettings = "";
  }
}
function presetsDirty() {
  if (!settingsLoaded) return false;
  try {
    return JSON.stringify(collectPresets()) !== baselinePresets;
  } catch (error) {
    return true;
  }
}
function settingsDirty() {
  if (!settingsLoaded) return false;
  try {
    return JSON.stringify(collectGeneralSettings()) !== baselineSettings;
  } catch (error) {
    return true;
  }
}
function restoreSettingsUI() {
  if (!savedSettings) return;
  renderSettings(savedSettings);
  captureBaselines();
}
function syncModalScrollLock() {
  const anyOpen = [...document.querySelectorAll(".modal")].some((modal) => !modal.hidden);
  document.documentElement.classList.toggle("modal-open", anyOpen);
}
function closeModal(modal) {
  modal.hidden = true;
  hideHelpPopover();
  syncModalScrollLock();
}
function requestCloseModal(modal) {
  const isPresets = modal === presetsModal;
  const dirty = isPresets ? presetsDirty()
    : modal === settingsModal ? settingsDirty() : false;
  if (!dirty) {
    closeModal(modal);
    return;
  }
  askConfirm({
    title: "Discard changes?",
    message: isPresets
      ? "You have unsaved preset changes. Discard them?"
      : "You have unsaved settings changes. Discard them?",
    confirmLabel: "Discard",
    danger: true,
  }).then((ok) => {
    if (!ok) return;
    restoreSettingsUI();
    closeModal(modal);
  });
}
function askConfirm({ title, message, confirmLabel, danger = false }) {
  hideHelpPopover();
  return new Promise((resolve) => {
    confirmResolver = resolve;
    $("confirm-title").textContent = title || "Confirm";
    $("confirm-message").textContent = message || "";
    const ok = $("confirm-ok");
    ok.textContent = confirmLabel || "Confirm";
    ok.className = danger ? "danger" : "primary";
    confirmModal.hidden = false;
    syncModalScrollLock();
    (danger ? $("confirm-cancel") : ok).focus();
  });
}
function settleConfirm(result) {
  confirmModal.hidden = true;
  syncModalScrollLock();
  const resolve = confirmResolver;
  confirmResolver = null;
  if (resolve) resolve(result);
}
$("confirm-ok").onclick = () => settleConfirm(true);
$("confirm-cancel").onclick = () => settleConfirm(false);
$("confirm-close").onclick = () => settleConfirm(false);
confirmModal.onclick = (event) => {
  if (event.target === confirmModal) settleConfirm(false);
};
$("help-popover").addEventListener("mouseenter", () => clearTimeout(helpHideTimer));
$("help-popover").addEventListener("mouseleave", () => {
  if (helpPinned) return;
  clearTimeout(helpHideTimer);
  helpHideTimer = setTimeout(hideHelpPopover, 150);
});
$("help-popover").addEventListener("mousedown", () => {
  helpPinned = true;
  clearTimeout(helpHideTimer);
});
document.addEventListener("mousedown", (event) => {
  if ($("help-popover").hidden) return;
  if (event.target.closest(".help-trigger") || $("help-popover").contains(event.target)) {
    return;
  }
  hideHelpPopover();
});
$("preset-rows").addEventListener("scroll", hideHelpPopover);
window.addEventListener("resize", hideHelpPopover);
$("bookmarklets-open").onclick = () => {
  bookmarkletsModal.hidden = false;
  syncModalScrollLock();
};
$("presets-open").onclick = () => {
  presetsModal.hidden = false;
  syncModalScrollLock();
  if (!settingsLoaded) loadSettings();
};
$("settings-open").onclick = () => {
  settingsModal.hidden = false;
  syncModalScrollLock();
  if (!settingsLoaded) loadSettings();
};
for (const id of ["bookmarklets-close", "bookmarklets-cancel"]) {
  $(id).onclick = () => closeModal(bookmarkletsModal);
}
for (const id of ["presets-close", "presets-cancel"]) {
  $(id).onclick = () => requestCloseModal(presetsModal);
}
for (const id of ["settings-close", "settings-cancel"]) {
  $(id).onclick = () => requestCloseModal(settingsModal);
}
for (const modal of [bookmarkletsModal, presetsModal, settingsModal]) {
  modal.onclick = (event) => {
    if (event.target !== modal) return;
    if (modal === bookmarkletsModal) closeModal(modal);
    else requestCloseModal(modal);
  };
}
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!$("help-popover").hidden) {
    hideHelpPopover();
    return;
  }
  if (!confirmModal.hidden) {
    settleConfirm(false);
    return;
  }
  if (!dirPicker.hidden) {
    closeDirPicker();
    return;
  }
  for (const modal of [presetsModal, settingsModal, bookmarkletsModal]) {
    if (!modal.hidden) {
      if (modal === bookmarkletsModal) closeModal(modal);
      else requestCloseModal(modal);
      return;
    }
  }
});

let helpHideTimer = null;
let helpPinned = false;

function hideHelpPopover() {
  const popover = $("help-popover");
  clearTimeout(helpHideTimer);
  helpPinned = false;
  if (popover) popover.hidden = true;
}

function showHelpPopover(trigger, content) {
  const popover = $("help-popover");
  clearTimeout(helpHideTimer);
  helpPinned = false;
  popover.replaceChildren(content.cloneNode(true));
  popover.hidden = false;
  const rect = trigger.getBoundingClientRect();
  const popRect = popover.getBoundingClientRect();
  const margin = 8;
  let left = rect.left;
  if (left + popRect.width > window.innerWidth - margin) {
    left = window.innerWidth - popRect.width - margin;
  }
  left = Math.max(margin, left);
  let top = rect.bottom + 6;
  if (top + popRect.height > window.innerHeight - margin) {
    top = rect.top - popRect.height - 6;
  }
  top = Math.max(margin, top);
  popover.style.left = left + "px";
  popover.style.top = top + "px";
}

function attachHelp(trigger, content) {
  const scheduleHide = () => {
    if (helpPinned) return;
    clearTimeout(helpHideTimer);
    helpHideTimer = setTimeout(hideHelpPopover, 150);
  };
  const show = () => showHelpPopover(trigger, content);
  trigger.addEventListener("mouseenter", show);
  trigger.addEventListener("mouseleave", scheduleHide);
  trigger.addEventListener("focus", show);
  trigger.addEventListener("blur", scheduleHide);
  trigger.addEventListener("click", show);
}

function parseArgs(text) {
  const tokens = [];
  let current = "";
  let quote = null;
  for (const char of text) {
    if (quote) {
      if (char === quote) quote = null;
      else current += char;
    } else if (char === '"' || char === "'") {
      quote = char;
    } else if (/\s/.test(char)) {
      if (current) {
        tokens.push(current);
        current = "";
      }
    } else {
      current += char;
    }
  }
  if (current) tokens.push(current);
  return tokens;
}

function buildPresetRow(id, preset) {
  const card = document.createElement("div");
  card.className = "preset-card";

  const field = (labelText, control, cls, hintText) => {
    const label = document.createElement("label");
    label.className = "preset-field" + (cls ? " " + cls : "");
    const span = document.createElement("span");
    span.textContent = labelText;
    label.append(span, control);
    if (hintText) {
      const hint = document.createElement("small");
      hint.className = "preset-hint";
      hint.textContent = hintText;
      label.append(hint);
    }
    return label;
  };
  const textInput = (cls, value, placeholder) => {
    const input = document.createElement("input");
    input.type = "text";
    input.className = cls;
    input.value = value || "";
    if (placeholder) input.placeholder = placeholder;
    return input;
  };
  const section = (titleText, ...children) => {
    const wrap = document.createElement("div");
    wrap.className = "preset-section";
    const title = document.createElement("div");
    title.className = "preset-section-title";
    title.textContent = titleText;
    const grid = document.createElement("div");
    grid.className = "preset-grid";
    grid.append(...children);
    wrap.append(title, grid);
    return { wrap, grid };
  };

  const labelInput = textInput("p-label", preset.label || "", "e.g. Video (1080p)");
  labelInput.oninput = refreshPresetTabs;
  const idInput = textInput("p-id", id, "");
  idInput.readOnly = true;
  idInput.tabIndex = -1;

  const head = document.createElement("div");
  head.className = "preset-head";
  const identity = document.createElement("div");
  identity.className = "preset-identity";
  identity.append(
    field("Preset name", labelInput, "label-field",
          "Shown in the preset menu and on bookmarklet buttons."),
    field("Preset ID", idInput, "id-field",
          "Fixed internal key used in bookmarklet links and saved jobs."),
  );
  head.append(identity);
  card.append(head);

  const typeSelect = document.createElement("select");
  typeSelect.className = "p-type";
  for (const [value, text] of [
    ["video", "Video"], ["audio", "Audio"], ["gallery", "Gallery (images)"],
  ]) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    typeSelect.append(option);
  }
  const initialKind = preset.kind || (preset.audio_format ? "audio" : "video");
  typeSelect.value = ["video", "audio", "gallery"].includes(initialKind)
    ? initialKind : "video";

  const baseSelect = document.createElement("select");
  baseSelect.className = "p-base";
  fillBaseSelect(baseSelect, true, preset.base || "");

  const outputWrap = document.createElement("div");
  outputWrap.className = "field-with-button";
  const outputInput = textInput("p-path", preset.path || "",
                                "Relative to base (optional)");
  const browse = document.createElement("button");
  browse.type = "button";
  browse.textContent = "Choose";
  browse.onclick = () => openDirPickerForPreset(baseSelect, outputInput);
  outputWrap.append(outputInput, browse);

  const subInput = textInput("p-subfolder", preset.subfolder || "",
                             "e.g. Auto");

  const formatInput = textInput("p-format", preset.format || "");
  const mergeInput = document.createElement("select");
  mergeInput.className = "p-merge";
  const mergeFormats = [
    ["mp4", "MP4"],
    ["mkv", "MKV"],
    ["webm", "WebM"],
    ["mov", "MOV"],
    ["avi", "AVI"],
    ["flv", "FLV"],
  ];
  const currentMerge = (preset.merge_output_format || "mp4").toLowerCase();
  if (!mergeFormats.some(([value]) => value === currentMerge)) {
    mergeFormats.push([currentMerge, currentMerge]);
  }
  for (const [value, text] of mergeFormats) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    mergeInput.append(option);
  }
  mergeInput.value = currentMerge;
  const audioFormatInput = document.createElement("select");
  audioFormatInput.className = "p-audio-format";
  const audioFormats = [
    ["best", "Best (auto)"],
    ["mp3", "MP3"],
    ["m4a", "M4A (AAC)"],
    ["aac", "AAC"],
    ["opus", "Opus"],
    ["vorbis", "Vorbis (OGG)"],
    ["flac", "FLAC"],
    ["wav", "WAV"],
    ["alac", "ALAC"],
  ];
  const currentAudioFormat = (preset.audio_format || "best").toLowerCase();
  if (!audioFormats.some(([value]) => value === currentAudioFormat)) {
    audioFormats.push([currentAudioFormat, currentAudioFormat]);
  }
  for (const [value, text] of audioFormats) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    audioFormatInput.append(option);
  }
  audioFormatInput.value = currentAudioFormat;
  const audioQualityInput = textInput("p-audio-quality",
    preset.audio_quality || "", "e.g. 192");
  const imageFormatInput = document.createElement("select");
  imageFormatInput.className = "p-image-format";
  for (const [value, text] of [["webp", "WebP"], ["jpg", "JPG"], ["png", "PNG"]]) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    imageFormatInput.append(option);
  }
  const initialImageFormat = (preset.image_format || "webp").toLowerCase();
  imageFormatInput.value = ["webp", "jpg", "png"].includes(initialImageFormat)
    ? initialImageFormat : "webp";
  const argsArea = document.createElement("textarea");
  argsArea.className = "p-args";
  argsArea.rows = 2;
  argsArea.placeholder = "e.g. --cookies-from-browser brave";
  argsArea.value = (preset.args || []).join("\n");

  const argsChoice = document.createElement("select");
  argsChoice.className = "p-format-choice";
  const argsOptions = [
    ["", "Add a common argument ..."],
    ["--cookies-from-browser brave", "Use cookies from Brave"],
    ["--cookies-from-browser firefox", "Use cookies from Firefox"],
    ["--cookies-from-browser chrome", "Use cookies from Chrome"],
    ["--cookies /config/login-cookies.txt", "Use a cookies.txt file"],
    ["--limit-rate 5M", "Limit download rate to 5 MB/s"],
    ["--embed-metadata", "Embed metadata into the media file"],
    ["--embed-thumbnail", "Embed thumbnail into the media file"],
    ["--sleep-requests 1", "Wait 1s between requests"],
  ];
  for (const [value, text] of argsOptions) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    argsChoice.append(option);
  }
  argsChoice.onchange = () => {
    if (!argsChoice.value) return;
    const existing = argsArea.value.trim();
    if (!parseArgs(existing).join("\u0000").includes(parseArgs(argsChoice.value).join("\u0000"))) {
      argsArea.value = existing ? existing + "\n" + argsChoice.value : argsChoice.value;
      argsArea.dispatchEvent(new Event("input", { bubbles: true }));
    }
    argsChoice.value = "";
  };
  const argsHelp = document.createElement("button");
  argsHelp.type = "button";
  argsHelp.className = "help-trigger";
  argsHelp.textContent = "Arguments help";
  const argsHelpBody = document.createElement("div");
  argsHelpBody.innerHTML = [
    "<p>Passed directly to yt-dlp (no shell). Separate arguments with spaces/newlines; quotes are supported.</p>",
    "<ul>",
    "<li><code>--cookies-from-browser brave</code> — use browser cookies for login-protected sites</li>",
    "<li><code>--cookies /config/login-cookies.txt</code> — use an exported cookies file</li>",
    "<li><code>--limit-rate 5M</code> — cap download speed</li>",
    "<li><code>--embed-metadata</code> / <code>--embed-thumbnail</code> — embed metadata or cover into the file</li>",
    "<li><code>--sleep-requests 1</code> — pause between requests</li>",
    "</ul>",
    "<p>Note: built-in options like <code>--no-overwrites</code> and <code>--no-playlist</code> are already set; later arguments may override them.</p>",
  ].join("");
  attachHelp(argsHelp, argsHelpBody);
  const argsField = document.createElement("label");
  argsField.className = "preset-field wide";
  const argsLabel = document.createElement("span");
  argsLabel.textContent = "Extra yt-dlp arguments";
  argsField.append(argsLabel, argsArea, argsChoice, argsHelp);

  const destination = section(
    "Destination",
    field("Base folder", baseSelect, "output-base-field",
          "Global default uses the default output."),
    field("Path", outputWrap, "output-field",
          "Relative to the base; empty uses the default."),
    field("Subfolder", subInput, "subfolder-field",
          "Optional folder inside the destination."),
  );
  destination.grid.classList.add("destination-grid");

  const formatChoice = document.createElement("select");
  formatChoice.className = "p-format-choice";
  const formatOptions = [
    ["", "Custom / advanced selector"],
    ["bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b", "Best video ≤1080p + best audio (recommended)"],
    ["bv*[height<=720]+ba/b[height<=720]/bv*+ba/b", "Best video ≤720p + best audio"],
    ["bv*[height<=2160]+ba/b[height<=2160]/bv*+ba/b", "Best video ≤2160p + best audio"],
    ["bv*+ba/b", "Best available video + audio (no height limit)"],
    ["b[ext=mp4]", "Best single MP4 file"],
    ["bestaudio/best", "Best audio only"],
    ["best", "Best single file"],
  ];
  for (const [value, text] of formatOptions) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    formatChoice.append(option);
  }
  const syncFormatChoice = () => {
    const current = formatInput.value.trim();
    formatChoice.value = formatOptions.some(([v]) => v === current) ? current : "";
  };
  formatChoice.onchange = () => {
    if (!formatChoice.value) return;
    formatInput.value = formatChoice.value;
    formatInput.dispatchEvent(new Event("input", { bubbles: true }));
  };
  formatInput.addEventListener("input", syncFormatChoice);
  syncFormatChoice();

  const formatField = document.createElement("label");
  formatField.className = "preset-field format-field";
  const formatLabel = document.createElement("span");
  formatLabel.textContent = "Format (yt-dlp selector)";
  const formatHelp = document.createElement("button");
  formatHelp.type = "button";
  formatHelp.className = "help-trigger";
  formatHelp.textContent = "Format help";
  const helpBody = document.createElement("div");
  helpBody.innerHTML = [
    "<p>Passed to <code>yt-dlp --format</code>. Pick a common preset above or enter a custom selector.</p>",
    "<ul>",
    "<li><code>bv*[height<=1080]+ba</code> — best video up to 1080p + best audio</li>",
    "<li><code>/b[height<=1080]</code> — fallback: best single file up to 1080p</li>",
    "<li><code>/bv*+ba/b</code> — fallback: best available regardless of height</li>",
    "<li><code>bestaudio/best</code> — best audio-only stream (use Type: Audio)</li>",
    "<li><code>b[ext=mp4]</code> — best single MP4 file</li>",
    "</ul>",
    "<p>Filters: <code>height</code>, <code>ext</code>, <code>vcodec</code> (e.g. <code>[vcodec^=avc1]</code> for H.264), <code>acodec</code>.</p>",
  ].join("");
  attachHelp(formatHelp, helpBody);
  formatField.append(formatLabel, formatInput, formatChoice, formatHelp);

  const formatSection = section(
    "Format",
    field("Type", typeSelect),
    formatField,
    field("Merge format", mergeInput, "video-only"),
    field("Audio format", audioFormatInput, "audio-only"),
    field("Audio quality", audioQualityInput, "audio-only"),
    field("Image format", imageFormatInput, "gallery-only"),
  );

  const advanced = section("Advanced", argsField);

  card.append(destination.wrap, formatSection.wrap, advanced.wrap);

  const toggleType = () => {
    const kind = typeSelect.value;
    const audio = kind === "audio";
    const gallery = kind === "gallery";
    for (const item of formatSection.grid.querySelectorAll(".audio-only")) {
      item.hidden = !audio;
    }
    for (const item of formatSection.grid.querySelectorAll(".video-only")) {
      item.hidden = kind !== "video";
    }
    for (const item of formatSection.grid.querySelectorAll(".gallery-only")) {
      item.hidden = !gallery;
    }
    formatField.hidden = gallery;
    advanced.wrap.hidden = gallery;
  };
  typeSelect.onchange = () => {
    toggleType();
    refreshPresetTabs();
  };
  baseSelect.addEventListener("change", refreshPresetTabs);
  audioFormatInput.addEventListener("change", refreshPresetTabs);
  mergeInput.addEventListener("change", refreshPresetTabs);
  imageFormatInput.addEventListener("change", refreshPresetTabs);
  for (const control of [outputInput, subInput, formatInput, audioQualityInput]) {
    control.addEventListener("input", refreshPresetTabs);
  }
  toggleType();
  return card;
}

let draggingPresetCard = null;

function clearPresetDropMarkers() {
  for (const tab of $("preset-list").querySelectorAll(".preset-tab")) {
    tab.classList.remove("drop-before", "drop-after");
  }
}

function refreshPresetTabs() {
  const list = $("preset-list");
  const cards = [...$("preset-rows").querySelectorAll(".preset-card")];
  const selected = cards.find((card) => !card.hidden);
  const selectedIndex = selected ? cards.indexOf(selected) : -1;
  const selectedId = selected ? selected.querySelector(".p-id").value.trim() : "";
  const selectedKind = selected ? selected.querySelector(".p-type").value : "";
  const ids = cards.map((card) => card.querySelector(".p-id").value.trim());
  const idsByKind = {};
  for (const card of cards) {
    const id = card.querySelector(".p-id").value.trim();
    const kind = card.querySelector(".p-type").value;
    if (!idsByKind[kind]) idsByKind[kind] = [];
    idsByKind[kind].push(id);
  }
  for (const kind of ["video", "audio", "gallery"]) {
    const kindIds = idsByKind[kind] || [];
    if (!kindIds.length) {
      delete defaultPresetIds[kind];
      continue;
    }
    if (!kindIds.includes(defaultPresetIds[kind])) {
      defaultPresetIds[kind] = kindIds[0];
    }
  }
  for (const id of [...selectedPresetIds]) {
    if (!ids.includes(id)) selectedPresetIds.delete(id);
  }
  if (!selectedPresetIds.size && ids.length) {
    selectedPresetIds.add(selectedId || ids[0]);
  }
  $("preset-move-up").disabled = selectedIndex <= 0;
  $("preset-move-down").disabled =
    selectedIndex < 0 || selectedIndex >= cards.length - 1;
  $("preset-default").disabled =
    !selected || defaultPresetIds[selectedKind] === selectedId;
  $("preset-default").title = selectedKind
    ? "Set selected " + selectedKind + " preset as default"
    : "Set selected preset as default";
  $("preset-copy").disabled = !selected;
  $("preset-delete").disabled = !selected;
  list.replaceChildren(...cards.map((card) => {
    const id = card.querySelector(".p-id").value.trim();
    const label = card.querySelector(".p-label").value.trim() || id;
    const type = card.querySelector(".p-type").value;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "preset-tab" + (card.hidden ? "" : " active") +
      (selectedPresetIds.has(id) ? " selected" : "");
    const tabHead = document.createElement("span");
    tabHead.className = "tab-head";
    const labelSpan = document.createElement("span");
    labelSpan.className = "tab-label";
    labelSpan.textContent = label;
    tabHead.append(labelSpan);
    const subLine = document.createElement("span");
    subLine.className = "tab-sub";
    const idSpan = document.createElement("span");
    idSpan.className = "tab-id";
    idSpan.textContent = "ID: " + id;
    subLine.append(idSpan);
    if (defaultPresetIds[type] === id) {
      const badge = document.createElement("span");
      badge.className = "tab-default";
      const capitalized = type.charAt(0).toUpperCase() + type.slice(1);
      badge.textContent = capitalized + " default";
      badge.title = "Default " + type + " preset";
      subLine.append(badge);
    }
    const source = presetFromCard(card);
    const bases = displayBases();
    const parts = [];
    if (source.base) {
      parts.push(bases[source.base]
        ? (bases[source.base].label || source.base)
        : source.base);
    }
    if (source.path) parts.push(source.path);
    else if (!source.base) parts.push("global output");
    if (source.subfolder) parts.push(source.subfolder);
    const folder = parts.join(" / ");
    let detail;
    if (type === "audio") {
      const audioFormat = source.audio_format || "best";
      const quality = source.audio_quality ? " @ " + source.audio_quality : "";
      detail = "Audio · " + audioFormat + quality + " · " + folder;
    } else if (type === "gallery") {
      detail = "Gallery · " + (source.image_format || "webp") + " · " + folder;
    } else {
      detail = "Video · " + (source.merge_output_format || "mp4") + " · " + folder;
    }
    const metaSpan = document.createElement("span");
    metaSpan.className = "tab-meta";
    metaSpan.textContent = detail;
    metaSpan.title = detail;
    button.append(tabHead, subLine, metaSpan);
    button.draggable = true;
    button.title = "Click to edit, Ctrl/Cmd-click to select multiple, drag to reorder";
    button.addEventListener("dragstart", (event) => {
      draggingPresetCard = card;
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", id);
      }
      button.classList.add("dragging");
    });
    button.addEventListener("dragend", () => {
      button.classList.remove("dragging");
      clearPresetDropMarkers();
      draggingPresetCard = null;
    });
    button.addEventListener("dragover", (event) => {
      if (!draggingPresetCard || draggingPresetCard === card) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
      const rect = button.getBoundingClientRect();
      const after = event.clientY > rect.top + rect.height / 2;
      clearPresetDropMarkers();
      button.classList.add(after ? "drop-after" : "drop-before");
    });
    button.addEventListener("drop", (event) => {
      if (!draggingPresetCard || draggingPresetCard === card) return;
      event.preventDefault();
      const after = button.classList.contains("drop-after");
      if (after) card.after(draggingPresetCard);
      else card.before(draggingPresetCard);
      const moved = draggingPresetCard;
      draggingPresetCard = null;
      clearPresetDropMarkers();
      selectPresetCard(moved);
    });
    button.onclick = (event) => {
      if (event.ctrlKey || event.metaKey) togglePresetSelection(card);
      else selectPresetCard(card);
    };
    return button;
  }));
  updateBaseRemoveState();
}

function showPresetCard(selected) {
  const cards = [...$("preset-rows").querySelectorAll(".preset-card")];
  for (const card of cards) card.hidden = card !== selected;
}
function selectPresetCard(selected) {
  selectedPresetIds.clear();
  if (selected) selectedPresetIds.add(selected.querySelector(".p-id").value.trim());
  showPresetCard(selected);
  refreshPresetTabs();
  const activeTab = $("preset-list").querySelector(".preset-tab.active");
  if (activeTab) activeTab.scrollIntoView({ block: "nearest" });
}
function togglePresetSelection(card) {
  const id = card.querySelector(".p-id").value.trim();
  if (selectedPresetIds.has(id)) {
    if (selectedPresetIds.size <= 1) return;
    selectedPresetIds.delete(id);
    if (!card.hidden) {
      const next = [...$("preset-rows").querySelectorAll(".preset-card")]
        .find((item) => selectedPresetIds.has(item.querySelector(".p-id").value.trim()));
      if (next) showPresetCard(next);
    }
  } else {
    selectedPresetIds.add(id);
    showPresetCard(card);
  }
  refreshPresetTabs();
  const activeTab = $("preset-list").querySelector(".preset-tab.active");
  if (activeTab) activeTab.scrollIntoView({ block: "nearest" });
}

function ensurePresetSelection() {
  const cards = [...$("preset-rows").querySelectorAll(".preset-card")];
  if (!cards.length) {
    selectedPresetIds.clear();
    refreshPresetTabs();
    return;
  }
  if (!cards.some((card) => !card.hidden)) selectPresetCard(cards[0]);
  else refreshPresetTabs();
}

function renderPresetEditor(data) {
  defaultPresetIds = { ...(data.default_presets || {}) };
  const rows = $("preset-rows");
  rows.replaceChildren(...Object.entries(data.presets || {}).map(
    ([id, preset]) => buildPresetRow(id, preset)));
  ensurePresetSelection();
  if (rows.querySelector(".preset-card")) {
    selectPresetCard(rows.querySelector(".preset-card"));
  }
}

function displayBases() {
  const bases = domBases();
  return Object.keys(bases).length ? bases : currentBases;
}

function domBases() {
  const bases = {};
  const list = $("base-list");
  if (!list) return bases;
  for (const row of list.querySelectorAll(".base-row")) {
    const id = row.dataset.baseId;
    bases[id] = {
      label: row.querySelector(".base-label").value.trim() || id,
      path: row.querySelector(".base-path").value.trim(),
    };
  }
  return bases;
}

function fillBaseSelect(select, includeGlobal, selected) {
  const bases = domBases();
  const ids = Object.keys(bases);
  const previous = selected !== undefined ? selected : select.value;
  select.replaceChildren();
  if (includeGlobal) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "Global default";
    select.append(option);
  }
  for (const id of ids) {
    const option = document.createElement("option");
    option.value = id;
    option.textContent = bases[id].label || id;
    option.title = bases[id].path || "";
    select.append(option);
  }
  if (previous && ids.includes(previous)) select.value = previous;
  else if (!includeGlobal && ids.length) select.value = ids[0];
  else select.value = "";
}

function refreshBaseOptions() {
  const outBase = $("set-output-base");
  if (outBase) fillBaseSelect(outBase, false, outBase.value || currentOutputBase);
  for (const select of document.querySelectorAll("#preset-rows .p-base")) {
    fillBaseSelect(select, true, select.value);
  }
}

function randomBaseId() {
  const existing = new Set(Object.keys(domBases()));
  for (;;) {
    const bytes = crypto.getRandomValues(new Uint8Array(4));
    const suffix = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
    const id = "base-" + suffix;
    if (!existing.has(id)) return id;
  }
}

function baseUsage(baseId) {
  const uses = [];
  if ($("set-output-base").value === baseId) uses.push("default destination");
  for (const card of document.querySelectorAll("#preset-rows .preset-card")) {
    const select = card.querySelector(".p-base");
    if (!select || select.value !== baseId) continue;
    const label = card.querySelector(".p-label").value.trim() ||
      card.querySelector(".p-id").value.trim();
    uses.push('preset "' + label + '"');
  }
  return uses;
}

function updateBaseRemoveState() {
  for (const row of $("base-list").querySelectorAll(".base-row")) {
    const id = row.dataset.baseId;
    const uses = baseUsage(id);
    const button = row.querySelector(".base-remove");
    if (!button) continue;
    button.disabled = uses.length > 0;
    button.title = uses.length
      ? "Used by " + uses.join(", ") + " - change it first"
      : "Remove base folder";
  }
}

function buildBaseRow(id, base) {
  const row = document.createElement("div");
  row.className = "base-row";
  row.dataset.baseId = id;
  const label = document.createElement("input");
  label.type = "text";
  label.className = "base-label";
  label.value = base.label || id;
  label.placeholder = "Label";
  const path = document.createElement("input");
  path.type = "text";
  path.className = "base-path";
  path.value = base.path || "";
  path.placeholder = "/absolute/path";
  const del = document.createElement("button");
  del.type = "button";
  del.className = "base-remove";
  del.textContent = "Remove";
  del.onclick = () => {
    const uses = baseUsage(id);
    if (uses.length) {
      $("settings-status").textContent =
        "Cannot remove base folder: still used by " + uses.join(", ") + ".";
      $("settings-status").className = "hint error";
      return;
    }
    row.remove();
    refreshBaseOptions();
    updateBaseRemoveState();
  };
  label.addEventListener("input", refreshBaseOptions);
  path.addEventListener("input", refreshBaseOptions);
  row.append(label, path, del);
  return row;
}

function renderBaseRows(bases) {
  const list = $("base-list");
  list.replaceChildren(...Object.entries(bases || {}).map(
    ([id, base]) => buildBaseRow(id, base)));
  refreshBaseOptions();
}

function openDirPickerForPreset(baseSelect, pathInput) {
  openDirPickerFor(
    { kind: "preset", baseSelect, pathInput },
    baseSelect.value,
    pathInput.value.trim(),
  );
}

const authDependentControls = [
  "set-auth-public-url",
  "set-auth-issuer",
  "set-auth-client-id",
  "set-auth-client-secret",
  "set-auth-groups",
  "set-auth-users",
  "auth-api-token",
  "auth-token-copy",
  "auth-token-generate",
  "set-auth-session-days",
  "auth-rotate-session",
];
function updateAuthDependentState() {
  const disabled = !$("set-auth-enabled").checked;
  for (const id of authDependentControls) {
    const control = $(id);
    if (control) control.disabled = disabled;
  }
  for (const group of document.querySelectorAll(".auth-dependent")) {
    group.classList.toggle("is-disabled", disabled);
  }
}
$("set-auth-enabled").addEventListener("change", updateAuthDependentState);

function renderSettingsFields(data) {
  $("set-clean-names").checked = data.clean_names !== false;
  $("set-detect-lists").checked = data.detect_lists !== false;
  currentOutputBase = data.output_base || "";
  renderBaseRows(data.bases || {});
  $("set-output-base").value = currentOutputBase;
  $("set-output-path").value = data.output_path || "";
  $("set-page-size").value = String(pageSizeValue(data.page_size));
  $("set-jobs-page-size").value = String(pageSizeValue(data.jobs_page_size));
  $("set-parallel-jobs").value = String(data.parallel_jobs || 5);
  const auth = data.auth || {};
  $("set-auth-enabled").checked = Boolean(auth.enabled);
  updateAuthDependentState();
  $("set-auth-public-url").value = auth.public_url || "";
  $("set-auth-issuer").value = auth.oidc_issuer || "";
  $("set-auth-client-id").value = auth.oidc_client_id || "";
  $("set-auth-client-secret").value = "";
  $("set-auth-client-secret").placeholder = auth.oidc_client_secret_set
    ? "Leave empty to keep current secret" : "OIDC client secret";
  $("set-auth-session-days").value = String(auth.session_days || 400);
  $("set-auth-groups").value = (auth.oidc_allowed_groups || []).join(", ");
  $("set-auth-users").value = (auth.oidc_allowed_users || []).join(", ");
  $("auth-api-token").value = auth.api_token || "";
  $("auth-rotate-session").checked = false;
}

function renderSettings(data) {
  currentBases = data.bases || {};
  renderSettingsFields(data);
  renderPresetEditor(data);
  updateBaseRemoveState();
}

function applySettingsToUI(data) {
  savedSettings = data;
  currentBases = data.bases || {};
  currentOutputBase = data.output_base || "";
  const presets = Object.entries(data.presets || {}).map(([id, preset]) => ({
    id,
    label: preset.label || id,
    kind: preset.kind || (preset.audio_format ? "audio" : "video"),
  }));
  window.__PRESETS__ = presets;
  window.__DEFAULT_PRESETS__ = { ...(data.default_presets || {}) };
  window.__PAGE_SIZE__ = pageSizeValue(data.page_size);
  window.__JOBS_PAGE_SIZE__ = pageSizeValue(data.jobs_page_size);
  currentPageSize = window.__PAGE_SIZE__;
  jobsPageSize = window.__JOBS_PAGE_SIZE__;
  $("pick-page-size").value = String(currentPageSize);
  $("jobs-page-size").value = String(jobsPageSize);
  activePage = 1;
  historyPage = 1;
  renderPresets();
  renderSettings(data);
  captureBaselines();
}

async function loadSettings() {
  try {
    const response = await fetch("/api/settings");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    savedSettings = data;
    renderSettings(data);
    settingsLoaded = true;
    captureBaselines();
    $("settings-status").textContent = "";
    $("presets-status").textContent = "";
  } catch (error) {
    $("settings-status").textContent = "Error: " + error.message;
    $("settings-status").className = "hint error";
  }
}

function presetFromCard(card) {
  const value = (cls) => card.querySelector("." + cls).value.trim();
  const type = card.querySelector(".p-type").value;
  const preset = { label: value("p-label"), kind: type };
  if (type === "gallery") {
    preset.image_format = value("p-image-format") || "webp";
  } else {
    preset.format = value("p-format");
    preset.args = parseArgs(card.querySelector(".p-args").value);
  }
  const base = value("p-base");
  if (base) preset.base = base;
  const path = value("p-path");
  if (path) preset.path = path;
  const sub = value("p-subfolder");
  if (sub) preset.subfolder = sub;
  if (type === "audio") {
    preset.audio_format = value("p-audio-format") || "best";
    const quality = value("p-audio-quality");
    if (quality) preset.audio_quality = quality;
  } else if (type === "video") {
    const merge = value("p-merge");
    if (merge) preset.merge_output_format = merge;
  }
  return preset;
}

function collectPresets() {
  const presets = {};
  const cards = [...$("preset-rows").querySelectorAll(".preset-card")];
  if (!cards.length) throw new Error("Add at least one preset.");
  for (const card of cards) {
    const id = card.querySelector(".p-id").value.trim();
    if (!id) throw new Error("Preset ID must not be empty.");
    if (!/^[A-Za-z0-9_-]+$/.test(id)) throw new Error("Invalid preset ID: " + id);
    if (presets[id]) throw new Error("Duplicate preset ID: " + id);
    presets[id] = presetFromCard(card);
  }
  const idsByKind = {};
  for (const [id, preset] of Object.entries(presets)) {
    const kind = preset.kind || "video";
    if (!idsByKind[kind]) idsByKind[kind] = [];
    idsByKind[kind].push(id);
  }
  const defaults = {};
  for (const kind of ["video", "audio", "gallery"]) {
    const ids = idsByKind[kind] || [];
    if (!ids.length) continue;
    let candidate = defaultPresetIds[kind];
    if (!ids.includes(candidate)) candidate = ids[0];
    defaults[kind] = candidate;
  }
  defaultPresetIds = defaults;
  return { presets, default_presets: defaults };
}

function collectGeneralSettings() {
  const bases = {};
  const rows = [...$("base-list").querySelectorAll(".base-row")];
  if (!rows.length) throw new Error("Add at least one base folder.");
  for (const row of rows) {
    const id = row.dataset.baseId;
    const label = row.querySelector(".base-label").value.trim() || id;
    const path = row.querySelector(".base-path").value.trim();
    if (!path) throw new Error("Base folder " + label + " needs a path.");
    bases[id] = { label, path };
  }
  return {
    bases,
    output_base: $("set-output-base").value,
    output_path: $("set-output-path").value.trim(),
    clean_names: $("set-clean-names").checked,
    detect_lists: $("set-detect-lists").checked,
    page_size: Number($("set-page-size").value),
    jobs_page_size: Number($("set-jobs-page-size").value),
    parallel_jobs: Number($("set-parallel-jobs").value),
    auth: {
      enabled: $("set-auth-enabled").checked,
      public_url: $("set-auth-public-url").value.trim(),
      oidc_issuer: $("set-auth-issuer").value.trim(),
      oidc_client_id: $("set-auth-client-id").value.trim(),
      oidc_client_secret: $("set-auth-client-secret").value.trim(),
      oidc_allowed_groups: $("set-auth-groups").value.split(",")
        .map((item) => item.trim()).filter(Boolean),
      oidc_allowed_users: $("set-auth-users").value.split(",")
        .map((item) => item.trim()).filter(Boolean),
      session_days: Number($("set-auth-session-days").value),
      api_token: $("auth-api-token").value.trim(),
      rotate_session_secret: $("auth-rotate-session").checked,
    },
  };
}

$("set-output-base").addEventListener("change", updateBaseRemoveState);

$("base-add").onclick = () => {
  const id = randomBaseId();
  const row = buildBaseRow(id, { label: "New base", path: "" });
  $("base-list").append(row);
  refreshBaseOptions();
  const label = row.querySelector(".base-label");
  label.focus();
  label.select();
};

function newPresetId() {
  const existing = new Set([...document.querySelectorAll("#preset-rows .p-id")]
    .map((input) => input.value.trim()));
  for (;;) {
    const bytes = crypto.getRandomValues(new Uint8Array(4));
    const id = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
    if (!existing.has(id)) return id;
  }
}

function selectedPresetCard() {
  return $("preset-rows").querySelector(".preset-card:not([hidden])");
}
function moveSelectedPreset(direction) {
  const cards = [...$("preset-rows").querySelectorAll(".preset-card")];
  const card = selectedPresetCard();
  if (!card) return;
  const index = cards.indexOf(card);
  const target = index + direction;
  if (target < 0 || target >= cards.length) return;
  if (direction < 0) cards[target].before(card);
  else cards[target].after(card);
  refreshPresetTabs();
  card.scrollIntoView({ block: "nearest" });
}
$("preset-move-up").onclick = () => moveSelectedPreset(-1);
$("preset-move-down").onclick = () => moveSelectedPreset(1);
$("preset-default").onclick = () => {
  const card = selectedPresetCard();
  if (!card) return;
  const id = card.querySelector(".p-id").value.trim();
  const kind = card.querySelector(".p-type").value;
  defaultPresetIds[kind] = id;
  refreshPresetTabs();
};
$("preset-copy").onclick = () => {
  const card = selectedPresetCard();
  if (!card) return;
  const id = card.querySelector(".p-id").value.trim();
  const source = presetFromCard(card);
  source.label = (source.label || id) + " (copy)";
  const copyCard = buildPresetRow(newPresetId(), source);
  $("preset-rows").append(copyCard);
  selectPresetCard(copyCard);
  copyCard.scrollIntoView({ block: "nearest" });
};
$("preset-delete").onclick = async () => {
  const cards = [...$("preset-rows").querySelectorAll(".preset-card")];
  const targets = cards.filter((card) =>
    selectedPresetIds.has(card.querySelector(".p-id").value.trim()));
  if (!targets.length) {
    const active = selectedPresetCard();
    if (active) targets.push(active);
  }
  if (!targets.length) return;
  const multiple = targets.length > 1;
  const label = targets[0].querySelector(".p-label").value.trim() ||
    targets[0].querySelector(".p-id").value.trim();
  const ok = await askConfirm({
    title: multiple ? "Delete presets" : "Delete preset",
    message: multiple
      ? "Delete " + targets.length + " selected presets? Save presets to apply the change."
      : 'Delete preset "' + label + '"? Save presets to apply the change.',
    confirmLabel: multiple ? "Delete " + targets.length + " presets" : "Delete preset",
    danger: true,
  });
  if (!ok) return;
  for (const card of targets) card.remove();
  const remaining = [...$("preset-rows").querySelectorAll(".preset-card")];
  if (!remaining.length) {
    selectedPresetIds.clear();
    refreshPresetTabs();
    return;
  }
  const active = remaining.find((card) => !card.hidden);
  if (active) {
    refreshPresetTabs();
  } else {
    selectedPresetIds.clear();
    selectPresetCard(remaining[0]);
  }
};

$("preset-add").onclick = () => {
  const id = newPresetId();
  const card = buildPresetRow(id, {
    label: "New preset",
    format: "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
    merge_output_format: "mp4",
    subfolder: "",
    args: [],
  });
  $("preset-rows").append(card);
  selectPresetCard(card);
  $("preset-rows").scrollTop = 0;
};

async function saveModalSettings(statusId, payload, modal) {
  const status = $(statusId);
  try {
    const response = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || result.statusText);
    const authWasEnabled = Boolean(savedSettings && savedSettings.auth && savedSettings.auth.enabled);
    const authJustEnabled = !authWasEnabled && Boolean(result.auth && result.auth.enabled);
    const rotated = Boolean(payload && payload.auth && payload.auth.rotate_session_secret);
    applySettingsToUI(result);
    status.textContent = "";
    closeModal(modal);
    if (authJustEnabled || rotated) {
      window.location.href = "/auth/login?next=" + encodeURIComponent("/");
      return;
    }
    statusEl.textContent = "Saved.";
    statusEl.className = "hint done";
    refresh();
  } catch (error) {
    status.textContent = "Error: " + error.message;
    status.className = "hint error";
  }
}

$("presets-save").onclick = () => {
  try {
    saveModalSettings("presets-status", collectPresets(), presetsModal);
  } catch (error) {
    $("presets-status").textContent = "Error: " + error.message;
    $("presets-status").className = "hint error";
  }
};

$("auth-token-generate").onclick = () => {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  $("auth-api-token").value = btoa(binary)
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
};
$("auth-token-copy").onclick = async () => {
  const value = $("auth-api-token").value.trim();
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
    $("settings-status").textContent = "API token copied.";
    $("settings-status").className = "hint done";
  } catch (error) {
    $("auth-api-token").select();
  }
};

$("settings-save").onclick = () => {
  try {
    saveModalSettings("settings-status", collectGeneralSettings(), settingsModal);
  } catch (error) {
    $("settings-status").textContent = "Error: " + error.message;
    $("settings-status").className = "hint error";
  }
};

const pickFilterHelpContent = document.createElement("div");
pickFilterHelpContent.innerHTML = [
  "<p>Filter titles and URLs across all pages.</p>",
  "<ul>",
  "<li><code>beach sunset</code> — both terms must match (AND)</li>",
  "<li><code>\"ocean sunset\"</code> — exact phrase in this order (quote it)</li>",
  "<li><code>beach -trailer</code> — match beach, exclude trailer</li>",
  "<li><code>beach | sunset</code> — either term matches (OR)</li>",
  "<li><code>\"ocean sunset\" -trailer | beach -short</code> — combine phrase, groups and exclusions</li>",
  "</ul>",
  "<p>Prefix a term with <code>-</code> or <code>!</code> to exclude it. Use double quotes for literal phrases with spaces. Matching is case-insensitive.</p>",
].join("");
attachHelp($("pick-filter-help"), pickFilterHelpContent);

$("pick-filter").addEventListener("input", onPickerFilterInput);

const params = new URLSearchParams(location.search);
const shareError = params.get("share_error");
if (shareError === "no-url") {
  statusEl.textContent = "No URL found in shared content.";
  statusEl.className = "hint error";
}
const given = params.get("url");
const givenPreset = params.get("preset");
const givenSubfolder = params.get("subfolder");
if (givenSubfolder !== null) subfolderInput.value = givenSubfolder;
if (given) {
  input.value = given;
  renderPresets();
  if (givenPreset && [...presetSelect.options].some((option) => option.value === givenPreset)) {
    presetSelect.value = givenPreset;
  }
  history.replaceState(null, "", location.pathname);
} else if (givenPreset) {
  renderPresets();
  if ([...presetSelect.options].some((option) => option.value === givenPreset)) {
    presetSelect.value = givenPreset;
  }
}
refresh();
setInterval(refresh, 1000);
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
