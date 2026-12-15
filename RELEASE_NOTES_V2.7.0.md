# V2.7.0 Release Notes

## 版本概述

本次发布完成 Phase 2 的第一阶段交付。
主要新增本地历史采样与趋势看板能力。

## 新增功能

- 新增本地历史采样，默认每 5 分钟记录一次 CPU 等关键指标
- 新增 `/sysinfo_history [小时]` 指令，输出带历史趋势面板的看板
- 主看板新增 CPU、内存、磁盘、网络四类趋势卡片
- 告警消息附带最近一段时间的峰值与波动摘要
- 历史数据保存在本地 `system_history.json`，并按保留时长自动裁剪

## 本版新增配置

- `enable_system_history`
- `show_system_history_panel`
- `history_sample_minutes`
- `history_retention_hours`
- `history_chart_hours`
- `history_chart_points`
- `history_alert_context_hours`

## 指令兼容性说明

- `/sysinfo` 行为保持不变
- `/sysinfo_auto` 定时发送保持不变
- `/sysinfo_alert` 阈值告警保持不变
- `/sysinfo_stats_diag` 仍用于诊断 AstrBot 统计数据来源

## 安装与构建产物

- WebUI 上传包：`dist/sysinfoimg_V2.7.0_astrbot_upload.zip`
- 覆盖安装时保留原有 `metadata.yaml`，若 zip 中缺少该文件请以仓库里的 `metadata.yaml` 为准
- 首次安装后请在 AstrBot WebUI 中确认插件已启用，并检查 `metadata.yaml`
- 手动安装目录：`release_upload_V2.7.0/sysinfoimg`，对应压缩包 `dist/sysinfoimg_V2.7.0_manual_folder.zip`

## 环境要求

- 需要 AstrBot `v4.25.x` 或更高版本
- 插件目录名需与 `metadata.name` 保持一致，升级时不要重命名插件目录

## 建议验证项

- 运行 `/sysinfo` 确认主看板与趋势面板渲染正常
- 运行 `/sysinfo_history 24` 确认 24 小时趋势正常
- 运行 `/sysinfo_alert` 确认阈值告警与波动摘要正常
- 运行 `/sysinfo_stats_diag` 确认 AstrBot 统计数据来源正常
