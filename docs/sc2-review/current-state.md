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
