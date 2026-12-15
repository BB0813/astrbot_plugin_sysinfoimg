# V2.8.2 Release Notes

## Summary

V2.8.2 is a corrective release. It repairs user-visible damage that shipped in
V2.8.1 — corrupted alert text, broken Chinese command aliases, and placeholder
config descriptions — and removes the ways the plugin could stall the bot or
outlive its own reload.

## Fixed

- Restore the Chinese and English alert messages, which rendered as `?? ???????`
  instead of readable text
- Restore the degree-Celsius sign in temperature alerts and host diagnostics
- Restore the plugin description in the AstrBot plugin store, which was
  double-encoded mojibake
- Restore the seven config descriptions that the WebUI showed as `????????`
  (`enable_deep_host_metrics`, the four deep-host card toggles,
  `alert_gpu_percent`, and `alert_temperature_c`)
- Fix the Chinese command aliases so they capture their arguments again:
  `系统历史趋势 24` and `系统状态告警 30` previously never matched at all
- Fix `/sysinfo_disks`, which imported `monitor` absolutely and raised
  ImportError when the plugin was loaded as a package
- Keep the mount name on disk alerts when a single partition is the peak, and
  label the aggregate as `总览` instead of dropping the attribution
- Stop session keys from colliding: `abc` + `def` and `ab` + `cdef` used to
  produce the same task key
- Title scheduled reports in the configured locale instead of always in English
- Respect the configured locale in command replies, which were hardcoded to
  Chinese even though `locale` was advertised as an interface-language setting

## Performance and Stability

- Run the `nvidia-smi` and `docker ps` probes in worker threads and probe them
  concurrently, so a slow Docker daemon no longer blocks the whole bot
- Resolve process command lines lazily instead of reading `/proc/<pid>/cmdline`
  for every process on the host
- Cache the detected Linux distribution instead of re-running `lsb_release`
- Cache the encoded background image instead of re-reading and re-encoding it
  on every render, and emit a valid MIME type (`image/jpeg`, not `image/jpg`)
- Start the scheduler and history loops in `initialize()` and cancel them in
  `terminate()`, so reloading the plugin no longer leaves an orphaned scheduler
  running that keeps sending reports
- Pass the session origin to the renderer so a session-bound render endpoint is
  honoured
- Store `system_history.json` compactly, since it is rewritten on every sample
- Keep runtime state out of the plugin source tree: `system_history.json` and
  `auto_tasks.json` now live in AstrBot's plugin data directory, with existing
  files migrated over on first run

## Cleanup

- Remove the duplicated theme presets and theme-token helpers from `main.py`;
  the canonical versions live in `dashboard_runtime.py`, and the copies in
  `main.py` had drifted, so editing them had no effect
- Remove the unused `get_top_processes()` and `net_sample()` helpers from
  `monitor.py`
- Remove the unused runtime collector from `main.py`
- Stop tracking `system_history.json`, which had committed real host telemetry
  to the repository

## Added

- Add a pytest suite under `tests/` covering alert wording, disk alert
  attribution, session keys, command regexes, background caching, plugin
  lifecycle, and config schema consistency

## Artifacts

- WebUI upload package: `dist/sysinfoimg_V2.8.2_astrbot_upload.zip`
- Manual install package: `dist/sysinfoimg_V2.8.2_manual_folder.zip`

## Suggested Checks

- Run `/sysinfo` and confirm the dashboard still renders correctly
- Run `/sysinfo_alert 5` on a host under load and confirm the alert text is
  readable and names the triggering metric
- Run `系统历史趋势 24` and `系统状态告警 30` and confirm both now respond
- Open the WebUI config page and confirm the deep-host and alert descriptions
  are readable
- Reload the plugin twice and confirm only one scheduled report is sent per
  interval
