import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class AppScriptReviewFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "media_inbox" / "static" / "app.js").read_text()

    def test_query_params_only_prefill_form_without_posting(self):
        self.assertNotIn("submitUrl(given)", self.source)
        block = self.source.split('const given = params.get("url");', 1)[1]
        block = block.split("refresh();", 1)[0]
        self.assertIn("input.value = given;", block)
        self.assertIn("givenSubfolder", block)
        self.assertIn("presetSelect.value = givenPreset;", block)

    def test_logout_submits_post_form(self):
        self.assertIn('logoutForm.method = "POST";', self.source)
        self.assertIn('logoutForm.action = "/auth/logout";', self.source)
        self.assertNotIn('window.location.href = "/auth/logout";', self.source)

    def test_picker_async_flows_use_generation_guards(self):
        for token in (
            "function invalidatePickerAsync()",
            "function closePicker()",
            "let pickerContext = 0;",
            "let pickerListSeq = 0;",
            "let pickerAllSeq = 0;",
            "let pickerResolveSeq = 0;",
            "clearTimeout(pickerFilterTimer);",
            "requestedUrl !== pickerUrl",
            "pickerAllData = { ...result, url: requestedUrl };",
            "if (!state || picker.hidden || pickerSingle) return;",
            '$("pick-clear").onclick = closePicker;',
        ):
            self.assertIn(token, self.source)
        self.assertNotIn('$("pick-clear").onclick = () => { picker.hidden = true; };', self.source)

    def test_queue_refresh_uses_sequence_guard(self):
        self.assertIn("let refreshSeq = 0;", self.source)
        block = self.source.split("async function refresh()", 1)[1]
        block = block.split("let currentBases", 1)[0]
        self.assertIn("const seq = ++refreshSeq;", block)
        self.assertGreaterEqual(block.count("if (seq !== refreshSeq) return;"), 2)
        self.assertIn("if (seq === refreshSeq) {", block)


class ServiceWorkerReviewFixTests(unittest.TestCase):
    def _run_service_worker_node(self, body):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        source = (ROOT / "media_inbox" / "static" / "sw.js").read_text()
        body_source = json.dumps(f"(async () => {{\n{body}\n}})()")
        wrapper = f"""
const vm = require("vm");
const cacheStores = new Map();
const calls = {{ fetch: 0, deleted: [] }};
const listeners = new Map();
function normalize(request) {{ return typeof request === "string" ? request : request.url; }}
function makeCache(name) {{
  if (!cacheStores.has(name)) cacheStores.set(name, new Map());
  const map = cacheStores.get(name);
  return {{
    async addAll(urls) {{
      for (const url of urls) map.set(normalize(url), {{ ok: true, url: String(url), clone() {{ return this; }} }});
    }},
    async put(request, response) {{ map.set(normalize(request), response); }},
    async match(request) {{ return map.get(normalize(request)); }},
  }};
}}
const caches = {{
  async open(name) {{ return makeCache(name); }},
  async keys() {{ return [...cacheStores.keys()]; }},
  async delete(name) {{ calls.deleted.push(name); return cacheStores.delete(name); }},
  async match(request) {{
    for (const map of cacheStores.values()) {{
      if (map.has(normalize(request))) return map.get(normalize(request));
    }}
    return undefined;
  }},
}};
const context = {{
  console,
  URL,
  Promise,
  caches,
  location: {{ origin: "http://inbox.test" }},
  fetch: async () => {{
    calls.fetch += 1;
    throw new Error("offline");
  }},
  self: {{ addEventListener(type, fn) {{ listeners.set(type, fn); }} }},
  __helpers: {{ listeners, calls, cacheStores }},
}};
context.globalThis = context;
vm.createContext(context);
vm.runInContext({json.dumps(source)}, context);
const runTest = vm.runInContext({body_source}, context);
Promise.resolve(runTest).then((result) => {{
  process.stdout.write(JSON.stringify(result));
}}).catch((error) => {{
  console.error(error && error.stack || String(error));
  process.exit(1);
}});
"""
        proc = subprocess.run(
            [node, "-"],
            input=wrapper,
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if proc.returncode != 0:
            self.fail(f"node service worker test failed:\n{proc.stdout}\n{proc.stderr}")
        return json.loads(proc.stdout)

    def test_service_worker_never_caches_or_redirects_auth_routes(self):
        result = self._run_service_worker_node("""
const calls = __helpers.calls;
const listeners = __helpers.listeners;
function dispatch(request) {
  const event = {
    request,
    responded: undefined,
    waited: undefined,
    respondWith(promise) { this.responded = promise; },
    waitUntil(promise) { this.waited = promise; },
  };
  listeners.get("fetch")(event);
  return event;
}
const fetchBefore = calls.fetch;
const root = dispatch({ method: "GET", url: "http://inbox.test/" });
const fetchAfterRoot = calls.fetch;

const cache = await caches.open("user-cache");
await cache.put("http://inbox.test/app.css", { ok: true, url: "http://inbox.test/app.css" });
const offline = dispatch({ method: "GET", url: "http://inbox.test/app.css" });
const offlineResponse = await offline.responded;

const logout = dispatch({ method: "POST", url: "http://inbox.test/auth/logout" });
await logout.waited;
const keysAfterLogout = await caches.keys();

const second = await caches.open("other-cache");
await second.put("http://inbox.test/app.js", { ok: true });
const login = dispatch({ method: "GET", url: "http://inbox.test/auth/login" });
await login.waited;
const keysAfterLogin = await caches.keys();

return {
  rootResponded: Boolean(root.responded),
  rootFetched: fetchAfterRoot !== fetchBefore,
  offlineOk: Boolean(offlineResponse && offlineResponse.ok),
  logoutResponded: Boolean(logout.responded),
  keysAfterLogout,
  keysAfterLogin,
  deleted: calls.deleted,
};
""")
        self.assertFalse(result["rootResponded"])
        self.assertFalse(result["rootFetched"])
        self.assertTrue(result["offlineOk"])
        self.assertFalse(result["logoutResponded"])
        self.assertEqual(result["keysAfterLogout"], [])
        self.assertEqual(result["keysAfterLogin"], [])
        self.assertGreaterEqual(len(result["deleted"]), 2)


class ExtensionReviewFixTests(unittest.TestCase):
    def test_firefox_min_version_matches_optional_host_permissions(self):
        manifest = json.loads(
            (ROOT / "browser_extension" / "firefox" / "manifest.json").read_text()
        )
        gecko = manifest["browser_specific_settings"]["gecko"]
        self.assertEqual(gecko["strict_min_version"], "128.0")
        self.assertEqual(manifest["optional_host_permissions"], ["http://*/*", "https://*/*"])

    def test_popup_chrome_firefox_copies_stay_identical(self):
        chrome = (ROOT / "browser_extension" / "chrome" / "popup.js").read_bytes()
        firefox = (ROOT / "browser_extension" / "firefox" / "popup.js").read_bytes()
        self.assertEqual(chrome, firefox)

    def _run_popup_node(self, body):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        source = (ROOT / "browser_extension" / "chrome" / "popup.js").read_text()
        source = source.replace(
            'init().catch((error) => setStatus("Extension error: " + error.message, "error"));',
            "",
        )
        body_source = json.dumps(f"(async () => {{\n{body}\n}})()")
        wrapper = f"""
const vm = require("vm");
const elements = new Map();
function makeElement(tag, id) {{
  return {{
    tagName: (tag || "DIV").toUpperCase(),
    id: id || "",
    textContent: "",
    className: "",
    hidden: false,
    value: "",
    title: "",
    children: [],
    options: [],
    replaceChildren(...nodes) {{
      this.children = nodes;
      this.options = [];
      syncSelect(this);
    }},
    append(...nodes) {{
      this.children.push(...nodes);
      syncSelect(this);
    }},
    addEventListener() {{}},
    setAttribute() {{}},
    focus() {{}},
    select() {{}},
  }};
}}
function syncSelect(el) {{
  if (el.tagName !== "SELECT") return;
  const options = [];
  for (const node of el.children) {{
    if (node.tagName === "OPTION") options.push(node);
    else if (node.tagName === "OPTGROUP") {{
      for (const child of node.children) {{
        if (child.tagName === "OPTION") options.push(child);
      }}
    }}
  }}
  el.options = options;
}}
const state = {{ fetchCalls: [], fetchHandler: null, persisted: [] }};
const context = {{
  console,
  URL,
  Headers,
  AbortController,
  setTimeout,
  clearTimeout,
  document: {{
    getElementById(id) {{
      if (!elements.has(id)) {{
        elements.set(id, makeElement(id === "preset" ? "select" : "div", id));
      }}
      return elements.get(id);
    }},
    createElement(tag) {{ return makeElement(tag); }},
  }},
  chrome: {{
    storage: {{
      local: {{
        async get() {{ return {{}}; }},
        set(values) {{ state.persisted.push(values); }},
      }},
    }},
    permissions: {{
      async contains() {{ return true; }},
      async request() {{ return true; }},
    }},
  }},
  fetch: async (url) => {{
    state.fetchCalls.push(String(url));
    return state.fetchHandler(String(url));
  }},
  __helpers: {{ state, elements }},
}};
context.globalThis = context;
vm.createContext(context);
const source = {json.dumps(source)};
vm.runInContext(source, context);
const runTest = vm.runInContext({body_source}, context);
"""
        wrapper += (
            "Promise.resolve(runTest).then((result) => {"
            "process.stdout.write(JSON.stringify(result));"
            "}).catch((error) => {"
            "console.error(error && error.stack || String(error));"
            "process.exit(1);"
            "});\n"
        )
        proc = subprocess.run(
            [node, "-"],
            input=wrapper,
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if proc.returncode != 0:
            self.fail(f"node popup test failed:\n{proc.stdout}\n{proc.stderr}")
        return json.loads(proc.stdout)

    def test_origin_pattern_omits_port_and_preserves_ipv6(self):
        result = self._run_popup_node("""
const __state = __helpers.state;
return {
  ipv4: originPattern("http://127.0.0.1:8787"),
  ipv6: originPattern("http://[::1]:8787/base/"),
  https: originPattern("https://Example.com:443/"),
  ftp: originPattern("ftp://example.com"),
};
""")
        self.assertEqual(result["ipv4"], "http://127.0.0.1/*")
        self.assertEqual(result["ipv6"], "http://[::1]/*")
        self.assertEqual(result["https"], "https://example.com/*")
        self.assertEqual(result["ftp"], "")

    def test_popup_retries_after_initial_failure_and_uses_cached_sites(self):
        result = self._run_popup_node("""
const __state = __helpers.state;
let online = false;
function jsonResponse(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "Error",
    text: async () => JSON.stringify(data),
  };
}
__state.fetchHandler = async (url) => {
  if (!online) throw new Error("offline");
  if (url.endsWith("/api/settings")) {
    return jsonResponse(200, {
      version: "1.0.10",
      bases: { default: { label: "Downloads" } },
      output_base: "default",
      output_path: "",
      presets: { video: { label: "Video", kind: "video" } },
    });
  }
  if (url.endsWith("/api/sites")) {
    return jsonResponse(200, [{ id: "cached", patterns: ["example\\\\.com"], preset_group: "gallery" }]);
  }
  if (url.includes("/api/jobs")) {
    return jsonResponse(200, {
      active: [], history: [], active_total: 0, history_total: 0,
      active_running: 0, active_queued: 0, active_paused: 0,
      active_page: 1, active_pages: 1, active_total: 0,
      history_page: 1, history_pages: 1,
    });
  }
  throw new Error("unexpected " + url);
};
serverUrl = "http://127.0.0.1:8787";
sitePatterns = [{ id: "stored", patterns: ["stored\\\\.com"], preset_group: "video" }];
await refreshAll(true);
const afterFailure = {
  settings: settingsData,
  presetOptions: document.getElementById("preset").options.length,
};
online = true;
await poll();
const presetEl = document.getElementById("preset");
const afterRecovery = {
  connected: settingsData !== null,
  presetValues: presetEl.options.map((option) => option.value),
  siteIds: sitePatterns.map((site) => site.id),
  serverState: document.getElementById("server-state-text").textContent,
  statusText: document.getElementById("status").textContent,
  storedSites: __state.persisted.some((entry) => Array.isArray(entry.sites)),
};
return { afterFailure, afterRecovery };
""")
        self.assertIsNone(result["afterFailure"]["settings"])
        self.assertTrue(result["afterRecovery"]["connected"])
        self.assertIn("video", result["afterRecovery"]["presetValues"])
        self.assertEqual(result["afterRecovery"]["siteIds"], ["cached"])
        self.assertEqual(result["afterRecovery"]["serverState"], "Connected")
        self.assertEqual(result["afterRecovery"]["statusText"], "")
        self.assertTrue(result["afterRecovery"]["storedSites"])

        cached_result = self._run_popup_node("""
const __state = __helpers.state;
function jsonResponse(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "Error",
    text: async () => JSON.stringify(data),
  };
}
__state.fetchHandler = async (url) => {
  if (url.endsWith("/api/settings")) {
    return jsonResponse(200, {
      version: "1.0.10",
      bases: { default: { label: "Downloads" } },
      output_base: "default",
      output_path: "",
      presets: { gallery: { label: "Gallery", kind: "gallery", image_format: "webp" } },
    });
  }
  if (url.endsWith("/api/sites")) throw new Error("sites unavailable");
  throw new Error("unexpected " + url);
};
serverUrl = "http://127.0.0.1:8787";
sitePatterns = [{ id: "stored", patterns: ["stored\\\\.com"], preset_group: "gallery" }];
const ok = await loadServerInfo(true);
return {
  ok,
  siteIds: sitePatterns.map((site) => site.id),
  presetValues: document.getElementById("preset").options.map((option) => option.value),
};
""")
        self.assertTrue(cached_result["ok"])
        self.assertEqual(cached_result["siteIds"], ["stored"])
        self.assertIn("gallery", cached_result["presetValues"])


class PackagingAndInstallScriptTests(unittest.TestCase):
    def test_wheel_contains_plugin_and_runtime_dependencies(self):
        if (
            importlib.util.find_spec("setuptools") is None
            or importlib.util.find_spec("wheel") is None
        ):
            self.skipTest("setuptools and wheel are required to build the wheel test")
        import setuptools.build_meta as build_meta

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            project = tmp_path / "project"
            project.mkdir()
            shutil.copy2(ROOT / "pyproject.toml", project / "pyproject.toml")
            shutil.copy2(ROOT / "README.md", project / "README.md")
            shutil.copytree(ROOT / "media_inbox", project / "media_inbox")
            shutil.copytree(ROOT / "yt_dlp_plugins", project / "yt_dlp_plugins")
            dist = tmp_path / "dist"
            dist.mkdir()
            old_cwd = os.getcwd()
            os.chdir(project)
            try:
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    wheel_name = build_meta.build_wheel(str(dist))
            finally:
                os.chdir(old_cwd)
            wheel_path = dist / wheel_name
            with zipfile.ZipFile(wheel_path) as archive:
                names = archive.namelist()
                self.assertIn("yt_dlp_plugins/postprocessor/clean_names.py", names)
                self.assertIn("media_inbox/static/app.js", names)
                metadata_name = next(name for name in names if name.endswith(".dist-info/METADATA"))
                metadata = archive.read(metadata_name).decode()
            requires = [line for line in metadata.splitlines() if line.startswith("Requires-Dist:")]
            self.assertTrue(any("yt-dlp" in line and "curl-cffi" in line for line in requires))
            self.assertTrue(
                any(line.lower().startswith("requires-dist: pillow") for line in requires)
            )

    def _load_update_extension_module(self):
        path = ROOT / "scripts" / "update_extension.py"
        spec = importlib.util.spec_from_file_location("update_extension_under_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _extension_zip(self, browser, filename, content):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr(f"{browser}/{filename}", content)
        return payload.getvalue()

    def test_update_extension_replaces_existing_directory(self):
        module = self._load_update_extension_module()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            target = dest / "chrome"
            target.mkdir()
            (target / "old.txt").write_text("old")
            payload = self._extension_zip("chrome", "new.txt", "new")

            class FakeResponse(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            with (
                mock.patch.object(
                    sys, "argv", ["update_extension.py", "chrome", "--dest", str(dest)]
                ),
                mock.patch.object(
                    module.urllib.request, "urlopen", return_value=FakeResponse(payload)
                ),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(module.main(), 0)
            self.assertEqual((target / "new.txt").read_text(), "new")
            self.assertFalse((target / "old.txt").exists())
            leftovers = [entry.name for entry in dest.iterdir() if entry.name.startswith(".")]
            self.assertEqual(leftovers, [])

    def test_update_extension_rolls_back_when_swap_fails(self):
        module = self._load_update_extension_module()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            target = dest / "chrome"
            target.mkdir()
            (target / "old.txt").write_text("old")
            payload = self._extension_zip("chrome", "new.txt", "new")

            class FakeResponse(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            real_replace = os.replace
            calls = []

            def failing_replace(src, dst):
                calls.append((src, dst))
                if len(calls) == 2:
                    raise OSError("simulated swap failure")
                return real_replace(src, dst)

            with (
                mock.patch.object(
                    sys, "argv", ["update_extension.py", "chrome", "--dest", str(dest)]
                ),
                mock.patch.object(
                    module.urllib.request, "urlopen", return_value=FakeResponse(payload)
                ),
                mock.patch.object(module.os, "replace", side_effect=failing_replace),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(OSError),
            ):
                module.main()
            self.assertEqual((target / "old.txt").read_text(), "old")
            self.assertFalse((target / "new.txt").exists())
            leftovers = [entry.name for entry in dest.iterdir() if entry.name.startswith(".")]
            self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
