# ihsplay / ihslib SC2 Native RemoteHID — Research Review and Next Fix Directive

**Audience:** Codex 5.5 xhigh
**Mode:** continue in the same conversation; targeted fixes only
**Date:** 2026-05-16 Australia/Melbourne
**Review pack:** `ihsplay-sc2-chatgpt-review-pack-96886055db1b-cd35a9539d2b.tar.gz`
**Archive HEADs:**

- `ihsplay`: `96886055db1b38448d547764ba437b2f5999e76b`
- `ihslib core`: `cd35a9539d2b1b85c5eb868ba509eb13afb29fdd`

## 0. Executive verdict

Current branch is the correct execution base **for now**.

Do **not** switch to Aurora/moonlight-tv as the product base. Do **not** restart on SDL GameController, Xbox emulation, V1 child fanout, or fake child devices. Native `steam://hidapi` is the proven input architecture and must remain the baseline.

However, this is still **not PR/MR ready**. The next pass must fix three concrete risks before broader optimization:

1. `IHS_HIDProviderSteamConnectedCount()` currently enumerates/probes through `SteamHIDEnumerate()`; this can open/read hidraw while streaming and may consume reports or perturb the active device.
2. Startup video still has occasional recoverable overflow / leading-fragment behavior. The next fix should target video reassembly/keyframe startup, not SC2 identity.
3. Lifecycle/reconnect/audio is not proven through repeated runs.

The best near-term plan is:

```text
Keep current branch -> fix side-effectful UI enumeration -> improve startup video recovery -> run 3x lifecycle -> then consider clean replay.
```

Clean replay onto `h4de5/ihsplay` is useful later as a cleanup/reduction branch, not as the immediate debug branch. Aurora/moonlight-tv is a media reference corpus, not a Steam Remote Play replacement.

---

## 1. Repo sync gate before Codex edits

The review pack says the local branches were ahead of origin:

```text
ihsplay-status: ## sc2-sdl3-ihslib...origin/sc2-sdl3-ihslib [ahead 2]
ihslib-status: ## sc2-sdl3-compat-base...origin/sc2-sdl3-compat-base [ahead 2]
```

The GitHub API view I checked did not resolve `e4268a6` or show the latest review-pack commits on the visible branch. This may be propagation, auth, or simply local commits not pushed.

Codex must first run:

```bash
git fetch --all --prune

git -C ihsplay rev-parse HEAD
git -C ihsplay show --stat --oneline --decorate -1

git -C ihsplay/core rev-parse HEAD
git -C ihsplay/core show --stat --oneline --decorate -1

git -C ihsplay status -sb
git -C ihsplay/core status -sb
```

Expected archive heads:

```text
ihsplay ~= 96886055db1b38448d547764ba437b2f5999e76b
core    ~= cd35a9539d2b1b85c5eb868ba509eb13afb29fdd
```

If remote does not contain these heads, do not invent new fixes against stale code. Apply/inspect the archive patches first:

```text
patches/ihsplay-branch-origin-to-head.patch
patches/ihslib-core-branch-origin-to-head.patch
source/ihsplay/...
```

---

## 2. Current baseline from the review pack

### 2.1 Verified good facts

Latest review-pack verification:

```text
RESULT OK
steam:// provider selected/opened
first raw report len=54 first=42
SteamControllerInput=1
Data is flowing=1
zombie=0
read_failure=0
HID_RAW_RATE=270
HID_TX_RATE=270
HID_DROPPED_BY_PACING=0
remote_input_reports=202
one recoverable video overflow in the UI/status run
```

Build/test evidence:

```text
git diff --check -- . ':!core'     OK
git -C core diff --check          OK
python3 -m py_compile tools       OK
webos-verify-unit-test            OK
core-test                         14/14 PASS
build-ipk                         PASS
sensitive scan                    no strict secret/IP matches
IPK SHA256                        4b2ee9d7c7b5e52cfdc94987118b4e1cf21b3b6eeec933803707aa51978a47fa
```

### 2.2 Current remaining failures / warnings

The latest `webos-verify` is OK, but with one warning:

```text
WARN webOS no stream overflow/stop during capture overflows=1 stops_crashes=0
```

This is not an input failure. It is a startup video/data recovery issue.

The native input path is not the current blocker.

---

## 3. Answers to research questions

## 3.1 Startup freeze / video overflow root cause

### Verdict

The current startup freeze is most likely **video data reassembly/keyframe startup behavior**, not SteamHID identity and not raw HID semantic failure.

The evidence points to:

```text
video starts -> startup keyframe preflight -> some non-keyframe / tail fragments arrive -> leading fragments or reassembly gap -> one overflow or recoverable drop -> stream recovers
```

The latest UI/status run shows:

```text
[11.313] Media Video start
[11.486] Startup keyframe preflight; request initial keyframe
[13.248] SteamHID first report len=54 first=42
[14.936] Video channel packet window overflow ... size=2048 available=0 since_start_ms=3621
```

Important: this happens while native input is already correct and the host has no zombie/read-failure loop.

### Most likely causes ranked

1. **Video packet reassembly gap / tail-fragment accumulation** — most likely. `size=2048 available=0` means the data packet window filled before a pollable frame was assembled. This is a window health issue, not a controller issue.
2. **Startup keyframe timing / preflight ordering** — likely. The current preflight helped in one run (`overflow=0`) but not deterministically (`overflow=1`).
3. **Decoder/SS4S/NDL startup warmup** — possible, but the logged overflow is in ihslib data reassembly before clean decoder submission.
4. **Steam feature-report burst / control-channel contention** — possible as pressure, but current HID TX is stable at ~270/sec and host input works. Do not treat this as primary until correlation logs prove it.
5. **HID pacing** — not current blocker. Edgefix correctly returned to effectively immediate TX because full 54-byte report changes nearly every packet.

### First code-level change to try

Do **not** increase video data window capacity.

Do **not** reorder `VideoDecoderInfo` / `DataLost` again; the pack says that attempt regressed.

The first targeted change should be **video window health / gap recovery before hard overflow**:

```text
In the video data channel, if the packet window is accumulating but cannot poll a frame for a bounded startup window, reset/drop and request keyframe before it reaches 2048 capacity.
```

Concrete design:

1. Add per-data-channel fields:

```c
uint64_t firstUnpollableWindowMs;
uint32_t preemptiveWindowResetCount;
uint32_t highWatermarkLostCount;
```

2. When video channel receives packets and `IHS_SessionPacketsWindowPoll()` repeatedly cannot produce a frame:

```text
if window size > high watermark, e.g. 1536/2048
and channel is video
and since first unpollable packet > 150-300ms during startup
then reset window, mark video unsynced, request keyframe once under 1000ms throttle
```

3. Log:

```text
Video window high-watermark reset size=%u available=%u since_start_ms=%llu since_unpollable_ms=%llu packetId=%u fragmentId=%d
```

This addresses the actual symptom: an unproductive window filling to 2048.

### What logs/metrics to add

Add for first 5 seconds after video data start:

```text
video_start_ms
first_packet_ms
first_keyframe_ms
first_submitted_frame_ms
first_overflow_ms
first_high_watermark_reset_ms
window_size_before_add
window_available_before_add
packetId
fragmentId
packet_type
has_pollable_frame_after_add
keyframe request reason: preflight | leading_fragment | sequence_gap | high_watermark | decoder_bufferfull
DataLost throttle state
```

Verifier should summarize:

```text
VIDEO_STARTUP_FIRST_KEYFRAME_MS
VIDEO_STARTUP_FIRST_SUBMIT_MS
VIDEO_STARTUP_OVERFLOWS
VIDEO_STARTUP_HIGH_WATERMARK_RESETS
VIDEO_STARTUP_LEADING_FRAGMENTS
VIDEO_STARTUP_KEYFRAME_REQUESTS_BY_REASON
```

### Should `IHS_SessionChannelDataLost()` be before or after `VideoDecoderInfo`?

Keep current ordering for now. The pack says an attempted `VideoDecoderInfo before DataLost` reorder regressed to packet-window overflow, while current preflight ordering produced one clean overflow-free run and one recoverable one-overflow run.

Do not change ordering again without a controlled A/B capture.

Better fix: centralize keyframe requests with reason + throttle, so startup does not issue duplicate or poorly timed `DataLost` from multiple layers.

### Invariant while fixing video

The verifier must always enforce:

```text
steam_open > 0
first_report len=54 first=42
remote_input_reports > 0
SteamControllerInput=1 OR Data is flowing=1
zombie=0
read_failure=0
no SDL duplicate forwarding for 28de:1304
```

Video fixes must never regress native SC2 input.

---

## 3.2 Keep current branch vs clean replay onto h4de5/ihsplay

### Verdict

Keep hardening the current branch **until startup/lifecycle is stable**.

Then create a clean replay branch for auditability.

Reason:

- Current branch has working native `steam://hidapi` SC2 input.
- The remaining bug is a startup video/data issue, not a messy-branch-only problem.
- Clean replay now would mix “cleanup” with “active root-cause debugging”. That increases risk.

The clean h4de5 base is real and simpler; the referenced upstream commit `73d12aa` updates the support screen and points ihslib to the h4de5 fork. Use it later as a cleanup base, not as the current debug branch.

### Minimum clean replay patch series

If/when replaying onto clean h4de5/ihsplay, use this order:

1. **ihslib RemoteHID correctness foundation**
   - byte-count responses for read/getFeatureReport;
   - no retransmit for `k_EStreamControlRemoteHID`;
   - telemetry hooks.

2. **`ihslib-hid-steam` provider**
   - `steam://hidapi` provider;
   - raw `SDL_hid_*` backend;
   - lizard-off;
   - feature/write/read passthrough;
   - raw full report forwarding.

3. **SC2 duplicate suppression**
   - suppress SDL GameController forwarding for Valve Triton devices;
   - keep SDL fallback for non-SC2 only if needed.

4. **Provider wiring**
   - add Steam provider before SDL fallback in `stream_manager_start_session()`;
   - link `ihslib-hid-steam`.

5. **Video startup recovery**
   - startup keyframe preflight;
   - leading fragment drop/recovery;
   - sequence-gap recovery;
   - high-watermark window reset once implemented;
   - no window capacity inflation.

6. **SS4S / webOS lifecycle stabilizers**
   - audio cleanup/defaults;
   - NDL unload/quit discipline;
   - frame flags.

7. **Verifier/tools**
   - native-mode verifier;
   - source-log-only mode;
   - startup metrics;
   - tests.

8. **UI count**
   - native SC2 gamepad count without opening/probing active hidraw.

### Essential changes vs debug debt

Essential:

```text
core/src/hid/steam/*
core/src/session/channels/control/control_hid.c essential fixes
core/src/session/channels/ch_control.c RemoteHID retransmit rule
core/src/session/channels/video/ch_data_video.c startup/keyframe handling
app/backend/input_manager.* duplicate suppression + safe count
app/backend/stream/stream_manager.c provider ordering
app/backend/stream/stream_media.c frame flags
app/settings/settings.c audio default if it prevents webOS poisoning
tools/sc2/* verifier and replay tests
```

Debug debt / candidate cleanup:

```text
excessive SDL.Event logs
old synthetic/V1 docs
old topology warnings that confuse native mode
any current branch diagnostics not needed after lifecycle stability
broad Moonlight/Aurora planning docs if they distract from SC2 PR scope
```

### Prove replay parity

A clean replay branch must pass the same verifier against the same capture style:

```text
steam:// open
lizard-off
first report len=54 first=42
RemoteHID reports
SteamControllerInput=1 OR Data is flowing=1
zombie=0
read_failure=0
overflow=0 target
3x lifecycle pass
```

---

## 3.3 SDL pruning / SC2-only build

### What can be deleted/gated

For an SC2-only webOS build, compile-gate rather than delete first:

```c
IHSPLAY_SC2_ONLY=ON
```

Gate or disable:

```text
SDL GameController RemoteHID fallback for VID_28DE / Triton
synthetic SDL HID provider for SC2
V1 bridge / synthetic child paths
Xbox/generic identity fallbacks for SC2
verbose SDL.Event input logs outside debug builds
generic multi-controller UI assumptions when SC2-only mode is enabled
```

Do **not** delete generic SDL fallback globally until non-SC2 controller support is explicitly out of scope for the build.

### What SDL must stay today

Keep:

```text
SDL2 window/event plumbing on webOS
SDL hints required by webOS SDL stack
SDL_hid_* as the current raw hidapi backend
SDL timers/thread/mutex usage if code depends on it
```

### Should native SteamHID move away from `SDL_hid_*`?

Not now.

For this target, `SDL_hid_*` is already opening `/dev/hidraw0` and delivering correct `0x42 len=54` reports. Moving to direct hidraw now risks destabilizing a working path.

Future path:

```text
steam_hid_backend.h
  backend_sdl_hidapi.c  current default
  backend_linux_hidraw.c optional future direct backend
```

Add the abstraction only when needed. Do not rewrite backend just for purity.

### UI gamepad status without SDL emulation

Current idea is correct: UI should count native SteamHID as connected without re-adding SDL duplicate.

But current implementation has an important risk:

```c
input_manager_gamepad_count()
  -> IHS_HIDProviderSteamConnectedCount()
  -> SteamHIDEnumerate()
  -> SteamHIDProbeCandidate()
  -> SDL_hid_open_path/read_timeout
```

This can probe/open/read hidraw during active streaming. The latest log tail shows candidate enumeration happening while RemoteHID streaming is active. That is unnecessary and potentially harmful.

Fix now:

```text
Make native gamepad count side-effect-free.
```

Options:

1. Provider maintains cached `lastKnownConnectedCount` from last real enumeration.
2. During active stream, `IHS_HIDProviderSteamConnectedCount()` returns active open count or cached count.
3. Add a `SteamHIDEnumerateNoProbe()` mode for UI count.
4. Do not call `SteamHIDProbeCandidate()` while any SteamHIDDevice is open.

Acceptance:

```text
UI still shows 1 gamepad
no SteamHID candidate/probe logs while streaming solely due to UI refresh
no extra hidraw open/read during active input stream
```

### SDL pruning tests

Add tests for:

```text
SC2 VID/PID suppressed from SDL fallback
non-SC2 controller still appears in SDL fallback when SC2-only OFF
SC2-only build does not call IHS_HIDHandleSDLEvent for SC2
UI count reports native SC2 without probing active hidraw
```

---

## 3.4 Aurora / moonlight-tv research

### Verdict

Aurora/moonlight-tv should remain a **media-performance reference**, not the application base.

It speaks Moonlight/GameStream/Sunshine protocol, not Steam IHS Remote Play. Replacing ihsplay with Aurora would require re-transplanting Steam IHS, RemoteHID, pairing/session/control/data semantics, and the SC2 native provider. That is too costly and loses the working input baseline.

### Ideas worth porting now

Low-risk ideas already validated by the research pack and external inspection:

1. `FRAME_START | FRAME_END` on complete frame feed.
2. 2 MB decoder frame buffer with near-limit warning.
3. 1000 ms IDR/keyframe request throttle to avoid IDR storms and control-channel input latency.
4. Received bitrate / submit latency / decoder latency stats.
5. Reduced stats overhead when overlay is hidden.

The moonlight-tv `session_video.c` explicitly uses a 2 MB decode buffer, `CAPABILITY_DIRECT_SUBMIT`, `CAPABILITY_SLICES_PER_FRAME(4)` for HEVC/AV1, `FRAME_START | FRAME_END`, and a 1000 ms IDR-request throttle because IDR storms can inflate input latency.

### Ideas not to port now

Do not port yet:

```text
tightFramePacing / presentationOffsetMs
Sunshine URL params
Moonlight/GameStream RFI negotiation as-is
AV1/HDR negotiation as-is
300 Mbps default
soft keyboard / overlay helpers
zero-copy assumptions
```

Reason: those are either Moonlight/Sunshine-specific or require SS4S/API changes not proven in ihsplay. The research pack already flags an API mismatch around `tightFramePacing` / `presentationOffsetMs` in Aurora.

### Is Aurora a better base?

No for this product stage.

Best architecture:

```text
ihsplay/ihslib remains Steam protocol base
Aurora/moonlight-tv remains webOS media reference
owned ss4s/SDL-webOS forks receive selected ideas
```

### Realistic zero-copy path

True zero-copy is not a near-term claim. The realistic path is **single-copy** first:

1. Instrument current copy locations.
2. Introduce explicit `IHS_VideoFrame` ownership object.
3. Add buffer pool / allocator contract.
4. Extend SS4S to accept frame objects with release callback.
5. Only then research whether webOS NDL/SMP supports external handles or only byte pointers.

Near-term target:

```text
single-copy network/decrypt/assembly -> final contiguous submit buffer
```

Not:

```text
socket directly to NDL decoder zero-copy
```

---

## 3.5 Native SC2/Triton hardening

### Is anything still synthetic/lossy?

Primary SC2 input path is now native/raw enough for functional input:

```text
steam://hidapi -> raw read -> full RemoteHID report -> host
```

No Xbox translation or SDL synthetic state should be used for SC2.

Remaining risks:

1. UI native count can cause extra enumeration/probe while streaming.
2. Full 54-byte changed-state comparison treats volatile noise as semantic change.
3. Battery/pad/touch truth is not fully verified.
4. Reconnect lifecycle not proven.

### Is `RequestFullReport` safe now?

The patch now prefers `latestStateReport` over `latestAnyReport`. That fixes the main risk where `RequestFullReport` could return a short non-state report such as `0x7b`.

Still add strict validation:

```text
latestStateReport is valid only if len == 54 && first == 0x42
log if latestAny exists but latestState missing
never call it state unless both conditions pass
```

### Pads/touch zones

If raw `0x42 len=54` reports are passed through, Steam host should receive pad/touch fields. If pads do not work, likely causes are:

```text
Steam profile/config not enabling touchpad behavior
host expects additional non-state reports or feature setup
we are missing/altering output reports that enable modes
battery/wireless/other reports not forwarded correctly
```

Next test:

```text
Use Steam controller test screen and record pad/touch interactions.
Capture raw report diffs for left/right pad movement, touch, click, pressure.
Verify report first=42 len=54 changes reach RemoteHID.
```

Do not decode/translate pads locally unless diagnosing. Forward raw.

### Battery truth

Battery likely comes from `0x43` / `ID_TRITON_BATTERY_STATUS` or feature/status query. Current UI showing 100% may be generic fallback.

Next:

```text
log 0x43 reports count/length/payload preview
confirm host asks feature/status reports
compare with SDL Triton battery struct
expose native battery only if source data exists
otherwise UI should say unknown, not 100%
```

### Reconnect/lifecycle failure modes

Test specifically for:

```text
read thread exits and joins
hidraw handle closes
SDL duplicate suppression still works after reconnect
provider does not probe active hidraw for UI count
host does not keep zombie controller
TV audio is not poisoned after disconnect
NDL unload/quit does not race with stream finalization
lizard mode not left in broken state
```

---

## 3.6 Test and verifier plan

### Unit tests to add

1. `RequestFullReport` selection:

```text
latestAny=0x7b len=13, latestState=0x42 len=54 -> returns state
latestAny only -> returns fallback and logs no state
malformed state len!=54 -> not treated as state
```

2. UI connected count:

```text
active stream -> connected count does not call probe/open/read
idle -> connected count may enumerate no-probe
```

3. Feature passthrough:

```text
sendFeature preserves report_id 0x01/0x02
getFeature fills report[0] before backend call and returns byte count
```

4. Telemetry reset:

```text
new session starts counters at zero
parallel send/receive does not race/crash
```

5. Verifier native mode:

```text
source-log-only missing pcap -> SKIP not FAIL
SteamControllerInput=1 OR Data is flowing=1 accepted
Deck topology mismatch warning-only
stream_overflows strictness configurable
```

### Replay tests

Generate from captures:

```text
idle raw 0x42 reports
button tap press/release sequence
rapid dpad taps
pad/touch movement
battery/status report
non-state short reports
startup video packet sequence with leading fragments
overflow=1 capture vs overflow=0 capture
```

### Minimal live matrix before PR/MR

```text
1. 1080p60 native SC2 baseline, 2 min
2. 1080p60 native SC2 reconnect x3
3. audio-after-disconnect test on TV
4. startup capture with pcap + webOS logs
5. pad/touch Steam test screen capture
6. one higher-bitrate/higher-FPS smoke only after baseline stable
```

### Strict gates vs warnings

Strict:

```text
steam:// open
first=42 len=54
RemoteHID reports > 0
SteamControllerInput=1 OR Data is flowing=1
zombie=0
read_failure=0
no SDL duplicate
no crash/stop
no TV audio poison
```

Warning until fixed:

```text
Deck 5-puck + child topology mismatch
pcap missing in source-log-only pack
HID_TX=270 if correctness baseline
single recoverable startup overflow during research phase
pad/touch not confirmed
battery unknown
```

PR gate should eventually make startup overflow strict `0`.

---

## 4. Ordered action plan for Codex

### Step 1 — repo sync gate

Confirm archive heads are present. If not, stop and apply archive patches.

### Step 2 — fix side-effectful native gamepad count

Edit:

```text
core/src/hid/steam/src/steam_hid_provider.c
core/src/hid/steam/src/steam_hid_enumerator.c
core/src/hid/steam/src/steam_hid_common.h
app/backend/input_manager.c
app/ui/launcher.c if needed
```

Implement:

```text
IHS_HIDProviderSteamConnectedCount() must not probe/open/read hidraw while active stream/device is open.
Return cached count or active open count.
Add no-probe enumeration mode for UI count.
```

Acceptance:

```text
UI still shows 1 gamepad
no SteamHID candidate/probe logs during active streaming from UI refresh
input unchanged
```

### Step 3 — strengthen RequestFullReport validation

Edit:

```text
core/src/hid/steam/src/steam_hid_device.c
```

Implement:

```text
latestState valid iff len == 54 && first == 0x42
RequestFullReport prefers valid state
logs state_len/latest_any_len/latest_any_first/queued_state
```

### Step 4 — startup video high-watermark recovery

Edit:

```text
core/src/session/channels/ch_data.c
core/src/session/channels/ch_data.h
core/src/session/channels/video/ch_data_video.c
```

Implement controlled high-watermark detection before overflow. Keep data window `2048`.

Acceptance:

```text
latest UI/status style run overflow=0
startup hitch not worse
input gates pass
```

### Step 5 — improve startup metrics/verifier

Edit:

```text
tools/sc2/sc2_webos_verify.py
tools/sc2/sc2_webos_verify_unit_test.py
```

Add:

```text
VIDEO_STARTUP_FIRST_KEYFRAME_MS
VIDEO_STARTUP_FIRST_SUBMIT_MS
VIDEO_STARTUP_HIGH_WATERMARK_RESETS
VIDEO_STARTUP_KEYFRAME_REQUESTS_BY_REASON
```

### Step 6 — lifecycle x3

Run:

```text
connect -> wait input -> play 2 min -> disconnect -> verify TV audio -> repeat 3x
```

No PR before this.

### Step 7 — clean replay decision

Only after Step 6 passes:

```text
branch A: current hardening branch
branch B: clean replay from h4de5/ihsplay 73d12aa
```

Compare using same verifier and captures.

---

## 5. Risks and rollback points

### Rollback points

1. `SC2_NATIVE_BASELINE_EDGEFIX_OK` — last known input-correct baseline.
2. Preflight overflow-free IPK: `ff1a75bd...` — startup hitch around 200ms, overflow=0.
3. UI/status IPK: `42ba5ca...` — UI count fixed, overflow=1 but host input OK.
4. Latest build IPK: `4b2ee9d...` — review-pack build after latest fixes.

### Major risks

| Risk | Mitigation |
|---|---|
| UI count probes active hidraw | Make connected count cached/no-probe while active |
| High-watermark reset causes too many keyframe requests | 1000ms throttle + reason counters |
| Semantic HID pacing drops fast taps again | Keep disabled by default until replay tests pass |
| Clean replay loses hidden fixes | Replay only after lifecycle stable; use same verifier gates |
| Aurora port causes API drift | Port only small media ideas; no bulk base switch |
| TV audio poison returns | 3x lifecycle with external audio check before PR |

---

## 6. Additional capture/log needed

Minimum next live pack:

```text
webOS before/after logs
capture-start/stop sidecars
WinPC controller/streaming/remote logs
WinPC pcap for startup window if possible
webos-summary.json
IPK sha256
```

Specific new logs needed:

```text
SteamHID active_open_count
SteamHID connected_count source=cached|active|enumerate_no_probe|probe
Video high-watermark reset logs
Keyframe request reason logs
First keyframe/submitted frame timestamps
Audio/video close/finalized logs for lifecycle
```

---

## 7. Final Codex instruction

Do not broaden scope.

Next patch must be:

```text
1. side-effect-free SteamHID connected count
2. RequestFullReport stricter state validation
3. video startup high-watermark/gap recovery instrumentation/fix
4. verifier metrics for startup video
```

Do **not**:

```text
- change SC2 identity
- reintroduce SDL synthetic forwarding
- port Aurora wholesale
- increase video window capacity to hide overflow
- enable semantic HID traffic reduction by default
- touch HDR/4K/zero-copy until lifecycle passes
```

The project is now in stabilization, not architecture discovery.
