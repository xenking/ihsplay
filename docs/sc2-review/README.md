# ihsplay Steam Controller 2 / Triton webOS review pack

Date: 2026-05-16.

Goal: make LG webOS `ihsplay` stream Steam Controller 2 input natively through Steam Remote Play / RemoteHID to WinPC, matching a native Steam Deck Remote Play session.

Current status:
- webOS app can see SC2 puck locally; controller navigation inside ihsplay works.
- WinPC Steam sees RemoteHID topology after recent fixes: five `Steam Controller Puck` devices `28de:1304` + one child `Steam Controller` `28de:1205`.
- Child `28de:1205` release fixed from wrong `0x012c` display (`12c`) to native-looking `0x0300` display (`300`).
- Host still fails controller details in latest live capture: `SteamControllerInput=0`, no `GameControllerPID`, `CGetControllerInfoWorkItem::RunFunc: Read failure`, zombie controller.
- Newest source patch trims V1 child feature-report responses (0x83/0xae/etc.) instead of returning padded 65 bytes. Built OK, but not live-tested yet.
- Video/audio are separate unstable issues: black/frozen video with audio sometimes alive; audio pipeline can break on TV until reboot.

Archives expected:
- `*-source-logs.tar.gz`: docs, source patches/snapshot, text logs, summaries. No IPK/build binaries.
- `*-dumps.tar.gz`: pcap/pcapng/usbmon/usbpcap/tsv/zip dumps, separated because large/binary.

Main docs:
- `issues.md` — full issue list and current hypotheses.
- `troubleshooting.md` — repeatable debug workflow and commands.
- `artifacts.md` — capture/dump inventory and what each artifact proves.
- `review-prompt.md` — prompt to paste into ChatGPT Pro with the archives.
