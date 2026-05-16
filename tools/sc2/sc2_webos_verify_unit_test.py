#!/usr/bin/env python3
"""Unit checks for sc2_webos_verify native steam:// capture parsing."""
from __future__ import annotations

import tempfile
from pathlib import Path

from sc2_webos_verify import verify


def write(path: Path, text: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="sc2-webos-verify-test-") as tmp:
        root = Path(tmp)
        (root / "capture-meta.json").write_text("{}\n")
        write(root / "tv/capture-start.json", "{}\n")
        write(root / "tv/capture-stop.json", "{}\n")
        write(root / "tv/ihsplay-before.log")
        write(
            root / "tv/ihsplay-after.log",
            """
=== ihsplay log start ===
[1.000][I][App] Window requested
[1.010][I][IHS.SteamHID] candidate path=/dev/hidraw0 vid=28de pid=1304 iface=2 selected reason=triton_payload_detected
[1.020][I][IHS.SteamHID] open path=steam://hidapi//dev/hidraw0 vid=28de pid=1304 iface=2
[1.030][I][IHS.SteamHID] lizard off sent reason=open len=64 rc=64 bytes=01 87 03 09 00 00
[1.040][I][IHS.SteamHID] input first report len=54 first=42 type=controller_state paced=1
[1.050][W][IHS.Video] Startup keyframe preflight; request initial keyframe since_video_start_ms=0
[1.051][I][IHS.Data] Video channel request keyframe/data lost reason=startup_preflight total=1 since_start_ms=0
[1.060][W][IHS.Data] Video channel drop leading fragment packetId=10 fragmentId=7 total=8 since_start_ms=3336
[1.070][W][IHS.Data] Video channel high-watermark reset/request keyframe packetId=20 fragmentId=4 type=4 size=1536 available=512 total=1 since_start_ms=3444 since_unpollable_ms=200
[1.071][I][IHS.Data] Video channel request keyframe/data lost reason=window_high_watermark total=2 since_start_ms=3445
[1.080][I][IHS.Video] Startup first keyframe sequence=77 since_video_start_ms=456
[1.090][I][IHS.Video] Startup first submitted frame size=123456 flags=1 since_video_start_ms=789
[2.000][I][IHS.SteamHID] input rate raw_reports_read_per_sec=271 raw_state_per_sec=269 raw_nonstate_per_sec=2 remote_reports_sent_per_sec=271 remote_state_per_sec=269 remote_nonstate_per_sec=2 dropped_by_pacing_per_sec=0 latest_len=54 latest_first=42
[2.010][I][IHS.HID] RemoteHID telemetry messages_per_sec=271 bytes_per_sec=17262 reports_per_sec=271 responses_per_sec=0 feature_send_requests_per_sec=0 feature_get_requests_per_sec=0
[2.020][I][IHS.HID] Send input reports devices=1 ret=1 total=100 first_device=1 first_kind=full first_len=54
""".lstrip(),
        )
        for name in ("win-controller", "win-streaming_log", "win-remote_connections"):
            write(root / f"winpc/{name}-before.txt")
        write(
            root / "winpc/win-controller-after.txt",
            "Remote Device Found\nProduct:      Steam Controller Puck\nController uses V1 HID protocol via Dongle\n",
        )
        write(root / "winpc/win-streaming_log-after.txt", '"SteamControllerInput"      "1"\n"GameControllerPID"      "4866"\n')
        write(root / "winpc/win-remote_connections-after.txt", "Data is flowing\n")

        summary = verify(root, reference=None, deck_ip="127.0.0.1", no_pcap_required=True)
        check(summary.ok, "synthetic native steam:// capture should verify")
        check(summary.webos.video_startup_keyframe_preflight == 1, "preflight should be parsed")
        check(summary.webos.video_leading_fragment_drops == 8, "leading fragment total should be parsed")
        check(summary.webos.video_leading_fragment_last_since_ms == 3336, "leading fragment ms should be parsed")
        check(summary.webos.video_high_watermark_resets == 1, "high-watermark total should be parsed")
        check(summary.webos.video_high_watermark_last_since_ms == 3444, "high-watermark ms should be parsed")
        check(summary.webos.video_first_keyframe_ms == 456, "first keyframe ms should be parsed")
        check(summary.webos.video_first_submit_ms == 789, "first submit ms should be parsed")
        check(
            summary.webos.video_keyframe_request_reasons == {
                "startup_preflight": 1,
                "window_high_watermark": 1,
            },
            "keyframe request reasons should be parsed",
        )
        check(summary.host.data_is_flowing, "host data-flow telemetry should be parsed")
        check(summary.host.steam_controller_input, "SteamControllerInput=1 should be parsed")
        by_name = {c.name: c for c in summary.checks}
        check(by_name["WinPC native steam:// host input telemetry"].ok, "native host telemetry should be OK")
        check("WinPC SteamControllerInput=1" not in by_name, "native mode should not warn on optional SteamControllerInput")

        write(root / "winpc/win-streaming_log-after.txt", "")
        summary_bad = verify(root, reference=None, deck_ip="127.0.0.1", no_pcap_required=True)
        by_name_bad = {c.name: c for c in summary_bad.checks}
        check(not by_name_bad["WinPC native steam:// host input telemetry"].ok,
              "native host telemetry must fail when SteamControllerInput stays 0")
    print("RESULT OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
