# SC2 edgefix live audit — 2026-05-16

## TL;DR

Status: **working baseline restored and validated**.

User result on post-edgefix build:
- startup splash froze about 1 second, then recovered;
- audio OK;
- first D-pad Right registered;
- rapid D-pad/A/B/LB/RB style taps worked;
- no sticky input;
- no visible delayed replay;
- latency felt acceptable/better than previous broken builds.

Verifier result: **OK**.

Capture root:
- `/tmp/sc2-edgefix-20260516-145900-local`

IPK under test:
- `dist/org.mariotaku.ihsplay_0.0.0_arm.ipk`
- sha256: `9e17b0d25750342f3e5ea73d76fe9045a0699694626dd4fbc1c0efa4c405f33d`

## What changed since previous clean run

Previous clean run (`sc2-clean-20260516-144631`) was already mostly good but missed the first D-pad Right.

Root cause found:
- startup pacing at 60 Hz could drop a fast press/release if both reports happened between pacing ticks;
- we were preserving latest state, not every edge;
- therefore a short tap could collapse back to neutral before TX.

Fix:
- `0x42 len=54` reports that differ from the last sent `0x42` report are sent immediately;
- pacing can still suppress unchanged state repeats;
- non-state reports still pass immediately;
- all reports still pass before host output is seen.

Outcome:
- first D-pad tap now registered;
- no sticky/delayed replay reported.

## Verifier summary

From `webos-stop` verifier:

```text
RESULT OK
webOS new ihsplay log data: 124241 bytes
capture sidecars: OK
startup captured: OK
steam_open=2
first_report=1
remote_reports=285
HID_RAW_RATE=270
HID_TX_RATE=270
HID_DROPPED_BY_PACING=0
RemoteHID msg rate=269/sec
stream_overflows=0
crashes/stops=0
WinPC remote_device_found=1
WinPC SteamControllerInput=1
WinPC data_flowing=1
zombie=0
read_failure=0
pcap=267079152 bytes
```

Host mode:
- host sees one native-ish RemoteHID puck path;
- `GameControllerPID tail=['4866']` (`0x1302` decimal), expected for this native `steam://` path;
- old Steam Deck 5-puck + 28de:1205 synthetic reference is now warning-only, not native-mode acceptance.

## Startup timeline

TV app log:

```text
[1.107] SDL Window requested=1920x1080 actual=1920x1080
[1.360] exported window created
[7.456] CONNECTING
[8.345] STREAMING
[8.525] Audio start
[8.868] Video start 1920x1080 HEVC
[9.081] Drop video frame before keyframe sequence=2, request keyframe
[10.393] SteamHID open /dev/hidraw0 -> steam://hidapi//dev/hidraw0
[10.400] DeviceStartInputReports startup_hz=60 steady_hz=0 startup_ms=8000
[10.402] first input report len=54 first=42
[12.043] Video channel drop leading fragment packetId=3283..3290 fragmentId=13..20
```

Counts:
- `packet window overflow`: 0
- `Frames window overflow`: 0
- `drop leading fragment`: 8
- `Drop video frame before keyframe`: 1
- `Unexpected video frame sequence`: 0
- `Frame buffer near limit`: 0
- stop/crash/abort: 0

Interpretation:
- prior catastrophic startup packet-window overflow is gone;
- remaining visible 1s splash freeze correlates with early keyframe wait + leading fragment tail drop;
- stream recovers cleanly after keyframe recovery;
- current startup issue is video sync/warmup, not input flood or crash.

## SteamHID telemetry

First rates:

```text
t=11.401 raw=270 state=256 non=14 tx=270 tx_state=256 tx_non=14 drop=0 mode=startup host_out=1
t=12.403 raw=267 state=264 non=3  tx=267 tx_state=264 tx_non=3  drop=0 mode=startup host_out=1
t=13.405 raw=272 state=269 non=3  tx=272 tx_state=269 tx_non=3  drop=0 mode=startup host_out=1
```

Last rates:

```text
t=106.464 raw=271 tx=271 drop=0 mode=immediate host_out=1
t=107.464 raw=272 tx=272 drop=0 mode=immediate host_out=1
t=108.466 raw=270 tx=270 drop=0 mode=immediate host_out=1
```

Important caveat:
- changed-state immediate currently sends nearly every 54-byte state report;
- likely every report differs due timestamp/counter/gyro/noise fields;
- so startup pacing is effectively bypassed under the current full-report byte comparison;
- this is acceptable for correctness baseline, but not final optimization.

Next optimization must use a semantic report mask:
- send immediately for buttons/dpad/triggers/sticks/touch meaningful changes;
- pace/drop volatile idle changes like timestamp/counter/noise if present;
- keep non-state reports immediate;
- add replay/unit tests from raw HID fixtures before enabling default traffic reduction.

## Audit findings

### Input path

PASS:
- native `steam://hidapi` selected/opened;
- no SDL/GameController duplicate path;
- first report `len=54 first=42`;
- feature reports passthrough works;
- WinPC logs `SteamControllerInput=1`;
- no zombie/read-failure loop;
- user confirms first tap and rapid taps work.

Risk:
- full 54-byte change detection is too sensitive; it preserves input but loses startup traffic reduction.

Action:
- build idle-vs-active semantic diff/mask from raw captures.

### Video/data path

PASS:
- packet-window overflow eliminated in this capture;
- no crash/stop;
- no frame buffer near limit;
- early desync recovered.

Risk:
- still one visible startup freeze;
- leading fragments arrive while window empty around 3.17s since video data start;
- we drop them and recover, but user sees splash hitch.

Action:
- inspect data/video startup sequencing against Moonlight/Aurora;
- consider keyframe request earlier/on video channel start;
- consider delaying decoder submit until first clean keyframe frame is assembled;
- compare packet ordering in pcap around packetId 3283.

### Capture/verifier pipeline

PASS:
- sidecar markers work;
- startup is captured;
- dirty-capture bug fixed;
- audit now says `NEXT_FAIL none` for good native path;
- verifier labels now distinguish native `steam://` mode from Deck synthetic topology.

Risk:
- `webos-verify` pcap parsing can fall back to size-only depending invocation/parser availability;
- `webos-stop` full run did parse client traffic correctly.

Action:
- make parser dependency/report deterministic; always print whether parser used python-pcapng or size-only.

### Audio/lifecycle

PASS in this short run:
- audio normal;
- no reported TV audio poison.

Not yet complete:
- no 3x reconnect lifecycle test after edgefix;
- no app close/reopen audio validation after multiple runs.

Action:
- run scripted 3-iteration connect/play/disconnect test before PR/MR.

### Resolution/performance

Observation:
- app/window/video path in capture is `1920x1080`, not 4K;
- this test validates SC2/native input and 1080p startup stability only.

Action:
- after input baseline is frozen, test configured 4K/2K/120 settings separately;
- do not mix 4K/HDR tuning with SC2 input stabilization.

## Current acceptance matrix

Input:
- `steam://` DeviceOpen: PASS
- lizard-off: PASS
- first raw report `len=54 first=42`: PASS
- first D-pad tap: PASS by user
- rapid taps: PASS by user
- sticky/delayed replay: PASS / not observed
- SDL duplicate: PASS / not observed

AV:
- audio start: PASS
- no audio poison in this run: PASS
- no packet-window overflow: PASS
- no crash/stop: PASS
- startup video hitch: PARTIAL, ~1s still present

Host:
- RemoteHID device: PASS
- SteamControllerInput=1: PASS
- Data is flowing: PASS
- zombie/read failure: PASS, 0

Tooling:
- clean capture sidecars: PASS
- native-mode verifier: PASS
- audit: PASS, `NEXT_FAIL none`

## Concrete next plan

1. Freeze this as current working SC2 baseline.
2. Add/commit report docs once source diff is reviewed.
3. Add tests for SteamHID pacing semantics:
   - non-state immediate;
   - changed semantic state immediate;
   - unchanged state paced;
   - no stale backlog.
4. Derive semantic mask from raw SC2 reports:
   - idle report variance;
   - dpad/button press/release bytes;
   - stick/trigger bytes;
   - touch/pad bytes if available.
5. Fix startup video hitch:
   - inspect pcap/log around first keyframe and packetId 3283;
   - compare Moonlight/Aurora webOS data/video buffering;
   - decide if early keyframe request or decoder warmup gate is needed.
6. Run lifecycle test:
   - connect;
   - play/input 2 minutes;
   - disconnect cleanly;
   - verify TV audio in another app;
   - repeat 3x.
7. Only after lifecycle passes: PR/MR and external review.
