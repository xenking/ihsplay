# Codex 5.5 xhigh — SC2 native path stabilization pass
# Project: ihsplay / ihslib Steam Controller 2 / Triton support

We have a working native SC2 baseline. Do not restart architecture discovery.

Current success baseline:
- ihslib-hid-steam exists.
- Native provider path is steam://hidapi/...
- webOS selects /dev/hidraw0 for VID_28DE PID_1304.
- DeviceOpen uses steam://, not sdl://, for SC2.
- lizard-off works: 01 87 03 09 00 00, len=64, rc=64.
- raw input reports flow: len=54, first=42, around 263–273 reports/sec.
- RemoteHID input reports are sent.
- SDL duplicate is suppressed for Valve Triton devices.
- User confirmed remote Steam / Big Picture / game input works.
- Buttons/sticks/triggers/dpad work.
- Steam controller test through proxy passed.
- Known bad: startup AV corruption/black/lag for ~30 seconds and stream_overflows=8 during connect.

Non-negotiable constraints:
- Do not go back to SDL synthetic SC2 forwarding.
- Do not reintroduce V1 child fanout as the primary path.
- Do not mutate raw HID reports.
- Do not strip/prepend feature report IDs.
- Do not throttle host feature reports.
- Do not retransmit stale HID state.
- Do not allow duplicate steam:// + sdl:// forwarding for the same SC2.
- Keep generic SDL provider for non-SC2 controllers.

Primary goal:
Reduce startup AV/control/data pressure while preserving native SC2 input.

Main hypothesis:
DeviceReadWorker currently sends RemoteHID immediately for every raw HID report. At ~270 reports/sec this likely creates control-channel pressure during stream startup, overlapping with video/audio initialization and causing video packet window overflows.

Implement stabilization in this order.

================================================================================
1. Add paced RemoteHID send for SteamHID raw input
================================================================================

Current behavior:
- read raw report
- queue report
- call IHS_SessionHIDSendReport immediately

Replace with last-wins paced sending.

Required behavior:
- Always read raw HID reports as fast as backend provides them.
- Store latest report in SteamHIDDevice.
- Do not build a backlog.
- Do not send every read to RemoteHID.
- Send first valid Triton report immediately.
- During startup window after DeviceStartInputReports:
  - default send rate: 60 Hz
  - duration: 5000–8000 ms
- During steady state:
  - default send rate: 120 Hz
- Add debug env/settings:
  - IHSPLAY_STEAM_HID_STARTUP_HZ
  - IHSPLAY_STEAM_HID_STEADY_HZ
  - IHSPLAY_STEAM_HID_STARTUP_MS
  - IHSPLAY_STEAM_HID_IMMEDIATE=1 for baseline comparison only

Implementation suggestion:
- Add lastSendTick.
- Add startInputReportsTick.
- In read loop:
  - copy every report into latestReport/latestReportLen.
  - if first report: queue/send immediately.
  - otherwise send only if now - lastSendTick >= interval.
  - when sending, queue latest report once and call IHS_SessionHIDSendReport().
- Never queue multiple old reports.
- If a report arrives while waiting for interval, overwrite latest report.

Acceptance:
- input still works.
- Steam host still reaches Data is flowing.
- no sticky delayed replay.
- RemoteHID send rate logs show startup/steady pacing.
- stream_overflows reduce materially, target 0.

================================================================================
2. Add control/data pressure telemetry
================================================================================

Add compact per-second logs, not per-packet spam:

SteamHID:
- raw_reports_read_per_sec
- remote_reports_sent_per_sec
- dropped_by_pacing_per_sec
- latest_len/latest_first
- non_state_report_counts by first byte

HID/control:
- RemoteHID messages/sec
- RemoteHID bytes/sec
- responses/sec
- feature send/get counts
- current control queue/window pressure if available

Data/video:
- video window overflow count
- time since stream start for each overflow
- packetId/fragmentId already logged; keep it
- optionally log video packets/sec and frame submit rate

Verifier:
- capture these counters and print a single summary:
  HID_RAW_RATE
  HID_TX_RATE
  HID_DROPPED_BY_PACING
  VIDEO_OVERFLOWS
  AV_RECOVERY_TIME_ESTIMATE

================================================================================
3. Fix verifier/session scoping
================================================================================

The latest report says live input works, but the verifier still says SteamControllerInput=1 not seen in WinPC logs. Raw logs appear to include mixed sessions/history.

Update sc2_webos_verify.py / sc2_audit_capture.py:
- Parse only the active capture window.
- Use capture-meta timestamp or marker name.
- Ignore old Steam log history before capture start.
- Report:
  - latest_session_steam_controller_input
  - latest_session_game_controller_vid/pid
  - latest_session_data_is_flowing
  - latest_session_zombie_count
  - latest_session_read_failure_count

For native steam:// mode:
- old 5 puck + 1 child topology is not required.
- do not fail because child 28de:1205 is absent.
- success criteria:
  - steam_open=1
  - first_report first=42 len=54
  - remote_reports > 0
  - Data is flowing OR SteamControllerInput=1
  - no duplicate SDL forwarding
  - no sustained zombie/read-failure loop after successful Data is flowing

================================================================================
4. Classify non-0x42 reports
================================================================================

Current logs occasionally show full report lengths like 6, 9, 13, 15. Add classification:

Known Triton first bytes:
- 0x42: controller state
- 0x43: battery status
- 0x45: controller state BLE
- 0x46: wireless status X
- 0x79: wireless status

Add:
- first byte
- type name
- length
- count per second / per session

Do not drop non-0x42 reports unless proven harmful.
Do not mutate them.

================================================================================
5. Preserve feature passthrough; only improve diagnostics
================================================================================

Feature reports currently pass through and input works. Do not change semantics.

Add diagnostics:
- send feature report_id/cmd/len/rc
- get feature report_id/requested_len/rc/cmd
- count rc=-1 by report_id/cmd
- separate expected transient STALL/timeout from repeated hard failure

Do not add retries unless captures prove host expects retry behavior.
Do not delay feature reports.
Do not throttle feature reports.

================================================================================
6. Reconnect/audio lifecycle tests
================================================================================

Run repeated lifecycle test:

for 3 iterations:
- launch stream
- wait until input works
- play 2 minutes
- disconnect cleanly
- verify TV audio still works
- verify Steam host has no stale zombie controller loop
- reconnect

Acceptance:
- no global TV audio loss
- no stale /dev/hidraw handle
- no duplicate SC2 in SDL fallback list
- no controller stuck as zombie after next connect

If failures:
- inspect SS4S NDL unload/quit sequence
- inspect SteamHID read thread join/close sequence
- inspect app_destroy/session_finalized cleanup ordering

================================================================================
7. Docs and repo hygiene
================================================================================

Update docs/steam-controller-2.md:
- Native steam:// provider is primary SC2 path.
- SDL3/sdl2-compat and SDL-webOS Triton driver are fallback/protocol references.
- Add known limitations:
  - startup AV glitches under investigation
  - pad/touch not fully confirmed
  - input latency under optimization
- Add validation commands and success log examples.

Check repo-status:
- If tools/sc2 and tools/debug are intended for review/test pipeline, commit them.
- If .sc2-win-captures is local/private, add it to .gitignore.
- Do not include large pcap/zip/IPK artifacts in source commits.

================================================================================
8. Acceptance criteria for this stabilization iteration
================================================================================

Pass only if:

Input:
- steam:// DeviceOpen still happens.
- lizard-off still succeeds.
- first raw report still len=54 first=42.
- controller still works in remote Steam/Big Picture/game.
- no SDL duplicate for VID_28DE/PID_1304.

Performance:
- RemoteHID TX rate is paced, not every raw read.
- startup stream_overflows materially reduced; target 0.
- no delayed replay/sticky input.
- input latency not worse than current baseline.

AV:
- black/corrupt startup period reduced from ~30s to acceptable short warmup.
- video/audio recover without manual intervention.
- repeated reconnect does not poison TV audio.

Verifier:
- native mode verifier passes.
- session scoping fixed.
- old synthetic topology absence is warning, not failure.

Do not open PR/MR until this pass is clean.
