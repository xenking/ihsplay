# SC2 research review fixes — 2026-05-16

Source directive copied from:

- `docs/sc2-review/chatgpt-pro-research-review-20260516.md`

## Implemented

### 1. Side-effect-free SteamHID UI count

Files:

- `core/src/hid/steam/src/steam_hid_provider.c`
- `core/src/hid/steam/src/steam_hid_enumerator.c`
- `core/src/hid/steam/src/steam_hid_common.h`
- `core/src/hid/steam/src/steam_hid_device.c`

Changes:

- `IHS_HIDProviderSteamConnectedCount()` no longer runs probing enumeration while a native SteamHID device is open.
- Provider tracks `activeOpenCount` via `SteamHIDProviderDeviceOpened()` / `SteamHIDProviderDeviceClosed()`.
- UI count returns active open count while streaming.
- Idle count uses `SteamHIDEnumerateNoProbe()` and a short cache instead of `SDL_hid_open_path()` + `SDL_hid_read_timeout()` probing.
- Added throttled log:
  - `connected count source=active|cached|enumerate_no_probe count=N active_open_count=N`

Expected live acceptance:

- UI still shows native SC2 connected.
- During active stream, UI refresh must not emit SteamHID candidate/probe logs caused by connected-count polling.

### 2. `RequestFullReport` stricter state validation

File:

- `core/src/hid/steam/src/steam_hid_device.c`

Changes:

- Added explicit valid-state predicate: `len == 54 && first == 0x42`.
- `DeviceRequestFullReport()` queues latest state only when valid.
- Fallback to latest-any report remains for diagnostics/compat, but log now records:
  - `state_len`
  - `state_first`
  - `state_valid`
  - `latest_any_len`
  - `latest_any_first`
  - `queued_state`

Expected live acceptance:

- Full-report requests should prefer true Triton state reports.
- Short non-state reports such as battery/status must not be labeled state.

### 3. Video startup high-watermark recovery

Files:

- `core/src/session/window.c`
- `core/src/session/channels/ch_data.c`
- `core/src/session/channels/ch_data.h`
- `core/src/session/channels/video/ch_data_video.c`

Changes:

- Implemented `IHS_SessionPacketsWindowHasFrame()`.
- Video data channel now tracks unpollable packet-window time.
- Before hard packet-window overflow, video channel resets and requests keyframe when:
  - window size reaches `1536/2048`, and
  - no pollable frame exists for at least `150ms`, and
  - high-watermark keyframe request throttle allows it.
- Added high-watermark log:
  - `Video channel high-watermark reset/request keyframe ... size=... available=... since_start_ms=... since_unpollable_ms=...`
- Added `IHS_SessionChannelDataLostWithReason()` and reason logging:
  - `startup_preflight`
  - `leading_fragment`
  - `window_overflow`
  - `window_high_watermark`
  - `startup_waiting_for_keyframe`
  - `drop_before_keyframe`
  - `keyframe_wait_timeout`
  - `unexpected_sequence`
  - `decoder_report_lost`

Expected live acceptance:

- Target: latest UI/status style run has `overflow=0`.
- If recovery triggers, verifier should show `highwm_resets > 0` but no hard `packet window overflow`.
- Native SC2 input gates must stay green.

### 4. Startup video metrics / verifier

Files:

- `tools/sc2/sc2_webos_verify.py`
- `tools/sc2/sc2_webos_verify_unit_test.py`
- `tools/sc2/sc2_triton_replay_test.py`

Changes:

- Verifier now parses/summarizes:
  - `highwm_resets`
  - `highwm_last_ms`
  - `first_keyframe_ms`
  - `first_submit_ms`
  - `keyframe_reasons=reason:count,...`
- Unit test covers synthetic high-watermark, first keyframe, first submit, and reason counters.
- Replay/source smoke now checks no-probe count, active count, strict state validation, and high-watermark strings.

## Not done yet

- No live run after these fixes yet.
- No 3x lifecycle/reconnect/audio proof yet.
- No pad/touch/battery truth work in this pass.
- No Aurora/moonlight-tv media port in this pass.
- No clean replay branch yet.

## Next live test gate

Run one normal UI/status stream capture and verify:

```text
steam:// open
first report len=54 first=42
remote reports > 0
SteamControllerInput=1 OR Data is flowing=1
zombie=0
read_failure=0
overflow=0 target
highwm_resets allowed if overflow=0
UI still shows gamepad connected
no active-stream UI count probe spam
```

## Local verification

Commands run:

```text
graphifyq ensure
git diff --check -- . ':!core'
git -C core diff --check
python3 -m py_compile tools/sc2/*.py tools/debug/*.py
./tools/sc2/sc2_pipeline.py webos-verify-unit-test
./tools/sc2/sc2_webos_verify.py /tmp/sc2-nextfix-ui-overflow-20260516-175353-local --no-pcap-required
./tools/sc2/sc2_pipeline.py core-test
./tools/sc2/sc2_pipeline.py build-ipk
```

Results:

- verifier unit: `RESULT OK`
- old latest capture verifier: `RESULT OK`
- core C tests: `14/14 passed`
- triton replay/source smoke: passed
- webOS IPK build: passed
- IPK sha256: `f3561a83c9563d2582681a7e8c392700e8df576e3e0b5de90ed028027b8ab188`

Known compile warnings still exist in old code:

- `%llu` vs `uint64_t` warnings in `ch_control.c` / sample `authorize.c`.
