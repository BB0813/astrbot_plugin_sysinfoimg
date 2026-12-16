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


class TestProfilesAndLayouts(unittest.TestCase):
    """The profile and layout presets."""

    def _resolve(self, **overrides):
        import dashboard_runtime
        base = {
            "width": 960,
            "height": 1760,
            "render_scale": 3,
            "top_n": 10,
            "show_system_history_panel": True,
            "locale": "zh",
        }
        base.update(overrides)
        return dashboard_runtime.resolve_presentation(base)

    def test_default_profile_changes_nothing(self):
        result = self._resolve()
        self.assertEqual(result["profile"], "default")
        self.assertEqual(result["density"], "normal")
        self.assertEqual(result["cfg"]["width"], 960)

    def test_chat_profile_is_compact_and_light(self):
        result = self._resolve(profile="chat")
        self.assertEqual(result["density"], "compact")
        self.assertEqual(result["cfg"]["render_scale"], 2)
        self.assertEqual(result["cfg"]["top_n"], 5)
        self.assertFalse(result["show_token_top"])
        self.assertFalse(result["cfg"]["show_system_history_panel"])

    def test_lightweight_profile_hides_the_astrbot_stats(self):
        result = self._resolve(profile="lightweight")
        self.assertFalse(result["show_astrbot_stats"])
        self.assertTrue(result["show_system_metrics"])

    def test_system_only_and_astrbot_only_layouts(self):
        self.assertFalse(self._resolve(layout="system_only")["show_astrbot_stats"])
        self.assertFalse(self._resolve(layout="astrbot_only")["show_system_metrics"])

    def test_horizontal_layout_widens_the_page(self):
        result = self._resolve(layout="horizontal")
        self.assertEqual(result["cfg"]["width"], 1280)

    def test_an_explicit_setting_wins_over_the_preset(self):
        result = self._resolve(profile="chat", width=1200)
        self.assertEqual(result["cfg"]["width"], 1200)

    def test_an_unknown_profile_falls_back_to_default(self):
        result = self._resolve(profile="does-not-exist")
        self.assertEqual(result["profile"], "default")
        self.assertEqual(result["cfg"]["width"], 960)

    def test_scene_argument_splits_into_a_title_or_a_preset(self):
        split = main.ImgSysInfoPlugin._split_scene_argument
        self.assertEqual(split("chat"), ("", {"profile": "chat"}))
        self.assertEqual(split("system_only"), ("", {"layout": "system_only"}))
        self.assertEqual(split("我的标题"), ("我的标题", None))
        self.assertEqual(split(""), ("", None))

    def test_height_estimate_tracks_the_layout(self):
        import dashboard_runtime
        common = dict(
            page_width=960,
            density="normal",
            summary_cards=[1] * 4,
            system_metric_cards=[1] * 7,
            info_rows=[1] * 10,
            disk_rows=[1] * 4,
            bottom_rows=5,
            token_top=[],
            ranking_rows=0,
            history_cards=4,
            has_history_panel=True,
            has_message_chart=False,
            has_token_chart=False,
        )
        full = dashboard_runtime.estimate_logical_height(**common)
        without_system = dashboard_runtime.estimate_logical_height(
            **{**common, "show_system_metrics": False}
        )
        self.assertLess(without_system, full)


class TestVisualConfigPage(unittest.TestCase):
    """The plugin ships an AstrBot plugin page under views/."""

    def test_view_files_exist(self):
        views = os.path.join(PLUGIN_DIR, "views")
        for name in ("index.html", "style.css", "app.js"):
            self.assertTrue(os.path.exists(os.path.join(views, name)), name)

    def test_release_package_includes_the_views(self):
        script = os.path.join(PLUGIN_DIR, "scripts", "build_release.py")
        with open(script, encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn('"views"', content)

    def test_page_references_only_elements_it_defines(self):
        import re
        views = os.path.join(PLUGIN_DIR, "views")
        with open(os.path.join(views, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        with open(os.path.join(views, "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        ids = set(re.findall(r'id="([^"]+)"', html))
        for element in re.findall(r'\$\("([^"]+)"\)', js):
            self.assertIn(element, ids, element)


class TestSparklineSingleSample(unittest.TestCase):
    """A freshly installed plugin has one history sample; the card must not look empty."""

    def test_single_sample_exposes_a_point(self):
        import dashboard_runtime
        chart = dashboard_runtime.build_sparkline_chart(
            [{"label": "18:45", "value": 21.0}]
        )
        self.assertTrue(chart["has_data"])
        self.assertEqual(chart["point_count"], 1)
        self.assertIsNotNone(chart["single_point"])
        self.assertEqual(chart["area_points"], "")

    def test_two_samples_draw_a_line(self):
        import dashboard_runtime
        chart = dashboard_runtime.build_sparkline_chart(
            [{"label": "18:45", "value": 21.0}, {"label": "18:50", "value": 22.0}]
        )
        self.assertEqual(chart["point_count"], 2)
        self.assertIsNone(chart["single_point"])
        self.assertNotEqual(chart["area_points"], "")

    def test_empty_series_has_no_point(self):
        import dashboard_runtime
        chart = dashboard_runtime.build_sparkline_chart([])
        self.assertFalse(chart["has_data"])
        self.assertIsNone(chart["single_point"])
        self.assertEqual(chart["point_count"], 0)


class TestSplitOutput(unittest.TestCase):
    """output_mode=split renders the AstrBot stats and system status as two images."""

    def _plugin(self):
        from astrbot.api.star import Context

        class FakeContext(Context):
            def __init__(self):
                self.sent = []

            def get_config(self, umo=None):
                return {}

            def get_all_stars(self):
                return []

            async def send_message(self, umo, chain):
                self.sent.append(chain)

        return main.ImgSysInfoPlugin(FakeContext(), {})

    def test_single_mode_renders_once(self):
        import asyncio
        plugin = self._plugin()
        calls = []

        async def fake_render(cfg, title="", umo=""):
            calls.append((dict(cfg), title))
            return "url://1"

        plugin.render_dashboard = fake_render
        urls = asyncio.run(plugin.render_dashboard_parts({"output_mode": "single"}, title="T", umo="x"))
        self.assertEqual(urls, ["url://1"])
        self.assertEqual(len(calls), 1)

    def test_split_mode_renders_two_sections(self):
        import asyncio
        plugin = self._plugin()
        calls = []

        async def fake_render(cfg, title="", umo=""):
            calls.append((dict(cfg), title))
            return f"url://{len(calls)}"

        plugin.render_dashboard = fake_render
        urls = asyncio.run(plugin.render_dashboard_parts({"output_mode": "split", "locale": "zh"}, umo="x"))
        self.assertEqual(urls, ["url://1", "url://2"])
        self.assertEqual(len(calls), 2)
        first_cfg, first_title = calls[0]
        second_cfg, second_title = calls[1]
        self.assertFalse(first_cfg["show_system_metrics"])
        self.assertFalse(second_cfg["show_astrbot_stats"])
        self.assertEqual(first_title, "AstrBot 统计")
        self.assertEqual(second_title, "系统状态")

    def test_split_mode_keeps_a_user_title(self):
        import asyncio
        plugin = self._plugin()
        titles = []

        async def fake_render(cfg, title="", umo=""):
            titles.append(title)
            return "url://x"

        plugin.render_dashboard = fake_render
        asyncio.run(plugin.render_dashboard_parts({"output_mode": "split"}, title="我的标题", umo="x"))
        self.assertEqual(titles, ["我的标题", "我的标题"])

    def test_chain_sends_every_image(self):
        import asyncio
        plugin = self._plugin()
        sent = asyncio.run(plugin._send_scheduler_chain("umo", text="hi", image_urls=["https://a/1.jpg", "https://a/2.jpg"]))
        self.assertTrue(sent)
        self.assertEqual(len(plugin.context.sent), 1)
        chain = plugin.context.sent[0]
        self.assertEqual(len(chain), 3)  # Plain + 2 Images

    def test_split_alias_resolves(self):
        split = main.ImgSysInfoPlugin._split_scene_argument
        self.assertEqual(split("split"), ("", {"output_mode": "split"}))
        self.assertEqual(split("single"), ("", {"output_mode": "single"}))

    def test_hidden_system_section_skips_history_append(self):
        import dashboard_runtime
        import asyncio

        calls = []
        original = dashboard_runtime.append_history_sample
        dashboard_runtime.append_history_sample = lambda *a, **k: calls.append(a)
        try:
            class C:
                astrbot_config_mgr = None

                def get_all_stars(self):
                    return []

                def get_config(self, umo=None):
                    return {}

            asyncio.run(dashboard_runtime.build_dashboard_render_data(
                C(), {"show_system_metrics": False, "locale": "zh"}, title="T", umo="x"
            ))
        finally:
            dashboard_runtime.append_history_sample = original
        self.assertEqual(calls, [])


class TestSectionToggles(unittest.TestCase):
    """The section toggles exposed in the schema."""

    def _resolve(self, **overrides):
        import dashboard_runtime
        base = {"width": 960, "height": 1760, "render_scale": 3, "top_n": 10, "locale": "zh"}
        base.update(overrides)
        return dashboard_runtime.resolve_presentation(base)

    def test_defaults_show_everything(self):
        result = self._resolve()
        self.assertTrue(result["show_astrbot_stats"])
        self.assertTrue(result["show_system_metrics"])
        self.assertTrue(result["show_token_top"])
        self.assertEqual(result["density"], "normal")

    def test_token_top_can_be_hidden(self):
        result = self._resolve(show_token_top=False)
        self.assertFalse(result["show_token_top"])

    def test_sections_can_be_hidden(self):
        self.assertFalse(self._resolve(show_astrbot_stats=False)["show_astrbot_stats"])
        self.assertFalse(self._resolve(show_system_metrics=False)["show_system_metrics"])

    def test_density_can_be_compact(self):
        self.assertEqual(self._resolve(density="compact")["density"], "compact")

    def test_schema_declares_the_toggles(self):
        import json
        with open(os.path.join(PLUGIN_DIR, "_conf_schema.json"), encoding="utf-8") as fh:
            schema = json.load(fh)
        for key in ("output_mode", "density", "show_astrbot_stats", "show_system_metrics", "show_token_top"):
            self.assertIn(key, schema)
