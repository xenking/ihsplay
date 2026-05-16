# SC2 edgefix baseline — 2026-05-16

Status: **frozen working baseline before next-fixes pass**.

This document pins the last validated native Steam Controller 2 / Valve Triton RemoteHID state so review work does not drift back into SDL/Xbox/synthetic paths.

## Baseline commits

- ihsplay: `e4268a62078ccdaa23df297c48951ae36197b219` — `Validate native SC2 RemoteHID baseline`
- ihslib core: `1b97c656ef7d3f9b64ec8cc7fd84c1b39f1b1373` — `Stabilize Steam Controller 2 RemoteHID`

## Baseline capture

- Capture root: `/tmp/sc2-edgefix-20260516-145900-local`
- IPK: `dist/org.mariotaku.ihsplay_0.0.0_arm.ipk`
- IPK sha256: `9e17b0d25750342f3e5ea73d76fe9045a0699694626dd4fbc1c0efa4c405f33d`
- Report: `docs/sc2-review/edgefix-live-audit-20260516.md`

## Acceptance evidence

Verifier result: `RESULT OK`.

Input / RemoteHID:

```text
steam:// provider selected/opened
first raw report len=54 first=42
SteamControllerInput=1
Data is flowing=1
zombie=0
read_failure=0
HID_RAW_RATE=270
HID_TX_RATE=270
HID_DROPPED_BY_PACING=0
```

User result:

```text
first D-pad Right registered
rapid taps worked
no sticky input
no delayed replay
audio OK
startup splash froze about 1 second, then recovered
```

## Must-preserve constraints

Do not regress these invariants:

- raw SC2 path stays `steam://hidapi/...`;
- feature reports pass through with report ID and command bytes preserved;
- raw input reports pass through as full HID reports;
- no SDL GameController duplicate for Valve Triton;
- no fake Xbox identity;
- no synthetic V1 child/fanout as primary path;
- no stale snapshot replay;
- no video data window inflation to hide ordering bugs.

## Known remaining issues

- Startup video hitch remains: about 1 second on splash before clean recovery.
- Edgefix changed-state comparison sends almost every `0x42 len=54` report because volatile bytes differ; correctness good, traffic optimization pending.
- No 3x reconnect/audio lifecycle pass has been run after edgefix.
- Capture verifier can be used on source-log-only review bundles, but full live captures must still include WinPC pcap.

## Next-fixes pass scope

Implement only narrow review fixes:

1. prefer latest controller-state report in `DeviceRequestFullReport()`;
2. make RemoteHID telemetry session-safe enough for reconnect/lifecycle review;
3. add explicit startup keyframe request logging/state;
4. add verifier source-log-only pcap skip mode;
5. run local replay/core/build verification before any live lifecycle run.
