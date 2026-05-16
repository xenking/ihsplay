#!/usr/bin/env python3
"""Audit one SC2/webOS capture and print the next concrete failure."""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parent))

from sc2_webos_verify import summarize_host, summarize_webos  # noqa: E402


def read(path: Path) -> str:
    return path.read_text(errors="replace") if path.exists() else ""


def suffix(before: str, after: str) -> str:
    if after.startswith(before):
        return after[len(before):]
    marker_idx = after.rfind("=== sc2-capture-start ")
    if marker_idx >= 0:
        return after[marker_idx:]
    return after


def webos_new(root: Path) -> str:
    tv = root / "tv"
    return suffix(read(tv / "ihsplay-before.log"), read(tv / "ihsplay-after.log"))


def command_stats(log: str) -> tuple[Counter[str], list[str]]:
    sends: Counter[str] = Counter()
    gets: Counter[str] = Counter()
    sequence: list[str] = []
    current: dict[tuple[int, int], int] = {}
    for line in log.splitlines():
        m = re.search(
            r"Native Triton(?: V1)? SendFeatureReport\(if=(\d+) len=\d+ report=0x([0-9a-fA-F]{2}) cmd=0x([0-9a-fA-F]{2})",
            line,
        )
        if m:
            iface = int(m.group(1))
            report = int(m.group(2), 16)
            cmd = int(m.group(3), 16)
            current[(iface, report)] = cmd
            key = f"if{iface}:r{report:02x}:c{cmd:02x}"
            sends[key] += 1
            sequence.append(f"S:{key}")
            continue
        m = re.search(
            r"Native Triton(?: V1)? GetFeatureReport\(if=(\d+) report=0x([0-9a-fA-F]{2}) length=\d+\) => ([^ ]+)",
            line,
        )
        if m:
            iface = int(m.group(1))
            report = int(m.group(2), 16)
            cmd = current.get((iface, report), -1)
            status = m.group(3)
            key = f"if{iface}:r{report:02x}:c{cmd:02x}:{status}"
            gets[key] += 1
            sequence.append(f"G:{key}")
            continue
        m = re.search(r"SteamHID.*send feature report_id=([0-9a-fA-F]{2}) cmd=([0-9a-fA-F]{2}).*rc=(-?\d+)", line)
        if m:
            report = int(m.group(1), 16)
            cmd = int(m.group(2), 16)
            status = m.group(3)
            key = f"steam:r{report:02x}:c{cmd:02x}:{status}"
            sends[key] += 1
            sequence.append(f"S:{key}")
            continue
        m = re.search(r"SteamHID.*get feature report_id=([0-9a-fA-F]{2}).*rc=(-?\d+).*cmd=([0-9a-fA-F]{2})", line)
        if m:
            report = int(m.group(1), 16)
            status = m.group(2)
            cmd = int(m.group(3), 16)
            key = f"steam:r{report:02x}:c{cmd:02x}:{status}"
            gets[key] += 1
            sequence.append(f"G:{key}")
    return sends + gets, sequence


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args(argv)

    root = args.root
    host = summarize_host(root / "winpc")
    webos = summarize_webos(root / "tv")
    stats, seq = command_stats(webos_new(root))
    ctrl_new = suffix(read(root / "winpc/win-controller-before.txt"), read(root / "winpc/win-controller-after.txt"))

    print(f"ROOT {root}")
    print(
        "HOST "
        f"remote={host.remote_device_found} puck={host.puck_products} child={host.child_products} "
        f"child_v1={host.child_v1} type1205={getattr(host, 'child_type_1205', 0)} "
        f"type1302={getattr(host, 'child_type_1302', 0)} steam_input={int(host.steam_controller_input)} "
        f"data_flowing={int(getattr(host, 'data_is_flowing', False))} "
        f"read_fail={ctrl_new.count('Read failure')} "
        f"zombie={ctrl_new.count('Zombie Controller')}"
    )
    print(
        "WEBOS "
        f"steam_selected={getattr(webos, 'steam_hid_selected', 0)} "
        f"steam_open={getattr(webos, 'steam_hid_open', 0)} "
        f"capture_start={int(getattr(webos, 'capture_start_sidecar', False))} "
        f"capture_stop={int(getattr(webos, 'capture_stop_sidecar', False))} "
        f"missed_startup={int(getattr(webos, 'capture_missed_startup', False))} "
        f"steam_first={getattr(webos, 'steam_hid_first_reports', 0)} "
        f"steam_rate={getattr(webos, 'steam_hid_rate_reports', 0)} "
        f"HID_RAW_RATE={getattr(webos, 'hid_raw_rate_last', 0)} "
        f"HID_TX_RATE={getattr(webos, 'hid_tx_rate_last', 0)} "
        f"HID_DROPPED_BY_PACING={getattr(webos, 'hid_dropped_by_pacing_total', 0)} "
        f"HID_REMOTE_MSG_RATE={getattr(webos, 'hid_remote_messages_last', 0)} "
        f"HID_REMOTE_BYTES_RATE={getattr(webos, 'hid_remote_bytes_last', 0)} "
        f"remote_reports={getattr(webos, 'remote_input_reports', 0)} "
        f"raw_open={webos.native_raw_open} input_reports={webos.native_queue_reports} "
        f"sc2raw={webos.sc2_raw_lines} buttons={webos.controller_button_events} axes={webos.controller_axis_events} "
        f"overflow={webos.stream_overflows} crash_stop={webos.crashes_or_stops}"
    )
    print("FEATURE_TOP")
    for key, count in stats.most_common(12):
        print(f"  {count:4d} {key}")
    print("FEATURE_SEQ_HEAD")
    for item in seq[:40]:
        print(f"  {item}")

    steam_native = getattr(webos, "steam_hid_selected", 0) > 0 or getattr(webos, "steam_hid_open", 0) > 0
    if not steam_native and getattr(webos, "steam_hid_rate_reports", 0) > 0:
        print("NEXT_FAIL capture suffix missed SteamHID startup/open; rerun clean webos-start/webos-stop capture.")
        return 1
    if steam_native:
        if getattr(webos, "steam_hid_first_reports", 0) == 0:
            print("NEXT_FAIL steam:// provider selected but no first raw input report; inspect hidapi read/open.")
            return 1
        if webos.stream_overflows:
            print("NEXT_WARN native input works but stream overflows during connect; inspect AV/control-channel pressure.")
            return 0
        print("NEXT_FAIL none")
        return 0

    if host.child_products == 0:
        print("NEXT_FAIL missing 28de:1205 child Steam Controller device; native Deck advertises puck x5 + child x1.")
        return 2
    if getattr(host, "child_type_1302", 0) > 0 or getattr(host, "child_type_1205", 0) == 0:
        print("NEXT_FAIL child identity mismatch; native Deck child is 28de:1205 legacy Steam Controller, not Triton 28de:1302.")
        return 1
    if any(key.startswith("if7:r01:c83:-1") for key in stats):
        print("NEXT_FAIL child details GET 01 83 returns -1; Steam ignores child input until this answers.")
        return 1
    if any(key.startswith("if7:r00:c83:-1") for key in stats):
        print("NEXT_FAIL child V1 details GET 00 83 returns -1; 28de:1205 path needs legacy Steam Controller feature response.")
        return 1
    if not host.steam_controller_input:
        print("NEXT_FAIL host still has SteamControllerInput=0; inspect child open/input report path.")
        return 1
    if webos.stream_overflows or webos.crashes_or_stops:
        print("NEXT_FAIL stream pipeline bad; inspect audio/video before input.")
        return 1
    print("NEXT_FAIL none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
