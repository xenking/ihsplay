# SC2 next-fixes pass — 2026-05-16

Source directive: `/Users/xenking/Downloads/ihsplay-sc2-codex-next-fixes-report.md`.

Status: **local code pass complete; live lifecycle not started yet**.

## Baseline lock

Baseline doc added:

- `docs/sc2-review/edgefix-baseline-20260516.md`

Pinned baseline:

- ihsplay `e4268a62078ccdaa23df297c48951ae36197b219`
- ihslib core `1b97c656ef7d3f9b64ec8cc7fd84c1b39f1b1373`
- capture `/tmp/sc2-edgefix-20260516-145900-local`
- old IPK sha `9e17b0d25750342f3e5ea73d76fe9045a0699694626dd4fbc1c0efa4c405f33d`

Baseline remains: native `steam://hidapi/...` raw RemoteHID path only; no SDL/Xbox/synthetic fallback regression allowed.

## Code changes

### RequestFullReport state preference

Files:

- `core/src/hid/steam/src/steam_hid_common.h`
- `core/src/hid/steam/src/steam_hid_device.c`

Change:

- added `latestStateReport` / `latestStateReportLen`;
- `DeviceCopyReport()` still updates latest-any for all reports;
- `DeviceCopyReport()` updates latest-state only for `0x42 len=54` controller-state reports;
- `DeviceStartInputReports()` resets latest-state cache;
- `DeviceRequestFullReport()` now prefers latest state and falls back to latest any;
- log now includes `state_len`, `latest_any_len`, `latest_any_first`, `queued`.

Default TX/read-loop behavior is unchanged.

### RemoteHID telemetry session safety

Files:

- `core/src/session/channels/ch_control.c`
- `core/src/session/channels/ch_control.h`
- `core/src/session/channels/control/control_hid.c`

Change:

- telemetry reset is called from control channel init;
- telemetry also resets if a different session pointer appears;
- increments/log/reset are protected by a static mutex;
- current shape is transitional static state, not final per-channel storage.

Expected result: reconnect/capture telemetry starts from zero and does not carry old rates.

### Startup video keyframe experiment/logging

File:

- `core/src/session/channels/video/ch_data_video.c`

Change:

- added `videoStartMs` and `requestedInitialKeyFrame` state;
- video start marks a fresh unsynced startup window;
- first non-keyframe before sync logs:

```text
Startup waiting for keyframe; request initial keyframe sequence=<n> since_video_start_ms=<ms>
```

- first request still uses `IHS_SessionChannelDataLost()`;
- 1000 ms re-request throttle preserved;
- non-keyframes before sync are still not fed to decoder;
- data window remains `2048`.

### Verifier source-log-only pcap mode

Files:

- `tools/sc2/sc2_webos_verify.py`
- `tools/sc2/sc2_pipeline.py`

Change:

- added `--no-pcap-required`;
- missing pcap is printed as `SKIP`, not `FAIL`, only when explicitly requested or a review bundle root is detected;
- full live captures still require/validate pcap by default;
- human output now has `SKIP` status.

Smoke test:

```text
./tools/sc2/sc2_pipeline.py webos-verify /tmp/ihsplay-sc2-review-e4268a6-1b97c65/captures/sc2-edgefix-20260516-145900-local --no-pcap-required --quiet
SKIP WinPC pcap source-log-only mode ...
RESULT OK
```

Full-capture mode was also checked against the local edgefix capture with pcap present:

```text
./tools/sc2/sc2_pipeline.py webos-verify /tmp/sc2-edgefix-20260516-145900-local --quiet
OK WinPC pcap exists .../winpc-ethernet-all.pcapng
OK WinPC pcap size 267079152 bytes
RESULT OK
```

## Verification run

Commands passed:

```text
git diff --check -- . ':!core'
cd core && git diff --check
python3 -m py_compile tools/sc2/*.py tools/debug/*.py
./tools/sc2/sc2_pipeline.py triton-replay-test
./tools/sc2/sc2_pipeline.py core-test
./tools/sc2/sc2_pipeline.py build-ipk
```

Results:

- `triton-replay-test`: OK.
- `core-test`: 14/14 C tests passed, then replay test OK.
- `build-ipk`: OK.
- new IPK: `dist/org.mariotaku.ihsplay_0.0.0_arm.ipk`
- new IPK sha256: `0703a9f46e2843e563145b531debfd0772397bd1fb437416630284c249933660`

Known existing warnings only:

- old `%llu` vs `uint64_t` warnings in `ch_control.c` and sample `authorize.c` during docker core build.

## Not done in this slice

- No semantic HID pacing implementation. Review says default edgefix behavior must stay untouched; semantic pacing remains future/test-first behind `IHSPLAY_STEAM_HID_SEMANTIC_PACING=1`.
- No broad Moonlight/Aurora port.
- No PTS/tightFramePacing/4K/HDR/zero-copy changes.
- No live install/launch/capture was started.
- No PR/MR opened.

## Next live gate

Run one live validation first, then 3x lifecycle only if the first pass keeps baseline.

Expected gate:

```text
steam:// open > 0
request full state_len=54 ... queued=1 after first 0x42 report
SteamControllerInput=1
data_flowing=1
read_fail=0
zombie=0
overflow=0
first D-pad Right works
rapid taps work
no sticky replay
audio OK after close/reopen
startup hitch either reduced or explained by new keyframe log
```
## Live test 1 — sc2-nextfix-live-20260516-170748

Capture: `/tmp/sc2-nextfix-live-20260516-170748-local`.

User result:
- startup froze about 2 seconds;
- first D-pad Right and A/B did not register;
- input started working after rapid D-pad taps.

Audit/verifier:
- host native path still OK: `SteamControllerInput=1`, `data_flowing=1`, `read_fail=0`, `zombie=0`;
- `steam://` open OK, first raw report `len=54 first=42`;
- pcap OK: parser `python-pcapng`, client packets present;
- one video packet-window overflow at about `since_start_ms=3261`;
- startup keyframe lazy log did not trigger because no pre-sync non-keyframe path was hit.

Follow-up patch in same pass:
- changed video startup experiment from lazy first-nonkey request to immediate one-shot keyframe preflight after `Video start`;
- log: `Startup keyframe preflight; request initial keyframe since_video_start_ms=0`;
- still keeps 1000ms throttle, no buffer inflation, no non-key pre-sync feed.

Rebuild after follow-up patch:

- `./tools/sc2/sc2_pipeline.py core-test` — OK, 14/14.
- `./tools/sc2/sc2_pipeline.py build-ipk` — OK.
- IPK sha256: `ff1a75bd303cdd099bcc2d9ce6a79ee41e0ce83b1be609a54e7368cc895481a4`.

## Live test 2 — sc2-nextfix-preflight-20260516-172044

Report: `docs/sc2-review/nextfix-preflight-live-20260516-172044.md`.

Capture: `/tmp/sc2-nextfix-preflight-20260516-172044-local`.

User result:
- startup hitch about 200 ms;
- after explicit `GO INPUT`, all tested controller input works;
- no sticky input / delayed replay observed.

Audit/verifier:
- `RESULT OK`;
- `steam://` selected/opened;
- first raw report `len=54 first=42`;
- `HID_RAW_RATE=271`, `HID_TX_RATE=271`, `HID_DROPPED_BY_PACING=0`;
- `remote_reports=254`;
- `data_flowing=1`;
- `read_fail=0`, `zombie=0`;
- pcap present, `209642336` bytes;
- stream packet/window overflows `0`;
- app crash/stop `0`.

Startup/video:
- preflight log present at `[8.949]`;
- no packet-window overflow lines;
- 8 leading-fragment drops around `since_start_ms=3335`, then clean recovery.

Conclusion:
- current next-fixes baseline is usable;
- immediate keyframe preflight reduced the startup stall seen in Live test 1;
- first-input miss is avoided when input starts after SteamHID/RemoteHID readiness;
- next gate is 3x lifecycle/reconnect/audio validation.

## Live test 3 — sc2-nextfix-ui-overflow-20260516-175353

Report: `docs/sc2-review/nextfix-ui-live-20260516-175353.md`.

Capture: `/tmp/sc2-nextfix-ui-overflow-20260516-175353-local`.

User result:
- native SC2 now displays in launcher UI as connected gamepad;
- startup froze about 1 second;
- audio OK;
- remote input works.

Audit/verifier:
- `RESULT OK`;
- `steam://` selected/opened;
- first raw report `len=54 first=42`;
- `SteamControllerInput=1`;
- `Data is flowing=1`;
- zombie/read-failure count `0`;
- `HID_RAW_RATE=270`, `HID_TX_RATE=270`, `HID_DROPPED_BY_PACING=0`;
- pcap present, `214970536` bytes;
- stream packet/window overflows `1`.

Conclusion:
- UI/status fix is correct and does not fake SDL input;
- native input path remains good;
- remaining issue is startup video/control pressure, not controller mapping.

## Review readiness

Report: `docs/sc2-review/review-readiness-20260516.md`.

Ready for another ChatGPT Pro design/debug review.

Not ready for PR/MR merge review until:
- startup overflow is consistently zero or accepted as recoverable;
- 3x lifecycle/reconnect/audio passes;
- cleanup strategy is chosen: harden current branch vs replay onto clean upstream vs Aurora/moonlight-tv-based media/UI rewrite.
