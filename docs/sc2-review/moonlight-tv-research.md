# moonlight-tv / Aurora research notes

Repo: `https://github.com/GuiDev1994/moonlight-tv`.
Local clone inspected at branch `main`, commit `16aa6497` (`Fixes 1.0.4`).
Base upstream fetched: `mariotaku/moonlight-tv upstream/main`.

## What this fork is

Aurora is a Moonlight TV fork targeting LG webOS / Raspberry Pi with aggressive 4K 120fps HDR tuning.
README claims/test notes:
- 4K 120fps HDR target.
- bitrate limit raised to 300 Mbps.
- HDR10 over HEVC Main10 or AV1 Main10.
- optional AV1.
- full-range YUV request.
- optional tight display sync.
- performance overlay with decode/network/host/bitrate metrics.

## High-signal changes vs upstream

### Video path

File: `src/app/stream/video/session_video.c`.

Useful ideas:
- `DECODER_BUFFER_SIZE` stays 2MB, but warns when frame size nears 90%.
- Always feeds whole frame to `SS4S_PlayerVideoFeed` with `FRAME_START | FRAME_END`, plus `KEYFRAME` when needed.
- Adds `CAPABILITY_REFERENCE_FRAME_INVALIDATION_HEVC` when HEVC enabled.
- Adds `CAPABILITY_REFERENCE_FRAME_INVALIDATION_AV1` when AV1 enabled.
- Adds `CAPABILITY_SLICES_PER_FRAME(4)` for HEVC/AV1.
- Throttles decoder IDR/keyframe requests to 1000ms to avoid IDR storm/control-channel latency.
- Stats overhead reduced when overlay hidden: 2s window and skips RTT/decoder-latency query until visible.
- Tracks received bitrate, host latency, submit latency, decode latency.

Transfer to ihsplay:
- Good: send `FRAME_START | FRAME_END` flags in `stream_media.c`.
- Already partly present: ihslib video channel throttles decoder keyframe requests to 1000ms.
- Still worth checking: sequence-loss path re-requests every 200ms; that can still create pressure.
- Good: add near-buffer-limit warning and current bitrate stats.
- RFI/slices are Moonlight/Limelight-specific; only portable if Steam/IHS negotiation has equivalent fields.

### HDR / full range / color

Files:
- `src/app/stream/session.c`
- `third_party/ss4s/modules/webos/ndl/webos5/ndl_video.c`
- `third_party/ss4s/modules/webos/smp/src/smp_video.c`

Useful ideas:
- Force color range option at app config level.
- Pass HDR VUI/SEI metadata to SS4S.
- Starfish/SMP signals `hdrType=HDR10` only.
- NDL sends `NDL_DirectVideoSetHDRInfo` with primaries/luminance/VUI.

Transfer to ihsplay:
- ihsplay already has NDL HDR setter in ss4s.
- ihsplay protocol/config currently does not expose full-range YUV knob like Moonlight/Sunshine. Need confirm Steam Remote Play negotiation support before porting UI.
- HDR10-only policy is sane; avoid HLG/HDR10+/DV unless proven.

### Bitrate / refresh-rate

Files:
- `src/app/app_settings.c`
- `src/app/stream/session.c`
- `core/libgamestream/src/client.c`
- `src/app/ui/settings/panes/pref_fps.c`

Useful ideas:
- Default optimal bitrate returns 300 Mbps.
- On webOS, top-level code does not cap by conservative SS4S maxBitrate.
- Custom fractional refresh UI stores `client_refresh_rate_x100`.
- Sunshine launch URL gets `clientRefreshRateX100` and `displayRefreshRateMillihertz`.

Transfer to ihsplay:
- ihsplay currently exposes only 30/45/60 Mbps and 60/80/120 FPS.
- We can add a safer bitrate ladder: 60/80/120/150/180/230 Mbps, maybe hidden 300.
- ihsplay already uses numerator/denominator in config; can support fractional rates if host honors it.
- Moonlight Sunshine URL params do not apply to Steam/IHS protocol directly.

### NDL / SS4S backend

Moonlight `third_party/ss4s` is upstream `9cbad6a`.
Notable:
- NDL webOS5 advertises AV1 and HDR.
- Uses PTS based on `mediaLoadedTime` for `NDL_DirectVideoPlay` / `NDL_DirectAudioPlay`.
- Has high-end SoC bitrate/resolution helpers.

ihsplay current ss4s differs:
- Adds DirectMedia unload/driver quit cleanup to avoid TV audio staying captured.
- Defaults webOS audio to SDL to avoid poisoning system audio.
- Uses `NDL_DirectVideoPlay(..., pts=0)` and `NDL_DirectAudioPlay(..., pts=0)` after recent stabilization.
- Adds `NDL_DirectVideoSetArea` display-area support.

Transfer to ihsplay:
- Do not blindly replace ihsplay ss4s with Moonlight ss4s.
- PTS pacing from Moonlight is worth an experiment branch, but it may regress the audio/video crash we just mitigated.
- High-end bitrate/resolution helpers are optional; ihsplay can drive bitrate from app settings.
- Display-area support in ihsplay is already ahead for our fullscreen/overlay issue.

### Input/UI

Useful ideas:
- Filters webOS non-gamepad devices by name/shape.
- Handles joystick device add/remove better.
- Tracks announced gamepad mask.
- Adds soft keyboard overlay and remote OK long-press right-click.
- Compact stats overlay.

Transfer to ihsplay:
- Gamepad filtering is less relevant for SC2 native `steam://hidapi` because we suppress SDL duplicate for Valve HID.
- Soft keyboard/overlay could be useful later, not priority.
- Announced-mask cleanup pattern may be useful for generic SDL fallback devices.

## Red flags in Aurora main

Static source mismatch found:
- `src/app/stream/video/session_video.c` writes `SS4S_VideoInfo.tightFramePacing` and `.presentationOffsetMs`.
- Checked-out `third_party/ss4s/include/ss4s/video.h` does not define those fields.

Meaning:
- Current main may not build as cloned with its submodule SHA, or this code expects an uncommitted/other ss4s patch.
- Treat tight-display-sync code as design reference, not direct cherry-pick.
- If we want tight sync, first extend SS4S API cleanly and implement it in NDL/SMP with tests.

## Recommended actions for ihsplay

Architecture decision:
- We will fork/own every dependency needed for this target, not just `ihsplay`.
- Treat Aurora/Moonlight as a reference corpus, not a drop-in replacement.
- Port ideas into our owned `ihslib` / `ss4s` / `SDL-webOS` forks with tests.
- Zero-copy/single-copy streaming needs cross-layer API changes; see `fork-zero-copy-plan.md`.

P0 — current SC2 baseline:
- Keep native `steam://hidapi` path as success baseline.
- Do not open PR yet; use more review/debug iterations.

P1 — low-risk media hardening:
- Set `SS4S_VIDEO_FEED_DATA_FRAME_START | SS4S_VIDEO_FEED_DATA_FRAME_END` on every ihsplay video feed.
- Add near-buffer-limit warning for >90% of 2MB frame buffer.
- Add decode/current bitrate stats/logging to correlate with input lag.
- Review 200ms sequence-loss keyframe retry; consider exponential or 1000ms startup throttle.

P2 — startup pressure:
- Gate or coalesce raw SteamHID reports during first seconds of connect if AV/control overflows.
- Measure if 270 reports/sec contributes to control/data window pressure.
- Add counters for RemoteHID reports/sec vs video overflow/backlog.

P3 — settings:
- Add bitrate ladder above 60 Mbps for real 4K/120 testing.
- Add optional fractional FPS if Steam/IHS host honors numerator/denominator.
- Keep 300 Mbps as experimental warning, not default.

P4 — HDR/NDL experiments:
- Verify current HDR metadata path with screenshots/logs.
- Test Moonlight-style PTS pacing in a separate branch only.
- Do not drop ihsplay audio cleanup/default-SDL changes without proving TV audio survives reconnect/crash.

P5 — later polish:
- Compact performance overlay.
- Network test / measured bitrate recommendation.
- Soft keyboard / remote long-press helpers.
