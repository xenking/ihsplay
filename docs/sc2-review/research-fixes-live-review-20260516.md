# ihsplay SC2 Research Fixes — Live-Test Review

Date: 2026-05-16
Pack reviewed: `ihsplay-sc2-research-fixes-pack-6f23575f3c09-3a521371cae3.tar.gz`

## Verdict

**Keep the current native `steam://hidapi` branch as the execution/debug base.** Do not switch to Aurora/moonlight-tv as the base and do not clean-replay to `h4de5/ihsplay` yet.

However, the pack is **not PR-ready**. It proves a strong local/code pass and validates the previous live capture, but it does **not** include a new post-`6f23575 / 3a52137` live capture proving that the latest high-watermark and no-probe fixes eliminated the remaining startup overflow.

The next work remains narrow:

1. make SteamHID enumeration/open side-effect-free during active streams;
2. validate the latest high-watermark startup recovery on a fresh live capture;
3. keep native SC2 input green;
4. run the 3x reconnect/audio lifecycle gate.

No SDL synthetic, no Xbox identity, no V1 child fanout, no Aurora base switch.

---

## Pack evidence summary

### Commits in the pack

```text
ihsplay: 6f23575f3c096aa35c66b8611b9d9b960b8842dc
core/ihslib: 3a521371cae3bc10022d3ff1d65973802e2babb4
```

Patch logs show:

```text
ihsplay HEAD -> sc2-sdl3-ihslib: 6f23575 Complete SC2 research review fixes
core HEAD -> sc2-sdl3-compat-base: 3a52137 Stabilize SC2 startup recovery
```

But `patches/ihsplay-status.txt` says:

```text
## sc2-sdl3-ihslib...origin/sc2-sdl3-ihslib [ahead 3]
?? .grepaiignore
```

And `patches/ihslib-core-status.txt` says:

```text
## sc2-sdl3-compat-base...origin/sc2-sdl3-compat-base [ahead 3]
```

**Action:** before any Codex continuation, run a repo sync gate. The review pack itself says local branches are ahead of origin. Codex must not work on stale remote refs.

Recommended gate:

```bash
git rev-parse HEAD
git -C core rev-parse HEAD
git status -sb
git -C core status -sb
git log --oneline -5
git -C core log --oneline -5
```

Expected:

```text
ihsplay HEAD = 6f23575f3c096aa35c66b8611b9d9b960b8842dc
core HEAD    = 3a521371cae3bc10022d3ff1d65973802e2babb4
```

If remote does not contain those commits, either push them or apply the archive patches locally.

---

## What is confirmed good

### Local verification

Pack verification shows:

```text
git diff --check -- . ':!core'      OK
git -C core diff --check            OK
python3 -m py_compile tools/...      OK
webos verifier unit                  RESULT OK
core-test                            14/14 passed
triton replay/source smoke           passed
webOS IPK build                       passed
sensitive scan                        no strict secret/IP matches
binary exclusion                      clean
```

IPK generated in the pack:

```text
f3561a83c9563d2582681a7e8c392700e8df576e3e0b5de90ed028027b8ab188
```

### Previous live capture remains green enough for input

The included verifier run targets:

```text
/tmp/sc2-nextfix-ui-overflow-20260516-175353-local
```

It reports:

```text
RESULT OK
steam_open=2
steam_first=1
SteamControllerInput=1
data_flowing=1
zombie=0
read_failure=0
HID_RAW_RATE=270
HID_TX_RATE=270
HID_DROPPED_BY_PACING=0
remote_reports=202
```

This validates the native SC2 baseline:

- native `steam://hidapi` opens;
- raw `0x42 len=54` reports flow;
- host sees Steam input;
- no zombie/read-failure loop;
- SDL synthetic/V1 fallback remains dead and should not be resurrected.

---

## What is still not green

### Startup video overflow is still present in included live evidence

The included verifier output still has:

```text
WARN webOS no stream overflow/stop during capture overflows=1 stops_crashes=0
WEBOS_SUMMARY ... overflow=1 keyframe_preflight=1 leading_fragments=8 leading_last_ms=3622 highwm_resets=0
```

The user-facing result in the related doc says:

```text
Startup had about a 1 second freeze.
Audio was OK.
Remote input works.
```

So the status is:

```text
Input: good
Audio: good in this run
Video startup: still has one recoverable overflow/freeze in included live evidence
```

The latest `6f23575 / 3a52137` high-watermark recovery is implemented locally, but the pack explicitly says:

```text
No live run after these fixes yet.
```

If there was a newer live run after this pack was generated, it is not included in the archive. The next Codex step should run/collect that capture and feed it to the verifier.

---

## Code review findings

## Finding 1 — SteamHID UI count no-probe fix is incomplete for active streams

The pack correctly added `IHS_HIDProviderSteamConnectedCount()` with `activeOpenCount` and `SteamHIDEnumerateNoProbe()`. That fixes the UI count path in principle.

But the included verifier tail still shows candidate enumeration/probing while the stream is active:

```text
[80.286] candidate path=/dev/hidraw0 ... probed=0 ... allowed
[80.308] input rate raw_reports_read_per_sec=270 ...
[80.508] candidate path=/dev/hidraw0 ... probed=1 first=42 len=54 selected reason=triton_payload_detected
```

This is happening while input reports are still flowing. The source confirms why:

- `ProviderEnumerate()` still calls `SteamHIDEnumerate(steam)` with `probe=true`.
- `ProviderFindCandidate()` also calls `SteamHIDEnumerate(provider)` with `probe=true`.
- `IHS_SessionHIDNotifyDeviceChange()` during an active session can therefore probe/open/read hidraw even after native SteamHID is active.

### Required fix

Make active-stream enumeration/open side-effect-free.

Recommended approach:

1. Add provider-level selected/open candidate cache:
   - last selected `remote_path`;
   - backend path;
   - vid/pid/interface/usage/product/serial.
2. On initial provider enumeration before device open, probe is allowed.
3. Once a device is open (`activeOpenCount > 0`):
   - `ProviderEnumerate()` should return cached active device info, no `SDL_hid_open_path`, no probe;
   - `ProviderFindCandidate()` should match exact `steam://hidapi/...` path via cache or no-probe enumeration;
   - do not probe active `/dev/hidraw0` again.
4. Log distinct sources:
   - `enumerate source=probe_initial`
   - `enumerate source=active_cache`
   - `enumerate source=no_probe_idle`

Acceptance:

```text
During active stream:
- no "probed=1" candidate logs after DeviceOpen
- connected count uses source=active
- input rate continues
- UI still shows native SC2 connected
```

This is P0. It is exactly aligned with the current “do not side-effect the active input path” goal.

---

## Finding 2 — `RequestFullReport` state preference is fixed, but fallback should be explicit

The code now keeps:

```text
latestReport/latestReportLen
latestStateReport/latestStateReportLen
```

And `DeviceRequestFullReport()` prefers `latestStateReport` if `len == 54 && first == 0x42`. Good.

However, fallback to latest-any remains:

```c
} else if (steam->latestReportLen > 0) {
    queued = DeviceQueueReportLocked(steam, steam->latestReport, steam->latestReportLen);
}
```

This is acceptable for diagnostics/compat, but it should be logged as degraded behavior and verifier should warn if it happens after state was expected.

### Required refinement

Add explicit log severity:

```text
request full queued_state=1                INFO
request full queued_state=0 fallback_any=1 WARN
request full queued=0 no_report=1          WARN
```

Add verifier parser:

```text
WARN if requestFullReport fallback_any occurs after first 0x42 state was observed.
FAIL if fallback_any happens repeatedly during steady input.
```

---

## Finding 3 — HID telemetry reset is improved, but lock init is still lazy/global

The code moved RemoteHID telemetry behind a mutex and resets by session. That is an improvement.

Minor risk:

```c
static IHS_Mutex *HIDTelemetryLock;

static IHS_Mutex *HIDTelemetryGetLock(void) {
    if (HIDTelemetryLock == NULL) {
        HIDTelemetryLock = IHS_MutexCreate();
    }
    return HIDTelemetryLock;
}
```

Lazy initialization is not thread-safe if two paths call it first simultaneously.

### Recommended fix

Either:

- initialize telemetry lock at control channel/session init; or
- place telemetry in `IHS_SessionChannelControl` instance state; or
- add a static/global init guard if the platform has one.

This is P1, not a current blocker.

---

## Finding 4 — pacing still effectively bypassed, which is okay for baseline

Telemetry still shows:

```text
HID_RAW_RATE=270
HID_TX_RATE=270
HID_DROPPED_BY_PACING=0
```

This means current changed-state immediate logic sends almost every `0x42` state report, likely because volatile bytes change every tick: sequence, timestamp, IMU noise, pressure/noise.

This is acceptable for the current baseline because input correctness is more important than optimization. Do not change this blindly.

### Next optimization should be semantic, test-first

Do not use full `memcmp()` as the final filter. Add semantic mask later:

- buttons immediate;
- dpad immediate;
- stick threshold immediate;
- trigger threshold immediate;
- touch/pad meaningful movement immediate;
- non-state immediate;
- volatile timestamp/seq/IMU noise can be paced.

Default should remain current immediate-ish path until tests prove no missed taps.

---

## Finding 5 — video high-watermark recovery is implemented, not live-proven

Implemented:

```text
IHS_SessionPacketsWindowHasFrame()
VIDEO_WINDOW_HIGH_WATERMARK = 1536
VIDEO_WINDOW_HIGH_WATERMARK_MS = 150
VIDEO_WINDOW_HIGH_WATERMARK_LOST_THROTTLE_MS = 1000
reason=window_high_watermark
```

This is directionally correct: avoid hard `2048/2048` overflow by resetting when the video window is unpollable near capacity.

But the included live evidence still predates the high-watermark proof or at least does not show it fixing the overflow:

```text
overflow=1
highwm_resets=0
```

### Required live gate

Run a fresh capture after `3a52137` and require one of:

```text
A) overflow=0 and highwm_resets=0
B) overflow=0 and highwm_resets>0 with recovery
```

Reject if:

```text
overflow>0
or startup freeze > ~1s
or input regression
or zombie/read_failure loop returns
```

---

## Finding 6 — source pack does not include a fresh live capture after the newest fixes

The review pack includes:

- patches;
- selected source;
- local verification output;
- previous live capture verifier output.

It does not include a new `tv/ihsplay-before.log`, `tv/ihsplay-after.log`, WinPC log suffixes, or verifier output for a post-`6f23575 / 3a52137` live run.

### Required artifact for next review

Capture a small source-log-only pack from the new live run:

```text
capture-meta.json
verification/webos-verify.txt
tv/capture-start.json
tv/capture-stop.json
tv/ihsplay-before.log
tv/ihsplay-after.log
winpc/win-controller-before.txt
winpc/win-controller-after.txt
winpc/win-streaming_log-before.txt
winpc/win-streaming_log-after.txt
winpc/win-remote_connections-before.txt
winpc/win-remote_connections-after.txt
```

PCAP can remain excluded if verifier is run with `--no-pcap-required`.

---

## Moonlight/Aurora review

Keep using Aurora/moonlight-tv only as reference, not base.

Useful ideas already aligned with current work:

- whole-frame video feed flags: `FRAME_START | FRAME_END`;
- keyframe/IDR request throttle around 1000ms;
- near-buffer-limit warnings;
- stats around bitrate/frame submit/decoder latency;
- RFI/slices ideas later.

Do not port now:

- tightFramePacing / presentationOffsetMs;
- PTS pacing through NDL;
- AV1/HDR policy;
- 300 Mbps/4K120 ladder;
- soft keyboard/overlay;
- Aurora as base.

Reason: startup overflow and lifecycle are not closed yet. Also Aurora is Moonlight/GameStream/Sunshine protocol, not Steam IHS Remote Play.

---

## Ordered next actions for Codex

### P0 — repo sync gate

Verify local and remote refs:

```bash
git rev-parse HEAD
git -C core rev-parse HEAD
git status -sb
git -C core status -sb
```

If branches are still ahead of origin, push or continue from archive patches. Do not work against stale remote refs.

### P1 — eliminate active-stream SteamHID probe enumeration

Edit:

```text
core/src/hid/steam/src/steam_hid_provider.c
core/src/hid/steam/src/steam_hid_enumerator.c
core/src/hid/steam/src/steam_hid_common.h
```

Goal:

```text
No SDL_hid_open_path/read probe during active stream enumeration or UI count.
```

Implementation:

- cache active candidate;
- return active cache while `activeOpenCount > 0`;
- `ProviderFindCandidate()` should not probe exact `steam://` path if it already exists/can be matched no-probe;
- add logs: `enumerate source=active_cache|probe_initial|no_probe_idle`.

Verifier gate:

```text
FAIL if "probed=1" appears after first "open backend=hidapi" while input rate logs are still active.
```

### P2 — fresh live run after P1/high-watermark fixes

Run:

```bash
./tools/sc2/sc2_webos_verify.py /tmp/<fresh-capture> --no-pcap-required
```

Require:

```text
RESULT OK
steam_open > 0
first=42 len=54
SteamControllerInput=1 OR Data is flowing=1
zombie=0
read_failure=0
overflow=0
```

High-watermark recovery is allowed only if overflow remains zero.

### P3 — add verifier checks for side-effect-free enumeration

Update:

```text
tools/sc2/sc2_webos_verify.py
tools/sc2/sc2_webos_verify_unit_test.py
```

Add counters:

```text
steam_probe_after_open
steam_enumerate_active_cache
steam_connected_count_active
```

Gate:

```text
steam_probe_after_open == 0
```

### P4 — RequestFullReport fallback warning

Update:

```text
core/src/hid/steam/src/steam_hid_device.c
tools/sc2/sc2_webos_verify.py
```

Warn if fallback to latest-any happens after a valid state exists.

### P5 — 3x lifecycle test

After P1-P4:

```text
connect -> input/play 2 min -> disconnect -> verify TV audio -> repeat 3x
```

Gate:

```text
no TV audio poison
no stale hidraw handle
no duplicate SC2
no zombie/read-failure loop
no startup overflow regression
```

---

## PR/MR readiness

Not ready yet.

Ready only when:

```text
- commits visible/synced in repo or archive patch basis explicit;
- active-stream SteamHID probing eliminated;
- fresh post-fix live capture has overflow=0;
- input remains green;
- 3x lifecycle/audio reconnect passes;
- verifier has side-effect-free enumeration gate;
- source-log-only pack includes the fresh live evidence.
```

---

## Final recommendation

Stay focused:

```text
Do not switch base.
Do not optimize media broadly.
Do not touch controller identity.
Do not port Aurora now.
Do not re-enable SDL synthetic path.
```

The next real blocker is not SC2 input. It is:

```text
active-stream SteamHID probing + startup video overflow proof
```

Fix that, run one fresh clean live capture, then run 3x lifecycle.
