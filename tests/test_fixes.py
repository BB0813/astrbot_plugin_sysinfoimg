"""Regression tests for the sysinfoimg plugin.

Run with:  pytest -q
"""
import os
import re
import unittest

import main
import utils

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestAlertMessages(unittest.TestCase):
    def test_chinese_alert_is_not_corrupted(self):
        items = [{
            "key": "cpu", "label": "CPU", "value": 91.0, "threshold": 85,
            "value_display": "91%", "threshold_display": "85%",
            "comparison_symbol": "≥",
        }]
        text = main._format_alert_message(items, "zh")
        self.assertNotIn("?", text)
        self.assertIn("CPU", text)
        self.assertIn("91%", text)
        self.assertIn("85%", text)

    def test_english_alert_is_not_corrupted(self):
        items = [{
            "key": "cpu", "label": "CPU", "value": 91.0, "threshold": 85,
            "value_display": "91%", "threshold_display": "85%",
            "comparison_symbol": ">=",
        }]
        text = main._format_alert_message(items, "en")
        self.assertNotIn("?", text)
        self.assertIn("System alert", text)

    def test_recovery_messages(self):
        zh = main._format_recovery_message("zh")
        en = main._format_recovery_message("en")
        self.assertNotIn("?", zh)
        self.assertNotIn("?", en)

    def test_temperature_unit_is_degree_celsius(self):
        triggered = main._evaluate_alert_metrics(
            {"temperature": {"current_c": 91.0, "source": "x"}},
            {"locale": "en", "alert_temperature_c": 85},
        )
        self.assertEqual(len(triggered), 1)
        self.assertIn("°C", triggered[0]["value_display"])


class TestDiskAlert(unittest.TestCase):
    def test_partition_peak_keeps_mount_name(self):
        sysinfo = {
            "disk_total": {"percent": 40},
            "disk_info": [{"mount": "/data", "percent": 93}],
        }
        triggered = main._evaluate_alert_metrics(
            sysinfo, {"locale": "zh", "alert_disk_percent": 90}
        )
        self.assertEqual(len(triggered), 1)
        self.assertIn("/data", triggered[0]["label"])

    def test_aggregate_peak_is_labelled_overall(self):
        sysinfo = {
            "disk_total": {"percent": 95},
            "disk_info": [{"mount": "/data", "percent": 40}],
        }
        triggered = main._evaluate_alert_metrics(
            sysinfo, {"locale": "zh", "alert_disk_percent": 90}
        )
        self.assertEqual(len(triggered), 1)
        self.assertIn("总览", triggered[0]["label"])

    def test_no_false_positive_below_threshold(self):
        sysinfo = {
            "disk_total": {"percent": 10},
            "disk_info": [{"mount": "/data", "percent": 20}],
        }
        triggered = main._evaluate_alert_metrics(
            sysinfo, {"locale": "zh", "alert_disk_percent": 90}
        )
        self.assertEqual(triggered, [])


class TestUmoKey(unittest.TestCase):
    def test_no_collision_between_concatenations(self):
        a = main._build_umo_key({"session_id": "abc", "group_id": "def"})
        b = main._build_umo_key({"session_id": "ab", "group_id": "cdef"})
        self.assertNotEqual(a, b)

    def test_stable_for_same_input(self):
        a = main._build_umo_key({"session_id": "s1", "group_id": "g1"})
        b = main._build_umo_key({"session_id": "s1", "group_id": "g1"})
        self.assertEqual(a, b)


class TestCommandRegexes(unittest.TestCase):
    PATTERNS = {
        "系统状态": r"^[/!！\.]?(?:系统状态|系统状态面板)(?:\s+(.*))?$",
        "系统历史趋势": r"^[/!！\.]?(?:系统历史趋势|系统趋势)(?:\s+(.*))?$",
        "自动系统状态": r"^[/!！\.]?自动系统状态(?:\s+(.*))?$",
        "系统状态告警": r"^[/!！\.]?系统状态告警(?:\s+(.*))?$",
        "系统状态配置": r"^[/!！\.]?系统状态配置$",
        "系统磁盘列表": r"^[/!！\.]?系统磁盘列表$",
        "系统状态统计诊断": r"^[/!！\.]?系统状态统计诊断$",
        "系统主机诊断": r"^[/!！\.]?系统主机诊断$",
    }

    def test_arguments_are_captured(self):
        cases = [
            ("系统历史趋势 24", "系统历史趋势", "24"),
            ("系统状态告警 30", "系统状态告警", "30"),
            ("自动系统状态 60", "自动系统状态", "60"),
            ("/系统状态 我的标题", "系统状态", "我的标题"),
        ]
        for text, key, expected in cases:
            with self.subTest(text=text):
                m = re.match(self.PATTERNS[key], text)
                self.assertIsNotNone(m, f"did not match: {text}")
                self.assertEqual(m.group(1), expected)

    def test_plain_aliases_match(self):
        for key in ("系统状态配置", "系统磁盘列表", "系统状态统计诊断", "系统主机诊断"):
            with self.subTest(key=key):
                self.assertIsNotNone(re.match(self.PATTERNS[key], key))

    def test_decorators_in_source_are_consistent(self):
        with open(os.path.join(PLUGIN_DIR, "main.py"), encoding="utf-8") as fh:
            src = fh.read()
        found = re.findall(r'@filter\.regex\((r?"[^"]+")\)', src)
        self.assertEqual(len(found), 8)
        for pattern in found:
            self.assertNotIn("\\\\", pattern, f"double backslash in {pattern}")
            self.assertNotIn("\\/", pattern, f"escaped slash in {pattern}")


class TestFormatting(unittest.TestCase):
    def test_fmt_rate_scales_to_gb(self):
        self.assertEqual(utils.fmt_rate(2 * 1024 ** 3), "2.00 GB/s")
        self.assertEqual(utils.fmt_rate(512), "512 B/s")
        self.assertEqual(utils.fmt_rate(2 * 1024 ** 2), "2.0 MB/s")

    def test_fmt_bytes_scales_to_pb(self):
        self.assertEqual(utils.fmt_bytes(2 * 1024 ** 5), "2.0PB")


class TestBackground(unittest.TestCase):
    def test_resolve_background_caches_and_uses_valid_mime(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as fh:
            fh.write(b"\xff\xd8\xff\xe0fakejpegdata")
            path = fh.name
        try:
            bg, fit = utils.resolve_background("file", "", path, False, "cover")
            self.assertTrue(bg.startswith("data:image/jpeg;base64,"))
            self.assertEqual(fit, "cover")
            bg2, _ = utils.resolve_background("file", "", path, False, "cover")
            self.assertEqual(bg, bg2)
        finally:
            os.unlink(path)

    def test_mime_table_covers_common_types(self):
        self.assertEqual(utils._background_mime("jpg"), "image/jpeg")
        self.assertEqual(utils._background_mime("PNG"), "image/png")
        self.assertEqual(utils._background_mime("svg"), "image/svg+xml")


class TestMessageCatalog(unittest.TestCase):
    def test_both_locales_have_same_keys(self):
        self.assertEqual(set(utils.get_messages("zh")), set(utils.get_messages("en")))

    def test_unknown_locale_falls_back_to_english(self):
        self.assertEqual(utils.get_messages("fr"), utils.get_messages("en"))

    def test_no_corrupted_placeholders(self):
        for locale in ("zh", "en"):
            for key, value in utils.get_messages(locale).items():
                self.assertNotIn("????", value, f"{locale}.{key}")


class TestNoEncodingCorruption(unittest.TestCase):
    """Guard against the lossy-encoding regression that shipped in V2.8.1."""

    def test_source_files_have_no_replacement_runs(self):
        import glob
        for path in glob.glob(os.path.join(PLUGIN_DIR, "*.py")) + \
                glob.glob(os.path.join(PLUGIN_DIR, "*.json")):
            with open(path, encoding="utf-8") as fh:
                content = fh.read()
            with self.subTest(path=os.path.basename(path)):
                self.assertNotRegex(content, r"\?{4,}")
                self.assertNotIn("ç³»ç»", content)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestPluginLifecycle(unittest.TestCase):
    """The scheduler/history loops must not outlive the plugin instance."""

    def _make_plugin(self):
        from astrbot.api.star import Context

        class FakeContext(Context):
            def __init__(self):
                self.configs = {}

            def get_config(self, umo=None):
                return self.configs.get(umo, {})

            def get_all_stars(self):
                return []

        return main.ImgSysInfoPlugin(FakeContext(), {})

    def test_initialize_starts_and_terminate_stops_the_loops(self):
        import asyncio

        async def scenario():
            plugin = self._make_plugin()
            self.assertEqual(plugin._background_tasks, [])
            await plugin.initialize()
            self.assertEqual(len(plugin._background_tasks), 2)
            # Idempotent: a second initialize() must not spawn duplicates.
            await plugin.initialize()
            self.assertEqual(len(plugin._background_tasks), 2)

            await plugin.terminate()
            self.assertEqual(plugin._background_tasks, [])

        asyncio.run(scenario())

    def test_terminate_is_safe_without_initialize(self):
        import asyncio

        async def scenario():
            plugin = self._make_plugin()
            await plugin.terminate()

        asyncio.run(scenario())

    def test_initialize_without_a_running_loop_does_not_raise(self):
        plugin = self._make_plugin()
        # No running loop in a plain sync test: the helper must degrade quietly.
        plugin._start_background_tasks()
        self.assertEqual(plugin._background_tasks, [])


class TestRuntimeStateLocation(unittest.TestCase):
    """Runtime state must not be written into the plugin source tree."""

    def test_history_file_lives_in_the_data_dir(self):
        import history_store
        self.assertTrue(
            os.path.dirname(history_store.HISTORY_FILE).endswith(
                os.path.join("sysinfoimg")
            ) or os.path.basename(os.path.dirname(history_store.HISTORY_FILE)) == "data",
            history_store.HISTORY_FILE,
        )

    def test_legacy_history_file_is_migrated(self):
        import tempfile

        import utils
        with tempfile.TemporaryDirectory() as tmp:
            legacy = os.path.join(tmp, "system_history.json")
            target = os.path.join(tmp, "data", "system_history.json")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(legacy, "w", encoding="utf-8") as fh:
                fh.write('{"samples": []}')

            utils.migrate_runtime_file(legacy, target)

            self.assertFalse(os.path.exists(legacy))
            self.assertTrue(os.path.exists(target))

    def test_migration_never_overwrites_an_existing_target(self):
        import tempfile

        import utils
        with tempfile.TemporaryDirectory() as tmp:
            legacy = os.path.join(tmp, "legacy.json")
            target = os.path.join(tmp, "target.json")
            with open(legacy, "w", encoding="utf-8") as fh:
                fh.write("old")
            with open(target, "w", encoding="utf-8") as fh:
                fh.write("new")

            utils.migrate_runtime_file(legacy, target)

            with open(target, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "new")
            self.assertTrue(os.path.exists(legacy))

    def test_runtime_files_are_gitignored(self):
        gitignore = os.path.join(PLUGIN_DIR, ".gitignore")
        with open(gitignore, encoding="utf-8") as fh:
            content = fh.read()
        for pattern in ("system_history.json", "auto_tasks.json", "data/"):
            self.assertIn(pattern, content)
