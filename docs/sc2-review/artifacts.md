# Artifact inventory

## Source/log archive contents

Expected archive: `ihsplay-sc2-review-<timestamp>-source-logs.tar.gz`.

Contains:
- `docs/` — this documentation and review prompt.
- `repo-status/` — git status, stats, patches for ihsplay/core/commons/ss4s.
- `source-snapshot/` — modified source files copied with paths preserved.
- `text-logs/` — text logs from selected captures.
- `summaries/` — audit/verify summaries where available.

Excludes:
- IPK/build outputs.
- pcap/pcapng/zip dump binaries.
- `.git`, `.graphify`, build dirs.

## Dumps archive contents

Expected archive: `ihsplay-sc2-review-<timestamp>-dumps.tar.gz`.

Contains binary/large artifacts separately:
- Native reference dumps:
  - `/tmp/sc2-ref-20260515-192744-local/deck/deck-usbmon-0u.txt`
  - `/tmp/sc2-ref-20260515-192744-local/deck/deck-usbmon-1u.txt`
  - `/tmp/sc2-ref-20260515-192744-local/deck/deck-net.pcap`
  - `/tmp/sc2-ref-20260515-192744-local/winpc/winpc-ethernet-all.pcapng`
- Failed webOS captures:
  - `winpc-ethernet-all.pcapng` from selected `/tmp/sc2-*-local` captures.
- Direct WinPC USBPcap/TSV captures:
  - `.sc2-win-captures/*.tsv`
  - `.sc2-win-captures/*.zip`

## Capture meaning

### `/tmp/sc2-ref-20260515-192744-local`
Native Steam Deck Remote Play success. Ground truth for:
- RemoteHID topology.
- host Steam success log.
- USB control/report shapes.
- Deck-side + WinPC-side network captures.

### `/tmp/sc2-v1buffer65-v1-local`
webOS advertises child and answers V1 child feature reports with 65-byte `00 83 ...` response. Host still fails with `SteamControllerInput=0`.

### `/tmp/sc2-primary-input-v1-local`
webOS routes input through primary puck native reports (`first_device=1`, len 54), not child V1 bridge. Host still fails; child release was wrong (`12c`).

### `/tmp/sc2-release0300-v1-local`
Attempt after release fix setup, but capture did not include real new stream/log data. Not a valid success/failure proof except as pipeline artifact.

### `/tmp/sc2-release0300-autostream-local`
Best current failed live capture before trimmed V1 feature-report patch:
- RemoteHID topology matches native.
- child release is `300`.
- host still `SteamControllerInput=0`.
- 0x83 V1 loop persists.

## Direct WinPC USBPcap captures

Location: `.sc2-win-captures/`.

Important files:
- `sc2-puck-steam-bp-control.tsv` — decoded USB control transfers while native SC2 puck works in Steam Big Picture.
- `sc2-puck-steam-bp-hid.tsv` — HID traffic in Big Picture.
- `sc2-puck-steam-bp-hidctl.tsv` — HID control traffic.
- `sc2-puck-steam-bp-manual.zip` — raw USBPcap capture set from native WinPC/Steam Big Picture.
- `sc2-puck-steam-closed-hid.tsv` and zip — baseline with Steam closed.

Notable native Triton primary responses from USBPcap include:
- `01 83 19 01 02 13 ...` for primary report 0x01 device-info style response.
- `01 f2 ...` serial/details.
- `01 ae 14 01 FXA9960500227...` string attribute.
- `02 83 19 ...` secondary/report 0x02 response.

## Important source files for review

Core RemoteHID / input:
- `core/include/ihslib/hid.h`
- `core/src/hid/sdl/src/sdl_hid_common.h`
- `core/src/hid/sdl/src/sdl_hid_device.c`
- `core/src/hid/sdl/src/sdl_hid_feature_report.c`
- `core/src/hid/sdl/src/sdl_hid_manager.c`
- `core/src/hid/sdl/src/sdl_hid_write.c`
- `core/src/session/channels/control/control_hid.c`

Control/data/video robustness:
- `core/src/session/channels/ch_data.c/.h`
- `core/src/session/channels/ch_control_negotiation.c`
- `core/src/session/channels/video/ch_data_video.c`
- `core/src/session/window.c/.h`

webOS app/media/UI:
- `app/main.c`
- `app/backend/stream/stream_media.c`
- `app/backend/stream/stream_manager.c`
- `app/lvgl/display.c`
- `app/ui/settings/*`
- `third_party/ss4s/modules/webos/ndl/webos5/ndl_player.c`
- `third_party/ss4s/modules/webos/ndl/webos5/ndl_video.c`

### `/tmp/fanout-child-input-local`

Failed live capture after SDL event fanout attempt.

Observed:
- Audio/video OK.
- Controller input still not accepted by host.
- WebOS sent two device reports per event (`devices=2`): puck native 54-byte + synthetic child V1 64-byte.
- Host still `SteamControllerInput=0`.

Meaning:
- Confirms SDL/synthetic RemoteHID path remains wrong even after host notification/battery progress.
- Use this as the last SDL-path failure before pivoting to `steam://` native provider.

### `/tmp/steam-native-provider-m1-local`

First successful live native `steam://hidapi` provider capture.

User-observed result:
- Controller works in UI.
- Remote Steam input works: buttons/sticks/triggers/dpad OK.
- Pads/touch zones not confirmed.
- Audio/video glitched on connect and recovered after ~30 seconds.
- Host-side Steam controller test through the proxy passed full functionality.
- Input latency exists; semantic mapping is correct enough for controller test success.

Verifier result after native-provider-aware script update:
- `RESULT OK` for native pipeline evidence.
- `steam_selected=2`, `steam_open=1`, `steam_first=1`, `steam_rate=229`, `remote_reports=635`.
- Raw report evidence: `input first report len=54 first=42 type=triton`.
- Periodic rate: around 270 reports/sec.
- Lizard mode off: repeated `len=64 rc=64 bytes=01 87 03 09 00 00`.

Important caveat:
- Old Deck topology verifier expected 5 puck + 1 child from SDL synthetic path. Native `steam://` success currently exposes one raw puck endpoint, so those checks are downgraded to warnings for native mode.
- Capture had `overflows=8`; keep this as active AV/connect stability bug.

Next review focus for this artifact:
- Treat this as the success baseline, not the old failed SDL/synthetic path.
- Audit connect-time AV corruption, audio lifecycle cleanup, raw-input startup pressure, pad/touch semantics, battery truth.
- Research `https://github.com/GuiDev1994/moonlight-tv` for webOS decode/render/audio/queue/reconnect optimizations that can be ported safely.
