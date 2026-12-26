import json
import stat
import tempfile
import unittest
from pathlib import Path

from media_inbox import __version__
from media_inbox.config import (
    CONFIG_VERSION,
    PRESETS_SCHEMA_VERSION,
    default_config,
    default_presets,
    load_config,
    normalize_subfolder,
    write_kodi_nfo,
)
from yt_dlp_plugins.postprocessor.clean_names import clean_name


class ConfigTests(unittest.TestCase):
    def test_defaults_include_presets_and_flags(self):
        cfg = default_config()
        self.assertEqual(
            cfg["default_presets"],
            {"video": "video", "audio": "audio", "gallery": "gallery"},
        )
        self.assertEqual(set(cfg["presets"]), {"video", "audio", "gallery"})
        self.assertEqual(cfg["presets"]["gallery"]["kind"], "gallery")
        self.assertEqual(cfg["presets"]["gallery"]["image_format"], "webp")
        self.assertTrue(cfg["clean_names"])
        self.assertTrue(cfg["detect_lists"])
        self.assertEqual(cfg["page_size"], 10)
        self.assertEqual(cfg["jobs_page_size"], 10)
        self.assertEqual(cfg["parallel_jobs"], 5)
        self.assertEqual(cfg["config_version"], CONFIG_VERSION)
        self.assertEqual(default_presets()["audio"]["audio_format"], "mp3")

    def test_load_config_migrates_old_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "media"
            output_dir.mkdir()
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "output_dir": str(output_dir),
                        "yt_dlp_format": "bestvideo+bestaudio",
                    }
                )
            )
            cfg = load_config(path)
            self.assertEqual(cfg["default_presets"]["video"], "video")
            self.assertEqual(cfg["presets"]["video"]["format"], "bestvideo+bestaudio")
            self.assertEqual(cfg["presets"]["video"]["merge_output_format"], "mp4")
            self.assertIn(cfg["output_base"], cfg["bases"])
            base_path = Path(cfg["bases"][cfg["output_base"]]["path"])
            self.assertEqual(base_path / cfg["output_path"], output_dir.resolve())
            self.assertEqual(cfg["config_version"], CONFIG_VERSION)
            self.assertNotIn("output_dir", cfg)
            self.assertNotIn("browse_root", cfg)
            saved_config = json.loads(path.read_text())
            self.assertNotIn("presets", saved_config)
            self.assertNotIn("default_preset", saved_config)
            self.assertNotIn("output_dir", saved_config)
            saved_presets = json.loads((Path(tmp) / "presets.json").read_text())
            self.assertEqual(saved_presets["schema_version"], PRESETS_SCHEMA_VERSION)
            self.assertEqual(
                saved_presets["default_presets"],
                {"video": "video", "audio": "audio", "gallery": "gallery"},
            )
            self.assertIn("video", saved_presets["presets"])

    def test_load_config_moves_inline_presets_to_presets_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "bases": {"default": {"label": "Downloads", "path": tmp}},
                        "output_base": "default",
                        "output_path": "",
                        "config_version": CONFIG_VERSION,
                        "default_preset": "audio",
                        "presets": {
                            "audio": {
                                "label": "Audio (Auto)",
                                "format": "bestaudio/best",
                                "audio_format": "mp3",
                                "audio_quality": "192",
                                "subfolder": "Auto",
                            }
                        },
                    }
                )
            )
            cfg = load_config(path)
            self.assertEqual(cfg["default_presets"]["audio"], "audio")
            self.assertEqual(cfg["presets"]["audio"]["label"], "Audio (Auto)")
            self.assertEqual(cfg["presets"]["audio"]["kind"], "audio")
            self.assertIn("gallery", {p["kind"] for p in cfg["presets"].values()})
            saved_config = json.loads(path.read_text())
            self.assertNotIn("presets", saved_config)
            self.assertNotIn("default_preset", saved_config)
            saved_presets = json.loads((Path(tmp) / "presets.json").read_text())
            self.assertIn("audio", saved_presets["presets"])
            self.assertEqual(saved_presets["presets"]["audio"]["kind"], "audio")
            self.assertEqual(saved_presets["default_presets"]["audio"], "audio")
            self.assertIn("gallery", saved_presets["default_presets"])

    def test_load_config_migrates_presets_schema_v1(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            base.mkdir()
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "bases": {"default": {"label": "Downloads", "path": str(base)}},
                        "output_base": "default",
                        "output_path": "",
                        "config_version": CONFIG_VERSION,
                    }
                )
            )
            (Path(tmp) / "presets.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "default_preset": "audio",
                        "presets": {
                            "video": {
                                "label": "Video",
                                "format": "best",
                            },
                            "audio": {
                                "label": "Audio",
                                "format": "bestaudio/best",
                                "audio_format": "mp3",
                            },
                        },
                    }
                )
            )
            cfg = load_config(path)
            self.assertEqual(cfg["presets"]["video"]["kind"], "video")
            self.assertEqual(cfg["presets"]["audio"]["kind"], "audio")
            gallery_id = cfg["default_presets"]["gallery"]
            self.assertEqual(cfg["presets"][gallery_id]["kind"], "gallery")
            self.assertEqual(cfg["presets"][gallery_id]["image_format"], "webp")
            self.assertEqual(cfg["default_presets"]["video"], "video")
            self.assertEqual(cfg["default_presets"]["audio"], "audio")
            saved = json.loads((Path(tmp) / "presets.json").read_text())
            self.assertEqual(saved["schema_version"], PRESETS_SCHEMA_VERSION)
            self.assertEqual(saved["default_presets"]["audio"], "audio")
            self.assertEqual(saved["presets"][gallery_id]["kind"], "gallery")
            self.assertNotIn("default_preset", saved)

    def test_load_config_validates_and_prepares_optional_auth(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            base.mkdir()
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "bases": {"default": {"label": "Downloads", "path": str(base)}},
                        "output_base": "default",
                        "output_path": "",
                        "config_version": CONFIG_VERSION,
                        "auth": {
                            "enabled": True,
                            "public_url": "https://media-inbox.example.test/",
                            "oidc_issuer": "https://auth.example.test/application/o/media-inbox/",
                            "oidc_client_id": "client",
                            "oidc_client_secret": "secret",
                        },
                    }
                )
            )
            cfg = load_config(path)
            self.assertTrue(cfg["auth"]["enabled"])
            self.assertTrue(cfg["auth"]["session_secret"])
            self.assertTrue(cfg["auth"]["api_token"])
            self.assertEqual(cfg["auth"]["public_url"], "https://media-inbox.example.test")
            saved = json.loads(path.read_text())
            self.assertEqual(saved["auth"]["session_secret"], cfg["auth"]["session_secret"])
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "bases": {"default": {"label": "Downloads", "path": tmp}},
                        "output_base": "default",
                        "output_path": "",
                        "config_version": CONFIG_VERSION,
                        "auth": {"enabled": True},
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "missing config fields"):
                load_config(path)

    def test_load_config_rejects_newer_presets_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps(default_config()))
            (Path(tmp) / "presets.json").write_text(
                json.dumps({"schema_version": PRESETS_SCHEMA_VERSION + 1, "presets": {}})
            )
            with self.assertRaisesRegex(ValueError, "newer Media Inbox version"):
                load_config(path)

    def test_load_config_rejects_newer_config_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"config_version": CONFIG_VERSION + 1}))
            with self.assertRaisesRegex(ValueError, "newer Media Inbox version"):
                load_config(path)

    def test_clean_names_dos_safe_and_long(self):
        self.assertEqual(clean_name("Clip [mavar5e] title"), "Clip mavar5e title")
        self.assertEqual(clean_name("A/B: C?"), "A B C")
        self.assertEqual(clean_name("  What's up? ...  "), "Whats up")
        self.assertEqual(clean_name("CON"), "CON_")
        self.assertEqual(clean_name("aux.txt"), "aux_.txt")
        self.assertEqual(clean_name("Auml: äöü ß & more"), "Auml äöü ß more")
        long_title = "Clean " * 40
        cleaned_long = clean_name(long_title)
        self.assertLessEqual(len(cleaned_long), 150)
        self.assertGreater(len(cleaned_long), 140)
        self.assertTrue(cleaned_long.startswith("Clean Clean"))

    def test_clean_names_are_utf8_byte_safe_and_keep_extension(self):
        cleaned = clean_name("漢" * 200)
        self.assertTrue(cleaned)
        self.assertLessEqual(len(cleaned.encode("utf-8")), 255)
        self.assertTrue(cleaned.startswith("漢"))
        with_extension = clean_name("漢" * 200 + ".mp4")
        self.assertLessEqual(len(with_extension.encode("utf-8")), 255)
        self.assertTrue(with_extension.endswith(".mp4"))
        self.assertGreater(len(with_extension[:-4]), 0)

    def test_sxypix_sanitize_uses_clean_name(self):
        from media_inbox.sites.sxypix_dl import sanitize

        self.assertEqual(sanitize("Gallery [HD]: Part 1?"), "Gallery HD Part 1")
        self.assertEqual(sanitize("CON"), "CON_")
        self.assertEqual(sanitize("???"), "gallery")
        self.assertGreater(len(sanitize("x" * 200)), 100)

    def test_normalize_subfolder(self):
        self.assertEqual(normalize_subfolder(""), "")
        self.assertEqual(normalize_subfolder("Auto/Clips"), "Auto/Clips")
        self.assertEqual(normalize_subfolder("/Auto//Clips/"), "Auto/Clips")
        self.assertEqual(normalize_subfolder("Auto: Clips/[HD]"), "Auto Clips/HD")
        self.assertEqual(normalize_subfolder("CON"), "CON_")
        with self.assertRaises(ValueError):
            normalize_subfolder("../outside")
        with self.assertRaises(ValueError):
            normalize_subfolder("a/../b")
        with self.assertRaisesRegex(ValueError, "Invalid folder name"):
            normalize_subfolder("???")
        self.assertEqual(normalize_subfolder(None), "")
        for bad in (123, ["Auto"], {"path": "Auto"}):
            with self.assertRaises(ValueError):
                normalize_subfolder(bad)

    def test_load_config_fails_loud_on_invalid_paths_and_bases(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            base.mkdir()
            path = Path(tmp) / "config.json"

            def write_config(overrides):
                data = {
                    "bases": {"default": {"label": "Downloads", "path": str(base)}},
                    "output_base": "default",
                    "output_path": "",
                    "config_version": CONFIG_VERSION,
                }
                data.update(overrides)
                path.write_text(json.dumps(data))
                return path

            with self.assertRaises(ValueError):
                load_config(write_config({"output_path": "../outside"}))
            with self.assertRaisesRegex(ValueError, "Unknown default base folder"):
                load_config(write_config({"output_base": "missing"}))
            cfg = load_config(write_config({"output_path": 123}))
            self.assertEqual(cfg["output_path"], "")

            presets_path = Path(tmp) / "presets.json"
            presets_path.write_text(
                json.dumps(
                    {
                        "schema_version": PRESETS_SCHEMA_VERSION,
                        "default_presets": {"video": "v"},
                        "presets": {
                            "v": {
                                "label": "V",
                                "kind": "video",
                                "format": "best",
                                "base": "missing",
                            }
                        },
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "unknown base folder"):
                load_config(write_config({"output_path": ""}))

            presets_path.write_text(
                json.dumps(
                    {
                        "schema_version": PRESETS_SCHEMA_VERSION,
                        "default_presets": {"video": "v"},
                        "presets": {
                            "v": {
                                "label": "V",
                                "kind": "video",
                                "format": "best",
                                "base": "default",
                                "path": "../escape",
                            }
                        },
                    }
                )
            )
            with self.assertRaises(ValueError):
                load_config(write_config({"output_path": ""}))

            presets_path.write_text(
                json.dumps(
                    {
                        "schema_version": PRESETS_SCHEMA_VERSION,
                        "default_presets": {"video": "v"},
                        "presets": {
                            "v": {
                                "label": "V",
                                "kind": "video",
                                "format": "best",
                                "base": "default",
                                "path": 123,
                                "subfolder": ["bad"],
                            }
                        },
                    }
                )
            )
            cfg = load_config(write_config({"output_path": ""}))
            self.assertEqual(cfg["presets"]["v"]["path"], "")
            self.assertNotIn("subfolder", cfg["presets"]["v"])

    def test_load_config_rejects_invalid_base_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            base.mkdir()
            path = Path(tmp) / "config.json"

            def write_config(bases):
                path.write_text(
                    json.dumps(
                        {
                            "bases": bases,
                            "output_base": "default",
                            "output_path": "",
                            "config_version": CONFIG_VERSION,
                        }
                    )
                )
                return path

            with self.assertRaisesRegex(ValueError, "string path"):
                load_config(write_config({"default": {"label": "D", "path": 123}}))
            with self.assertRaisesRegex(ValueError, "Invalid base folder id"):
                load_config(write_config({"bad id": {"label": "D", "path": str(base)}}))
            with self.assertRaisesRegex(ValueError, "JSON object"):
                load_config(write_config([]))
            with self.assertRaisesRegex(ValueError, "valid base folder"):
                load_config(write_config({}))

    def test_load_config_normalizes_preset_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            base.mkdir()
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "bases": {"default": {"label": "Downloads", "path": str(base)}},
                        "output_base": "default",
                        "output_path": "",
                        "config_version": CONFIG_VERSION,
                    }
                )
            )
            (Path(tmp) / "presets.json").write_text(
                json.dumps(
                    {
                        "schema_version": PRESETS_SCHEMA_VERSION,
                        "default_presets": {"video": "v", "audio": "a"},
                        "presets": {
                            "v": {
                                "label": "V",
                                "kind": "video",
                                "format": "best",
                                "args": "--no-mtime\n\n  --embed-metadata  ",
                            },
                            "a": {
                                "label": "A",
                                "kind": "audio",
                                "format": "bestaudio/best",
                                "args": 123,
                            },
                            "l": {
                                "label": "L",
                                "kind": "video",
                                "format": "best",
                                "args": [1, "--x"],
                            },
                        },
                    }
                )
            )
            cfg = load_config(path)
            self.assertEqual(cfg["presets"]["v"]["args"], ["--no-mtime", "--embed-metadata"])
            self.assertEqual(cfg["presets"]["a"]["args"], [])
            self.assertEqual(cfg["presets"]["l"]["args"], ["1", "--x"])

    def test_write_kodi_nfo(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "gallery.nfo"
            write_kodi_nfo(
                target,
                title="A & B",
                date="2026-01-02",
                studio="Studio",
                tags=["Tag1"],
                website="https://example.test",
                uniqueid="abc",
            )
            text = target.read_text()
            self.assertIn("<title>A &amp; B</title>", text)
            self.assertIn("<premiered>2026-01-02</premiered>", text)
            self.assertIn("<tag>Tag1</tag>", text)
            self.assertIn('<uniqueid type="media-inbox" default="true">abc</uniqueid>', text)

    def test_invalid_page_sizes_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "output_dir": tmp,
                        "page_size": 33,
                        "jobs_page_size": -5,
                    }
                )
            )
            cfg = load_config(path)
            self.assertEqual(cfg["page_size"], 10)
            self.assertEqual(cfg["jobs_page_size"], 10)

    def test_valid_page_sizes_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "output_dir": tmp,
                        "page_size": 25,
                        "jobs_page_size": 0,
                    }
                )
            )
            cfg = load_config(path)
            self.assertEqual(cfg["page_size"], 25)
            self.assertEqual(cfg["jobs_page_size"], 0)

    def test_extension_manifests(self):
        root = Path(__file__).resolve().parent.parent / "browser_extension"
        for browser in ("chrome", "firefox"):
            manifest = json.loads((root / browser / "manifest.json").read_text())
            self.assertEqual(manifest["manifest_version"], 3)
            self.assertEqual(manifest["version"], __version__)
            self.assertEqual(manifest["action"]["default_popup"], "popup.html")
            self.assertTrue((root / browser / "popup.html").is_file())
            self.assertTrue((root / browser / "popup.css").is_file())
            for icon in manifest["icons"].values():
                self.assertTrue((root / browser / icon).is_file())
            popup_html = (root / browser / "popup.html").read_text()
            for element_id in ("config-modal", "config-server", "config-token", "queue-list"):
                self.assertIn(f'id="{element_id}"', popup_html)
            popup_js = (root / browser / "popup.js").read_text()
            self.assertIn("globalThis.browser || globalThis.chrome", popup_js)
            self.assertIn("/api/jobs", popup_js)
            self.assertIn("/api/resolve", popup_js)
            self.assertIn("/api/sites", popup_js)
            self.assertIn("Authorization", popup_js)
            self.assertIn("permissions.request", popup_js)
            self.assertNotIn("host_permissions", manifest)
            self.assertEqual(manifest["optional_host_permissions"], ["http://*/*", "https://*/*"])
            self.assertIn('params.set("subfolder"', popup_js)
            self.assertIn("clearSubfolder", popup_js)
            self.assertIn("Ask in picker", popup_js)
            self.assertIn("Send to Media Inbox", popup_html)
            self.assertNotIn("config-url", popup_html)
            self.assertNotIn("sxypix.com", popup_js)
        firefox = json.loads((root / "firefox" / "manifest.json").read_text())
        self.assertIn("gecko", firefox["browser_specific_settings"])
        chrome = json.loads((root / "chrome" / "manifest.json").read_text())
        self.assertNotIn("browser_specific_settings", chrome)
        for filename in ("popup.html", "popup.css", "popup.js"):
            self.assertEqual(
                (root / "chrome" / filename).read_text(),
                (root / "firefox" / filename).read_text(),
            )


if __name__ == "__main__":
    unittest.main()
