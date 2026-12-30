# V3.0.0 Release Notes

## Summary

V3.0.0 is a large corrective and feature release.

It repairs user-visible damage that shipped in V2.8.1 — corrupted alert text,
broken Chinese command aliases, and placeholder config descriptions — fixes the
measurements the dashboard reported, redesigns the image, and adds the profile
and layout presets together with a visual config page.

## Added

- Add named profiles: `default`, `chat`, `personal` and `lightweight`
- Add layout presets: `vertical`, `horizontal`, `compact`, `system_only` and
  `astrbot_only`
- Select a profile or layout straight from the command, for example
  `/sysinfo chat` or `/sysinfo horizontal`; any other argument is still used
  as the image title
- Add `output_mode=split` to send the AstrBot statistics and the system
  status as two images in one message; `/sysinfo split` and `/sysinfo single`
  switch it from the command, `/sysinfo_history` stays one image and an alert
  snapshot always shows the system status only
- Add an AstrBot plugin page under `views/` with a live preview of the theme,
  the colours, the background, the size, the profile and the layout, which
  can write the settings back or export them as JSON
- Add a pytest suite under `tests/`; the repository declared pytest in
  `requirements-dev.txt` but had no tests

## Redesigned

- Rebuild the image around a consistent surface, radius and spacing scale:
  cards carry a hairline border, a soft shadow and an accent rule, the section
  headings use a marker bar instead of a duplicated title, and the panel
  headers carry the headline figure
- Drop the "card inside a card" chart shell that made every chart sit in a
  second bordered box
- Give the empty states a deliberate look instead of a flat grey strip
- The process panel was titled "System Status" while its kicker said "Top
  Processes"; the two are now the right way round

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

## Correctness

- The render payload ended with the localized texts, and the texts carry a
  "message_total" label, so the formatted count was overwritten by the word
  "Messages". The Message Trend headline rendered as a label instead of a
  number
- `dashboard_texts()` had no "interfaces" or "summary" key, so
  `bottom_right_panel=net_ifaces` and `bottom_right_panel=summary` both
  raised an unhandled KeyError and produced no image at all
- The message trend treated a series as a cumulative counter when a single
  increasing step was enough to clear the threshold, and it added the first
  sample of such a counter to the first hour bucket, which flattened every
  real hour against the spike
- The summary card is captioned "last 24 hours" but the count was the maximum
  of the windowed total and the all-time platform counter
- ISO timestamps had their UTC offset stripped instead of converted, which put
  samples into the wrong hour bucket
- The stats collectors probed the database by catching TypeError, so a
  TypeError raised inside the database layer was swallowed and surfaced as
  "no data"
- The network rate was a byte delta formatted as "B/s", and the window is not
  exactly one second because the disk and process scans run inside it
- The disk total counted every APFS volume separately, so a 460 GB macOS disk
  was reported as 1.4 TB and 2% used
- The loopback interface was excluded by the name "lo", which only exists on
  Linux, so local traffic was included in the totals on macOS and Windows
- The CPU readings raced: psutil keeps the cpu_percent baseline in a module
  global and hands out shared Process objects, so two overlapping collections
  stole each other's baseline and one of them reported a bogus value that
  could trigger a false alert
- The token bar chart never rendered its bars: the percentage height resolved
  against an indefinite container and collapsed to the 6px minimum
- The sparklines were anchored at zero, so a steady 49% disk usage was drawn
  as a full height block that read like a peak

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

- WebUI upload package: `dist/sysinfoimg_V3.0.0_astrbot_upload.zip`
- Manual install package: `dist/sysinfoimg_V3.0.0_manual_folder.zip`

## Suggested Checks

- Run `/sysinfo` and confirm the dashboard renders correctly
- Run `/sysinfo_alert 5` on a host under load and confirm the alert text is
  readable and names the triggering metric
- Run `系统历史趋势 24` and `系统状态告警 30` and confirm both now respond
- Run `/sysinfo chat` and confirm the compact profile renders
- Open the WebUI config page and confirm the deep-host and alert descriptions
  are readable
- Reload the plugin twice and confirm only one scheduled report is sent per
  interval
