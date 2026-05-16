# ChatGPT Pro research brief — SC2 native RemoteHID / webOS ihsplay

Date: 2026-05-16 Australia/Melbourne

Use this as the next explicit review prompt. Treat this fork as product-specific, not generic upstream work.

## Hard constraints

- Target: one LG webOS TV / this user's TV setup.
- Input: one Steam Controller 2 through Valve puck/receiver.
- Protocol: Steam Remote Play / IHS only.
- Correct input path: native raw `steam://hidapi/...` RemoteHID passthrough.
- Do not propose SDL GameController remapping, Xbox emulation, V1 bridge fanout, fake child devices, or synthetic controller reports for SC2.
- Prefer smaller reliable code over generic controller support.
- It is acceptable to remove or compile-gate code unrelated to this SC2 + webOS + Steam Remote Play target.

## Current known-good baseline

Latest live run:

- Capture: `/tmp/sc2-nextfix-ui-overflow-20260516-175353-local`
- IPK sha256: `42ba5ca501ff13fb258ebb959faa7d8ed625ec766cd8bec28b5711f93444b65a`
- User result: gamepad now displayed in UI, startup froze about 1 second, audio OK, input works.
- Verifier: `RESULT OK`
- Host: `SteamControllerInput=1`, `Data is flowing=1`, zombie/read failure `0`
- webOS: `steam://` selected/opened, first report `len=54 first=42`, raw/tx rate `270/270`, drops `0`
- Remaining failure: one startup video packet-window overflow, visible as short splash/start freeze.

Relevant committed/uncommitted source areas in the attached pack:

- `core/src/hid/steam/*`
- `core/src/session/channels/control/control_hid.c`
- `core/src/session/channels/ch_control.*`
- `core/src/session/channels/video/ch_data_video.c`
- `app/backend/input_manager.*`
- `app/ui/launcher.c`
- `tools/sc2/sc2_webos_verify.py`
- `tools/sc2/sc2_webos_verify_unit_test.py`

## Questions to answer

### 1. Startup freeze / video overflow root cause

Analyze the video/control/HID startup ordering and the latest overflow log.

Answer:

1. Is the overflow likely caused by startup keyframe request timing, decoder-info ordering, Steam feature-report burst, control-channel contention, video packet reassembly window, or SS4S/player startup behavior?
2. What exact code-level change should be tried first?
3. What exact logs/metrics should be added to prove the cause?
4. Should `IHS_SessionChannelDataLost()` be called before or after `VideoDecoderInfo`, throttled, delayed, or replaced with another keyframe request mechanism?
5. What invariant should the verifier enforce so we do not regress input while fixing video?

### 2. Keep current branch vs clean replay onto h4de5/ihsplay

We inspected upstream `h4de5/ihsplay` at commit `73d12aa` (`2026-04-06`, `feat: show version in support screen; point ihslib to h4de5 fork`). It is simpler.

Answer:

1. Should we keep hardening the current branch or replay a minimal SC2 patchset onto clean `h4de5/ihsplay`?
2. If clean replay is better, list the minimum patch series in order.
3. Which current files/changes are essential, and which are debug debt?
4. What is the safest way to prove replay parity with existing captures?

### 3. SDL pruning / SC2-only build

User is OK with a purpose-built build. We can remove unrelated controller code if that improves reliability.

Answer:

1. Which SDL paths can be deleted, compile-gated, or ignored for an SC2-only webOS build?
2. Which SDL pieces must stay today because ihsplay still uses SDL2 for window/event plumbing or `SDL_hid_*` raw hidapi access?
3. Should the native SteamHID provider be moved away from `SDL_hid_*` to another hidapi backend?
4. How should UI gamepad status be represented without reintroducing SDL GameController emulation?
5. What regression tests should cover SDL pruning?

### 4. Aurora / moonlight-tv research

We inspected `GuiDev1994/moonlight-tv` / Aurora at commit `16aa649` (`2026-05-02`, `Fixes 1.0.4`). It targets LG C1-C5, 4K120 HDR, SS4S, RFI/slices, AV1/H265/HDR negotiation, display pacing, bitrate policy, and webOS media optimizations.

Answer:

1. Which ideas/files should be ported into ihsplay's Steam Remote Play stack?
2. Which ideas are Moonlight/GameStream-specific and should not be ported?
3. Can Aurora be a better base if we transplant Steam IHS/RemoteHID, or is protocol mismatch too costly?
4. What is the realistic path toward lower-copy or zero-copy video on webOS with SS4S/NDL?
5. What are the top three low-risk media optimizations to port first?

### 5. Native SC2/Triton hardening

Native input now works, but pads/touch, battery truth, reconnect lifecycle, and exact protocol coverage are still open.

Answer:

1. Review current raw report forwarding and feature/output-report handling. Is anything still synthetic or lossy?
2. Is `RequestFullReport` now safe against non-state reports, or does it need stricter report-id/length validation?
3. What is needed for pads/touch zones if Steam host expects native Triton semantics?
4. What is needed for true battery status instead of UI showing misleading 100%?
5. What reconnect/lifecycle failure modes should be tested?

### 6. Test and verifier plan

We want repeatable autonomous testing instead of manual user loops.

Answer:

1. What unit tests should exist for report parsing, report selection, feature pass-through, telemetry reset, and verifier parsing?
2. What replay tests should be generated from native Deck/Win/TV captures?
3. What live test matrix is minimal but sufficient before PR/MR?
4. Which verifier thresholds are strict gates vs warnings?
5. What small text artifacts should be captured for ChatGPT review, excluding huge pcaps/binaries?

## Required answer format

Please return:

1. verdict: current branch vs clean replay vs Aurora base;
2. ordered action plan with 5-10 steps;
3. exact files/functions to edit first;
4. concrete assertions/tests to add;
5. risks and rollback points;
6. what additional capture/log is needed, if any.
