# SC2 next-fixes preflight live capture — 2026-05-16 17:20

Capture: `/tmp/sc2-nextfix-preflight-20260516-172044-local`

IPK:

- path: `dist/org.mariotaku.ihsplay_0.0.0_arm.ipk`
- sha256: `ff1a75bd303cdd099bcc2d9ce6a79ee41e0ce83b1be609a54e7368cc895481a4`

## User result

- Startup hitch reduced to about 200 ms.
- After explicit `GO INPUT` gate, controller input works.
- Test sequence completed.
- No sticky input / delayed replay observed in this run.

## What changed before this capture

The previous next-fixes live run still had about a 2 second startup freeze and one video channel packet-window overflow.

Follow-up patch:

- send one immediate startup keyframe preflight request from `DataStart()`;
- mark video as unsynced before first frame;
- preserve 1000 ms lost/keyframe throttle;
- keep video data packet window at `2048`;
- do not feed non-keyframes before sync.

Expected log:

```text
Startup keyframe preflight; request initial keyframe since_video_start_ms=0
```

## Verifier result

`RESULT OK`.

Important checks:

```text
OK webOS capture contains app startup log_start=1 window_created=2
OK webOS capture did not miss SteamHID startup missed_startup=0 steam_open=2 first=1 rate=86
OK webOS native SteamHID provider selected candidates=12 selected=2
OK webOS opened steam:// device steam_open=2
OK webOS sent lizard-off lizard_off=30
OK webOS raw input report first=42 first_reports=1 rate_logs=86
OK webOS sends RemoteHID input reports remote_input_reports=254
OK webOS RemoteHID TX healthy HID_RAW_RATE=271 HID_TX_RATE=271 HID_DROPPED_BY_PACING=0
OK webOS no stream overflow/stop during capture overflows=0 stops_crashes=0
OK WinPC saw RemoteHID device remote_device_found=1
OK WinPC latest session data is flowing or Steam input latest_session_data_is_flowing=1
OK WinPC no sustained zombie/read-failure loop after native open latest_session_zombie_count=0 latest_session_read_failure_count=0
OK WinPC pcap exists
OK WinPC pcap size 209642336 bytes
```

Warnings:

```text
WARN WinPC SteamControllerInput=1 SteamControllerInput=0
WARN WinPC Steam Controller child PID 0x1205 GameControllerPID tail=[]
```

These are tolerated in current native `steam://` verifier mode because the live user result and host data-flow check prove usable input. The host log also contains `SteamControllerInput=1` / `GameControllerPID=4866` lines from the broader after-log, so this warning needs verifier-session-window cleanup rather than an input-path rollback.

## Audit result

```text
HOST remote=1 puck=1 child=0 child_v1=0 type1205=0 type1302=0 steam_input=0 data_flowing=1 read_fail=0 zombie=0
WEBOS steam_selected=2 steam_open=2 capture_start=1 capture_stop=1 missed_startup=0 steam_first=1 steam_rate=86 HID_RAW_RATE=271 HID_TX_RATE=271 HID_DROPPED_BY_PACING=0 remote_reports=254 overflow=0 crash_stop=0
NEXT_FAIL none
```

Feature report forwarding stayed active. Top commands in this capture:

```text
41 steam:r01:c87:64
19 steam:r01:cae:64
11 steam:r01:cae:63
5  steam:r01:c81:64
```

## Startup/video evidence

```text
[8.792][I][Media] Video start. codec=4, width=1920, height=1080
[8.949][W][IHS.Video] Startup keyframe preflight; request initial keyframe since_video_start_ms=0
```

No packet-window overflow lines were present in this capture.

There were still 8 leading-fragment drops around `since_start_ms=3335`, then the stream recovered. This is now a small startup warmup artifact, not a sustained overflow/freeze.

## Conclusion

This is the current best baseline after the next-fixes pass:

- native `steam://hidapi` SC2 path works;
- input correctness is preserved when user input starts after host/session readiness;
- startup freeze regressed from about 2 seconds to about 200 ms in this run;
- no stream overflow, no crash/stop, no zombie/read-failure loop;
- verifier `RESULT OK`.

Do not replace this with SDL/Xbox/synthetic-child logic. Next work should harden lifecycle/reconnect and reduce startup warmup further.

## Next actions

1. Run 3x close/reopen lifecycle with audio check.
2. Clean verifier latest-session logic for native mode so stale `SteamControllerInput=0` does not warn when current host log later proves `SteamControllerInput=1`.
3. Keep startup keyframe preflight, but inspect why leading fragments still arrive before a full frame after about 3.3 seconds.
4. Keep Moonlight-TV/webOS optimization research separate from the proven SC2 native input path.
