# V2.8.0 Release Notes

## 概述

本次发布完成 Phase 3 的第一阶段交付，把深度主机指标纳入看板采集。
现有的 `/sysinfo`、`/sysinfo_alert`、`/sysinfo_history`、`/sysinfo_stats_diag` 指令保持兼容。

## 新增功能

- 新增配置项 `enable_deep_host_metrics`，用于开关深度主机指标采集
- 采集 GPU 利用率与温度，并在可用时展示显存占用
- 采集电池状态与温度传感器数据
- 支持 `bottom_right_panel=deep_host` 深度主机明细面板
- 支持多 GPU 明细展示
- 支持 GPU 与容器相关阈值告警

## 相关配置

- `enable_deep_host_metrics`
- `show_battery_card`
- `show_temperature_card`
- `show_gpu_card`
- `show_container_card`
- `alert_gpu_percent`
- `alert_temperature_c`
- `bottom_right_panel=deep_host`

## 修复与优化

- 深度主机指标按主机能力自动降级
- 深度指标采集与卡片显隐解耦
- GPU 数据来源优先使用 `nvidia-smi`
- 容器数据来源优先使用 Docker 命令
- 任一探测不可用时自动回退，不影响基础看板渲染

## 兼容性

- 继续支持 AstrBot `v4.25.x` 系列
- 插件 `metadata.yaml` 保持不变，可直接通过 WebUI 覆盖升级
- 深度主机指标依赖 GPU 与 Docker 探测能力，缺失时仅隐藏对应指标

## 构建产物

- WebUI 上传包：`dist/sysinfoimg_V2.8.0_astrbot_upload.zip`
- 手动安装包：`dist/sysinfoimg_V2.8.0_manual_folder.zip`

## 建议验证

- 运行 `/sysinfo` 确认看板渲染正常
- 运行 `/sysinfo_history 24` 确认历史趋势面板渲染正常
- 运行 `/sysinfo_stats_diag` 确认 AstrBot 统计数据来源诊断正常
- 在具备 GPU 的主机上确认深度主机指标显示正常
