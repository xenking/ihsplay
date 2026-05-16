# ihsplay / ihslib SC2 Native RemoteHID — Review Report and Next Fix Plan

**Audience:** Codex 5.5 xhigh
**Mode:** continue in the same conversation, do targeted fixes under review
**Date:** 2026-05-16 Australia/Melbourne
**Source bundle:** `ihsplay-sc2-review-e4268a6-1b97c65.tar.gz`
**Baseline commits from bundle:**

- `ihsplay`: `e4268a62078ccdaa23df297c48951ae36197b219` — `Validate native SC2 RemoteHID baseline`
- `ihslib core`: `1b97c656ef7d3f9b64ec8cc7fd84c1b39f1b1373` — `Stabilize Steam Controller 2 RemoteHID`

---

## 0. Executive verdict

The project is past the architecture-discovery phase. Native Steam Controller 2 / Valve Triton forwarding is now a **working baseline**.

Do **not** restart from SDL GameController mapping, fake child devices, Xbox fallback, V1 bridge fanout, or synthetic 48-byte SDL reports. The correct path is already established:

```text
local SC2 / Valve Triton HID
  -> ihslib-hid-steam
  -> steam://hidapi/...
  -> raw RemoteHID passthrough
  -> Steam host
```

The latest live edgefix run is a valid success baseline:

```text
HOST remote=1 puck=1 steam_input=1 data_flowing=1 read_fail=0 zombie=0
WEBOS steam_selected=2 steam_open=2 steam_first=1 overflow=0
HID_RAW_RATE=270 HID_TX_RATE=270 HID_DROPPED_BY_PACING=0
FEATURE: lizard-off 01 87 03 09 00 00 present
User: first D-pad Right works, rapid taps OK, no sticky replay, audio OK
Known issue: startup splash/video freezes for about 1 second, then recovers
```

The next work is **not broad optimization**. The next work is a narrow stabilization pass:

1. preserve the edgefix input baseline;
2. fix `RequestFullReport` state-vs-non-state risk;
3. make RemoteHID telemetry session-safe enough for reconnect review;
4. isolate startup video hitch/keyframe recovery;
5. run lifecycle/reconnect/audio tests;
6. keep Moonlight/Aurora work as reference, not a bulk port.

---

## 1. Repo sync gate before editing

Before making changes, verify the repo state. The review bundle contains patch headers for `ihsplay` commit `e4268a6` and `ihslib` commit `1b97c65`. If the remote branch does not resolve those commits, fetch all refs and compare against the archive patch.

Run:

```bash
git fetch --all --prune

git -C ihsplay rev-parse HEAD
git -C ihsplay show --stat --oneline --decorate -1

git -C ihsplay/core rev-parse HEAD
git -C ihsplay/core show --stat --oneline --decorate -1
```

Expected:

```text
ihsplay HEAD ~= e4268a62078ccdaa23df297c48951ae36197b219
core HEAD    ~= 1b97c656ef7d3f9b64ec8cc7fd84c1b39f1b1373
```

If the pushed branch does not contain them, apply or inspect:

```text
patches/ihsplay-e4268a6.patch
patches/ihslib-core-1b97c65.patch
source/ihsplay/...
source/ihslib-core/...
```

Do not begin new architecture work until this baseline is present.

---

## 2. Current proven baseline

### 2.1 Input / RemoteHID

The native provider is present and doing the correct thing:

- `ihslib-hid-steam` exists.
- Provider path prefix is `steam://hidapi/`.
- `stream_manager_start_session()` adds the Steam provider before SDL fallback.
- `input_manager_sdl_gamepad_added()` suppresses SDL duplicate forwarding for Valve Triton VID/PID.
- Device open goes through `SDL_hid_open_path(...)`, not `SDL_GameController` state.
- Feature reports preserve report IDs and command bytes.
- Input reports are forwarded raw through `IHS_HIDDeviceReportAddFull(...)`.

Key success evidence from latest edgefix audit:

```text
HOST remote=1 puck=1 child=0 child_v1=0 type1205=0 type1302=0
HOST steam_input=1 data_flowing=1 read_fail=0 zombie=0
WEBOS steam_selected=2 steam_open=2 capture_start=1 capture_stop=1
WEBOS missed_startup=0 steam_first=1 remote_reports=285 overflow=0
HID_RAW_RATE=270 HID_TX_RATE=270 HID_DROPPED_BY_PACING=0
```

User-observed result:

```text
startup splash froze about 1 second, then recovered
first D-pad Right registered
rapid taps worked
no sticky input
no visible delayed replay
audio OK
latency acceptable/better than broken builds
```

### 2.2 Video/data

The old major issue — packet-window overflow — is gone in the latest clean and edgefix captures:

```text
overflow=0
zombie=0
read_fail=0
```

The video channel now has meaningful startup/keyframe guards:

- video data window remains `2048`, not inflated to hide the bug;
- leading fragments on an empty data window are dropped;
- leading-fragment DataLost/keyframe request is throttled;
- video channel starts unsynced and drops non-keyframes until a keyframe arrives;
- sequence mismatch discards pending partials, marks unsynced, and requests keyframe;
- decoder keyframe requests are throttled to 1000 ms;
- frame buffer near-limit warnings are present.

### 2.3 Moonlight/Aurora reference already partially applied

The low-risk Moonlight/Aurora idea that belongs in this baseline is already present:

```c
SS4S_VIDEO_FEED_DATA_FRAME_START | SS4S_VIDEO_FEED_DATA_FRAME_END
```

This is correct because ihsplay submits complete assembled frames to `SS4S_PlayerVideoFeed(...)`. Keep this change.

---

## 3. Non-negotiable constraints

Do **not** do any of the following:

```text
- Do not return to SDL synthetic SC2 forwarding.
- Do not reintroduce V1 child fanout as the primary path.
- Do not fake Xbox or generic-gamepad identity for SC2.
- Do not mutate raw Triton HID reports.
- Do not strip or prepend feature report IDs.
- Do not throttle host feature reports.
- Do not retransmit stale HID snapshots.
- Do not forward the same SC2 through both steam:// and sdl://.
- Do not increase video packet window to hide sequence/fragment bugs.
- Do not port broad Moonlight/Aurora features before lifecycle baseline is stable.
```

The current target is:

```text
make current native path reliable, measurable, reconnect-safe, and PR-ready
```

---

## 4. Review findings that require fixes

## Finding P0-1 — `DeviceRequestFullReport()` can return a non-state report

### Current risk

Current `SteamHIDDevice` stores one `latestReport` buffer. It is updated for every report type:

```c
static void DeviceCopyReport(SteamHIDDevice *device, const uint8_t *report, size_t reportLen) {
    memcpy(device->latestReport, report, reportLen);
    device->latestReportLen = reportLen;
}
```

`DeviceRequestFullReport()` then sends that latest report:

```c
if (steam->latestReportLen > 0) {
    queued = DeviceQueueReportLocked(steam, steam->latestReport, steam->latestReportLen);
}
```

But telemetry shows `latest_len=13 latest_first=7b latest_type=other` can occur. That means `RequestFullReport` can return a short non-state report instead of the latest `0x42 len=54` controller state.

This is not a confirmed live blocker, but it is an avoidable correctness risk.

### Required fix

Keep separate buffers:

```c
latestAnyReport/latestAnyReportLen
latestStateReport/latestStateReportLen
```

Minimal implementation option:

- keep existing `latestReport` as “latest any” to reduce diff size;
- add:

```c
uint8_t latestStateReport[STEAM_HID_MAX_REPORT];
size_t latestStateReportLen;
```

Update `DeviceCopyReport(...)`:

```c
static void DeviceCopyReport(SteamHIDDevice *device, const uint8_t *report, size_t reportLen) {
    size_t copyLen = reportLen;
    if (copyLen > sizeof(device->latestReport)) {
        copyLen = sizeof(device->latestReport);
    }
    memcpy(device->latestReport, report, copyLen);
    device->latestReportLen = copyLen;

    if (DeviceReportIsPaceableState(report, reportLen)) {
        size_t stateLen = reportLen;
        if (stateLen > sizeof(device->latestStateReport)) {
            stateLen = sizeof(device->latestStateReport);
        }
        memcpy(device->latestStateReport, report, stateLen);
        device->latestStateReportLen = stateLen;
    }
}
```

Update `DeviceRequestFullReport(...)`:

```c
const uint8_t *report = NULL;
size_t reportLen = 0;

if (steam->latestStateReportLen > 0) {
    report = steam->latestStateReport;
    reportLen = steam->latestStateReportLen;
} else if (steam->latestReportLen > 0) {
    report = steam->latestReport;
    reportLen = steam->latestReportLen;
}

if (reportLen > 0) {
    queued = DeviceQueueReportLocked(steam, report, reportLen);
}

IHS_HIDDeviceLog(device, IHS_LogLevelInfo, "SteamHID",
                 "request full state_len=%zu latest_any_len=%zu latest_any_first=%02x queued=%d",
                 steam->latestStateReportLen,
                 steam->latestReportLen,
                 steam->latestReportLen > 0 ? steam->latestReport[0] : 0,
                 queued ? 1 : 0);
```

Reset `latestStateReportLen` in `DeviceStartInputReports()`.

### Acceptance

```text
- RequestFullReport log prefers state_len=54 once a 0x42 report has been seen.
- Non-state reports still pass normally in read loop.
- No regression in SteamControllerInput=1 / data_flowing=1.
```

---

## Finding P0-2 — Current changed-state check is correctness-safe but not a real pacing optimization

### Current behavior

Edgefix intentionally sends every `0x42 len=54` report that differs from the last sent state:

```c
return memcmp(device->lastSentStateReport, report, reportLen) != 0;
```

This fixed fast tap loss. Good.

But it means traffic reduction is mostly disabled because `0x42` reports contain volatile fields:

```text
seq_num
timestamp
IMU noise
possibly pad pressure/noise
```

Evidence:

```text
HID_RAW_RATE=270
HID_TX_RATE=270
HID_DROPPED_BY_PACING=0
```

### Directive

Do **not** change this default yet. It is the current correctness baseline.

The next pacing optimization must be **semantic and test-first**, behind a flag. It must not be enabled by default until live-validated.

Add a planned/optional flag only:

```text
IHSPLAY_STEAM_HID_SEMANTIC_PACING=1
```

Default remains current edgefix behavior.

### Semantic mask design target

Build a helper that compares meaningful fields only:

```c
static bool DeviceStateReportMeaningfullyChanged(const uint8_t *prev, const uint8_t *cur, size_t len);
```

Suggested initial meaningful set:

```text
buttons
left/right triggers
left/right sticks
left/right touchpad x/y/pressure
maybe touch bits / grip touch bits
```

Do not include:

```text
seq_num
IMU timestamp
raw gyro/accel noise
small stick jitter below threshold
small trigger jitter below threshold
small pad pressure jitter below threshold
```

### Required tests before enabling

Add replay/unit tests using captured/fixture raw reports:

```text
idle volatile reports -> can be paced
button press -> immediate
button release -> immediate
dpad press/release -> immediate
first fast tap -> immediate both edges
trigger threshold crossing -> immediate
stick threshold crossing -> immediate
touch/pad meaningful change -> immediate
non-state report -> immediate
```

### Acceptance

For this iteration, acceptance is only:

```text
- current default remains edgefix behavior;
- semantic pacing code may exist but is OFF by default;
- tests prove it before live opt-in;
- no first-tap regression.
```

---

## Finding P0-3 — RemoteHID telemetry is static global and not session-safe

### Current risk

`control_hid.c` contains:

```c
typedef struct HIDTelemetry { ... } HIDTelemetry;
static HIDTelemetry HIDTelemetryState;
```

This is a static global. It is updated by both inbound command handling and outbound RemoteHID response/report sending.

Risks:

```text
- cross-session contamination;
- reconnect summaries can include previous session counts;
- possible data race because SteamHID read thread can call IHS_SessionHIDSendReport();
- verifier can be misled by carry-over counts.
```

### Required minimum fix

Do not over-engineer. Minimum acceptable:

1. reset telemetry at control channel init/start;
2. protect telemetry increments/log/reset with a mutex or move it into a per-session/channel struct;
3. ensure reconnect starts at zero.

Best local shape:

```c
// in IHS_SessionChannelControl or hidManager/session private state
HIDTelemetry hidTelemetry;
IHS_Mutex *hidTelemetryLock;
```

If modifying structs is too invasive for this pass, use a static mutex and explicit reset on `OnControlInit`, but mark it as transitional.

Pseudo:

```c
static IHS_Mutex *HIDTelemetryLock;

static void HIDTelemetryResetLocked(void) {
    memset(&HIDTelemetryState, 0, sizeof(HIDTelemetryState));
}
```

Call reset from control init for a new session.

### Acceptance

```text
- Reconnect telemetry starts from zero.
- No cross-session rate carry-over.
- No obvious race in ThreadSanitizer-style reasoning.
- Audit output can trust per-capture telemetry.
```

---

## Finding P1-1 — Startup video hitch still exists, but overflow is gone

### Current evidence

The latest live result:

```text
startup splash froze about 1 second, then recovered
packet-window overflow=0
Steam input OK
Audio OK
```

Timeline from logs shows:

```text
Video start
Drop video frame before keyframe sequence=2, request keyframe
SteamHID opens and first 0x42 report flows
Later leading fragments are dropped
Stream recovers
```

This is now a startup sync/keyframe recovery issue, not the previous huge overflow/input flood issue.

### Current video logic

`ch_data_video.c` starts unsynced:

```c
videoCh->states.synced = false;
```

Non-key frames before sync are dropped and request keyframe at most once per throttle interval:

```c
if (!videoCh->states.synced) {
    if (waitingKeyFrame == 0 || now - waitingKeyFrame >= VIDEO_KEYFRAME_REREQUEST_MS) {
        IHS_SessionChannelDataLost(channel);
        waitingKeyFrame = now;
    }
    goto unlock;
}
```

Leading fragments are dropped in `ch_data.c` when the data window is empty.

This is a correct safety model. The question is whether the first keyframe request should be made earlier or whether the decoder should receive codec data / first keyframe differently.

### Next controlled experiment

Do **one** experiment at a time. First recommended experiment:

```text
Video startup keyframe preflight
```

On video data channel start, set a startup marker and request keyframe once early if we do not already have a first keyframe quickly.

Candidate implementation:

1. Add state:

```c
bool requestedInitialKeyFrame;
uint64_t videoStartMs;
```

2. In `DataStart(...)`, after callbacks start successfully:

```c
videoCh->states.videoStartMs = IHS_TimerNow();
videoCh->states.requestedInitialKeyFrame = false;
```

3. In `DataReceived(...)` before dropping first non-keyframe:

```c
if (!synced && !requestedInitialKeyFrame) {
    IHS_SessionLog(..., "Startup waiting for keyframe; request initial keyframe sequence=%u", vhead.sequence);
    IHS_SessionChannelDataLost(channel);
    requestedInitialKeyFrame = true;
    waitingKeyFrame = now;
    goto unlock;
}
```

This is close to current behavior, but logs make it explicit and avoid repeated ambiguity.

4. Keep `VIDEO_KEYFRAME_REREQUEST_MS = 1000`.

5. Do not feed non-keyframes before sync.

### Alternative experiment if hitch persists

If explicit initial request does not reduce hitch:

```text
Delay decoder open/feed until first complete keyframe assembled.
```

This can increase first-frame latency but may avoid visible corrupt/frozen startup.

### Acceptance

```text
- overflow remains 0.
- startup freeze/hitch is reduced or clearly explained by logs.
- no long black screen.
- no repeated DataLost storm.
- no input regression.
```

---

## Finding P1-2 — Verifier should support source-log-only review bundles

The archive intentionally excludes pcap files. That is fine.

However, verifier/audit tooling should not hard-fail when pcap is intentionally absent from a sanitized source-log bundle.

Add either:

```text
--no-pcap-required
```

or automatic mode detection:

```text
if README_REVIEW.md says pcap excluded OR no .pcap/.pcapng exists:
    mark pcap checks as SKIP, not FAIL
```

Acceptance:

```text
- source-log-only review bundle can produce RESULT OK/SKIP with no false pcap failure;
- full capture bundle still validates pcap when present;
- audit output clearly distinguishes PASS / WARN / SKIP / FAIL.
```

---

## Finding P1-3 — Lifecycle/reconnect/audio is not proven yet

Short run audio is OK. Previous webOS experiments could poison TV audio until reboot. The current code has audio lifecycle hardening, but a repeated lifecycle test is still required.

Required test sequence:

```bash
for i in 1 2 3; do
  ./tools/sc2/sc2_pipeline.py webos-start --name sc2-lifecycle-$i-$(date +%Y%m%d-%H%M%S)
  # user connects stream, waits until input works, plays/input-tests for ~2 min
  ./tools/sc2/sc2_pipeline.py webos-stop
  ./tools/sc2/sc2_pipeline.py audit /tmp/<capture>-local
  ./tools/sc2/sc2_pipeline.py webos-verify /tmp/<capture>-local
  # verify TV audio works outside ihsplay before next iteration
  sleep 10
done
```

Acceptance:

```text
- TV global audio not poisoned after close.
- No stale /dev/hidraw handle.
- No duplicate SC2 in SDL fallback on reconnect.
- No WinPC zombie/read-failure loop on reconnect.
- No stream overflow on reconnect.
- input still works after each reconnect.
```

Do not open PR before this passes.

---

## 5. Moonlight/Aurora review: keep narrow

Moonlight/Aurora is useful as a reference corpus, but do **not** bulk-port.

### Already accepted / low-risk ideas

Keep and/or finish these:

```text
- whole-frame feed flags: FRAME_START | FRAME_END
- keyframe flag for IDR
- IDR/keyframe request throttle ~1000ms
- near-buffer-limit warning around 2MB frame buffer
- stats for bitrate/frame submit/decoder latency when needed
```

Moonlight/Aurora has a useful pattern: avoid IDR request storms because they can flood control channels and increase perceived input latency. That matches our current philosophy.

### Not now

Do not port these in the current SC2 stabilization slice:

```text
- tightFramePacing
- presentationOffsetMs
- PTS scheduling
- 300 Mbps defaults
- 4K/120 bitrate ladder
- AV1/HDR tuning
- zero-copy frame object
- soft keyboard / overlay helpers
```

Reason:

```text
SC2 baseline still needs lifecycle proof and startup-video polish.
```

Also, the research doc found a potential Aurora source/submodule mismatch around `SS4S_VideoInfo.tightFramePacing` and `.presentationOffsetMs`; treat this as design reference, not cherry-pick code.

### Zero-copy plan status

The zero-copy/single-copy plan is good, but it is **not this slice**.

Keep the plan as future M0/M1:

```text
M0: measure copies/backpressure first
M1: low-risk media API hardening
M2: explicit IHS_VideoFrame ownership object
M3: buffer pool/allocator contract
M4: SS4S frame-feed API
M5: webOS NDL/SMP API research
```

No implementation until lifecycle baseline is stable.

---

## 6. Specific task list for the next Codex pass

## Task A — Baseline lock

Add/update a baseline note in docs:

```text
docs/sc2-review/edgefix-baseline-20260516.md
```

Must include:

```text
- commits tested
- IPK sha
- capture root
- audit summary
- user-observed result
- known issue: ~1s startup hitch
- explicit forbidden regressions
```

This gives future agents a stable target.

## Task B — Fix `RequestFullReport` state preference

Files:

```text
core/src/hid/steam/src/steam_hid_common.h
core/src/hid/steam/src/steam_hid_device.c
```

Required:

```text
- add latestStateReport/latestStateReportLen
- update state-only in DeviceCopyReport
- reset in DeviceStartInputReports
- DeviceRequestFullReport prefers state report
- log state_len + any_len + any_first
```

Do not change default TX behavior.

## Task C — Make RemoteHID telemetry session-safe

Files:

```text
core/src/session/channels/control/control_hid.c
possibly core/src/session/channels/ch_control.h or session private structs
```

Minimum acceptable:

```text
- reset telemetry per session/control channel init
- protect increments/logs with lock or move into channel/session instance
- reconnect logs start at zero
```

Do not remove telemetry. It is useful.

## Task D — Verifier optional pcap mode

Files:

```text
tools/sc2/sc2_webos_verify.py
tools/sc2/sc2_audit_capture.py
possibly tools/sc2/sc2_pipeline.py
```

Required:

```text
- source-log-only bundle does not falsely fail because pcap is excluded
- print SKIP, not FAIL, for pcap-specific checks when pcap intentionally absent
- preserve full pcap checks for full capture bundles
```

## Task E — Startup video keyframe logging/experiment

Files:

```text
core/src/session/channels/video/ch_data_video.c
core/src/session/channels/ch_data.c only if needed for logging
```

Required first pass:

```text
- add explicit startup keyframe request log/state
- keep 1000ms throttle
- do not feed non-keyframes before sync
- preserve leading-fragment drop
- preserve window capacity 2048
```

Do not implement PTS/tightFramePacing yet.

## Task F — Add tests where possible

Suggested:

```text
core tests:
- RequestFullReport prefers latest state
- non-state report updates latestAny but not latestState
- state report updates both latestAny and latestState

Python/tool tests:
- verifier source-log-only mode
- verifier full-capture mode with pcap if fixture exists
```

If private struct access is hard, add a small internal test hook guarded by test build or test the helper functions directly.

## Task G — Do not open PR/MR yet

After code pass, run:

```bash
git diff --check -- . ':!core'
cd core && git diff --check
python3 -m py_compile tools/sc2/*.py tools/debug/*.py
./tools/sc2/sc2_pipeline.py triton-replay-test
./tools/sc2/sc2_pipeline.py core-test
./tools/sc2/sc2_pipeline.py build-ipk
```

Then request one live lifecycle run. No PR until that is green.

---

## 7. Acceptance gates for the next iteration

## Gate 1 — No input regression

Must remain true:

```text
steam:// open > 0
first_report len=54 first=42
SteamControllerInput=1
data_flowing=1
read_fail=0
zombie=0
overflow=0
first D-pad Right works
rapid taps work
no sticky replay
```

## Gate 2 — RequestFullReport fixed

Logs should show:

```text
request full state_len=54 latest_any_len=<...> latest_any_first=<...> queued=1
```

after first state report has been seen.

## Gate 3 — Telemetry session-safe

On reconnect:

```text
RemoteHID telemetry starts near zero
no carry-over total/rate from previous session
```

## Gate 4 — Startup video hitch improved or explained

Acceptable outcomes:

```text
A. hitch visibly reduced; or
B. hitch remains but logs prove exact keyframe/fragment sequence and no overflow/storm
```

Still unacceptable:

```text
long black screen
corrupt delayed replay
DataLost storm
window overflow
input regression
```

## Gate 5 — Lifecycle

At least one 3x lifecycle run must pass before PR:

```text
connect -> input -> disconnect -> external TV audio OK -> reconnect
```

---

## 8. Notes for future optimization after this slice

Only after the above gates pass:

1. semantic HID pacing behind `IHSPLAY_STEAM_HID_SEMANTIC_PACING=1`;
2. input-latency measurement;
3. Moonlight-style media stats and bitrate tuning;
4. zero-copy/single-copy design work;
5. HDR/4K/120 experiments.

Do not mix these into the current stabilization pass.

---

## 9. Final directive

This pass should be boring and surgical.

Correct shape:

```text
small code changes
clear logs
tests/replay first
one live validation
no architecture reset
no wide optimization sweep
```

Reject any patch that:

```text
- changes SC2 identity again;
- removes raw steam:// path;
- makes SDL synthetic path primary;
- changes feature-report semantics;
- hides video sync issues by inflating buffers;
- introduces broad Moonlight/Aurora features before lifecycle proof.
```

The next successful handoff should say:

```text
RequestFullReport state risk fixed.
RemoteHID telemetry reset/thread-safe.
Source-log verifier mode added.
Startup keyframe path instrumented/improved.
SC2 edgefix baseline still passes.
3x lifecycle test ready or complete.
```
