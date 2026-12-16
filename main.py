from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, register
from astrbot.api import logger, AstrBotConfig
from astrbot.api.message_components import Image, Plain

import asyncio
import datetime
import json
import os
import platform
import psutil
import re
import sys
import urllib.parse
from typing import Any, Dict, List, Optional

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

try:
    from .monitor import collect_system_info, list_disks, norm_mounts
    from . import dashboard_runtime as dashboard_runtime_module
    from .utils import (
        get_messages,
        get_plugin_data_dir,
        migrate_runtime_file,
        check_chinese_fonts,
        merge_config,
        resolve_background,
    )
    from .history_store import (
        append_history_sample,
        build_alert_history_context,
        build_history_record,
        estimate_history_max_entries,
    )
except ImportError:
    from monitor import collect_system_info, list_disks, norm_mounts
    import dashboard_runtime as dashboard_runtime_module
    from utils import (
        get_messages,
        get_plugin_data_dir,
        migrate_runtime_file,
        check_chinese_fonts,
        merge_config,
        resolve_background,
    )
    from history_store import (
        append_history_sample,
        build_alert_history_context,
        build_history_record,
        estimate_history_max_entries,
    )

build_dashboard_render_data = dashboard_runtime_module.build_dashboard_render_data
PROFILE_PRESETS = getattr(dashboard_runtime_module, "PROFILE_PRESETS", {}) or {}
LAYOUT_PRESETS = getattr(dashboard_runtime_module, "LAYOUT_PRESETS", {}) or {}
collect_astrbot_dashboard_stats = dashboard_runtime_module.collect_astrbot_dashboard_stats
build_stats_diagnostics_payload = getattr(
    dashboard_runtime_module,
    "build_stats_diagnostics_payload",
    None,
)

if not callable(build_stats_diagnostics_payload):
    logger.warning(
        "dashboard_runtime.build_stats_diagnostics_payload not found; "
        "using fallback diagnostics payload."
    )

    def build_stats_diagnostics_payload(stats: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(stats, dict):
            return {
                "ok": False,
                "data_sources": {},
                "warning": "dashboard_runtime.py version mismatch",
            }

        return {
            "ok": bool(stats),
            "data_sources": stats.get("data_sources") or {},
            "warning": "dashboard_runtime.py version mismatch",
        }

TASK_MODE_REPORT = "report"
TASK_MODE_ALERT = "alert"


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default



def _normalize_umo_dict(umo: Any) -> Dict[str, Any]:
    if hasattr(umo, "to_dict"):
        try:
            data = umo.to_dict()
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    raw = getattr(umo, "__dict__", None)
    if isinstance(raw, dict):
        return {key: value for key, value in raw.items() if not key.startswith("_")}
    return {}



def _build_umo_key(umo_dict: Dict[str, Any]) -> str:
    session_id = str(umo_dict.get("session_id") or "unknown")
    group_id = str(umo_dict.get("group_id") or "")
    return f"{session_id}::{group_id}"



def _format_timestamp(timestamp: Any) -> Optional[str]:
    try:
        if not timestamp:
            return None
        return datetime.datetime.fromtimestamp(float(timestamp)).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return None



def _image_component_from_render_url(url: str) -> Optional[Image]:
    value = str(url or "").strip()
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return Image.fromURL(value)
    if value.startswith("file:///"):
        return Image.fromFileSystem(urllib.parse.unquote(value.removeprefix("file:///")))
    if value.startswith("file://"):
        return Image.fromFileSystem(urllib.parse.unquote(value[7:]))
    if os.path.exists(value):
        return Image.fromFileSystem(value)
    return None



def _alert_metric_labels(locale: str) -> Dict[str, str]:
    if locale == "zh":
        return {
            "cpu": "CPU",
            "memory": '内存',
            "disk": '磁盘',
            "swap": "Swap",
            "gpu": "GPU",
            "temperature": '温度',
            "battery": '电池',
            "containers": '停止容器',
        }
    return {
        "cpu": "CPU",
        "memory": "Memory",
        "disk": "Disk",
        "swap": "Swap",
        "gpu": "GPU",
        "temperature": "Temperature",
        "battery": "Battery",
        "containers": "Stopped Containers",
    }


def _build_alert_thresholds(cfg: Dict[str, Any]) -> Dict[str, int]:
    return {
        "cpu": max(0, _safe_int(cfg.get("alert_cpu_percent"), 85)),
        "memory": max(0, _safe_int(cfg.get("alert_memory_percent"), 90)),
        "disk": max(0, _safe_int(cfg.get("alert_disk_percent"), 90)),
        "swap": max(0, _safe_int(cfg.get("alert_swap_percent"), 80)),
        "gpu": max(0, _safe_int(cfg.get("alert_gpu_percent"), 95)),
        "temperature": max(0, _safe_int(cfg.get("alert_temperature_c"), 85)),
        "battery": max(0, _safe_int(cfg.get("alert_battery_percent"), 0)),
        "containers": max(0, _safe_int(cfg.get("alert_container_stopped"), 0)),
    }



def _evaluate_alert_metrics(sysinfo: Dict[str, Any], cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    locale = str(cfg.get("locale", "zh"))
    labels = _alert_metric_labels(locale)
    thresholds = _build_alert_thresholds(cfg)

    disk_peak = {"value": 0.0, "name": "", "overall": False}
    for row in sysinfo.get("disk_info") or []:
        try:
            percent = float(row.get("percent") or 0)
        except (TypeError, ValueError):
            continue
        if percent > disk_peak["value"]:
            disk_peak = {
                "value": percent,
                "name": str(row.get("mount") or "").strip(),
                "overall": False,
            }

    disk_total = sysinfo.get("disk_total") or {}
    try:
        disk_total_percent = float(disk_total.get("percent") or 0)
    except (TypeError, ValueError):
        disk_total_percent = 0.0
    if disk_total_percent > disk_peak["value"]:
        disk_peak = {"value": disk_total_percent, "name": "", "overall": True}

    battery_info = sysinfo.get("battery") or {}
    container_info = sysinfo.get("containers") or {}
    container_total = max(0, _safe_int(container_info.get("total"), 0))
    container_running = max(0, _safe_int(container_info.get("running"), 0))
    container_stopped = max(0, _safe_int(container_info.get("stopped"), max(0, container_total - container_running)))

    candidates = {
        "cpu": float(sysinfo.get("cpu_percent") or 0),
        "memory": float(((sysinfo.get("mem") or {}).get("percent")) or 0),
        "disk": float(disk_peak["value"] or 0),
        "swap": float(((sysinfo.get("swap") or {}).get("percent")) or 0),
        "gpu": float(((sysinfo.get("gpu") or {}).get("util_percent")) or 0),
        "temperature": float(((sysinfo.get("temperature") or {}).get("current_c")) or 0),
        "battery": float(battery_info.get("percent") or 0),
        "containers": float(container_stopped),
    }
    rules = {
        "cpu": {"comparison": "ge", "unit": "%", "available": True},
        "memory": {"comparison": "ge", "unit": "%", "available": True},
        "disk": {"comparison": "ge", "unit": "%", "available": True},
        "swap": {"comparison": "ge", "unit": "%", "available": True},
        "gpu": {"comparison": "ge", "unit": "%", "available": bool(sysinfo.get("gpu"))},
        "temperature": {"comparison": "ge", "unit": "°C", "available": bool(sysinfo.get("temperature"))},
        "battery": {"comparison": "le", "unit": "%", "available": bool(battery_info) and not bool(battery_info.get("plugged"))},
        "containers": {"comparison": "ge", "unit": "", "available": bool(container_info)},
    }

    triggered: List[Dict[str, Any]] = []
    for key in ("cpu", "memory", "disk", "swap", "gpu", "temperature", "battery", "containers"):
        threshold = thresholds.get(key, 0)
        if threshold <= 0:
            continue
        rule = rules.get(key, {"comparison": "ge", "unit": "%", "available": True})
        if not bool(rule.get("available", True)):
            continue

        value = float(candidates.get(key, 0) or 0)
        comparison = str(rule.get("comparison") or "ge")
        if comparison == "le":
            if value > threshold:
                continue
            comparison_symbol = chr(0x2264) if locale == "zh" else "<="
        else:
            if value < threshold:
                continue
            comparison_symbol = chr(0x2265) if locale == "zh" else ">="

        label = labels[key]
        if key == "disk":
            if disk_peak["name"]:
                label = f"{label}({disk_peak['name']})" if locale == "zh" else f"{label} ({disk_peak['name']})"
            elif disk_peak["overall"]:
                label = f"{label}(总览)" if locale == "zh" else f"{label} (overall)"

        unit = str(rule.get("unit") or "")
        if key == "containers":
            value_display = str(int(round(value)))
            threshold_display = str(int(threshold))
        else:
            value_display = f"{round(value, 1):g}{unit}"
            threshold_display = f"{threshold}{unit}"

        triggered.append(
            {
                "key": key,
                "label": label,
                "value": round(value, 1),
                "threshold": threshold,
                "value_display": value_display,
                "threshold_display": threshold_display,
                "comparison_symbol": comparison_symbol,
            }
        )
    return triggered



def _format_alert_metric_line(item: Dict[str, Any]) -> str:
    symbol = str(item.get("comparison_symbol") or chr(0x2265))
    return f"{item['label']} {item['value_display']} {symbol} {item['threshold_display']}"



def _format_alert_message(triggered: List[Dict[str, Any]], locale: str) -> str:
    if locale == "zh":
        return "⚠️ 系统状态告警：" + "；".join(_format_alert_metric_line(item) for item in triggered)
    return "⚠️ System alert: " + "; ".join(_format_alert_metric_line(item) for item in triggered)



def _format_recovery_message(locale: str) -> str:
    if locale == "zh":
        return "✅ 系统指标已恢复到告警阈值内。"
    return "✅ System metrics are back within the configured alert thresholds."



def _build_deep_host_probe_flags(cfg: Dict[str, Any]) -> Dict[str, bool]:
    deep_host_enabled = bool(cfg.get("enable_deep_host_metrics", True))
    battery_alert_enabled = _safe_int(cfg.get("alert_battery_percent"), 0) > 0
    temperature_alert_enabled = _safe_int(cfg.get("alert_temperature_c"), 85) > 0
    gpu_alert_enabled = _safe_int(cfg.get("alert_gpu_percent"), 95) > 0
    container_alert_enabled = _safe_int(cfg.get("alert_container_stopped"), 0) > 0
    any_host_alert_enabled = (
        battery_alert_enabled
        or temperature_alert_enabled
        or gpu_alert_enabled
        or container_alert_enabled
    )
    if deep_host_enabled:
        return {
            "enable_deep_host_metrics": True,
            "show_battery": True,
            "show_temperature": True,
            "show_gpu": True,
            "show_containers": True,
        }
    return {
        "enable_deep_host_metrics": any_host_alert_enabled,
        "show_battery": battery_alert_enabled,
        "show_temperature": temperature_alert_enabled,
        "show_gpu": gpu_alert_enabled,
        "show_containers": container_alert_enabled,
    }



def _build_host_diagnostics_payload(sysinfo: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    battery_info = sysinfo.get("battery") or {}
    temperature_info = sysinfo.get("temperature") or {}
    gpu_info = sysinfo.get("gpu") or {}
    container_info = sysinfo.get("containers") or {}
    host_capabilities = sysinfo.get("host_capabilities") or {}

    def make_entry(status: str, source: str, detail: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        entry = {
            "status": status,
            "source": source,
            "detail": detail,
        }
        if extra:
            entry.update(extra)
        return entry

    battery_detail = "no battery detected or battery sensor unavailable"
    if battery_info:
        battery_detail = f"{battery_info.get('percent', 0)}% / {'charging' if battery_info.get('plugged') else 'on battery'}"
        if battery_info.get("time_left"):
            battery_detail += f" / {battery_info.get('time_left')}"
    temperature_detail = "no temperature sensor data detected"
    if temperature_info:
        temperature_detail = (
            f"{temperature_info.get('current_c', 0)}?C / sensors={temperature_info.get('sensor_count', 0)}"
        )
    gpu_detail = "nvidia-smi unavailable or no supported GPU detected"
    if gpu_info:
        gpu_detail = (
            f"{gpu_info.get('name', 'GPU')} / util={gpu_info.get('util_percent', 0)}% / count={gpu_info.get('count', 0)}"
        )
        if gpu_info.get("temp_c") not in (None, ""):
            gpu_detail += f" / temp={gpu_info.get('temp_c')}?C"
    container_detail = "docker CLI unavailable or container runtime not accessible"
    if container_info:
        container_detail = (
            f"running={container_info.get('running', 0)} / total={container_info.get('total', 0)} / stopped={container_info.get('stopped', 0)}"
        )

    return {
        "probe_mode": "forced_deep_host_diagnostics",
        "host": {
            "hostname": sysinfo.get("hostname", platform.node()),
            "system": sysinfo.get("distro", platform.system()),
            "kernel": sysinfo.get("kernel", platform.release()),
            "processor": sysinfo.get("processor", platform.processor() or "Unknown CPU"),
            "load_avg": sysinfo.get("load_avg", "N/A"),
        },
        "config": {
            "enable_deep_host_metrics": bool(cfg.get("enable_deep_host_metrics", True)),
            "show_battery_card": bool(cfg.get("show_battery_card", True)),
            "show_temperature_card": bool(cfg.get("show_temperature_card", True)),
            "show_gpu_card": bool(cfg.get("show_gpu_card", True)),
            "show_container_card": bool(cfg.get("show_container_card", True)),
            "alert_gpu_percent": max(0, _safe_int(cfg.get("alert_gpu_percent"), 95)),
            "alert_temperature_c": max(0, _safe_int(cfg.get("alert_temperature_c"), 85)),
            "alert_battery_percent": max(0, _safe_int(cfg.get("alert_battery_percent"), 0)),
            "alert_container_stopped": max(0, _safe_int(cfg.get("alert_container_stopped"), 0)),
        },
        "capabilities": host_capabilities,
        "sources": {
            "battery": make_entry(
                "ok" if battery_info else "missing",
                str(battery_info.get("source") or "psutil.sensors_battery"),
                battery_detail,
                {
                    "percent": battery_info.get("percent"),
                    "plugged": battery_info.get("plugged"),
                    "time_left": battery_info.get("time_left"),
                } if battery_info else None,
            ),
            "temperature": make_entry(
                "ok" if temperature_info else "missing",
                str(temperature_info.get("source") or "psutil.sensors_temperatures / linux_thermal"),
                temperature_detail,
                {
                    "current_c": temperature_info.get("current_c"),
                    "average_c": temperature_info.get("average_c"),
                    "sensor_count": temperature_info.get("sensor_count"),
                } if temperature_info else None,
            ),
            "gpu": make_entry(
                "ok" if gpu_info else "missing",
                str(gpu_info.get("source") or "nvidia-smi"),
                gpu_detail,
                {
                    "name": gpu_info.get("name"),
                    "util_percent": gpu_info.get("util_percent"),
                    "temp_c": gpu_info.get("temp_c"),
                    "count": gpu_info.get("count"),
                } if gpu_info else None,
            ),
            "containers": make_entry(
                "ok" if container_info else "missing",
                str(container_info.get("source") or "docker ps -a"),
                container_detail,
                {
                    "runtime": container_info.get("runtime"),
                    "running": container_info.get("running"),
                    "total": container_info.get("total"),
                    "stopped": container_info.get("stopped"),
                    "states": container_info.get("states"),
                } if container_info else None,
            ),
        },
    }


@register("sysinfoimg", "Binbim", "系统状态图片插件", "V3.0.0")
class ImgSysInfoPlugin(Star):
    CONFIG_NAMESPACE = "astrbot_plugin_sysinfoimg"

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.auto_tasks: Dict[str, Dict[str, Any]] = {}
        self.last_run: Dict[str, float] = {}
        self._last_history_sample_at = 0.0
        self._background_tasks: List[asyncio.Task] = []
        migrate_runtime_file(
            os.path.join(os.path.dirname(__file__), "auto_tasks.json"),
            self._tasks_file(),
        )
        self._load_tasks()
        check_chinese_fonts()

    async def initialize(self) -> None:
        """Start the background loops once the plugin is activated.

        AstrBot calls this when the plugin loads and calls terminate() when it
        is disabled or reloaded, so the loops never outlive the plugin instance.
        """
        self._start_background_tasks()
        self._register_web_apis()

    def _register_web_apis(self) -> None:
        """Expose the preview endpoint used by the visual config page."""
        register = getattr(self.context, "register_web_api", None)
        if not callable(register):
            logger.info("This AstrBot version does not support plugin web APIs.")
            return
        try:
            register(
                "/sysinfoimg/preview",
                self._handle_preview_api,
                ["GET"],
                "Render a dashboard preview with a candidate configuration",
            )
        except Exception as exc:
            logger.warning(f"Could not register the preview endpoint: {exc}")

    async def _handle_preview_api(self, **kwargs):
        """Render a dashboard preview for the visual config page."""
        try:
            from astrbot.api.web import json_response, request
        except Exception as exc:  # pragma: no cover - depends on the host
            logger.warning(f"The plugin web API is unavailable: {exc}")
            return {"status": "error", "message": str(exc)}

        raw = request.query.get("config") or ""
        try:
            candidate = json.loads(raw) if raw else {}
        except Exception:
            candidate = {}
        if not isinstance(candidate, dict):
            candidate = {}

        cfg = dict(self.config)
        cfg.update(candidate)
        try:
            url = await self.render_dashboard(cfg, title=str(cfg.get("title", "") or ""))
        except Exception as exc:
            logger.error(f"Preview render failed: {exc}")
            return json_response({"status": "error", "message": str(exc)}, status_code=500)
        return json_response({"status": "ok", "url": url})

    async def terminate(self) -> None:
        """Cancel the background loops when the plugin is disabled or reloaded."""
        tasks = list(self._background_tasks)
        self._background_tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        for task in tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.error(f"Sysinfo background task shutdown error: {exc}")

    def _start_background_tasks(self) -> None:
        if self._background_tasks:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.warning(
                "No running event loop; the sysinfo scheduler and history sampler were not started."
            )
            return
        for coro in (self._scheduler_loop(), self._history_loop()):
            task = loop.create_task(coro)
            self._background_tasks.append(task)
            task.add_done_callback(self._on_background_task_done)

    def _on_background_task_done(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error(f"Sysinfo background task stopped unexpectedly: {exc}")

    @staticmethod
    def _tasks_file() -> str:
        """Path of the persisted scheduler task state."""
        return os.path.join(get_plugin_data_dir("sysinfoimg"), "auto_tasks.json")

    def _load_tasks(self):
        try:
            path = self._tasks_file()
            self.auto_tasks = {}
            self.last_run = {}
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as file:
                    data = json.load(file)
                raw_tasks = data.get("tasks", {}) or {}
                if isinstance(raw_tasks, dict):
                    for task_id, task in raw_tasks.items():
                        if not isinstance(task, dict):
                            continue
                        normalized = dict(task)
                        normalized["mode"] = str(normalized.get("mode") or TASK_MODE_REPORT)
                        normalized["enabled"] = bool(normalized.get("enabled", True))
                        normalized["alert_active"] = bool(normalized.get("alert_active", False))
                        normalized["last_alert_at"] = float(normalized.get("last_alert_at", 0) or 0)
                        if not isinstance(normalized.get("last_alert_metrics"), list):
                            normalized["last_alert_metrics"] = []
                        self.auto_tasks[str(task_id)] = normalized
                raw_last_run = data.get("last_run", {}) or {}
                if isinstance(raw_last_run, dict):
                    for task_id, value in raw_last_run.items():
                        try:
                            self.last_run[str(task_id)] = float(value)
                        except (TypeError, ValueError):
                            continue
        except Exception as exc:
            logger.error(f"Failed to load auto tasks: {exc}")

    def _save_tasks(self):
        try:
            path = self._tasks_file()
            with open(path, "w", encoding="utf-8") as file:
                json.dump({"tasks": self.auto_tasks, "last_run": self.last_run}, file, indent=2, ensure_ascii=False)
        except Exception as exc:
            logger.error(f"Failed to save auto tasks: {exc}")

    def _reload_settings(self):
        self._load_tasks()

    def _iter_session_tasks(self, umo_key: str, mode: Optional[str] = None):
        for task_id, task in list(self.auto_tasks.items()):
            task_mode = str(task.get("mode") or TASK_MODE_REPORT)
            if task.get("umo_key") != umo_key:
                continue
            if mode and task_mode != mode:
                continue
            yield task_id, task

    def _remove_session_tasks(self, umo_key: str, mode: Optional[str] = None) -> int:
        removed = 0
        for task_id, _task in list(self._iter_session_tasks(umo_key, mode)):
            self.auto_tasks.pop(task_id, None)
            self.last_run.pop(task_id, None)
            removed += 1
        return removed

    async def _collect_alert_snapshot(self, event_or_umo: Any) -> Dict[str, Any]:
        cfg = self._get_cfg(event_or_umo)
        deep_host_probe = _build_deep_host_probe_flags(cfg)
        return await collect_system_info(
            show_cpu=bool(cfg.get("show_cpu", True)),
            show_memory=bool(cfg.get("show_memory", True)),
            show_swap=bool(cfg.get("show_swap", True)),
            show_disk=bool(cfg.get("show_disk", True)),
            disk_partitions=cfg.get("disk_partitions", []),
            show_disk_total=bool(cfg.get("show_disk_total", True)),
            show_network=bool(cfg.get("show_network", True)),
            network_interfaces=cfg.get("network_interfaces", []),
            show_network_per_iface=bool(cfg.get("show_network_per_iface", False)),
            show_top_processes=bool(cfg.get("show_top_processes", True)),
            top_n=int(cfg.get("top_n", 10) or 10),
            process_sort_key=str(cfg.get("process_sort_key", "cpu")),
            enable_deep_host_metrics=bool(deep_host_probe.get("enable_deep_host_metrics")),
            show_battery=bool(deep_host_probe.get("show_battery")),
            show_temperature=bool(deep_host_probe.get("show_temperature")),
            show_gpu=bool(deep_host_probe.get("show_gpu")),
            show_containers=bool(deep_host_probe.get("show_containers")),
        )


    def _get_history_cfg(self) -> Dict[str, Any]:
        cfg = dict(self.config)
        sample_minutes = max(1, _safe_int(cfg.get("history_sample_minutes"), 5))
        retention_hours = max(1, _safe_int(cfg.get("history_retention_hours"), 72))
        context_hours = max(1, _safe_int(cfg.get("history_alert_context_hours"), 1))
        return {
            "enabled": bool(cfg.get("enable_system_history", True)),
            "sample_minutes": sample_minutes,
            "retention_hours": retention_hours,
            "context_hours": context_hours,
            "max_entries": estimate_history_max_entries(retention_hours, sample_minutes),
        }

    def _persist_history_snapshot(self, snapshot: Dict[str, Any], timestamp: Optional[float] = None) -> None:
        history_cfg = self._get_history_cfg()
        if not history_cfg.get("enabled"):
            return
        append_history_sample(
            build_history_record(snapshot, timestamp=timestamp),
            retention_hours=int(history_cfg["retention_hours"]),
            max_entries=int(history_cfg["max_entries"]),
            # Share the configured cadence with the render path so the two
            # samplers do not each write their own series.
            dedupe_window_seconds=max(45, int(history_cfg["sample_minutes"]) * 60),
        )

    async def _history_loop(self):
        logger.info("Sysinfo history sampler started")
        await asyncio.sleep(6)
        while True:
            try:
                history_cfg = self._get_history_cfg()
                if not history_cfg.get("enabled"):
                    await asyncio.sleep(60)
                    continue
                now = datetime.datetime.now().timestamp()
                if now - self._last_history_sample_at < int(history_cfg["sample_minutes"]) * 60:
                    await asyncio.sleep(30)
                    continue
                raw_cfg = dict(self.config)
                deep_host_probe = _build_deep_host_probe_flags(raw_cfg)
                snapshot = await collect_system_info(
                    show_cpu=True,
                    show_memory=True,
                    show_swap=True,
                    show_disk=True,
                    disk_partitions=raw_cfg.get("disk_partitions", []),
                    show_disk_total=True,
                    show_network=True,
                    network_interfaces=raw_cfg.get("network_interfaces", []),
                    show_network_per_iface=False,
                    show_top_processes=False,
                    top_n=1,
                    process_sort_key="cpu",
                    enable_deep_host_metrics=bool(deep_host_probe.get("enable_deep_host_metrics")),
                    show_battery=bool(deep_host_probe.get("show_battery")),
                    show_temperature=bool(deep_host_probe.get("show_temperature")),
                    show_gpu=bool(deep_host_probe.get("show_gpu")),
                    show_containers=bool(deep_host_probe.get("show_containers")),
                )
                self._persist_history_snapshot(snapshot, timestamp=now)
                self._last_history_sample_at = now
            except Exception as exc:
                logger.error(f"History loop error: {exc}")
            await asyncio.sleep(30)

    async def _send_scheduler_chain(self, umo: Any, text: str = "", image_url: str = "", image_urls: Optional[List[str]] = None):
        chain = []
        if text:
            chain.append(Plain(text=text))
        urls = list(image_urls or [])
        if image_url:
            urls.insert(0, image_url)
        for url in urls:
            image_component = _image_component_from_render_url(url)
            if image_component is not None:
                chain.append(image_component)
        if not chain:
            return False
        await self.context.send_message(umo, chain)
        return True

    def _build_alert_status_payload(self, cfg: Dict[str, Any], task_id: Optional[str], task: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        payload = {
            "enabled": bool(task),
            "interval_minutes": task.get("interval") if task else None,
            "cooldown_minutes": max(0, _safe_int(cfg.get("alert_cooldown_minutes"), 120)),
            "with_image": bool(cfg.get("alert_with_image", True)),
            "send_recovery": bool(cfg.get("alert_send_recovery", True)),
            "thresholds": _build_alert_thresholds(cfg),
            "alert_active": bool(task.get("alert_active", False)) if task else False,
            "last_check_at": _format_timestamp(self.last_run.get(task_id)) if task_id else None,
            "last_alert_at": _format_timestamp(task.get("last_alert_at")) if task else None,
            "last_alert_metrics": task.get("last_alert_metrics", []) if task else [],
        }
        return payload

    def _get_cfg(self, event_or_umo: Any, command_params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        plugin_config = dict(self.config)
        session_config = None
        if bool(plugin_config.get("enable_session_config", False)):
            try:
                umo = event_or_umo.unified_msg_origin if hasattr(event_or_umo, "unified_msg_origin") else event_or_umo
                session_cfg = self.context.get_config(umo=umo)
                if isinstance(session_cfg, dict):
                    session_config = session_cfg
            except Exception:
                session_config = None
        return merge_config(plugin_config, session_config, command_params)

    def _messages(self, event_or_umo: Any) -> Dict[str, str]:
        """Return the user-facing message catalog for the active locale."""
        try:
            locale = str(self._get_cfg(event_or_umo).get("locale", "zh"))
        except Exception:
            locale = "zh"
        return get_messages(locale)

    async def get_sysinfo_url(self, event_or_umo, title: str = "", command_params: Optional[Dict[str, Any]] = None):
        cfg = self._get_cfg(event_or_umo, command_params=command_params)
        umo = str(event_or_umo.unified_msg_origin) if hasattr(event_or_umo, "unified_msg_origin") else str(event_or_umo)
        return await self.render_dashboard(cfg, title=title, umo=umo)

    async def get_sysinfo_urls(self, event_or_umo, title: str = "", command_params: Optional[Dict[str, Any]] = None) -> List[str]:
        cfg = self._get_cfg(event_or_umo, command_params=command_params)
        umo = str(event_or_umo.unified_msg_origin) if hasattr(event_or_umo, "unified_msg_origin") else str(event_or_umo)
        return await self.render_dashboard_parts(cfg, title=title, umo=umo)

    async def render_dashboard_parts(self, cfg: Dict[str, Any], title: str = "", umo: str = "") -> List[str]:
        """Render the dashboard, splitting it into two images when configured.

        ``output_mode="split"`` renders the AstrBot statistics and the system
        status as two images so a long dashboard can be sent as two readable
        pictures instead of one very tall one.
        """
        mode = str(cfg.get("output_mode", "single") or "single").strip().lower()
        if mode != "split":
            url = await self.render_dashboard(cfg, title=title, umo=umo)
            return [url] if url else []
        messages = get_messages(str(cfg.get("locale", "zh")))
        sections = (
            ({**cfg, "show_system_metrics": False, "height": 0}, messages["split_title_astrbot"]),
            ({**cfg, "show_astrbot_stats": False, "height": 0}, messages["split_title_system"]),
        )
        urls: List[str] = []
        for section_cfg, default_title in sections:
            url = await self.render_dashboard(section_cfg, title=title or default_title, umo=umo)
            if url:
                urls.append(url)
        return urls

    async def render_dashboard(self, cfg: Dict[str, Any], title: str = "", umo: str = "") -> str:
        """Render the dashboard with an explicit configuration."""
        bg_image, background_fit_css = resolve_background(
            str(cfg.get("background_mode", "none")),
            str(cfg.get("background_url", "")),
            str(cfg.get("background_file", "")),
            bool(cfg.get("auto_background", True)),
            str(cfg.get("background_fit", "cover")),
        )

        render_data = await build_dashboard_render_data(
            self.context,
            cfg,
            title=title,
            bg_image=bg_image,
            background_fit_css=background_fit_css,
            umo=umo,
        )

        template_path = os.path.join(os.path.dirname(__file__), "templates", "apple_class.html")
        try:
            with open(template_path, "r", encoding="utf-8") as file:
                template = file.read()
        except Exception as exc:
            logger.error(f"Failed to load template: {exc}")
            return ""

        return await self.html_render(
            template,
            render_data,
            options={"width": render_data["canvas_width"], "height": render_data["canvas_height"]},
            umo=umo,
        )

    async def _handle_sysinfo(self, event: AstrMessageEvent, title: str = "", command_params: Optional[Dict[str, Any]] = None):
        urls = await self.get_sysinfo_urls(event, title, command_params=command_params)
        if not urls:
            yield event.plain_result(self._messages(event)["render_failed"])
            return
        if len(urls) == 1:
            yield event.image_result(urls[0])
            return
        components = [
            component
            for component in (_image_component_from_render_url(url) for url in urls)
            if component is not None
        ]
        if not components:
            yield event.plain_result(self._messages(event)["render_failed"])
            return
        yield event.chain_result(components)

    @filter.command("sysinfo")
    async def sysinfo(self, event: AstrMessageEvent, title: str = ""):
        # A profile or layout name selects that preset; anything else is a
        # title for the image.
        title, command_params = self._split_scene_argument(title)
        async for result in self._handle_sysinfo(event, title, command_params=command_params):
            yield result

    @filter.regex(r"^[/!！\.]?(?:系统状态|系统状态面板)(?:\s+(.*))?$")
    async def sysinfo_regex(self, event: AstrMessageEvent):
        msg = event.message_str.strip()
        match = re.match(r"^[/!！\.]?(?:系统状态|系统状态面板)(?:\s+(.*))?$", msg)
        title = match.group(1) if match and match.group(1) else ""
        async for result in self._handle_sysinfo(event, title):
            yield result


    @filter.command("sysinfo_history")
    async def sysinfo_history(self, event: AstrMessageEvent, hours: str = ""):
        async for result in self._handle_sysinfo_history(event, hours):
            yield result

    @filter.regex(r"^[/!！\.]?(?:系统历史趋势|系统趋势)(?:\s+(.*))?$")
    async def sysinfo_history_regex(self, event: AstrMessageEvent):
        msg = event.message_str.strip()
        match = re.match(r"^[/!！\.]?(?:系统历史趋势|系统趋势)(?:\s+(.*))?$", msg)
        hours = match.group(1) if match and match.group(1) else ""
        async for result in self._handle_sysinfo_history(event, hours):
            yield result

    @staticmethod
    def _split_scene_argument(argument: str) -> tuple:
        """Split an argument into a title and the preset it selects.

        "/sysinfo chat" renders the chat profile, "/sysinfo my title" renders
        the dashboard with that title.
        """
        text = str(argument or "").strip()
        if not text:
            return "", None
        key = text.lower()
        if key in PROFILE_PRESETS:
            return "", {"profile": key}
        if key in LAYOUT_PRESETS:
            return "", {"layout": key}
        if key in ("split", "multi"):
            return "", {"output_mode": "split"}
        if key == "single":
            return "", {"output_mode": "single"}
        return text, None

    async def _handle_sysinfo_history(self, event: AstrMessageEvent, hours: str = ""):
        locale = str(self._get_cfg(event).get("locale", "zh"))
        # The history command is about the trend panel; keep it one image.
        command_params: Dict[str, Any] = {"show_system_history_panel": True, "output_mode": "single"}
        if hours:
            try:
                command_params["history_chart_hours"] = max(1, min(72, int(hours)))
            except ValueError:
                yield event.plain_result(self._messages(event)["invalid_hours"])
                return
        title = self._messages(event)["history_title"]
        async for result in self._handle_sysinfo(event, title, command_params=command_params):
            yield result

    @filter.command("sysinfo_auto")
    async def sysinfo_auto(self, event: AstrMessageEvent, interval: str = ""):
        async for result in self._handle_sysinfo_auto(event, interval):
            yield result

    @filter.regex(r"^[/!！\.]?自动系统状态(?:\s+(.*))?$")
    async def sysinfo_auto_regex(self, event: AstrMessageEvent):
        msg = event.message_str.strip()
        match = re.match(r"^[/!！\.]?自动系统状态(?:\s+(.*))?$", msg)
        interval = match.group(1) if match and match.group(1) else ""
        async for result in self._handle_sysinfo_auto(event, interval):
            yield result

    async def _handle_sysinfo_auto(self, event: AstrMessageEvent, interval: str = ""):
        if not interval:
            help_text = str(self._get_cfg(event).get("sysinfo_auto_help", "")).strip()
            yield event.plain_result(help_text or self._messages(event)["auto_usage"])
            return

        self._reload_settings()
        umo = event.unified_msg_origin
        try:
            umo_dict = _normalize_umo_dict(umo)
            umo_key = _build_umo_key(umo_dict)
        except Exception as exc:
            yield event.plain_result(self._messages(event)["session_info_failed"].format(error=exc))
            return

        if interval.lower() == "off":
            removed = self._remove_session_tasks(umo_key, TASK_MODE_REPORT)
            self._save_tasks()
            if removed:
                yield event.plain_result(self._messages(event)["auto_disabled"])
            else:
                yield event.plain_result(self._messages(event)["auto_not_enabled"])
            return

        try:
            minutes = int(interval)
            if minutes < 1:
                yield event.plain_result(self._messages(event)["invalid_interval"])
                return

            self._remove_session_tasks(umo_key, TASK_MODE_REPORT)
            now = datetime.datetime.now().timestamp()
            task_id = f"report_{umo_key}_{now}"
            self.auto_tasks[task_id] = {
                "mode": TASK_MODE_REPORT,
                "interval": minutes,
                "umo_dict": umo_dict,
                "umo_key": umo_key,
                "created_at": now,
                "enabled": True,
            }
            self.last_run[task_id] = now
            self._save_tasks()

            messages = self._messages(event)
            url = await self.get_sysinfo_url(event, messages["test_title"])
            if url:
                yield event.image_result(url)
                yield event.plain_result(messages["auto_enabled"].format(minutes=minutes))
            else:
                yield event.plain_result(messages["test_send_failed"])
        except ValueError:
            yield event.plain_result(self._messages(event)["invalid_minutes"])

    @filter.command("sysinfo_alert")
    async def sysinfo_alert(self, event: AstrMessageEvent, interval: str = ""):
        async for result in self._handle_sysinfo_alert(event, interval):
            yield result

    @filter.regex(r"^[/!！\.]?系统状态告警(?:\s+(.*))?$")
    async def sysinfo_alert_regex(self, event: AstrMessageEvent):
        msg = event.message_str.strip()
        match = re.match(r"^[/!！\.]?系统状态告警(?:\s+(.*))?$", msg)
        interval = match.group(1) if match and match.group(1) else ""
        async for result in self._handle_sysinfo_alert(event, interval):
            yield result

    async def _handle_sysinfo_alert(self, event: AstrMessageEvent, interval: str = ""):
        cfg = self._get_cfg(event)
        locale = str(cfg.get("locale", "zh"))
        messages = self._messages(event)
        if not interval:
            help_text = str(cfg.get("sysinfo_alert_help", "")).strip()
            yield event.plain_result(help_text or messages["alert_usage"])
            return

        self._reload_settings()
        try:
            umo_dict = _normalize_umo_dict(event.unified_msg_origin)
            umo_key = _build_umo_key(umo_dict)
        except Exception as exc:
            yield event.plain_result(self._messages(event)["session_info_failed"].format(error=exc))
            return

        action = interval.strip().lower()
        if action == "off":
            removed = self._remove_session_tasks(umo_key, TASK_MODE_ALERT)
            self._save_tasks()
            if removed:
                yield event.plain_result(self._messages(event)["alert_disabled"])
            else:
                yield event.plain_result(self._messages(event)["alert_not_enabled"])
            return

        if action == "status":
            task_id = None
            task = None
            for found_task_id, found_task in self._iter_session_tasks(umo_key, TASK_MODE_ALERT):
                task_id = found_task_id
                task = found_task
                break
            payload = self._build_alert_status_payload(cfg, task_id, task)
            yield event.plain_result(json.dumps(payload, ensure_ascii=False, indent=2))
            return

        try:
            minutes = int(action)
            if minutes < 1:
                yield event.plain_result(self._messages(event)["invalid_interval"])
                return

            self._remove_session_tasks(umo_key, TASK_MODE_ALERT)
            now = datetime.datetime.now().timestamp()
            task_id = f"alert_{umo_key}_{now}"
            task = {
                "mode": TASK_MODE_ALERT,
                "interval": minutes,
                "umo_dict": umo_dict,
                "umo_key": umo_key,
                "created_at": now,
                "enabled": True,
                "alert_active": False,
                "last_alert_at": 0,
                "last_alert_metrics": [],
            }
            self.auto_tasks[task_id] = task

            snapshot = await self._collect_alert_snapshot(event)
            triggered = _evaluate_alert_metrics(snapshot, cfg)
            self.last_run[task_id] = now
            if triggered:
                task["alert_active"] = True
                task["last_alert_at"] = now
                task["last_alert_metrics"] = [
                    _format_alert_metric_line(item)
                    for item in triggered
                ]
            self.auto_tasks[task_id] = task
            self._save_tasks()

            status_text = messages["alert_status_normal"]
            if triggered:
                status_text = _format_alert_message(triggered, locale)
            yield event.plain_result(
                messages["alert_enabled"].format(minutes=minutes) + status_text
            )
        except ValueError:
            yield event.plain_result(self._messages(event)["invalid_minutes"])

    async def _run_report_task(self, task_id: str, task: Dict[str, Any], now: float):
        from astrbot.core.platform.sources.unified_message_origin import UnifiedMessageOrigin

        umo = UnifiedMessageOrigin(**task["umo_dict"])
        title = get_messages(str(self._get_cfg(umo).get("locale", "zh")))["report_title"]
        urls = await self.get_sysinfo_urls(umo, title)
        if urls:
            sent = await self._send_scheduler_chain(umo, image_urls=urls)
            if sent:
                self.last_run[task_id] = now
                self._save_tasks()

    async def _run_alert_task(self, task_id: str, task: Dict[str, Any], now: float):
        from astrbot.core.platform.sources.unified_message_origin import UnifiedMessageOrigin

        umo = UnifiedMessageOrigin(**task["umo_dict"])
        cfg = self._get_cfg(umo)
        locale = str(cfg.get("locale", "zh"))
        cooldown_sec = max(0, _safe_int(cfg.get("alert_cooldown_minutes"), 120)) * 60
        snapshot = await self._collect_alert_snapshot(umo)
        self._persist_history_snapshot(snapshot, timestamp=now)
        self._last_history_sample_at = now
        triggered = _evaluate_alert_metrics(snapshot, cfg)
        task["last_alert_metrics"] = [
            _format_alert_metric_line(item)
            for item in triggered
        ]

        if triggered:
            should_send = (not bool(task.get("alert_active"))) or cooldown_sec == 0 or (
                now - float(task.get("last_alert_at", 0) or 0) >= cooldown_sec
            )
            task["alert_active"] = True
            if should_send:
                image_url = ""
                if bool(cfg.get("alert_with_image", True)):
                    image_url = await self.get_sysinfo_url(
                        umo,
                        "告警快照" if locale == "zh" else "Alert Snapshot",
                        # The alert is about a host metric, so the snapshot
                        # shows the system status only.
                        command_params={"output_mode": "single", "show_astrbot_stats": False},
                    )
                alert_text = _format_alert_message(triggered, locale)
                history_cfg = self._get_history_cfg()
                context_text = build_alert_history_context(
                    locale=locale,
                    metric_keys=[item["key"] for item in triggered],
                    within_hours=int(history_cfg.get("context_hours", 1)),
                )
                if context_text:
                    alert_text = f"{alert_text}\n{context_text}"
                sent = await self._send_scheduler_chain(
                    umo,
                    text=alert_text,
                    image_url=image_url,
                )
                if sent:
                    task["last_alert_at"] = now
        else:
            if bool(task.get("alert_active")) and bool(cfg.get("alert_send_recovery", True)):
                await self._send_scheduler_chain(umo, text=_format_recovery_message(locale))
            task["alert_active"] = False
            task["last_alert_metrics"] = []

        self.auto_tasks[task_id] = task
        self.last_run[task_id] = now
        self._save_tasks()

    async def _scheduler_loop(self):
        logger.info("Sysinfo scheduler started")
        await asyncio.sleep(10)
        while True:
            try:
                self._load_tasks()
                now = datetime.datetime.now().timestamp()
                if not self.auto_tasks:
                    await asyncio.sleep(60)
                    continue

                for task_id, task in list(self.auto_tasks.items()):
                    try:
                        interval_sec = max(60, int(task.get("interval", 1)) * 60)
                        last_run = float(self.last_run.get(task_id, 0) or 0)
                        if now - last_run < interval_sec:
                            continue
                        task_mode = str(task.get("mode") or TASK_MODE_REPORT)
                        if task_mode == TASK_MODE_ALERT:
                            await self._run_alert_task(task_id, task, now)
                        else:
                            await self._run_report_task(task_id, task, now)
                    except Exception as exc:
                        logger.error(f"Scheduler failed for task {task_id}: {exc}")
            except Exception as exc:
                logger.error(f"Scheduler loop error: {exc}")
            await asyncio.sleep(60)

    @filter.command("sysinfo_conf")
    async def sysinfo_conf(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_conf(event):
            yield result

    @filter.regex(r"^[/!！\.]?系统状态配置$")
    async def sysinfo_conf_regex(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_conf(event):
            yield result

    async def _handle_sysinfo_conf(self, event: AstrMessageEvent):
        cfg = self._get_cfg(event)
        interesting_keys = [
            "theme",
            "width",
            "height",
            "auto_background",
            "background_mode",
            "bottom_right_panel",
            "show_network_per_iface",
            "process_sort_key",
            "alert_cpu_percent",
            "alert_memory_percent",
            "alert_disk_percent",
            "alert_swap_percent",
            "alert_gpu_percent",
            "alert_temperature_c",
            "alert_battery_percent",
            "alert_container_stopped",
            "alert_cooldown_minutes",
            "alert_send_recovery",
            "alert_with_image",
            "enable_system_history",
            "show_system_history_panel",
            "history_sample_minutes",
            "history_retention_hours",
            "history_chart_hours",
            "history_chart_points",
            "history_alert_context_hours",
            "enable_deep_host_metrics",
            "show_battery_card",
            "show_temperature_card",
            "show_gpu_card",
            "show_container_card",
        ]
        info = {key: cfg.get(key) for key in interesting_keys}
        yield event.plain_result(json.dumps(info, ensure_ascii=False, indent=2))

    @filter.command("sysinfo_disks")
    async def sysinfo_disks(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_disks(event):
            yield result

    @filter.regex(r"^[/!！\.]?系统磁盘列表$")
    async def sysinfo_disks_regex(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_disks(event):
            yield result

    @filter.command("sysinfo_stats_diag")
    async def sysinfo_stats_diag(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_stats_diag(event):
            yield result

    @filter.regex(r"^[/!！\.]?系统状态统计诊断$")
    async def sysinfo_stats_diag_regex(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_stats_diag(event):
            yield result

    async def _handle_sysinfo_stats_diag(self, event: AstrMessageEvent):
        stats = await collect_astrbot_dashboard_stats(self.context, hours=24, umo=str(event.unified_msg_origin))
        payload = build_stats_diagnostics_payload(stats)
        yield event.plain_result(json.dumps(payload, ensure_ascii=False, indent=2))


    @filter.command("sysinfo_host_diag")
    async def sysinfo_host_diag(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_host_diag(event):
            yield result

    @filter.regex(r"^[/!！\.]?系统主机诊断$")
    async def sysinfo_host_diag_regex(self, event: AstrMessageEvent):
        async for result in self._handle_sysinfo_host_diag(event):
            yield result

    async def _handle_sysinfo_host_diag(self, event: AstrMessageEvent):
        cfg = self._get_cfg(event)
        sysinfo = await collect_system_info(
            show_cpu=False,
            show_memory=False,
            show_swap=False,
            show_disk=False,
            show_disk_total=False,
            show_network=False,
            show_network_per_iface=False,
            show_top_processes=False,
            top_n=1,
            process_sort_key="cpu",
            enable_deep_host_metrics=True,
            show_battery=True,
            show_temperature=True,
            show_gpu=True,
            show_containers=True,
        )
        payload = _build_host_diagnostics_payload(sysinfo, cfg)
        yield event.plain_result(json.dumps(payload, ensure_ascii=False, indent=2))

    async def _handle_sysinfo_disks(self, event: AstrMessageEvent):
        cfg = self._get_cfg(event)
        partitions = norm_mounts(cfg.get("disk_partitions", []))
        disks, _, _ = list_disks(partitions)
        yield event.plain_result(json.dumps(disks, ensure_ascii=False, indent=2))
