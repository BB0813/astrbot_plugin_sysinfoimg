import os
import base64
import platform
import subprocess
import logging
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger("astrbot")

_DISTRO_CACHE: Optional[str] = None

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
_PLUGIN_DATA_DIR_CACHE: Optional[str] = None


def get_plugin_data_dir(plugin_name: str = "sysinfoimg") -> str:
    """Return a writable directory for this plugin's runtime state.

    AstrBot keeps plugin runtime data under ``<data>/plugin_data/<plugin>/``,
    which is removed when the plugin is uninstalled. Writing history samples
    and task state into the plugin source tree instead would leave untracked
    files behind on every install and, on a checkout, commit host telemetry
    into version control.

    Falls back to a local ``data/`` directory when AstrBot is not importable
    (tests, manual runs) or when the AstrBot data directory is not writable.
    """
    global _PLUGIN_DATA_DIR_CACHE
    if _PLUGIN_DATA_DIR_CACHE is not None:
        return _PLUGIN_DATA_DIR_CACHE

    candidates = []
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path
        candidates.append(os.path.join(get_astrbot_data_path(), "plugin_data", plugin_name))
    except Exception:
        pass
    candidates.append(os.path.join(CURRENT_DIR, "data"))

    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            probe = os.path.join(path, ".write_probe")
            with open(probe, "w", encoding="utf-8") as file:
                file.write("ok")
            os.remove(probe)
            _PLUGIN_DATA_DIR_CACHE = path
            return path
        except Exception:
            continue

    _PLUGIN_DATA_DIR_CACHE = CURRENT_DIR
    return CURRENT_DIR


def migrate_runtime_file(legacy_path: str, target_path: str) -> None:
    """Move a runtime file from the plugin directory into the data directory.

    Older releases stored their runtime files next to the plugin source. The
    first run after the upgrade moves them over so existing history samples
    and scheduled tasks are not lost.
    """
    if not legacy_path or not target_path:
        return
    if os.path.abspath(legacy_path) == os.path.abspath(target_path):
        return
    if os.path.exists(target_path) or not os.path.exists(legacy_path):
        return
    try:
        os.replace(legacy_path, target_path)
    except Exception as exc:
        logger.warning(f"Could not migrate {legacy_path} to {target_path}: {exc}")


def detect_linux_distro() -> str:
    """Detect Linux distribution.

    The result cannot change while the process is running, so it is cached:
    the lookup shells out to ``lsb_release`` on hosts without /etc/os-release.
    """
    global _DISTRO_CACHE
    if _DISTRO_CACHE is not None:
        return _DISTRO_CACHE

    result = "unknown"
    try:
        if os.path.exists('/etc/os-release'):
            with open('/etc/os-release', 'r') as f:
                for line in f:
                    if line.startswith('ID='):
                        result = line.split('=')[1].strip().strip('"').lower()
                        break

        if result == "unknown":
            try:
                proc = subprocess.run(['lsb_release', '-i'], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                if proc.stdout:
                    result = proc.stdout.split(':')[1].strip().lower()
            except Exception:
                pass

        if result == "unknown":
            if os.path.exists('/usr/bin/apt-get'):
                result = 'ubuntu'
            elif os.path.exists('/usr/bin/dnf'):
                result = 'fedora'
            elif os.path.exists('/usr/bin/yum'):
                result = 'centos'
            elif os.path.exists('/usr/bin/zypper'):
                result = 'opensuse'
            elif os.path.exists('/usr/bin/pacman'):
                result = 'arch'
    except Exception as e:
        logger.warning(f"Failed to detect Linux distro: {e}")
        result = 'unknown'

    _DISTRO_CACHE = result
    return result

COMMON_CHINESE_FONT_PATHS = [
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/wqy-microhei/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
]

FONT_PACKAGES_BY_DISTRO = {
    'ubuntu': ['fonts-wqy-microhei', 'fonts-wqy-zenhei', 'fonts-noto-cjk'],
    'debian': ['fonts-wqy-microhei', 'fonts-wqy-zenhei', 'fonts-noto-cjk'],
    'linuxmint': ['fonts-wqy-microhei', 'fonts-wqy-zenhei', 'fonts-noto-cjk'],
    'fedora': ['wqy-microhei-fonts', 'wqy-zenhei-fonts', 'google-noto-cjk-fonts-common'],
    'centos': ['wqy-microhei-fonts', 'wqy-zenhei-fonts', 'google-noto-cjk-fonts-common'],
    'redhat': ['wqy-microhei-fonts', 'wqy-zenhei-fonts', 'google-noto-cjk-fonts-common'],
    'opensuse': ['wqy-microhei-fonts', 'wqy-zenhei-fonts', 'google-noto-cjk-fonts'],
    'arch': ['ttf-wqy-microhei', 'ttf-wqy-zenhei', 'noto-fonts-cjk'],
}


def _recommended_font_packages(distro: str) -> str:
    packages = FONT_PACKAGES_BY_DISTRO.get(distro, [])
    return ' '.join(packages)


def check_chinese_fonts():
    """Log a warning on Linux when common Chinese fonts appear to be missing."""
    if platform.system() == "Windows":
        return

    try:
        distro = detect_linux_distro()
        logger.info(f"Detected Linux distro for font check: {distro}")
        if any(os.path.exists(path) for path in COMMON_CHINESE_FONT_PATHS):
            logger.info("Chinese fonts seem to be present.")
            return

        package_hint = _recommended_font_packages(distro)
        if package_hint:
            logger.warning(
                "Chinese fonts were not detected. Please install them manually before rendering, for example: %s",
                package_hint,
            )
        else:
            logger.warning(
                "Chinese fonts were not detected. Please install a CJK font package manually before rendering.",
            )
    except Exception as e:
        logger.warning(f"Chinese font check failed: {e}")


def install_chinese_fonts():
    """Backward-compatible alias that now only checks font availability."""
    check_chinese_fonts()

def fmt_bytes(n: int) -> str:
    """Format bytes to human-readable string."""
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    step = 0
    value = float(n)
    while value >= 1024 and step < len(units) - 1:
        value /= 1024
        step += 1
    return f"{value:.1f}{units[step]}"

def fmt_duration(seconds: float) -> str:
    """Format seconds to duration string."""
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    minutes = int((seconds % 3600) // 60)
    if days > 0:
        return f"{days}d {hours}h {minutes}m"
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"

def fmt_rate(b_per_sec: float) -> str:
    """Format bytes per second to rate string."""
    value = float(b_per_sec)
    if value < 1024:
        return f"{int(value)} B/s"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB/s"
    if value < 1024 * 1024 * 1024:
        return f"{value / 1024 / 1024:.1f} MB/s"
    return f"{value / 1024 / 1024 / 1024:.2f} GB/s"

def merge_config(plugin_config: Dict[str, Any],
                 session_config: Optional[Dict[str, Any]],
                 command_params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    effective = dict(plugin_config or {})
    if session_config and isinstance(session_config, dict):
        for key in list(effective.keys()):
            if key in session_config:
                effective[key] = session_config[key]
    if command_params and isinstance(command_params, dict):
        for key, value in command_params.items():
            if value is not None:
                effective[key] = value
    return effective

_MIME_BY_EXT = {
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "png": "png",
    "webp": "webp",
    "gif": "gif",
    "bmp": "bmp",
    "svg": "svg+xml",
    "avif": "avif",
}

# Cache of base64-encoded background files keyed by (resolved path, mtime, size).
# Scheduled reports re-render the same background over and over, so re-reading and
# re-encoding the file every time is pure overhead.
_BACKGROUND_CACHE: Dict[str, Tuple[str, str]] = {}


def _background_mime(ext: str) -> str:
    key = (ext or "").strip().lower().lstrip(".")
    return f"image/{_MIME_BY_EXT.get(key, key or 'jpeg')}"


def resolve_background(mode: str,
                       url: str,
                       file_path: str,
                       auto_background: bool,
                       fit: str) -> Tuple[str, str]:
    """Resolve background image URL/data and CSS fit property."""
    if auto_background and mode == "none":
        if url:
            mode = "url"
        elif file_path:
            mode = "file"

    bg_image = ""
    if mode == "url" and url:
        bg_image = url
    elif mode == "file" and file_path:
        try:
            fp = file_path
            if not os.path.isabs(fp):
                if not os.path.exists(fp):
                    parent = os.path.dirname(os.path.dirname(__file__))
                    if os.path.exists(os.path.join(parent, fp)):
                        fp = os.path.join(parent, fp)
                    else:
                        fp = os.path.join(os.path.dirname(__file__), fp)

            stat = os.stat(fp)
            cache_key = os.path.abspath(fp)
            cached = _BACKGROUND_CACHE.get(cache_key)
            if cached and cached[0] == str(stat.st_mtime_ns) and cached[1] == str(stat.st_size):
                bg_image = cached[2]
            else:
                with open(fp, "rb") as f:
                    data = f.read()
                ext = os.path.splitext(fp)[1][1:] or "jpeg"
                encoded = "data:" + _background_mime(ext) + ";base64," + base64.b64encode(data).decode()
                _BACKGROUND_CACHE[cache_key] = (str(stat.st_mtime_ns), str(stat.st_size), encoded)
                bg_image = encoded
        except Exception:
            bg_image = ""

    if fit == "fill":
        fit_css = "100% 100%"
    elif fit == "contain":
        fit_css = "contain"
    else:
        fit_css = "cover"

    return bg_image, fit_css

LABELS = {
    "zh": {
        "cpu": "CPU",
        "memory": "内存",
        "disk": "磁盘",
        "network": "网络",
        "swap": "交换内存",
        "total": "总览",
        "no_part": "无可用分区",
        "top": "进程榜单",
        "powered": "Powered by AstrBot",
        "system_info": "系统信息",
        "basic_info": "基础信息",
        "hostname": "主机名",
        "processor": "处理器",
        "kernel": "内核版本",
        "uptime": "运行时长",
        "load_avg": "系统负载",
        "current_time": "当前时间",
        "upload": "上传速率",
        "download": "下载速率",
        "interfaces": "网卡明细",
        "summary": "摘要",
        "disk_usage": "磁盘占用",
        "used": "已用",
        "total_capacity": "总容量",
        "status": "状态",
        "user": "用户",
        "usage": "占用",
        "no_data": "暂无数据",
        "auto_layout": "自适应布局",
        "astrbot": "AstrBot",
        "dashboard_user": "Dashboard 用户",
        "provider": "当前提供商",
        "model": "当前模型",
        "plugins": "插件数",
        "platforms": "平台数",
        "providers": "提供商数"
    },
    "en": {
        "cpu": "CPU",
        "memory": "Memory",
        "disk": "Disk",
        "network": "Network",
        "swap": "Swap",
        "total": "Total",
        "no_part": "No partitions",
        "top": "Top Processes",
        "powered": "Powered by AstrBot",
        "system_info": "System Info",
        "basic_info": "Overview",
        "hostname": "Hostname",
        "processor": "Processor",
        "kernel": "Kernel",
        "uptime": "Uptime",
        "load_avg": "Load Average",
        "current_time": "Current Time",
        "upload": "Upload",
        "download": "Download",
        "interfaces": "Interfaces",
        "summary": "Summary",
        "disk_usage": "Disk Usage",
        "used": "Used",
        "total_capacity": "Total",
        "status": "Status",
        "user": "User",
        "usage": "Usage",
        "no_data": "No data",
        "auto_layout": "Adaptive Layout",
        "astrbot": "AstrBot",
        "dashboard_user": "Dashboard User",
        "provider": "Current Provider",
        "model": "Current Model",
        "plugins": "Plugins",
        "platforms": "Platforms",
        "providers": "Providers"
    }
}

def get_labels(locale: str) -> Dict[str, str]:
    if locale not in LABELS:
        locale = "en"

    labels = {}
    for key in LABELS["en"].keys():
        if locale in LABELS and key in LABELS[locale]:
            labels[f"label_{key}"] = LABELS[locale][key]
        else:
            labels[f"label_{key}"] = LABELS["en"][key]
    return labels


MESSAGES = {
    "zh": {
        "render_failed": "生成图片失败，请检查日志。",
        "invalid_hours": "请输入有效的小时数，例如：/sysinfo_history 24。",
        "auto_usage": "请提供间隔分钟数，例如：sysinfo_auto 60。输入 off 关闭。",
        "alert_usage": "请使用 /sysinfo_alert <分钟> 开启阈值告警，输入 status 查看状态，输入 off 关闭。",
        "session_info_failed": "无法获取会话信息：{error}",
        "auto_disabled": "已关闭当前会话的自动发送。",
        "auto_not_enabled": "当前会话没有开启定时发送。",
        "alert_disabled": "已关闭当前会话的阈值告警。",
        "alert_not_enabled": "当前会话没有开启阈值告警。",
        "invalid_interval": "间隔必须大于等于 1 分钟。",
        "invalid_minutes": "请输入有效的分钟数。",
        "auto_enabled": "✅ 已开启自动发送，每 {minutes} 分钟发送一次。",
        "alert_enabled": "✅ 已开启阈值告警，每 {minutes} 分钟检查一次。",
        "test_send_failed": "❌ 测试发送失败，请检查日志。",
        "alert_status_normal": "当前状态正常。",
        "report_title": "定时报告",
        "test_title": "测试报告",
        "history_title": "系统历史趋势",
        "split_title_astrbot": "AstrBot 统计",
        "split_title_system": "系统状态",
    },
    "en": {
        "render_failed": "Failed to generate the image, please check the logs.",
        "invalid_hours": "Please enter a valid number of hours, for example: /sysinfo_history 24.",
        "auto_usage": "Please provide the interval in minutes, for example: sysinfo_auto 60. Use off to disable.",
        "alert_usage": "Use /sysinfo_alert <minutes> to enable threshold alerts, status to inspect, off to disable.",
        "session_info_failed": "Could not resolve the session information: {error}",
        "auto_disabled": "Scheduled reporting has been disabled for this session.",
        "auto_not_enabled": "Scheduled reporting is not enabled for this session.",
        "alert_disabled": "Threshold alerts have been disabled for this session.",
        "alert_not_enabled": "Threshold alerts are not enabled for this session.",
        "invalid_interval": "The interval must be at least 1 minute.",
        "invalid_minutes": "Please enter a valid number of minutes.",
        "auto_enabled": "✅ Scheduled reporting enabled, sending every {minutes} minutes.",
        "alert_enabled": "✅ Threshold alerts enabled, checking every {minutes} minutes.",
        "test_send_failed": "❌ The test render failed, please check the logs.",
        "alert_status_normal": "Current status is normal.",
        "report_title": "Scheduled Report",
        "test_title": "Test Report",
        "history_title": "System History",
        "split_title_astrbot": "AstrBot Stats",
        "split_title_system": "System Status",
    },
}


def get_messages(locale: str) -> Dict[str, str]:
    """Return the user-facing message catalog for the given locale."""
    if locale not in MESSAGES:
        locale = "en"
    return dict(MESSAGES[locale])

