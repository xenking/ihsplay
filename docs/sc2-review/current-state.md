# Current state snapshot

Branch: `sc2-sdl3-ihslib` in ihsplay.
Submodule core branch: `sc2-sdl3-compat-base`.

## Strict review pivot

`docs/sc2-review/sc2-review-response.md` is now the source of truth.

Decision after review:
- Stop treating SDL3 / SDL-webOS / sdl2-compat as native SC2 support.
- SDL path stays fallback only.
- Native target is `steam://` raw Valve HID provider.
- Host feature reports must pass through unchanged.
- Local raw input reports must pass through unchanged.
- SDL GameController duplicate input must be suppressed for VID `28de`, PID `1302..1305`.

## Latest failed SDL/synthetic test

Capture: `/tmp/fanout-child-input-local`.

User result:
- Input: not working.
- Audio: works.
- Video: works.

Audit/verify:
- `webOS new ihsplay log data`: 53480 bytes.
- `raw_open=6 cache=10 raw=0 sc2raw=29`.
- `native_queue_reports=17`.
- `v1_bridge_reports=20`.
- `overflows=0 stops_crashes=0`.
- Host topology OK: `remote=6 puck=5 child=1 child_v1=1 type1205=1 type1302=0`.
- Host still failed: `SteamControllerInput=0`, `GameControllerPID tail=[]`.
- Host still logged many `read_fail`/`zombie` events.

Key proof from TV log:
- Reports finally fanned out to two RemoteHID devices: `Send input reports devices=2 first_device=1 first_len=54`.
- Child V1 state was queued: `Native Triton V1 bridge queue state len=64 raw_len=54`.
- Host still did not classify input.

Conclusion:
- More SDL/synthetic child/V1 fanout is dead end.
- The review diagnosis is correct: current path is still not native raw RemoteHID.

## Current implementation after pivot

Implemented M1/M2/M3 skeleton pieces from review:
- New `ihslib-hid-steam` target.
- Public API: `IHS_HIDProviderSteamCreate`, `IHS_HIDProviderSteamDestroy`.
- Provider path prefix: `steam://hidapi/`.
- Uses `SDL_hid_*` only as raw HID backend, not SDL GameController state.
- Enumerates Valve Triton candidates via `SDL_hid_enumerate(28de,1304)`.
- Logs candidates and selected candidate.
- Suppresses SDL duplicate SC2 controllers in `input_manager_sdl_gamepad_added()`.
- Adds native Steam provider before SDL fallback in `stream_manager_start_session()`.
- Sends lizard-mode-off `01 87 03 09 00 00 ...` on open and every 3000 ms during read loop.
- Feature report send/get passes bytes through to backend with report ID preserved.
- Raw input read loop forwards full reports through `IHS_HIDDeviceReportAddFull`.

Still needs live validation:
- TV/webOS must show `SteamHID: candidate ...` and `selected ...`.
- RemoteHID list must show `steam://...`, not `sdl://...` for SC2.
- Host must call `DeviceOpen steam://...`.
- Read loop must log `input first report len≈54 first=42`.
- Host must reach `SteamControllerInput=1`.

## Latest local verification

Commands:
- `./tools/sc2/sc2_pipeline.py triton-replay-test` — OK.
- `./tools/sc2/sc2_pipeline.py core-test` — OK, 14/14.

Expected warnings still present:
- Existing `%llu` vs `uint64_t` warnings in unrelated files.

## Latest native-provider live result — SUCCESS for input

Capture: `/tmp/steam-native-provider-m1-local`.

User result:
- Controller works in ihsplay UI.
- On connect, audio/video glitched badly, then recovered after ~30 seconds.
- Controller works in remote Steam/Big Picture/game path.
- Buttons/sticks/triggers/dpad work.
- Pad/touch areas not confirmed / likely missing.
- Host-side Steam controller test through the proxy passed full functionality.
- There is visible input latency through the proxy, but semantic mapping is now correct.

Verifier after native-provider-aware update:
- `webOS native SteamHID provider selected`: OK, `candidates=12 selected=2`.
- `webOS opened steam:// device`: OK, `steam_open=1`.
- `webOS sent lizard-off`: OK, `lizard_off=78`.
- `webOS raw input report first=42`: OK, `first_reports=1 rate_logs=229`.
- `webOS sends RemoteHID input reports`: OK, `remote_input_reports=635`.
- `input rate`: ~263-273 reports/sec, `last_len=54 last_first=42`.
- `WinPC RemoteHID`: sees one Steam Controller Puck device.
- Old SDL-topology checks are warnings now for `steam://` mode, not failures.
- `SteamControllerInput=1` still not seen in WinPC logs, but live user-observed input works.

Known issue from same capture:
- `stream_overflows=8` during connect.
- User observed audio/video corruption/black/lag for ~30 seconds before recovery.
- Next work: reduce startup/control-channel pressure or delay raw input flood until AV settles, without breaking input.

Current best acceptance evidence:
- Native provider selected real `/dev/hidraw0` producing `len=54 first=42`.
- Lizard-off sent with exact bytes `01 87 03 09 00 00`.
- Raw reports forwarded full-size through RemoteHID at native-ish rate.
- User confirmed remote input works completely except pad areas.
- User confirmed Steam controller-test path through the proxy passes full functionality.

## Next hardening / review actions

Do not open PR/MR yet. Current branch is a success baseline for follow-up review loops.


## Latest local stabilization code pass — 2026-05-16

No live launch/install/capture was started in this pass.

Report: `docs/sc2-review/stabilization-fixes-20260516.md`.

Key changes after failed paced run:
- SteamHID pacing is now state-only: only `0x42 len=54` controller-state reports can be paced.
- Non-state Triton reports pass immediately.
- All reports pass immediately until host output `Write(...)` is observed; this should preserve the previously working native input path.
- Steady default is immediate (`IHSPLAY_STEAM_HID_STEADY_HZ=0`) unless explicitly overridden.
- Video data window stays `2048`; no capacity inflation.
- Data channel drops leading fragments on an empty window and throttles video lost/keyframe requests.
- Video channel now gates on keyframes after desync and discards pending partial state on sequence mismatch.
- Capture pipeline now starts clean by default and writes sidecar markers for TV/WinPC capture scoping.
- Verifier detects dirty/missed-startup captures and parses the expanded SteamHID telemetry.

Next required validation is a clean live capture after local tests pass.


Latest stabilization pass result:
- Capture: `/tmp/sc2-paced-startup-20260516-061155-local`.
- User result: startup audio overload and ~10s video freeze still present. Remote controller input does not work.
- Pacing telemetry works: raw about 271/sec, TX about 114/sec, dropped_by_pacing observed.
- Acceptance failed. See `stabilization-pass-20260516.md`.

Current ChatGPT Pro directive:
- `docs/sc2-review/sc2-review-response-2.md` is the active implementation order for this pass.
- Primary hypothesis: ~270 raw HID reports/sec sent 1:1 through RemoteHID creates startup control/data pressure and contributes to AV corruption/overflows.
- Current patch adds last-wins paced SteamHID TX: first report immediate, startup 60 Hz, steady 120 Hz, with env overrides.
- Current patch adds compact SteamHID/control/data telemetry and native-mode verifier criteria.
- Current patch sends `FRAME_START | FRAME_END` flags with every complete SS4S video frame.

Priority actions:
1. Harden connect startup:
   - isolate why connect can corrupt/black video/audio for ~30 seconds;
   - inspect `stream_overflows=8` and control/data/video queue pressure;
   - consider delaying or rate-limiting SteamHID raw input until AV/control channels settle;
   - ensure no input backlog causes delayed replay after stalls.
2. Harden audio lifecycle:
   - previous webOS runs could break TV audio until reboot;
   - audit ss4s/NDL open/close/flush paths and app stop/reconnect cleanup.
3. Harden SteamHID provider:
   - keep raw pass-through, no Xbox translation;
   - reduce lizard-off spam if not needed after stable state;
   - add better disconnect/reconnect handling;
   - verify pad/touch-area reports and battery truth.
4. Add tests:
   - unit test native provider invariants where possible;
   - replay test should assert `steam://hidapi` path, no SDL duplicate, full 0x42 report pass-through;
   - capture verifier should stay native-provider-aware and treat old synthetic topology as warning.
5. Research/performance baseline:
   - inspect `GuiDev1994/moonlight-tv` for low-level webOS optimizations relevant to decode, render, audio, queueing, and reconnect;
   - compare with ihsplay media/data channel handling before porting anything.
6. Review loop:
   - run several ChatGPT Pro review/audit/debug iterations on the success baseline plus captures;
   - only after that open PR/MR and let Codex/agent review workflows audit branches.


## Clean live capture — 2026-05-16 14:46

Report: `docs/sc2-review/live-clean-capture-20260516-144631.md`.

Result:
- verifier `RESULT OK`;
- user confirms remote input works;
- audio OK;
- only small startup video stall remains;
- first D-pad Right was missed, later input worked and latency felt better.

Key evidence:
- clean capture sidecars OK;
- `steam://` selected/opened;
- first raw report `len=54 first=42`;
- WinPC `SteamControllerInput=1` and `Data is flowing=1`;
- zombie/read-failure count 0;
- stream packet/window overflows 0;
- startup had one pre-keyframe drop and one sequence mismatch, both recovered.

Follow-up code fix after capture:
- changed SteamHID pacing to send changed `0x42 len=54` state reports immediately;
- pacing now only drops unchanged state repeats;
- expected to fix missed fast taps during startup pacing.


## Edgefix live capture — 2026-05-16 14:59

Report: `docs/sc2-review/edgefix-live-audit-20260516.md`.

Result:
- verifier `RESULT OK`;
- user confirms first D-pad Right now registers;
- rapid taps work;
- no zалипания/no delayed replay;
- audio OK;
- startup has only ~1s splash freeze.

Key evidence:
- `steam://` selected/opened;
- first raw report `len=54 first=42`;
- `SteamControllerInput=1`;
- `Data is flowing=1`;
- zombie/read-failure count 0;
- packet/window overflows 0;
- startup still has one pre-keyframe drop and 8 leading fragment drops, then recovers.

Audit conclusion:
- current SC2 input baseline is usable and should be frozen;
- changed-state immediate fix makes startup pacing effectively bypassed because raw reports differ every tick;
- next optimization needs semantic HID diff/mask, not full-report byte compare;
- remaining visible bug is startup video sync/warmup, not controller mapping.

## Next-fixes code pass — 2026-05-16

Report: `docs/sc2-review/next-fixes-20260516.md`.

Implemented per `/Users/xenking/Downloads/ihsplay-sc2-codex-next-fixes-report.md`:
- baseline lock doc added;
- `DeviceRequestFullReport()` now prefers latest `0x42 len=54` state report over latest non-state report;
- RemoteHID telemetry resets at control-channel init and is mutex-protected;
- video startup now logs/requests the first keyframe explicitly while preserving 1000 ms throttle and window 2048;
- `webos-verify --no-pcap-required` prints `SKIP` for intentionally absent pcap in source-log review bundles.

Verification passed:
- `git diff --check -- . ':!core'`;
- `cd core && git diff --check`;
- `python3 -m py_compile tools/sc2/*.py tools/debug/*.py`;
- `./tools/sc2/sc2_pipeline.py triton-replay-test`;
- `./tools/sc2/sc2_pipeline.py core-test` — 14/14;
- `./tools/sc2/sc2_pipeline.py build-ipk` — IPK sha256 `0703a9f46e2843e563145b531debfd0772397bd1fb437416630284c249933660`.

Follow-up live patch:
- moved startup keyframe request to immediate `DataStart()` preflight;
- rebuilt IPK sha256 `ff1a75bd303cdd099bcc2d9ce6a79ee41e0ce83b1be609a54e7368cc895481a4`.

Latest live result:
- Report: `docs/sc2-review/nextfix-preflight-live-20260516-172044.md`;
- Capture: `/tmp/sc2-nextfix-preflight-20260516-172044-local`;
- verifier `RESULT OK`;
- user confirms controller input works after readiness gate;
- startup hitch about 200 ms;
- stream overflows `0`, crash/stop `0`;
- `steam://` selected/opened, first raw report `len=54 first=42`;
- `HID_RAW_RATE=271`, `HID_TX_RATE=271`, `HID_DROPPED_BY_PACING=0`;
- `data_flowing=1`, zombie/read-failure count `0`.

Next: 3x reconnect/audio lifecycle before PR/MR.

## UI/status live capture — 2026-05-16 17:53

Report: `docs/sc2-review/nextfix-ui-live-20260516-175353.md`.

Result:
- verifier `RESULT OK`;
- user confirms ihsplay launcher now shows native SC2 as connected gamepad;
- user confirms remote input works;
- audio OK;
- startup still froze about 1 second.

Key evidence:
- capture: `/tmp/sc2-nextfix-ui-overflow-20260516-175353-local`;
- IPK sha256: `42ba5ca501ff13fb258ebb959faa7d8ed625ec766cd8bec28b5711f93444b65a`;
- `steam://` selected/opened;
- first raw report `len=54 first=42`;
- WinPC `SteamControllerInput=1` and `Data is flowing=1`;
- zombie/read-failure count `0`;
- `HID_RAW_RATE=270`, `HID_TX_RATE=270`, `HID_DROPPED_BY_PACING=0`;
- packet/window overflows `1`.

Interpretation:
- input correctness and UI status are good;
- remaining hardening target is startup video/control pressure;
- current branch is ready for ChatGPT Pro review, not PR/MR merge review.

Strategic input captured in `docs/sc2-review/review-readiness-20260516.md`:
- user is OK with a SC2-only, LG webOS-only, Steam Remote Play-only fork;
- consider deleting/fencing generic SDL GameController/synthetic paths;
- consider replaying minimal patches onto clean `h4de5/ihsplay`;
- consider borrowing Aurora/moonlight-tv webOS media ideas, but not as a drop-in Steam Remote Play replacement.

## Research review fixes — 2026-05-16

Applied directive from:

- `docs/sc2-review/chatgpt-pro-research-review-20260516.md`

Implemented:

- side-effect-free native SteamHID UI count using active-open count / no-probe idle enumeration;
- stricter `RequestFullReport` state validation (`len == 54 && first == 0x42`);
- video packet-window high-watermark reset before hard overflow;
- keyframe/data-lost reason logging;
- startup video metrics in verifier: high-watermark resets, first keyframe, first submitted frame, keyframe reasons;
- verifier/unit/source smoke updates.

Still requires live validation:

- target `overflow=0` on UI/status style run;
- no active-stream candidate/probe logs from UI count;
- 3x lifecycle/reconnect/audio pass.
