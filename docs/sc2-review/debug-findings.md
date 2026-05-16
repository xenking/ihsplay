# SC2 debug findings

## Final input result

Status: success baseline.

Observed by user:
- Controller works in ihsplay UI.
- Connect still can corrupt/black audio/video; recovered after about 30 seconds.
- Controller works through RemoteHID in Steam/Big Picture/game path.
- Host-side Steam `Test device inputs` through proxy passed full functionality.
- Buttons/sticks/triggers/dpad OK.
- Pads/touch zones not confirmed.
- Input latency exists, but mapping is semantically correct now.

Capture: `/tmp/steam-native-provider-m1-local`.

Verifier result:
- Native SteamHID provider selected.
- `steam://hidapi` device opened.
- Lizard mode disabled repeatedly with `01 87 03 09 00 00`.
- Raw Triton input reports forwarded: first byte `0x42`, length `54`.
- Report rate about 270 reports/sec.
- RemoteHID input reports were sent continuously.
- Stream overflow count: `8` during connect.

## What was wrong before

Old path: SDL/GameController/synthetic RemoteHID.

Findings:
- SDL event translation and Xbox-style mapping were wrong target for Steam Controller 2.
- Synthetic child/V1 topology could make host logs look closer to native Deck, but host still failed classification/input.
- Even with topology close to Deck shape, host could stay at `SteamControllerInput=0` and zombie/read-failure loops.
- Fanning out events to primary puck + synthetic V1 child still failed.
- Feature-report padding/length tweaks were not enough.

Conclusion:
- Do not continue Xbox or synthetic SDL bridge work for SC2.
- Correct base is raw native Valve HID pass-through.

## Why native path works

Implemented success path:
- New native provider: `ihslib-hid-steam`.
- Public path: `steam://hidapi/...`.
- Enumerates `28de:1304` puck via raw `SDL_hid_*` backend.
- Selects the hidraw endpoint producing real Triton reports.
- Suppresses duplicate SDL GameController handling for native Steam HID.
- Passes feature reports through unchanged.
- Passes raw input reports through unchanged.
- Sends lizard-off command at open/refresh.

Important behavior:
- Host Steam did not need our old synthetic five-puck + one-child topology for this working path.
- `SteamControllerInput=1` was not seen in logs, but live input and Steam input test worked. Treat that log as unreliable acceptance criterion for `steam://` mode.
- Real acceptance criterion is raw report pass-through + user/Steam test success.

## Active bugs after success

1. Connect-time AV corruption.
   - Same successful capture had `stream_overflows=8`.
   - User saw audio/video go bad for about 30 seconds, then recover.
   - Suspect startup pressure: RemoteHID/raw input/control/data/video all compete during connect.

2. Input latency.
   - Controller functionality passes, but latency visible.
   - Need measure where delay appears: TV raw HID read, RemoteHID send, host receive, video render backlog.

3. Pad/touch zones.
   - Not confirmed.
   - Need raw report decode or Steam test sequence for pads.

4. Audio lifecycle.
   - Earlier runs could break TV-wide audio until reboot.
   - Current branch defaults webOS audio to SDL and adds NDL cleanup; still needs stress/reconnect testing.

5. Video stability.
   - Need test 4K/2K, 80/120 FPS, HDR, bitrate ladder.
   - Need avoid long black/corrupt startup before declaring usable.

## Next debug rules

- Keep native `steam://hidapi` path. No Xbox fallback for SC2.
- Do not trust old SDL topology verifier as pass/fail for native mode.
- Record every live run with webOS logs + WinPC logs + pcap when debugging AV/input timing.
- For AV glitches, inspect overflow/backpressure first, not controller mapping.
- For input latency, compare raw HID report timestamps vs RemoteHID send vs host Steam logs vs video backlog.
