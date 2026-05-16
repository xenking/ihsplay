# SC2 stabilization pass report — 2026-05-16

Source directive: `docs/sc2-review/sc2-review-response-2.md`.

## Live result

Capture: `/tmp/sc2-paced-startup-20260516-061155-local`.

User result:
- startup audio overload still present;
- video still freezes/corrupts for about 10 seconds at start;
- controller input does not work at all in Steam remote session.

Verifier result for active capture suffix:
- `RESULT FAIL`.
- `HID_RAW_RATE=271`.
- `HID_TX_RATE=114`.
- `HID_DROPPED_BY_PACING=5198`.
- `HID_REMOTE_MSG_RATE=114`.
- `VIDEO_OVERFLOWS=0` inside captured suffix.
- `WinPC RemoteHID device=0` inside captured suffix.
- `SteamControllerInput=0`, `Data is flowing=0` inside captured suffix.

Important capture caveat:
- The capture did not bracket stream startup cleanly.
- `ihsplay-before.log` already contained stream start/open/input and all startup overflows.
- Startup evidence is still visible in the before log, but verifier suffix only saw steady state.

## Startup evidence from before-log

Stream start/open sequence happened before capture suffix:
- `Change state to CONNECTING` at app time `20.014`.
- `Change state to STREAMING` at `20.990`.
- `Audio start` at `21.162`.
- `Video start` at `21.412`.
- `Open(path=steam://hidapi//dev/hidraw0)` at `22.485`.
- `DeviceStartInputReports steam:// length=73 pacing startup_hz=60 steady_hz=120 startup_ms=6000 immediate=0` at `22.488`.

Startup video overflows still happened:
- total `8` video packet window overflows;
- first at `since_start_ms=5864`;
- last logged at `since_start_ms=15997`.

This matches user symptom: startup AV still bad.

## Directive checklist

### 1. Paced RemoteHID send for SteamHID raw input

Status: implemented, but acceptance failed.

Implemented:
- read raw HID as fast as backend provides;
- store latest report;
- no backlog of old reports;
- first valid Triton report immediate;
- startup default 60 Hz;
- steady default 120 Hz;
- env knobs:
  - `IHSPLAY_STEAM_HID_STARTUP_HZ`;
  - `IHSPLAY_STEAM_HID_STEADY_HZ`;
  - `IHSPLAY_STEAM_HID_STARTUP_MS`;
  - `IHSPLAY_STEAM_HID_IMMEDIATE=1`.

Evidence:
- startup telemetry: about 58-59 RemoteHID reports/sec after open;
- steady telemetry: about 114-116 reports/sec;
- raw stays about 271-273 reports/sec;
- dropped_by_pacing increments.

Failed acceptance:
- user reports zero controller input;
- previous success baseline had input at ~270 RemoteHID reports/sec;
- pacing likely broke host-side effective input path, or capture/session was not clean enough to prove otherwise.

### 2. Control/data pressure telemetry

Status: partially implemented.

Implemented:
- SteamHID raw/sec;
- RemoteHID sent/sec;
- dropped_by_pacing/sec;
- latest len/first/type;
- report type counts;
- RemoteHID messages/sec;
- RemoteHID bytes/sec;
- responses/sec;
- feature send/get request counts;
- video overflow count and `since_start_ms`.

Not fully implemented:
- exact control queue/window pressure if available;
- video packets/sec and frame submit rate.

### 3. Verifier/session scoping

Status: partially implemented, not complete.

Implemented:
- native `steam://` mode no longer requires old synthetic 5-puck + child topology;
- native success criteria accept `Data is flowing OR SteamControllerInput=1`;
- latest session zombie/read-failure counters added;
- HID pacing summary added.

Not complete:
- verifier still depends mostly on before/after suffix;
- capture can be invalid if stream/open happened before `before` snapshot;
- need explicit markers or app/log reset before capture start.

### 4. Classify non-0x42 reports

Status: implemented.

Types:
- `0x42 controller_state`;
- `0x43 battery_status`;
- `0x45 controller_state_ble`;
- `0x46 wireless_status_x`;
- `0x79 wireless_status`;
- `other`.

No mutation/drop added.

### 5. Preserve feature passthrough, diagnostics only

Status: implemented.

Implemented diagnostics:
- send feature report_id/cmd/len/rc;
- get feature report_id/requested_len/rc/cmd;
- total and fail_total counts.

No feature throttling/retry/semantic changes added.

### 6. Reconnect/audio lifecycle tests

Status: not completed.

Reason:
- current stabilization acceptance failed immediately: no controller input and startup AV still bad.
- 3-iteration lifecycle test is not meaningful until basic run works.

### 7. Docs/repo hygiene

Status: mostly done.

Updated:
- `docs/steam-controller-2.md`;
- `docs/sc2-review/README.md`;
- `docs/sc2-review/current-state.md`;
- `.sc2-win-captures/` ignored.

Tools remain untracked by user preference unless explicitly requested.

### 8. Acceptance criteria

Status: failed.

Input:
- `steam:// DeviceOpen` happened in before-log, not active suffix;
- lizard-off succeeds;
- raw reports still `len=54 first=42`;
- no SDL duplicate observed;
- controller does not work remotely after pacing.

Performance:
- RemoteHID TX is paced;
- captured suffix had no new video overflows;
- startup before-log still had 8 overflows and AV corruption;
- input latency/input acceptance worse: zero input.

AV:
- startup black/corrupt/freeze still present;
- audio overload still present.

Verifier:
- native-mode logic improved;
- capture scoping still insufficient for dirty/active sessions.

## Current conclusion

The pass implemented most requested code mechanics, but failed the actual acceptance.

Primary regression:
- pacing from ~270 TX/sec to ~60/120 TX/sec correlates with zero remote controller input.

Primary unresolved AV issue:
- startup video overflows still occur in the first ~6-16 seconds after stream data begins.
- overflows persisted even with startup HID pacing.
- So HID flood was not the only cause, or 60 Hz still too much, or the overflow root is independent video/data startup/backpressure.

## Next action

Do not continue random tuning.

Next controlled tests:
1. Run `IHSPLAY_STEAM_HID_IMMEDIATE=1` build/env test to confirm pacing regression vs prior success.
2. Run `startup_hz=0/1`-style near-muted startup test only after feature/open completes, to isolate AV from input TX.
3. Fix capture pipeline first: stop app, clear/reset `/tmp/ihsplay-debug.log`, start capture, then launch app/connect. Current capture did not bracket startup.
4. If immediate mode restores input, implement adaptive policy:
   - no pacing until host feature/open handshake complete and first input accepted;
   - or pace only during first seconds but with a fallback ramp to raw rate if host does not show data/input.
5. Investigate video overflows independent of HID: data window size, keyframe/IDR storm, decode/NDL startup, frame queue pressure.

## Follow-up code pass after this failed run

See `docs/sc2-review/stabilization-fixes-20260516.md`.

Implemented after diagnosing this failed capture:
- state-only SteamHID pacing (`0x42 len=54` only);
- non-state reports immediate;
- all reports immediate until host output write is observed;
- steady default changed to immediate (`0`) to recover the known-good native input baseline;
- video window capacity kept at `2048` and leading-fragment/keyframe-desync recovery added;
- clean capture sidecars and missed-startup verifier checks added.

No live retest has been started yet.
