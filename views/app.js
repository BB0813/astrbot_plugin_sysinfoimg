/* Visual config page for the sysinfoimg plugin.
 *
 * Talks to the AstrBot dashboard API through the plugin page bridge:
 *   - GET  /api/plugins/config?plugin_id=sysinfoimg   read the config
 *   - PUT  /api/plugins/config                        write the config
 *   - GET  /api/plug/sysinfoimg/preview?config=...   render a preview
 */
(function () {
    "use strict";

    var PLUGIN_ID = "sysinfoimg";
    var CONFIG_ENDPOINT = "/api/plugins/config";
    var PREVIEW_ENDPOINT = "/api/plug/" + PLUGIN_ID + "/preview";

    var PROFILES = ["default", "chat", "personal", "lightweight"];
    var LAYOUTS = ["vertical", "horizontal", "compact", "system_only", "astrbot_only"];
    var THEMES = ["custom_dashboard", "dark_glass", "light_card", "neon"];

    var TOGGLES = [
        "show_cpu", "show_memory", "show_swap", "show_disk",
        "show_network", "show_top_processes", "show_system_history_panel"
    ];

    var bridge = window.AstrBotPluginPage || window.AstrBotPluginView || null;
    var originalConfig = {};
    var currentConfig = {};
    var refreshTimer = null;

    function $(id) { return document.getElementById(id); }

    function setStatus(text, isError) {
        var node = $("status");
        node.textContent = text;
        node.className = isError ? "status error" : "status";
    }

    function toast(text, isError) {
        var node = $("toast");
        node.textContent = text;
        node.hidden = false;
        node.className = isError ? "toast error" : "toast";
        window.clearTimeout(node._timer);
        node._timer = window.setTimeout(function () { node.hidden = true; }, 3200);
    }

    function fillSelect(id, options) {
        var select = $(id);
        select.innerHTML = "";
        options.forEach(function (option) {
            var node = document.createElement("option");
            node.value = option;
            node.textContent = option;
            select.appendChild(node);
        });
    }

    function syncColor(kind) {
        var picker = $(kind + "_color");
        var text = $(kind + "_color_text");
        if (text.value && /^#[0-9a-fA-F]{6}$/.test(text.value)) {
            picker.value = text.value;
        } else {
            text.value = picker.value;
        }
    }

    function readForm() {
        var config = {};
        PROFILES.concat(LAYOUTS).forEach(function (key) {});
        config.profile = $("profile").value;
        config.layout = $("layout").value;
        config.theme = $("theme").value;
        config.background_mode = $("background_mode").value;
        config.background_url = $("background_url").value.trim();
        config.background_file = $("background_file").value.trim();
        config.background_fit = $("background_fit").value;
        config.accent_color = $("accent_color_text").value.trim() || $("accent_color").value;
        config.text_color = $("text_color_text").value.trim() || $("text_color").value;
        config.width = parseInt($("width").value, 10) || 960;
        config.render_scale = parseInt($("render_scale").value, 10) || 3;
        config.locale = $("locale").value;
        config.bottom_right_panel = $("bottom_right_panel").value;
        config.title = $("title").value.trim();
        TOGGLES.forEach(function (key) {
            config[key] = $(key).checked;
        });
        return config;
    }

    function writeForm(config) {
        $("profile").value = config.profile || "default";
        $("layout").value = config.layout || "vertical";
        $("theme").value = config.theme || "custom_dashboard";
        $("background_mode").value = config.background_mode || "none";
        $("background_url").value = config.background_url || "";
        $("background_file").value = config.background_file || "";
        $("background_fit").value = config.background_fit || "cover";
        var accent = config.accent_color || "#7c6cff";
        var text = config.text_color || "#f8fafc";
        $("accent_color").value = accent;
        $("accent_color_text").value = accent;
        $("text_color").value = text;
        $("text_color_text").value = text;
        $("width").value = config.width || 960;
        $("render_scale").value = config.render_scale || 3;
        $("locale").value = config.locale || "zh";
        $("bottom_right_panel").value = config.bottom_right_panel || "processes";
        $("title").value = config.title || "";
        TOGGLES.forEach(function (key) {
            var node = $(key);
            if (node) { node.checked = config[key] !== false; }
        });
        $("width_value").textContent = $("width").value;
        $("render_scale_value").textContent = $("render_scale").value + "×";
    }

    function unwrap(payload) {
        if (payload && typeof payload === "object" && "data" in payload) {
            return payload.data;
        }
        return payload;
    }

    function apiGet(endpoint, params) {
        if (!bridge || typeof bridge.apiGet !== "function") {
            return Promise.reject(new Error("当前 AstrBot 版本不支持插件页面接口"));
        }
        return bridge.apiGet(endpoint, params).then(unwrap);
    }

    function apiPost(endpoint, body) {
        if (!bridge || typeof bridge.apiPost !== "function") {
            return Promise.reject(new Error("当前 AstrBot 版本不支持插件页面接口"));
        }
        return bridge.apiPost(endpoint, body).then(unwrap);
    }

    function loadConfig() {
        setStatus("正在读取配置…");
        return apiGet(CONFIG_ENDPOINT, { plugin_id: PLUGIN_ID }).then(function (data) {
            var config = (data && data.config) || data || {};
            originalConfig = JSON.parse(JSON.stringify(config));
            currentConfig = JSON.parse(JSON.stringify(config));
            writeForm(config);
            setStatus("已载入当前配置");
            return refreshPreview();
        }).catch(function (error) {
            setStatus("读取配置失败：" + error.message, true);
            toast("读取配置失败：" + error.message, true);
        });
    }

    function refreshPreview() {
        currentConfig = readForm();
        setStatus("正在渲染预览…");
        return apiGet(PREVIEW_ENDPOINT, { config: JSON.stringify(currentConfig) })
            .then(function (data) {
                var url = (data && data.url) || "";
                var image = $("preview-image");
                if (!url) {
                    image.classList.remove("ready");
                    setStatus("预览渲染失败", true);
                    return;
                }
                image.onload = function () {
                    setStatus("预览已更新");
                };
                image.onerror = function () {
                    setStatus("预览图片加载失败", true);
                };
                image.src = url;
                image.classList.add("ready");
                $("preview-empty").style.display = "none";
            })
            .catch(function (error) {
                setStatus("预览失败：" + error.message, true);
                toast("预览失败：" + error.message, true);
            });
    }

    function scheduleRefresh() {
        window.clearTimeout(refreshTimer);
        refreshTimer = window.setTimeout(refreshPreview, 420);
    }

    function saveConfig() {
        currentConfig = readForm();
        setStatus("正在保存…");
        return apiPost(CONFIG_ENDPOINT, {
            plugin_id: PLUGIN_ID,
            config: currentConfig
        }).then(function () {
            originalConfig = JSON.parse(JSON.stringify(currentConfig));
            setStatus("已保存");
            toast("配置已保存");
        }).catch(function (error) {
            setStatus("保存失败：" + error.message, true);
            toast("保存失败：" + error.message, true);
        });
    }

    function exportConfig() {
        currentConfig = readForm();
        var payload = JSON.stringify(currentConfig, null, 2);
        try {
            navigator.clipboard.writeText(payload).then(function () {
                toast("配置已复制到剪贴板");
            }, function () {
                downloadConfig(payload);
            });
        } catch (error) {
            downloadConfig(payload);
        }
    }

    function downloadConfig(payload) {
        var blob = new Blob([payload], { type: "application/json" });
        var url = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = url;
        link.download = "sysinfoimg_config.json";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
        toast("配置已下载");
    }

    function bind() {
        $("refresh-btn").addEventListener("click", refreshPreview);
        $("save-btn").addEventListener("click", saveConfig);
        $("export-btn").addEventListener("click", exportConfig);
        $("reset-btn").addEventListener("click", function () {
            writeForm(originalConfig);
            refreshPreview();
        });

        document.querySelectorAll(".controls input, .controls select").forEach(function (node) {
            node.addEventListener("change", function () {
                if (node.type === "checkbox") { scheduleRefresh(); return; }
                if (node.id === "width") { $("width_value").textContent = node.value; }
                if (node.id === "render_scale") { $("render_scale_value").textContent = node.value + "×"; }
                scheduleRefresh();
            });
        });

        ["accent_color", "text_color"].forEach(function (kind) {
            $(kind + "_color").addEventListener("input", function () {
                $(kind + "_color_text").value = this.value;
                scheduleRefresh();
            });
            $(kind + "_color_text").addEventListener("change", function () {
                syncColor(kind);
                scheduleRefresh();
            });
        });
    }

    function start() {
        fillSelect("profile", PROFILES);
        fillSelect("layout", LAYOUTS);
        fillSelect("theme", THEMES);
        bind();

        if (!bridge || typeof bridge.ready !== "function") {
            setStatus("未检测到 AstrBot 插件页面桥接", true);
            toast("未检测到 AstrBot 插件页面桥接", true);
            return;
        }
        bridge.ready().then(loadConfig).catch(function (error) {
            setStatus("初始化失败：" + error.message, true);
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }
})();
