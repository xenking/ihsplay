#!/usr/bin/env python3
"""Replay-test the SC2/Triton RemoteHID feature-report policy.

This keeps us honest against the native Steam Deck usbmon capture. It does not
decode Steam's encrypted Remote Play transport; it verifies the local layer we
control:

* native receiver feature GET behavior from Deck usbmon
* ihsplay/webOS feature GET behavior from app logs
* source guard that primary report 0x01 failures are not hidden by retries
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path


TRITON_PRIMARY_REPORT = 0x01
TRITON_GET_DEVICE_INFO = 0x83


@dataclass
class GetResult:
    iface: int
    report: int
    cmd: int | None
    status: int
    payload: bytes


def payload_hex(line: str) -> str:
    if "=" not in line:
        return ""
    return re.sub(r"[^0-9a-fA-F]", "", line.split("=", 1)[1])


def parse_deck_usbmon(path: Path) -> list[GetResult]:
    pending_get: dict[str, tuple[int, int]] = {}
    current_cmd: dict[tuple[int, int], int] = {}
    results: list[GetResult] = []

    for line in path.read_text(errors="replace").splitlines():
        parts = line.split()
        if not parts:
            continue
        urb = parts[0]

        m_set = re.search(
            r" S Co:[^ ]+ s 21 09 03([0-9a-fA-F]{2}) 000([0-9a-fA-F]) 0040 64 = ([0-9a-fA-F]{8})",
            line,
        )
        if m_set:
            report = int(m_set.group(1), 16)
            iface = int(m_set.group(2), 16)
            payload = bytes.fromhex(m_set.group(3))
            if len(payload) >= 2:
                current_cmd[(iface, report)] = payload[1]
            continue

        m_get = re.search(
            r" S Ci:[^ ]+ s a1 01 03([0-9a-fA-F]{2}) 000([0-9a-fA-F]) 00[0-9a-fA-F]{2} [0-9]+ <",
            line,
        )
        if m_get:
            report = int(m_get.group(1), 16)
            iface = int(m_get.group(2), 16)
            pending_get[urb] = (iface, report)
            continue

        m_complete = re.search(r" C Ci:[^ ]+ (-?\d+) (\d+)", line)
        if m_complete and urb in pending_get:
            iface, report = pending_get.pop(urb)
            status = int(m_complete.group(1))
            payload = bytes.fromhex(payload_hex(line)) if status == 0 else b""
            cmd = payload[1] if len(payload) >= 2 else current_cmd.get((iface, report))
            results.append(GetResult(iface=iface, report=report, cmd=cmd, status=status, payload=payload))

    return results


def parse_webos_log(path: Path) -> list[GetResult]:
    current_cmd: dict[tuple[int, int], int] = {}
    results: list[GetResult] = []

    for line in path.read_text(errors="replace").splitlines():
        m_set = re.search(
            r"Native Triton SendFeatureReport\(if=(\d+) len=\d+ report=0x([0-9a-fA-F]{2}) cmd=0x([0-9a-fA-F]{2})",
            line,
        )
        if m_set:
            iface = int(m_set.group(1))
            report = int(m_set.group(2), 16)
            cmd = int(m_set.group(3), 16)
            current_cmd[(iface, report)] = cmd
            continue

        m_get = re.search(
            r"Native Triton GetFeatureReport\(if=(\d+) report=0x([0-9a-fA-F]{2}) length=\d+\) => (-?\d+)",
            line,
        )
        if not m_get:
            continue
        iface = int(m_get.group(1))
        report = int(m_get.group(2), 16)
        raw_status = int(m_get.group(3))
        # SDL_hid_get_feature_report returns positive payload length on success;
        # ihsplay returns 0 to RemoteHID after copying the payload.
        status = 0 if raw_status > 0 else raw_status
        cmd = current_cmd.get((iface, report))
        results.append(GetResult(iface=iface, report=report, cmd=cmd, status=status, payload=b""))

    return results


def first_command_statuses(results: list[GetResult], cmd: int, limit: int = 8) -> list[int]:
    statuses: list[int] = []
    seen = False
    for result in results:
        if result.iface != 2 or result.report != TRITON_PRIMARY_REPORT:
            continue
        if result.cmd == cmd:
            seen = True
            statuses.append(result.status)
            if len(statuses) >= limit:
                break
        elif seen:
            break
    return statuses


def check_native_reference(reference: Path) -> bool:
    usbmon = reference / "deck/deck-usbmon-1u.txt"
    if not usbmon.exists():
        print(f"FAIL native usbmon missing: {usbmon}")
        return False
    statuses = first_command_statuses(parse_deck_usbmon(usbmon), TRITON_GET_DEVICE_INFO)
    print(f"NATIVE_01_83_STATUSES {statuses[:6]}")
    ok = len(statuses) >= 3 and statuses[0] < 0 and statuses[1] < 0 and statuses[2] == 0
    print(("OK" if ok else "FAIL") + " native Deck 01 83 exposes STALL, STALL, payload")
    return ok


def check_webos_log(path: Path) -> bool:
    statuses = first_command_statuses(parse_webos_log(path), TRITON_GET_DEVICE_INFO)
    print(f"WEBOS_01_83_STATUSES {statuses[:6]}")
    ok = len(statuses) >= 3 and statuses[0] < 0 and statuses[1] < 0 and statuses[2] == 0
    print(("OK" if ok else "FAIL") + " webOS 01 83 matches native STALL exposure")
    return ok


def check_source(path: Path) -> bool:
    text = path.read_text(errors="replace")
    primary_branch = text[text.find("sdl->tritonPrimaryFeatureGetAttempts++") :]
    non_primary_branch = text[text.find("!IHS_HIDDeviceSDLIsNativeTritonPrimaryInterface(sdl)") :]
    synthetic_after_stalls = primary_branch.find('"synthetic-primary-after-stalls"')
    cached_after_stalls = primary_branch.find("cached-primary-after-stalls")
    ok = (
        "maxAttempts" in text
        and "TRITON_FEATURE_REPORT_PRIMARY" in text
        and "TRITON_FEATURE_REPORT_PRIMARY_EXPOSED_STALLS" in text
        and "TRITON_FEATURE_REPORT_PRIMARY_READY_RETRIES" in text
        and "tritonPrimaryFeatureGetAttempts" in text
        and "synthetic-exposed-stall" in text
        and "synthetic-primary-after-stalls" in text
        and "cached-primary-after-stalls" in text
        and "synthetic-primary-after-raw-fail" in text
        and synthetic_after_stalls >= 0
        and cached_after_stalls >= 0
        and synthetic_after_stalls < cached_after_stalls
    )
    print(("OK" if ok else "FAIL") + " source primary report exposes STALLs then synthetic/cached payload")

    child_synthetic = non_primary_branch.find('"synthetic-child-primary"')
    child_control_stall = non_primary_branch.find("=> -1 control-only")
    child_ok = (
        "IHS_HIDDeviceSDLIsNativeTritonChildInterface(sdl)" in non_primary_branch
        and child_synthetic >= 0
        and child_control_stall >= 0
        and child_synthetic < child_control_stall
    )
    print(("OK" if child_ok else "FAIL") + " source child 28de:1205 primary GET is answered before control-only STALL")
    v1_ok = (
        "VALVE_V1_CMD_GET_ATTRIBUTES_VALUES" in text
        and "ValveV1WriteSyntheticFeatureReport" in text
        and '"synthetic-child-v1"' in text
        and "0x83, 0x2d" in text
        and "Steam RemoteHID consumes hidapi-style buffers" in text
        and "byte 0 is still the report-id slot" in text
        and "FeatureReportMsg.type (0x83) at byte 1" in text
        and "keeps retrying GET_ATTRIBUTES forever" in text
    )
    print(("OK" if v1_ok else "FAIL") + " source child 28de:1205 report 0 V1 feature GET returns hidapi report-id-slot payload")
    return ok and child_ok and v1_ok


def check_device_source(path: Path) -> bool:
    text = path.read_text(errors="replace")
    cache = text.find("memcpy(sdl->tritonLastFeatureRequest[data[0]], data, cacheLen);")
    control_only = text.find("=> 0 control-only")
    child_hint = text.find("The 28de:1205 child")
    v1_ack = text.find("synthetic-child")
    child_native_v1 = text.find("=> native-v1")
    child_feature_only = text.find("=> feature-only")
    v1_read_cache = text.find("DeviceUsesValveV1RemoteHID(sdl) && sdl->currentRawReportLen > 0")
    ok = (
        cache >= 0
        and control_only >= 0
        and cache < control_only
        and child_hint >= 0
        and v1_ack >= 0
        and child_native_v1 >= 0
        and child_feature_only < 0
        and v1_read_cache >= 0
    )
    print(("OK" if ok else "FAIL") + " source caches child primary SET before control-only return")
    print(("OK" if child_native_v1 >= 0 and child_feature_only < 0 and v1_read_cache >= 0 else "FAIL")
          + " source 28de:1205 child sends native V1 reports, not feature-only")
    return ok


def check_control_hid_source(path: Path) -> bool:
    text = path.read_text(errors="replace")
    ok = (
        "hid_get_feature_report() semantics" in text
        and "result == 0 ? (int32_t) str.size : result" in text
        and "`buf[2] > res`" in text
        and "ResetSteamController()" in text
    )
    print(("OK" if ok else "FAIL") + " control HID feature/read responses return byte counts on success")
    return ok


def check_event_source(path: Path) -> bool:
    text = path.read_text(errors="replace")
    ok = (
        "HandleNativeTritonButtonEvent" not in text
        and "HandleNativeTritonAxisEvent" not in text
        and "Fan out the same native state transition" not in text
    )
    print(("OK" if ok else "FAIL") + " SDL event path does not duplicate native SC2 fanout")
    return ok


def check_native_provider_sources(root: Path) -> bool:
    steam_header = root / "core/src/hid/steam/include/ihslib/hid/steam.h"
    steam_common = root / "core/src/hid/steam/src/steam_hid_common.h"
    steam_device = root / "core/src/hid/steam/src/steam_hid_device.c"
    steam_enum = root / "core/src/hid/steam/src/steam_hid_enumerator.c"
    steam_provider = root / "core/src/hid/steam/src/steam_hid_provider.c"
    data_channel = root / "core/src/session/channels/ch_data.c"
    video_channel = root / "core/src/session/channels/video/ch_data_video.c"
    input_manager = root / "app/backend/input_manager.c"
    stream_manager = root / "app/backend/stream/stream_manager.c"
    top_cmake = root / "CMakeLists.txt"
    hid_cmake = root / "core/src/hid/CMakeLists.txt"
    texts = {p: p.read_text(errors="replace") if p.exists() else "" for p in [
        steam_header, steam_common, steam_device, steam_enum, steam_provider, data_channel, video_channel,
        input_manager, stream_manager, top_cmake, hid_cmake
    ]}
    ok = (
        "IHS_HIDProviderSteamCreate" in texts[steam_header]
        and "steam://hidapi/" in texts[steam_common]
        and "SDL_hid_enumerate" in texts[steam_enum]
        and "SteamHIDEnumerateNoProbe" in texts[steam_enum]
        and "activeOpenCount" in texts[steam_provider]
        and "candidate path=" in texts[steam_enum]
        and "selected reason=" in texts[steam_enum]
        and "SDL_hid_send_feature_report" in texts[steam_device]
        and "SDL_hid_get_feature_report" in texts[steam_device]
        and "SDL_hid_read_timeout" in texts[steam_device]
        and "state_valid" in texts[steam_device]
        and "lizard off sent" in texts[steam_device]
        and "IHS_HIDDeviceReportAddFull" in texts[steam_device]
        and "high-watermark reset/request keyframe" in texts[data_channel]
        and "Startup first keyframe" in texts[video_channel]
        and "suppressing SDL HID duplicate for native Steam HID" in texts[input_manager]
        and "native_ui_controllers" in texts[input_manager]
        and "input_manager_get_steam_hid_provider" in texts[stream_manager]
        and texts[stream_manager].find("input_manager_get_steam_hid_provider") <
        texts[stream_manager].find("input_manager_get_hid_provider")
        and "ihslib-hid-steam" in texts[top_cmake]
        and "add_subdirectory(steam)" in texts[hid_cmake]
    )
    print(("OK" if ok else "FAIL") + " native steam:// provider skeleton, lizard-off, raw read, duplicate suppression wired")
    return ok


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=Path("/tmp/sc2-ref-20260515-192744-local"))
    parser.add_argument("--webos-log", type=Path)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "core/src/hid/sdl/src/sdl_hid_feature_report.c",
    )
    parser.add_argument(
        "--device-source",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "core/src/hid/sdl/src/sdl_hid_device.c",
    )
    parser.add_argument(
        "--control-source",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "core/src/session/channels/control/control_hid.c",
    )
    parser.add_argument(
        "--event-source",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "core/src/hid/sdl/src/sdl_hid_event.c",
    )
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args(argv)

    ok = True
    ok = check_native_reference(args.reference) and ok
    ok = check_source(args.source) and ok
    ok = check_device_source(args.device_source) and ok
    ok = check_control_hid_source(args.control_source) and ok
    ok = check_event_source(args.event_source) and ok
    ok = check_native_provider_sources(args.repo_root) and ok
    if args.webos_log:
        ok = check_webos_log(args.webos_log) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
