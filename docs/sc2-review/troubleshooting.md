# Troubleshooting workflow

## Golden rule

For every live user test capture:

```bash
cd <ihsplay>
./tools/sc2/sc2_pipeline.py webos-stop
./tools/sc2/sc2_pipeline.py audit /tmp/<capture-root>
./tools/sc2/sc2_pipeline.py webos-verify /tmp/<capture-root>
```

Do not patch from raw tail alone. Compare against native Deck reference.

## Build/test pipeline

```bash
cd <ihsplay>
./tools/sc2/sc2_pipeline.py triton-replay-test
./tools/sc2/sc2_pipeline.py core-test
./tools/sc2/sc2_pipeline.py build-ipk
./tools/sc2/sc2_pipeline.py install-launch
./tools/sc2/sc2_pipeline.py watch-idle --window 10 --samples 3
```

Latest verification before this package:
- `triton-replay-test`: OK.
- `core-test`: 14/14 passed; only pre-existing `%llu` warnings.
- `build-ipk`: OK.
- IPK SHA256: `5331046e39ee39c568480f7992894c847ff47fef470de44049d5c699d233c721`.
- IPK itself is not included in source archive.

## Start a webOS + WinPC capture

```bash
cd <ihsplay>
./tools/sc2/sc2_pipeline.py webos-start --name <capture-name>
./tools/sc2/sc2_pipeline.py launch --autostart
```

Autostart host files on TV:
- `/tmp/ihsplay-autostart`
- `/tmp/ihsplay-autostart-host` containing `<steam-host-name>`

Manual test sequence used for clean input samples:
1. Wait for Big Picture / stream UI.
2. Press `A` once.
3. Wait 1s.
4. Press D-pad Right once.
5. Wait 1s.
6. Press D-pad Down once.
7. Wait 1s.
8. Press `B` once.
9. Report: input yes/no, picture live/frozen, sound yes/no.

## Analyze current TV log

```bash
./tools/sc2/sc2_pipeline.py analyze-log --window 20
./tools/sc2/sc2_pipeline.py watch-idle --window 10 --samples 3
```

Watch for:
- `PHANTOM_INPUT_CANDIDATE yes`
- `HID_FLOOD yes`
- `STREAM_BAD yes`
- `Frames window overflow`
- `packet window overflow`
- `Change state to STOPPED`
- `Segmentation fault` / `abort`
- `Native Triton ... report`
- `Native Triton V1 GetFeatureReport`

## Host Steam log checks

WinPC log path:

```text
C:\Program Files (x86)\Steam\logs\controller.txt
C:\Program Files (x86)\Steam\logs\streaming_log.txt
C:\Program Files (x86)\Steam\logs\remote_connections.txt
```

Good native indicators:
- `Product: Steam Controller Puck` x5.
- `Product: Steam Controller` x1.
- Child `Release: 300`.
- `Controller uses V1 HID protocol`.
- `ConfigSet - found ... configset_FVZZ41303DEC.vdf`.
- `SetLocalControllerConnectionState for 0 to wireless_unknown because Data is flowing`.
- `WIRELESS SYSTEM DEBUG: CURRENT FW TS: 69FE17FF ... SERIAL: FXA9960500227`.
- `SteamControllerInput=1` in streaming stats.
- `GameControllerPID=4613` in streaming stats.

Bad indicators:
- `Release: 12c` for child (fixed by `0x0300`).
- `Warning, couldn't get controller details for SC, PID=4613`.
- `CGetControllerInfoWorkItem::RunFunc: Read failure.`
- `Disconnecting zombie controller 0` / `15`.
- Repeated 0x83 feature loop without configset/data-flow.
- `SteamControllerInput=0`.

## Native reference compare

Reference:

```bash
/tmp/sc2-ref-20260515-192744-local
```

Verify:

```bash
./tools/sc2/sc2_pipeline.py e2e-verify /tmp/sc2-ref-20260515-192744-local --require-triple
```

Important native files:
- `deck/deck-usbmon-0u.txt` — physical controller USB raw/control.
- `deck/deck-net.pcap` — Deck-side network capture.
- `winpc/winpc-ethernet-all.pcapng` — WinPC network capture.
- `winpc/win-controller-after.txt` — successful host controller log.

## Current webOS compare

Key failed captures:
- `/tmp/sc2-v1buffer65-v1-local` — child V1 response 65 bytes, host still `SteamControllerInput=0`.
- `/tmp/sc2-primary-input-v1-local` — primary input routing; child release still wrong `12c`.
- `/tmp/sc2-release0300-autostream-local` — child release fixed `300`; host still read failure/zombie; V1 response still 65 bytes.

Latest untested patch should produce trimmed V1 report lengths; next live capture should prove whether host advances beyond 0x83.

## TV recovery

If TV audio dies globally after ihsplay:
- close ihsplay;
- if other apps still have no sound, reboot TV.

If ihsplay stuck after timeout:

```bash
./tools/sc2/sc2_pipeline.py close
./tools/sc2/sc2_pipeline.py launch --autostart
```

If Steam host is stale/zombie:
- close stream;
- restart Steam on WinPC;
- reconnect from ihsplay;
- avoid pressing many buttons during init.
