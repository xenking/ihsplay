# Issues and hypotheses

## Target behavior

User wants:
- SC2 connected to LG TV/webOS by Steam Controller 2 puck.
- ihsplay streams controller input over Steam Remote Play / RemoteHID to WinPC.
- Host Steam sees native-ish Steam Controller 2/Triton, not Xbox fallback.
- Big Picture/game input works with correct buttons, sticks, triggers, pads where possible.
- Video/audio usable for 4K/HDR/high-FPS target, or at least stable lower mode.

## Known-good native reference

Reference capture: `/tmp/sc2-ref-20260515-192744-local`.

Native Steam Deck -> WinPC Remote Play success:
- Host sees 6 RemoteHID devices:
  - five `Steam Controller Puck`, VID/PID `28de:1304`, interfaces 2..6, release `2`.
  - one child `Steam Controller`, VID/PID `28de:1205`, interface 2, release displayed as `300` (hex `0x0300`).
- Host logs:
  - `Controller uses V1 HID protocol via Dongle` for puck devices.
  - `Controller uses V1 HID protocol` for child.
  - `ConfigSet ... configset_FVZZ41303DEC.vdf` for child.
  - `SetLocalControllerConnectionState for 0 to wireless_unknown because Data is flowing`.
  - `WIRELESS SYSTEM DEBUG: CURRENT FW TS: 69FE17FF, HWID: 48, SHA: e259dc6bcab5, SERIAL: FXA9960500227`.
  - `SteamControllerInput=1` and `GameControllerPID=4613` in streaming stats.
- Native USB raw `GET_ATTRIBUTES` command 0x83 payload observed in `deck-usbmon-0u.txt`:
  - SET: `83000000 ...`
  - GET: `832d010512000002000000000a2b12a96204b7617c67092e0000000ba00f0000`

## Current webOS RemoteHID input state

Latest completed live capture before newest trim patch: `/tmp/sc2-release0300-autostream-local`.

What works:
- webOS detects raw SC2 puck.
- RemoteHID device topology now matches native count:
  - `remote=6`, `puck=5`, `child=1`, `type1205=1`.
- Child release now displayed as `300` after fixing `IHS_SDL_STEAM_CONTROLLER_V1_RELEASE` to `0x0300`.
- Input routing changed to primary puck; no V1 bridge fallback (`v1_bridge_reports=0`).

What still fails:
- `SteamControllerInput=0`.
- `GameControllerPID` missing/empty.
- Host logs show:
  - `Warning, couldn't get controller details for SC, PID=4613`.
  - `CGetControllerInfoWorkItem::RunFunc: Read failure.`
  - `Disconnecting zombie controller 0` and `Disconnecting zombie controller 15`.
- Host repeatedly sends V1 child `SendFeatureReport report=0x00 cmd=0x83`, followed by many `GetFeatureReport report=0x00 length=65`.
- Previous implementation returned 65 bytes: `00 83 2d 01 05 ...` padded to max. Steam never advanced to success.

Newest untested source change:
- `core/src/hid/sdl/src/sdl_hid_feature_report.c` now trims V1 child response lengths:
  - 0x83 attributes: report-id + 47-byte feature message = 48 bytes.
  - 0xae string attributes: report-id + command + length + 20 bytes = 23 bytes.
  - 0xa1 device info: report-id + command + length + 8 bytes = 11 bytes.
  - 0x82 digital mappings: report-id + command + length + payload = 4 bytes.
- Rationale: native SDL V1 BLE wrapper returns assembled feature message length, not full 65-byte buffer. Host may reject padded 65 responses.
- Build after patch succeeded; live webOS test pending.

## Historical input failure modes

Observed across attempts:
- Zero input at host while controller navigates ihsplay UI.
- Wrong/phantom mappings: D-pad/right/sticks triggering wrong actions, A moving cursor instead of confirm.
- Sticky/flooded input: one button press repeats; actions replay with long delay (~30-60s).
- Host backlog: audio click feedback immediate but video/input state catches up much later.
- Some attempts accidentally looked like Xbox fallback; user explicitly does not want Xbox fallback.
- Puck connected directly to TV works for ihsplay UI; Steam Link on HTPC/webOS had controller pass-through failures with puck in some modes.

Current code direction:
- Native Triton / V1 RemoteHID path only.
- Avoid Xbox emulation fallback.
- Primary puck queues native 54-byte Triton reports.
- Synthetic child `28de:1205` only answers V1-ish feature reports and identity; no V1 input bridge unless explicitly needed.

## Video/display issues

Observed:
- Black TV screen while Big Picture shown on WinPC monitor.
- Frozen image while audio continues.
- Half-rendered screen: part splash, part Big Picture.
- ihsplay UI not fullscreen: app/display reports `1920x1080@60`, window `1920x1080`; TV panel is 4K but app path currently runs 1080.
- Early launch video corruption/paint artifacts for ~3-6 seconds.
- Low-frequency unpleasant sound at stream startup in some builds.
- User reports TV picture frozen even when webOS log shows no `Frames window overflow` / crash; could be decoder/render path outside current stream-overflow detector.

Relevant source areas:
- `app/main.c` debug logging/lifecycle.
- `app/lvgl/display.c` display/window sizing.
- `app/backend/stream/stream_media.c` audio/video backend selection and cleanup.
- `core/src/session/channels/video/ch_data_video.c` data channel behavior.
- `third_party/ss4s/modules/webos/ndl/webos5/ndl_player.c` and `ndl_video.c`.

## Audio issues

Observed:
- Audio sometimes absent in stream.
- Audio sometimes works while video is frozen.
- After failed ihsplay run, TV audio can disappear in other apps until TV reboot.
- Startup audio glitch/corruption.

Hypotheses:
- Audio backend or ss4s/NDL resources not released on failed connect/timeout/crash.
- Stream init can corrupt pipeline before video stabilizes.
- Need explicit cleanup on session failure and app close.

## UI/settings issues

Observed:
- Settings screen shows little/incorrect controls.
- Audio backend dropdown and video decoder dropdown can be mixed up; selecting video decoder opens audio backend options.
- Need expose actual stream quality settings if testing 4K/HDR/FPS variants.

Relevant source:
- `app/ui/settings/basic.c`
- `app/ui/settings/widgets.c/.h`
- `app/settings/app_settings.h`
- `app/settings/settings.c`

## Steam Link / HTPC side path

Separate experiment:
- Steam Link on HTPC with controller through Bluetooth could navigate, but stream quality poor: red network icon, low FPS, audio lag/stutter.
- Puck path with Steam Link had known/no input issue in current setup.
- Beelink N150 HTPC likely cannot do 4K120 VRR over HDMI; 4K60 or lower/high-FPS modes more realistic.
- webOS native app path has TV LAN 100 Mbps constraint if using native TV network; still useful for input/latency experiments, but not ideal for 4K120.

## Core open questions for reviewer

1. For Steam RemoteHID V1 child `28de:1205`, should `GetFeatureReport(report=0, length=65)` return:
   - 65 bytes padded with report id at byte 0, or
   - trimmed length (`1 + assembled feature message len`), or
   - no report-id byte in RemoteHID response?
2. Does host Steam expect child `28de:1205` input reads at all, or only primary puck `28de:1304` input reads?
3. Which feature commands must child support beyond 0x83/0x82/0xA1/0xAE?
4. Is the repeated 0x83 loop caused by bad response length, bad attributes payload, missing string/device-info, timing/STALL sequence, or RemoteHID protocol framing?
5. Should primary `28de:1304` expose native Triton primary report 0x01 responses to child requests, or should child be pure V1 only?
6. How does native Steam Deck RemoteHID translate physical Triton USB into host RemoteHID V1 child + puck reports?
7. Can the video/audio failures be caused by HID control-channel flood starving stream channels, or are they independent webOS media backend bugs?
