# SC2 stabilization fixes — 2026-05-16

Source directive: `docs/sc2-review/sc2-review-response-2.md`.

This pass was code-only/local-test. No TV install, app launch, Steam stream launch, or live capture was started because the user is away.

## What was wrong in the previous paced build

Subagent audit found three concrete failures.

### 1. SteamHID pacing broke protocol startup

The first pacing implementation was whole-stream last-wins. It paced/dropped every Triton report type, not only high-rate controller state reports.

Observed bad shape in `/tmp/sc2-paced-startup-20260516-061155-local`:
- raw reports still arrived at about 270/sec;
- RemoteHID TX dropped to about 60/120/sec;
- non-state short reports such as battery/wireless/status could be overwritten before Steam saw them;
- host did not reach the later output/write phase in the dirty capture;
- user saw zero remote input.

Fix in this pass:
- only `0x42` controller-state reports with `len=54` are paceable;
- non-state/short protocol reports always pass immediately;
- until the host sends an output `Write(...)` to the device, all reports pass immediately;
- after host output is seen, state reports may be paced by env/defaults;
- steady-state default is now `0`, meaning immediate after startup/without explicit opt-in;
- telemetry now splits raw/sent state and non-state report rates plus `host_output_seen`.

Expected result:
- input should revert to the successful native pass-through behavior first;
- telemetry will prove if/when pacing actually engages;
- no stale input backlog is built.

### 2. Video startup overflows were independent of HID suffix

The dirty capture suffix missed app/stream startup, but the before-log showed video/data damage before the HID flood was fully relevant:
- video started around app time `21.412`;
- first unexpected sequence around `21.704`;
- SteamHID opened around `22.485`;
- 8 video packet-window overflows from about `since_start_ms=5864` to `15997`.

The important packet jump was capacity-shaped: packetId jumped by `2049`, i.e. `2048 + 1`. Raising the video window to `8192` would hide the symptom and increase memory/latency, not fix sync.

Fix in this pass:
- keep video data window capacity at `2048`;
- drop leading fragments when the data window is empty instead of seeding the sparse window with a non-head fragment;
- throttle video `DataLost` requests for leading fragments to 1/sec;
- add a video `synced` gate: drop non-key frames until first keyframe;
- on sequence mismatch, discard pending partial frame state, mark unsynced, request a keyframe, and do not submit mixed stale data;
- keep keyframe re-request throttle at `1000ms` to avoid startup request storms;
- retain frame-buffer near-limit warnings.

Expected result:
- no giant stale partial frame backlog after a missing head packet;
- no delayed/corrupt video replay from mixed pre/post-keyframe data;
- next capture should show leading-fragment/keyframe logs if this path is hit.

### 3. Capture scoping was dirty

Previous capture began after app/SteamHID startup had already happened, so verifier compared a steady suffix while user symptoms were startup symptoms.

Fix in this pass:
- `webos-start` capture now defaults to clean mode:
  - closes ihsplay by app id;
  - kills stale `ihsplay`;
  - truncates `/tmp/ihsplay-debug.log`;
  - waits before taking the before snapshot;
- capture markers are sidecar JSON files, not only log markers:
  - `tv/capture-start.json`;
  - `tv/capture-stop.json`;
  - `winpc/capture-start.json`;
  - `winpc/capture-stop.json`;
- verifier now warns/fails dirty captures when sidecars exist but startup is missing;
- verifier telemetry regex now handles the expanded SteamHID telemetry format;
- audit output prints capture sidecar/missed-startup status.

Expected result:
- next live capture can distinguish real startup behavior from stale previous sessions;
- verifier will not silently accept a suffix that missed SteamHID open/start.

## Changed files

Core / ihslib:
- `src/hid/steam/src/steam_hid_common.h`
- `src/hid/steam/src/steam_hid_device.c`
- `src/session/channels/ch_data.h`
- `src/session/channels/ch_data.c`
- `src/session/channels/video/ch_data_video.c`

Repo tools/docs:
- `tools/sc2/sc2_webos_capture.py`
- `tools/sc2/sc2_webos_verify.py`
- `tools/sc2/sc2_audit_capture.py`
- `tools/sc2/sc2_pipeline.py`
- `docs/sc2-review/stabilization-fixes-20260516.md`
- `docs/sc2-review/current-state.md`

## Local verification planned/rules

Allowed while user away:
- Python syntax checks;
- core local tests/builds;
- replay tests against saved fixtures/captures;
- diff hygiene.

Not allowed in this pass:
- install IPK to TV;
- launch ihsplay on TV;
- start Steam Remote Play stream;
- start live capture requiring user actions.

## Next live test request when user returns

Run only after local verification passes:

```bash
./tools/sc2/sc2_pipeline.py build-ipk
./tools/sc2/sc2_pipeline.py install-launch
./tools/sc2/sc2_pipeline.py webos-start --name sc2-clean-$(date +%Y%m%d-%H%M%S)
# user connects, waits through startup, performs fixed input sequence
./tools/sc2/sc2_pipeline.py webos-stop
./tools/sc2/sc2_pipeline.py audit /tmp/<capture>-local
./tools/sc2/sc2_pipeline.py webos-verify /tmp/<capture>-local
```

Success target for next live run:
- controller input works again;
- `host_output_seen` is visible in SteamHID telemetry or immediate pass-through is visible;
- startup capture includes app log start + SteamHID open + first report;
- `stream_overflows=0` or at least no long AV freeze/audio overload;
- no TV global audio poisoning after app close.

## Local verification results

Completed without TV/app/Steam launch:

- `git diff --check -- . ':!core'` — OK.
- `cd core && git diff --check` — OK.
- `python3 -m py_compile tools/sc2/*.py tools/debug/*.py` — OK.
- `./tools/sc2/sc2_pipeline.py triton-replay-test` — OK.
- `./tools/sc2/sc2_pipeline.py core-test` — OK: 14/14 tests passed. Existing unrelated `%llu` warnings remain.
- `./tools/sc2/sc2_pipeline.py build-ipk` — OK.
  - IPK: `dist/org.mariotaku.ihsplay_0.0.0_arm.ipk`
  - sha256: `85197c542a8de4b7b2e4a020ca43b37a0fd9768ac0a1f1a884b5133c2ad8fa66`
- Old dirty capture verifier smoke:
  - `/tmp/sc2-paced-startup-20260516-061155-local` still fails as expected;
  - new verifier flags missing sidecars/startup;
  - new audit now reports `NEXT_FAIL capture suffix missed SteamHID startup/open; rerun clean webos-start/webos-stop capture.`

Still not validated live:
- controller input after state-only/bootstrap gating;
- startup AV freeze/overload after data/video desync fixes;
- TV global audio lifecycle after disconnect/close.

## Live validation update — clean capture 2026-05-16 14:46

See `docs/sc2-review/live-clean-capture-20260516-144631.md`.

Result:
- verifier OK;
- input works again;
- audio OK;
- no packet-window/frame-window overflows;
- WinPC sees `SteamControllerInput=1` and data flowing;
- no zombie/read-failure loop;
- remaining symptom: small startup video hitch and first D-pad tap missed.

Code follow-up from this evidence:
- state reports that differ from the last sent state are now immediate even during startup pacing;
- startup pacing only suppresses unchanged idle repeats.
