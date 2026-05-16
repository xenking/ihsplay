# SC2 clean live capture — 2026-05-16 14:46

Capture root: `/tmp/sc2-clean-20260516-144631-local`.

Build under test:
- IPK sha256 before this capture: `85197c542a8de4b7b2e4a020ca43b37a0fd9768ac0a1f1a884b5133c2ad8fa66`.
- SteamHID state-only/bootstrap gating build.

User result:
- Startup: small video stall at beginning.
- Audio: OK; no reported audio poison during this run.
- Input: works.
- First `D-pad Right` did not register.
- Later D-pad/buttons/sticks/LB/LT/RB/RT worked.
- Extra presses felt lower latency than previous build.

## Verifier result

`./tools/sc2/sc2_pipeline.py webos-stop ...` ran verifier automatically.

Result: `OK`.

Important summary:
- clean capture sidecars: OK (`tv/capture-start.json`, `tv/capture-stop.json`);
- app startup captured: OK (`log_start=1`, `window_created=2`);
- missed startup: no;
- `steam://` provider selected: OK (`candidates=12`, `selected=2`);
- `steam://` opened: OK (`steam_open=2`);
- lizard-off: OK (`lizard_off=52`);
- first raw report: OK (`len=54 first=42`);
- RemoteHID reports: OK (`remote_reports=420`);
- WinPC RemoteHID device: OK (`remote_device_found=1`);
- WinPC Steam input: OK (`SteamControllerInput=1`);
- WinPC data flowing: OK;
- zombies/read failures: 0;
- pcap has client traffic: `274189` packets, `269437631` bytes;
- stream overflow/crash/stop: 0.

Host summary:
- `puck=1`, `v1_dongle=1`, `pid_tail=4866` (`0x1302`, native/Triton-ish path);
- old Steam Deck 5-puck + 28de:1205 child topology remains warning-only for `steam://` native mode.

## Startup log findings

Key TV timestamps:
- `[0.810]` SDL window requested `1920x1080`.
- `[0.986]` exported window created.
- `[8.970]` state `CONNECTING`.
- `[10.094]` state `STREAMING`.
- `[10.272]` audio start.
- `[10.563]` video start.
- `[10.901]` `Drop video frame before keyframe sequence=6, request keyframe`.
- `[11.018]` SteamHID raw open `/dev/hidraw0` as `steam://hidapi//dev/hidraw0`.
- `[11.033]` `DeviceStartInputReports ... startup_hz=60 steady_hz=0 startup_ms=8000`.
- `[11.036]` first input report `len=54 first=42`.
- `[13.437]` `Unexpected video frame sequence 174 (expect 29), drop pending/request keyframe`.

Counts:
- `packet window overflow`: 0.
- `Frames window overflow`: 0.
- `drop leading fragment`: 0.
- `Drop video frame before keyframe`: 1.
- `Unexpected video frame sequence`: 1.
- `Frame buffer near limit`: 0.
- stop/crash/abort: 0.

Interpretation:
- The previous 8x packet-window overflow problem is gone in this clean run.
- Startup video stall now correlates with keyframe/desync recovery, not packet-window overflow.
- New recovery code did not crash and recovered stream.
- Remaining startup video hitch likely needs gentler startup sync/keyframe handling or media/decoder warmup work.

## SteamHID telemetry

First rates:
- `t=12.040 raw=269 tx=269 drop=0 mode=startup host_out=0`.
- `t=13.041 raw=280 tx=166 drop=114 mode=startup host_out=1`.
- `t=14.040 raw=269 tx=59 drop=210 mode=startup host_out=1`.
- `t=15.040 raw=271 tx=58 drop=213 mode=startup host_out=1`.
- `t=16.040 raw=272 tx=60 drop=212 mode=startup host_out=1`.

Last rates:
- steady/immediate mode sends `~271/sec`, drops `0`.

Interpretation:
- Bootstrap works: before host output, input reports go immediate.
- Startup pacing engages after host output and sends about 60 Hz.
- After `startup_ms=8000`, steady default `0` returns to immediate, matching the successful native baseline.
- User's missed first `D-pad Right` is consistent with last-wins startup pacing losing a fast press/release edge.

## Follow-up fix after this capture

Implemented immediately after analyzing this capture:
- pace only unchanged state repeats;
- if `0x42 len=54` differs from the last sent state report, send immediately even during startup pacing;
- non-state reports stay immediate;
- unchanged idle state can still be paced.

Expected effect:
- fast button taps should no longer vanish during the startup 60 Hz window;
- idle startup control traffic is still reduced;
- active input remains responsive.

Also fixed capture-tool noise:
- log marker append is best-effort and no longer prints permission denied;
- sidecar byte counter no longer errors when `/tmp/ihsplay-debug.log` does not exist before app launch.

## Next test target

Build/install the new post-capture fix and rerun same short sequence.

Pass criteria:
- first D-pad tap registers;
- no startup audio poison;
- no packet-window overflow;
- at most short video hitch, ideally none;
- verifier OK with `SteamControllerInput=1`, `data_flowing=1`, zombies/read failures `0`.
