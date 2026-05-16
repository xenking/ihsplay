# ihsplay Steam Controller 2 / Triton webOS review pack

Date: 2026-05-16.

Goal: make LG webOS `ihsplay` stream Steam Controller 2 input natively through Steam Remote Play / RemoteHID to WinPC, matching a native Steam Deck Remote Play session.

Current status:
- Native `steam://hidapi` raw Valve HID provider is the success baseline.
- SC2 controller works in ihsplay UI and through RemoteHID in Steam/Big Picture/game path.
- Host-side Steam controller input test through the proxy passed full functionality.
- Old SDL/GameController/Xbox/synthetic topology path is dead end for SC2.
- Remaining blockers are hardening: connect-time AV corruption, input latency, pad/touch confirmation, audio lifecycle, and video stability.
- Architecture decision: own/fork every required dependency and align APIs for low-latency/zero-copy streaming work.

Archives expected:
- `*-source-logs.tar.gz`: docs, source patches/snapshot, text logs, summaries. No IPK/build binaries.
- `*-dumps.tar.gz`: pcap/pcapng/usbmon/usbpcap/tsv/zip dumps, separated because large/binary.

Main docs:
- `issues.md` — full issue list and current hypotheses.
- `troubleshooting.md` — repeatable debug workflow and commands.
- `artifacts.md` — capture/dump inventory and what each artifact proves.
- `review-prompt.md` — prompt to paste into ChatGPT Pro with the archives.
- `debug-findings.md` — latest SC2 native-provider findings and active bugs.
- `moonlight-tv-research.md` — Aurora/Moonlight webOS performance research.
- `fork-zero-copy-plan.md` — decision and plan for owned forks + zero-copy/single-copy streaming.
- `sc2-review-response-2.md` — current stabilization directive: pace SteamHID TX, add pressure telemetry, fix native-mode verifier.
