# SC2 review readiness report — 2026-05-16

## Status

Ready for another **ChatGPT Pro design/debug review**.

Not ready for PR/MR merge review yet.

Reason: native input path is working, but startup still sometimes has one video packet-window overflow and 3x reconnect/audio lifecycle is not complete.

## What was done from the ChatGPT Pro reports

Sources:

- `/Users/xenking/Downloads/ihsplay-sc2-codex-next-fixes-report.md`
- `docs/sc2-review/sc2-review-response-2.md`
- `docs/sc2-review/sc2-review-response.md`

### Completed / implemented

| Directive | Status | Evidence |
|---|---:|---|
| Do not restart architecture discovery | Done | stayed on native `steam://hidapi` path |
| Do not return to SDL synthetic / Xbox / V1 fanout | Done | SDL duplicate suppressed; native raw reports forwarded |
| Preserve raw Triton reports | Done | first input report `len=54 first=42`; full reports sent |
| Preserve feature report IDs/bytes | Done | logs show `send/get feature report_id/cmd/len/rc` |
| Add native Steam provider before SDL fallback | Done | `stream_manager_start_session()` uses Steam provider first |
| Suppress duplicate SDL SC2 forwarding | Done | `suppressing SDL duplicate for native Steam HID vid=28de pid=1304` |
| Add paced/last-wins SteamHID send | Done but effectively baseline-immediate after host output | startup/steady telemetry present; no backlog; no delayed replay |
| Avoid stale report replay | Done | no sticky/delayed replay observed in latest working tests |
| Add RemoteHID/control telemetry | Done | `HID_RAW_RATE`, `HID_TX_RATE`, `HID_DROPPED_BY_PACING`, RemoteHID messages/bytes |
| Add non-0x42 classification | Done | telemetry tracks state/battery/BLE/wireless/other counts |
| Fix verifier native-mode session criteria | Mostly done | native mode accepts `Data is flowing OR SteamControllerInput=1`; current capture has both |
| Make old Deck 5-puck+1-child topology non-fatal in native mode | Done | topology mismatch warnings only |
| Fix `DeviceRequestFullReport()` state-vs-non-state risk | Done | latest state report buffer preferred over latest any report |
| Reset RemoteHID telemetry per control-channel init | Done | telemetry reset + mutex |
| Add source-log-only verifier mode | Done | `--no-pcap-required` + `SKIP` status |
| Add native-mode verifier unit test | Done | `tools/sc2/sc2_webos_verify_unit_test.py` |
| Add startup keyframe preflight | Done | log present; startup reduced from long corruption to short warmup |
| Keep Moonlight/Aurora broad work as reference, not bulk port | Done | only research done; no broad port |
| UI should not lie via fake SDL gamepad | Done | native SteamHID contributes to count without re-enabling SDL duplicate |

### Partially done / still open

| Directive | Status | Next action |
|---|---:|---|
| Target startup stream overflows = 0 | Partial | latest capture still has `overflow=1`; previous preflight capture had `overflow=0`; need isolate nondeterministic startup burst |
| 3x lifecycle/reconnect/audio test | Open | run 3 clean iterations after startup overflow is stable |
| Global TV audio poisoning | Open | latest test audio OK, but no repeated lifecycle proof |
| Input latency optimization | Partial | acceptable in latest user tests; not quantified |
| Pad/touch areas | Open | not confirmed |
| Battery truth | Open | current path can show status but battery value not verified |
| True zero-copy streaming | Future | requires SS4S/platform API support, not a small ihsplay patch |

## Latest live captures

### Good preflight baseline

- Capture: `/tmp/sc2-nextfix-preflight-20260516-172044-local`
- IPK sha256: `ff1a75bd303cdd099bcc2d9ce6a79ee41e0ce83b1be609a54e7368cc895481a4`
- Result: verifier `RESULT OK`
- User result: about 200 ms startup hitch; input works after readiness gate
- Stream overflows: `0`

### UI/status test

- Capture: `/tmp/sc2-nextfix-ui-overflow-20260516-175353-local`
- IPK sha256: `42ba5ca501ff13fb258ebb959faa7d8ed625ec766cd8bec28b5711f93444b65a`
- Result: verifier `RESULT OK`
- User result: UI shows gamepad, startup froze about 1 second, audio OK, input works
- Host: `SteamControllerInput=1`, `Data is flowing=1`, zombie/read-failure `0`
- Stream overflows: `1`

## Current risk summary

Input correctness is no longer the main problem.

Main remaining issue:

```text
startup AV/control/data pressure -> occasional video packet-window overflow -> visible ~1s startup freeze
```

Evidence from latest capture:

```text
[14.936] Video channel packet window overflow ... since_start_ms=3621
```

This occurs during Steam feature/report handshake burst. It recovers. It does not break input.

## User strategic input for next review

User is explicitly OK with a purpose-built version for one TV / one usage:

- SC2-only;
- LG webOS target only;
- Steam Remote Play target only;
- remove or feature-gate generic/fallback code if it reduces bugs.

User wants the next review to consider these options:

1. **Keep current fork and harden it.**
   - Fastest path.
   - Already has working native SC2 RemoteHID.
   - Risk: accumulated debug/experimental changes and inherited generic paths.

2. **Return to clean `h4de5/ihsplay` and reapply only necessary patches.**
   - Upstream inspected at `73d12aa` (`2026-04-06`, `feat: show version in support screen; point ihslib to h4de5 fork`).
   - Architecture is simpler: SDL2 app, ihslib submodule, SS4S, LVGL.
   - Likely best cleanup path if current diff becomes hard to audit.
   - Required patch set: native `ihslib-hid-steam`, RemoteHID telemetry/verifier, startup video fixes, UI native-SC2 count, build/debug pipeline.

3. **Use `GuiDev1994/moonlight-tv` / Aurora as media/UI base.**
   - Inspected at `16aa649` (`2026-05-02`, `Fixes 1.0.4`).
   - Valuable webOS media ideas:
     - 4K 120 HDR focus;
     - bitrate cap raised up to 300 Mbps;
     - HDR10/PQ over HEVC Main10 / AV1 Main10;
     - optional tight display sync;
     - full-range color request;
     - AV1 negotiation;
     - RFI and 4 slices/frame hints;
     - IDR/keyframe request throttle because IDR storms increase input latency;
     - explicit note that current path still assembles frames into staging buffer before `SS4S_PlayerVideoFeed`.
   - Not a drop-in replacement for Steam Remote Play:
     - Moonlight/Aurora speaks Moonlight/GameStream/Sunshine protocol, not Steam IHS Remote Play;
     - SC2 RemoteHID support would still need to be ported/reimplemented;
     - useful as reference/base for webOS media pipeline, not directly for Steam Link semantics.

4. **Remove SDL where possible.**
   - Do not fake SC2 through SDL.
   - Candidate removals for SC2-only build:
     - SDL GameController fallback forwarding;
     - synthetic SDL HID provider for controllers;
     - generic multi-controller paths not needed for this TV.
   - SDL cannot be deleted blindly today because:
     - ihsplay uses SDL2 for webOS window/event handling;
     - current native SteamHID uses `SDL_hid_*` only as raw hidapi backend.
   - Clean target could keep SDL for platform/window and raw `SDL_hidapi`, while deleting/fencing SDL GameController/HID synthetic forwarding.

## Recommended next review question

Ask ChatGPT Pro to review this as a product-specific fork, not a general upstreamable feature:

```text
Given working native steam:// SC2 RemoteHID and remaining startup overflow,
should we:
1) keep hardening current branch,
2) rebase onto clean h4de5/ihsplay and reapply only native SC2 + startup fixes,
3) build a SC2-only Steam Remote Play client using Aurora/moonlight-tv media/UI ideas,
4) remove/fence SDL GameController and generic controller paths?

Constraints:
- one LG webOS TV;
- one Steam Controller 2 through puck;
- Steam Remote Play only;
- native raw reports only, no Xbox/SDL synthetic mapping;
- prefer smallest reliable code over generic support.
```

## Ready-to-send evidence bundle

Use these in the review:

- `docs/sc2-review/current-state.md`
- `docs/sc2-review/next-fixes-20260516.md`
- `docs/sc2-review/nextfix-preflight-live-20260516-172044.md`
- `docs/sc2-review/nextfix-ui-live-20260516-175353.md`
- `docs/sc2-review/review-readiness-20260516.md`
- captures:
  - `/tmp/sc2-nextfix-preflight-20260516-172044-local`
  - `/tmp/sc2-nextfix-ui-overflow-20260516-175353-local`

## Gate before PR/MR

Before opening PR/MR:

1. make startup overflow consistently `0` or document why one recoverable overflow is acceptable;
2. run 3x lifecycle/reconnect/audio;
3. confirm no TV audio poisoning;
4. confirm no stale/zombie controller after reconnect;
5. decide cleanup strategy: current branch vs clean upstream replay.

## 2026-05-16 handoff update

The external ChatGPT Pro review report from Downloads has been copied into repo so future turns do not depend on `/Users/xenking/Downloads`:

- `docs/sc2-review/chatgpt-pro-next-fixes-report-20260516.md`

Explicit research questions for the next ChatGPT Pro pass:

- `docs/sc2-review/chatgpt-pro-research-questions-20260516.md`

Archive policy for review packs:

- include docs, patches, selected source files, verifier outputs, and small text logs;
- exclude IPKs, pcaps, and bulky/binary captures by default;
- record excluded capture paths and hashes/manifests instead.
