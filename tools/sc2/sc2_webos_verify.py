#!/usr/bin/env python3
"""Verify webOS ihsplay SC2 capture against native Deck reference expectations.

Expected webOS artifact tree:
  ROOT/tv/ihsplay-before.log
  ROOT/tv/ihsplay-after.log
  ROOT/tv/tv-device-before.txt
  ROOT/tv/tv-device-after.txt
  ROOT/winpc/winpc-ethernet-all.pcapng
  ROOT/winpc/win-controller-before.txt
  ROOT/winpc/win-controller-after.txt
  ROOT/winpc/win-streaming_log-before.txt
  ROOT/winpc/win-streaming_log-after.txt
  ROOT/winpc/win-remote_connections-before.txt
  ROOT/winpc/win-remote_connections-after.txt

This intentionally checks only new log suffixes after capture start, so old
Steam/controller history cannot make a broken run look healthy.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parent))

from sc2_e2e_verify import PcapSummary, pcap_summary  # noqa: E402


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True
    skipped: bool = False


@dataclass
class WebOSLogSummary:
    new_bytes: int
    capture_start_sidecar: bool
    capture_stop_sidecar: bool
    log_start_count: int
    window_created: int
    capture_missed_startup: bool
    sc2_raw_lines: int
    steam_hid_candidates: int
    steam_hid_selected: int
    steam_hid_open: int
    steam_hid_lizard_off: int
    steam_hid_first_reports: int
    steam_hid_rate_reports: int
    steam_hid_probe_after_open: int
    steam_hid_enumerate_active_cache: int
    steam_hid_connected_count_active: int
    steam_hid_request_full_fallback_any: int
    steam_hid_request_full_no_report: int
    steam_hid_send_features: int
    steam_hid_get_features: int
    hid_raw_rate_last: int
    hid_tx_rate_last: int
    hid_dropped_by_pacing_total: int
    hid_remote_messages_last: int
    hid_remote_bytes_last: int
    remote_input_reports: int
    native_raw_open: int
    native_cache_reads: int
    native_raw_reads: int
    native_queue_reports: int
    native_v1_bridge_reports: int
    native_drops: int
    controller_button_events: int
    controller_axis_events: int
    controller_button_events_active: int
    controller_axis_events_active: int
    controller_button_events_inactive: int
    controller_axis_events_inactive: int
    hid_flood_reports: int
    stream_overflows: int
    crashes_or_stops: int
    video_startup_keyframe_preflight: int
    video_leading_fragment_drops: int
    video_leading_fragment_last_since_ms: int
    video_high_watermark_resets: int
    video_high_watermark_last_since_ms: int
    video_first_keyframe_ms: int
    video_first_submit_ms: int
    video_keyframe_request_reasons: dict[str, int]
    input_tail: list[str]


@dataclass
class HostSummary:
    new_controller_bytes: int
    new_stream_bytes: int
    new_remote_bytes: int
    puck_products: int
    child_products: int
    child_v1: int
    v1_via_dongle: int
    remote_device_found: int
    steam_controller_input: bool
    data_is_flowing: bool
    latest_session_zombie_count: int
    latest_session_read_failure_count: int
    steam_v1_child_pid: bool
    game_controller_pid_values: list[str]
    child_type_1205: int
    child_type_1302: int


@dataclass
class VerifySummary:
    root: str
    reference: str | None
    webos: WebOSLogSummary
    host: HostSummary
    winpc_pcap: PcapSummary | None
    checks: list[Check]

    @property
    def ok(self) -> bool:
        return all(c.skipped or c.ok or not c.required for c in self.checks)


def read(path: Path) -> str:
    return path.read_text(errors="replace") if path.exists() else ""


def suffix(before: str, after: str) -> str:
    if after.startswith(before):
        return after[len(before):]
    marker = "=== sc2-capture-start "
    marker_idx = after.rfind(marker)
    if marker_idx >= 0:
        return after[marker_idx:]
    # Steam can truncate/rewrite logs. Fallback to whole after-log but mark via
    # size in summary/checks.
    return after


def compact_tail(lines: list[str], limit: int = 60) -> list[str]:
    out: list[str] = []
    patterns = (
        "SC2.RAW",
        "CONTROLLERBUTTON",
        "CONTROLLERAXISMOTION",
        "Native Triton",
        "SteamHID",
        "RemoteHID",
        "Send input reports",
        "Frames window overflow",
        "packet window overflow",
        "high-watermark reset",
        "request keyframe/data lost",
        "Startup first keyframe",
        "Startup first submitted frame",
        "Change state to STOPPED",
        "Segmentation fault",
        "abort",
    )
    for line in lines:
        if any(p in line for p in patterns):
            out.append(line[:260])
    return out[-limit:]


def summarize_webos(tv_dir: Path) -> WebOSLogSummary:
    before = read(tv_dir / "ihsplay-before.log")
    after = read(tv_dir / "ihsplay-after.log")
    new = suffix(before, after)
    lines = new.splitlines()
    capture_start_sidecar = (tv_dir / "capture-start.json").exists()
    capture_stop_sidecar = (tv_dir / "capture-stop.json").exists()
    log_start_count = sum("=== ihsplay log start" in l for l in lines)
    window_created = sum("Window requested" in l or "Created exported window" in l for l in lines)
    native_queue = sum("Native Triton " in l and " report" in l and ("queue" in l or "event" in l or "RequestFullReport" in l)
                       for l in lines)
    remote_input_reports = sum("Send input reports" in l for l in lines)
    hid_raw_rate_last = 0
    hid_tx_rate_last = 0
    hid_dropped_by_pacing_total = 0
    hid_remote_messages_last = 0
    hid_remote_bytes_last = 0
    for line in lines:
        m = re.search(
            r"input rate raw_reports_read_per_sec=(\d+).*?remote_reports_sent_per_sec=(\d+).*?dropped_by_pacing_per_sec=(\d+)",
            line,
        )
        if m:
            hid_raw_rate_last = int(m.group(1))
            hid_tx_rate_last = int(m.group(2))
            hid_dropped_by_pacing_total += int(m.group(3))
            continue
        m = re.search(r"RemoteHID telemetry messages_per_sec=(\d+) bytes_per_sec=(\d+)", line)
        if m:
            hid_remote_messages_last = int(m.group(1))
            hid_remote_bytes_last = int(m.group(2))
    video_leading_fragment_drops = 0
    video_leading_fragment_last_since_ms = 0
    video_high_watermark_resets = 0
    video_high_watermark_last_since_ms = 0
    video_first_keyframe_ms = 0
    video_first_submit_ms = 0
    video_keyframe_request_reasons: dict[str, int] = {}
    for line in lines:
        if "Video channel drop leading fragment" not in line:
            continue
        m = re.search(r"total=(\d+).*?since_start_ms=(\d+)", line)
        if not m:
            continue
        video_leading_fragment_drops = int(m.group(1))
        video_leading_fragment_last_since_ms = int(m.group(2))
    for line in lines:
        if "Video channel high-watermark reset/request keyframe" in line:
            m = re.search(r"total=(\d+).*?since_start_ms=(\d+)", line)
            if m:
                video_high_watermark_resets = int(m.group(1))
                video_high_watermark_last_since_ms = int(m.group(2))
            continue
        m = re.search(r"Startup first keyframe .*?since_video_start_ms=(\d+)", line)
        if m:
            video_first_keyframe_ms = int(m.group(1))
            continue
        m = re.search(r"Startup first submitted frame .*?since_video_start_ms=(\d+)", line)
        if m:
            video_first_submit_ms = int(m.group(1))
            continue
        m = re.search(r"Video channel request keyframe/data lost reason=([a-zA-Z0-9_:-]+)", line)
        if m:
            reason = m.group(1)
            video_keyframe_request_reasons[reason] = video_keyframe_request_reasons.get(reason, 0) + 1
    steam_hid_open = sum(
        "SteamHID" in l and ("open path=steam://" in l or ("open backend=hidapi" in l and "remote=steam://" in l))
        for l in lines
    )
    first_open_idx = next(
        (i for i, l in enumerate(lines)
         if "SteamHID" in l and ("open path=steam://" in l or ("open backend=hidapi" in l and "remote=steam://" in l))),
        -1,
    )
    steam_hid_probe_after_open = 0
    if first_open_idx >= 0:
        steam_hid_probe_after_open = sum(
            "SteamHID" in l and "candidate path=" in l and "probed=1" in l
            for l in lines[first_open_idx + 1:]
        )
    steam_hid_first_reports = sum("SteamHID" in l and "input first report" in l for l in lines)
    steam_hid_rate_reports = sum("SteamHID" in l and "input rate" in l for l in lines)
    controller_button_events_active = sum("CONTROLLERBUTTON" in l and "active=1" in l for l in lines)
    controller_axis_events_active = sum("CONTROLLERAXISMOTION" in l and "active=1" in l for l in lines)
    controller_button_events_inactive = sum("CONTROLLERBUTTON" in l and "active=0" in l for l in lines)
    controller_axis_events_inactive = sum("CONTROLLERAXISMOTION" in l and "active=0" in l for l in lines)
    capture_missed_startup = (
        capture_start_sidecar and
        steam_hid_rate_reports > 0 and
        steam_hid_open == 0 and
        steam_hid_first_reports == 0 and
        log_start_count == 0
    )
    return WebOSLogSummary(
        new_bytes=len(new.encode()),
        capture_start_sidecar=capture_start_sidecar,
        capture_stop_sidecar=capture_stop_sidecar,
        log_start_count=log_start_count,
        window_created=window_created,
        capture_missed_startup=capture_missed_startup,
        sc2_raw_lines=sum("SC2.RAW" in l for l in lines),
        steam_hid_candidates=sum("SteamHID" in l and "candidate path=" in l for l in lines),
        steam_hid_selected=sum("SteamHID" in l and "selected reason=" in l for l in lines),
        steam_hid_open=steam_hid_open,
        steam_hid_lizard_off=sum("SteamHID" in l and "lizard off sent" in l for l in lines),
        steam_hid_first_reports=steam_hid_first_reports,
        steam_hid_rate_reports=steam_hid_rate_reports,
        steam_hid_probe_after_open=steam_hid_probe_after_open,
        steam_hid_enumerate_active_cache=sum("SteamHID" in l and "enumerate source=active_cache" in l for l in lines),
        steam_hid_connected_count_active=sum("SteamHID" in l and "connected count source=active" in l for l in lines),
        steam_hid_request_full_fallback_any=sum("SteamHID" in l and "request full" in l and "fallback_any=1" in l for l in lines),
        steam_hid_request_full_no_report=sum("SteamHID" in l and "request full" in l and "no_report=1" in l for l in lines),
        steam_hid_send_features=sum("SteamHID" in l and "send feature" in l for l in lines),
        steam_hid_get_features=sum("SteamHID" in l and "get feature" in l for l in lines),
        hid_raw_rate_last=hid_raw_rate_last,
        hid_tx_rate_last=hid_tx_rate_last,
        hid_dropped_by_pacing_total=hid_dropped_by_pacing_total,
        hid_remote_messages_last=hid_remote_messages_last,
        hid_remote_bytes_last=hid_remote_bytes_last,
        remote_input_reports=remote_input_reports,
        native_raw_open=sum("Native Triton raw HID open" in l for l in lines),
        native_cache_reads=sum("Native Triton SDL-cache latest" in l for l in lines),
        native_raw_reads=sum("Native Triton raw latest" in l for l in lines),
        native_queue_reports=native_queue,
        native_v1_bridge_reports=sum("Native Triton V1 bridge" in l for l in lines),
        native_drops=sum("Native Triton drop" in l for l in lines),
        controller_button_events=sum("CONTROLLERBUTTON" in l for l in lines),
        controller_axis_events=sum("CONTROLLERAXISMOTION" in l for l in lines),
        controller_button_events_active=controller_button_events_active,
        controller_axis_events_active=controller_axis_events_active,
        controller_button_events_inactive=controller_button_events_inactive,
        controller_axis_events_inactive=controller_axis_events_inactive,
        hid_flood_reports=native_queue,
        stream_overflows=sum("Frames window overflow" in l or "packet window overflow" in l for l in lines),
        crashes_or_stops=sum("Change state to STOPPED" in l or "Segmentation fault" in l or " abort" in l for l in lines),
        video_startup_keyframe_preflight=sum("Startup keyframe preflight" in l for l in lines),
        video_leading_fragment_drops=video_leading_fragment_drops,
        video_leading_fragment_last_since_ms=video_leading_fragment_last_since_ms,
        video_high_watermark_resets=video_high_watermark_resets,
        video_high_watermark_last_since_ms=video_high_watermark_last_since_ms,
        video_first_keyframe_ms=video_first_keyframe_ms,
        video_first_submit_ms=video_first_submit_ms,
        video_keyframe_request_reasons=video_keyframe_request_reasons,
        input_tail=compact_tail(lines),
    )


def summarize_host(win_dir: Path) -> HostSummary:
    ctrl = suffix(read(win_dir / "win-controller-before.txt"), read(win_dir / "win-controller-after.txt"))
    stream = suffix(read(win_dir / "win-streaming_log-before.txt"), read(win_dir / "win-streaming_log-after.txt"))
    remote = suffix(read(win_dir / "win-remote_connections-before.txt"), read(win_dir / "win-remote_connections-after.txt"))
    all_new = "\n".join([ctrl, stream, remote])
    pids = re.findall(r'"GameControllerPID"\s+"([^"]+)"', stream)
    return HostSummary(
        new_controller_bytes=len(ctrl.encode()),
        new_stream_bytes=len(stream.encode()),
        new_remote_bytes=len(remote.encode()),
        puck_products=all_new.count("Product:      Steam Controller Puck"),
        child_products=len(re.findall(r"Product:\s+Steam Controller\s*$", all_new, flags=re.MULTILINE)),
        child_v1=all_new.count("Controller uses V1 HID protocol") -
                 all_new.count("Controller uses V1 HID protocol via Dongle"),
        v1_via_dongle=all_new.count("Controller uses V1 HID protocol via Dongle"),
        remote_device_found=all_new.count("Remote Device Found"),
        steam_controller_input=re.search(r'"SteamControllerInput"\s+"1"', stream) is not None,
        data_is_flowing="Data is flowing" in all_new or "data is flowing" in all_new,
        latest_session_zombie_count=all_new.count("Zombie Controller"),
        latest_session_read_failure_count=all_new.count("Read failure"),
        steam_v1_child_pid='"4613"' in [f'"{p}"' for p in pids] or "4613" in pids,
        game_controller_pid_values=pids[-10:],
        child_type_1205=len(re.findall(r"type:\s+28de 1205", all_new)),
        child_type_1302=len(re.findall(r"type:\s+28de 1302", all_new)),
    )


def reference_host_counts(ref: Path | None) -> tuple[int | None, int | None, int | None]:
    if ref is None:
        return None, None, None
    win = ref / "winpc"
    host = summarize_host(win)
    return host.puck_products, host.v1_via_dongle, host.child_products


def find_pcap(root: Path) -> Path | None:
    for rel in ("winpc/winpc-ethernet-all.pcapng", "winpc/winpc-ethernet-all.pcap"):
        path = root / rel
        if path.exists():
            return path
    return None


def source_log_only_bundle(root: Path, pcap_path: Path | None) -> bool:
    if pcap_path is not None:
        return False
    return (root / "README_REVIEW.md").exists() and ((root / "patches").exists() or (root / "source").exists())


def verify(root: Path, *, reference: Path | None, deck_ip: str, no_pcap_required: bool = False) -> VerifySummary:
    checks: list[Check] = []
    tv = root / "tv"
    win = root / "winpc"
    checks.append(Check("artifact root", root.exists(), str(root)))
    checks.append(Check("tv dir", tv.exists(), str(tv)))
    checks.append(Check("winpc dir", win.exists(), str(win)))
    checks.append(Check("TV before log exists", (tv / "ihsplay-before.log").exists(), str(tv / "ihsplay-before.log")))
    checks.append(Check("TV after log exists", (tv / "ihsplay-after.log").exists(), str(tv / "ihsplay-after.log")))
    checks.append(Check("WinPC logs exist", any(win.glob("win-*-after.txt")), "controller/streaming/remote"))

    webos = summarize_webos(tv)
    host = summarize_host(win)
    ref_puck, ref_v1, ref_child = reference_host_counts(reference)
    steam_native = webos.steam_hid_selected > 0 or webos.steam_hid_open > 0
    has_capture_meta = (root / "capture-meta.json").exists()

    checks.append(Check("webOS new ihsplay log data", webos.new_bytes > 0, f"{webos.new_bytes} bytes"))
    checks.append(Check("webOS capture start sidecar exists", webos.capture_start_sidecar,
                        f"tv/capture-start.json={int(webos.capture_start_sidecar)}",
                        required=has_capture_meta))
    checks.append(Check("webOS capture stop sidecar exists", webos.capture_stop_sidecar,
                        f"tv/capture-stop.json={int(webos.capture_stop_sidecar)}",
                        required=has_capture_meta))
    checks.append(Check("webOS capture contains app startup",
                        webos.log_start_count > 0 or webos.window_created > 0,
                        f"log_start={webos.log_start_count} window_created={webos.window_created}",
                        required=has_capture_meta))
    checks.append(Check("webOS capture did not miss SteamHID startup",
                        not webos.capture_missed_startup,
                        f"missed_startup={int(webos.capture_missed_startup)} steam_open={webos.steam_hid_open} first={webos.steam_hid_first_reports} rate={webos.steam_hid_rate_reports}",
                        required=has_capture_meta))
    if steam_native:
        checks.append(Check("webOS native SteamHID provider selected",
                            webos.steam_hid_candidates > 0 and webos.steam_hid_selected > 0,
                            f"candidates={webos.steam_hid_candidates} selected={webos.steam_hid_selected}"))
        checks.append(Check("webOS opened steam:// device",
                            webos.steam_hid_open > 0,
                            f"steam_open={webos.steam_hid_open}"))
        checks.append(Check("webOS sent lizard-off",
                            webos.steam_hid_lizard_off > 0,
                            f"lizard_off={webos.steam_hid_lizard_off}"))
        checks.append(Check("webOS raw input report first=42",
                            webos.steam_hid_first_reports > 0,
                            f"first_reports={webos.steam_hid_first_reports} rate_logs={webos.steam_hid_rate_reports}"))
        checks.append(Check("webOS sends RemoteHID input reports",
                            webos.remote_input_reports > 0,
                            f"remote_input_reports={webos.remote_input_reports}"))
        checks.append(Check("webOS RemoteHID TX healthy",
                            webos.hid_tx_rate_last > 0 and webos.hid_raw_rate_last >= webos.hid_tx_rate_last,
                            f"HID_RAW_RATE={webos.hid_raw_rate_last} HID_TX_RATE={webos.hid_tx_rate_last} HID_DROPPED_BY_PACING={webos.hid_dropped_by_pacing_total}",
                            required=False))
        checks.append(Check("webOS no active-stream SteamHID probe after open",
                            webos.steam_hid_probe_after_open == 0,
                            f"probe_after_open={webos.steam_hid_probe_after_open} active_cache={webos.steam_hid_enumerate_active_cache} connected_count_active={webos.steam_hid_connected_count_active}"))
        checks.append(Check("webOS RequestFullReport did not fall back to latest-any",
                            webos.steam_hid_request_full_fallback_any == 0 and webos.steam_hid_request_full_no_report == 0,
                            f"fallback_any={webos.steam_hid_request_full_fallback_any} no_report={webos.steam_hid_request_full_no_report}",
                            required=False))
    else:
        checks.append(Check("webOS sees native Triton input source",
                            (webos.native_raw_open + webos.native_cache_reads + webos.native_raw_reads + webos.sc2_raw_lines) > 0,
                            f"raw_open={webos.native_raw_open} cache={webos.native_cache_reads} raw={webos.native_raw_reads} sc2raw={webos.sc2_raw_lines}"))
        checks.append(Check("webOS queues controller reports", webos.native_queue_reports > 0,
                            f"native_queue_reports={webos.native_queue_reports}"))
    checks.append(Check("webOS not using V1 bridge fallback", webos.native_v1_bridge_reports == 0,
                        f"v1_bridge_reports={webos.native_v1_bridge_reports}", required=False))
    checks.append(Check("webOS no stream overflow/stop during capture",
                        webos.stream_overflows == 0 and webos.crashes_or_stops == 0,
                        f"overflows={webos.stream_overflows} stops_crashes={webos.crashes_or_stops}", required=False))

    checks.append(Check("WinPC saw RemoteHID device", host.remote_device_found > 0,
                        f"remote_device_found={host.remote_device_found}"))
    checks.append(Check("WinPC saw Steam Controller Puck", host.puck_products > 0,
                        f"puck_products={host.puck_products} ref={ref_puck}"))
    if steam_native:
        checks.append(Check("WinPC native steam:// mode: synthetic V1 child optional", True,
                            f"child_products={host.child_products} child_v1={host.child_v1} type1205={host.child_type_1205} type1302={host.child_type_1302} ref={ref_child} pid_tail={host.game_controller_pid_values}",
                            required=False))
        checks.append(Check("WinPC native steam:// mode: Deck topology mismatch allowed", True,
                            f"type1205={host.child_type_1205} type1302={host.child_type_1302} v1_via_dongle={host.v1_via_dongle} ref_v1={ref_v1}",
                            required=False))
    else:
        checks.append(Check("WinPC saw Steam Controller V1 child", host.child_products > 0 or host.steam_v1_child_pid,
                            f"child_products={host.child_products} child_v1={host.child_v1} type1205={host.child_type_1205} type1302={host.child_type_1302} ref={ref_child} pid_tail={host.game_controller_pid_values}"))
        checks.append(Check("WinPC child identity matches Deck reference 28de:1205",
                            host.child_type_1205 > 0 and host.child_type_1302 == 0,
                            f"type1205={host.child_type_1205} type1302={host.child_type_1302}"))
        checks.append(Check("WinPC selected V1 HID via dongle", host.v1_via_dongle > 0,
                            f"v1_via_dongle={host.v1_via_dongle} ref={ref_v1}"))
    if ref_puck is not None:
        checks.append(Check("WinPC puck interface count matches Deck reference",
                            host.puck_products == ref_puck,
                            f"webos={host.puck_products} ref={ref_puck}", required=False))
    if ref_v1 is not None:
        checks.append(Check("WinPC V1 interface count matches Deck reference",
                            host.v1_via_dongle == ref_v1,
                            f"webos={host.v1_via_dongle} ref={ref_v1}", required=False))
    if ref_child is not None:
        checks.append(Check("WinPC child controller count matches Deck reference",
                            host.child_products == ref_child,
                            f"webos={host.child_products} ref={ref_child}", required=False))
    if steam_native:
        checks.append(Check("WinPC native steam:// host input telemetry",
                            host.steam_controller_input,
                            f"SteamControllerInput={int(host.steam_controller_input)} data_flowing={int(host.data_is_flowing)}"))
        checks.append(Check("WinPC native steam:// child PID optional", True,
                            f"GameControllerPID tail={host.game_controller_pid_values}", required=False))
    else:
        checks.append(Check("WinPC SteamControllerInput=1", host.steam_controller_input,
                            f"SteamControllerInput={int(host.steam_controller_input)}"))
        checks.append(Check("WinPC Steam Controller child PID 0x1205", host.steam_v1_child_pid,
                            f"GameControllerPID tail={host.game_controller_pid_values}"))
    checks.append(Check("WinPC latest session data is flowing or Steam input",
                        host.data_is_flowing or host.steam_controller_input,
                        f"latest_session_data_is_flowing={int(host.data_is_flowing)} latest_session_steam_controller_input={int(host.steam_controller_input)}",
                        required=False))
    checks.append(Check("WinPC no sustained zombie/read-failure loop after native open",
                        host.latest_session_zombie_count == 0 and host.latest_session_read_failure_count == 0,
                        f"latest_session_zombie_count={host.latest_session_zombie_count} latest_session_read_failure_count={host.latest_session_read_failure_count}",
                        required=False))

    pcap_path = find_pcap(root)
    no_pcap_required = no_pcap_required or source_log_only_bundle(root, pcap_path)
    pcap = pcap_summary(pcap_path, deck_ip) if pcap_path else None
    if pcap is None and no_pcap_required:
        checks.append(Check("WinPC pcap source-log-only mode", True,
                            "--no-pcap-required or review bundle without pcap", required=False, skipped=True))
    else:
        checks.append(Check("WinPC pcap exists", pcap is not None, str(pcap_path)))
    if pcap:
        checks.append(Check("WinPC pcap size", pcap.size > 1_000_000, f"{pcap.size} bytes"))
        if pcap.deck_ip_packets is not None:
            checks.append(Check("WinPC pcap has client traffic", pcap.deck_ip_packets > 1000,
                                f"packets={pcap.deck_ip_packets} bytes={pcap.deck_ip_bytes} parser={pcap.parser}"))
        else:
            checks.append(Check("WinPC pcap packet parser", True, "size-only", required=False))

    return VerifySummary(str(root), str(reference) if reference else None, webos, host, pcap, checks)


def print_human(summary: VerifySummary) -> None:
    for c in summary.checks:
        status = "SKIP" if c.skipped else ("OK" if c.ok else ("WARN" if not c.required else "FAIL"))
        print(f"{status}\t{c.name}\t{c.detail}")
    w = summary.webos
    h = summary.host
    print(
        "WEBOS_SUMMARY\t"
        f"new_bytes={w.new_bytes} capture_start={int(w.capture_start_sidecar)} capture_stop={int(w.capture_stop_sidecar)} "
        f"log_start={w.log_start_count} window_created={w.window_created} missed_startup={int(w.capture_missed_startup)} "
        f"steam_selected={w.steam_hid_selected} steam_open={w.steam_hid_open} "
        f"steam_first={w.steam_hid_first_reports} steam_rate={w.steam_hid_rate_reports} "
        f"steam_probe_after_open={w.steam_hid_probe_after_open} steam_active_cache={w.steam_hid_enumerate_active_cache} "
        f"steam_count_active={w.steam_hid_connected_count_active} steam_request_fallback_any={w.steam_hid_request_full_fallback_any} "
        f"steam_request_no_report={w.steam_hid_request_full_no_report} "
        f"HID_RAW_RATE={w.hid_raw_rate_last} HID_TX_RATE={w.hid_tx_rate_last} "
        f"HID_DROPPED_BY_PACING={w.hid_dropped_by_pacing_total} "
        f"HID_REMOTE_MSG_RATE={w.hid_remote_messages_last} HID_REMOTE_BYTES_RATE={w.hid_remote_bytes_last} "
        f"remote_reports={w.remote_input_reports} raw_open={w.native_raw_open} cache={w.native_cache_reads} "
        f"raw={w.native_raw_reads} queue={w.native_queue_reports} drops={w.native_drops} "
        f"buttons={w.controller_button_events} axes={w.controller_axis_events} "
        f"active_buttons={w.controller_button_events_active} active_axes={w.controller_axis_events_active} "
        f"inactive_buttons={w.controller_button_events_inactive} inactive_axes={w.controller_axis_events_inactive} "
        f"overflow={w.stream_overflows} keyframe_preflight={w.video_startup_keyframe_preflight} "
        f"leading_fragments={w.video_leading_fragment_drops} leading_last_ms={w.video_leading_fragment_last_since_ms} "
        f"highwm_resets={w.video_high_watermark_resets} highwm_last_ms={w.video_high_watermark_last_since_ms} "
        f"first_keyframe_ms={w.video_first_keyframe_ms} first_submit_ms={w.video_first_submit_ms} "
        f"keyframe_reasons={','.join(f'{k}:{v}' for k, v in sorted(w.video_keyframe_request_reasons.items()))}"
    )
    print(
        "HOST_SUMMARY\t"
        f"puck={h.puck_products} child={h.child_products} child_v1={h.child_v1} "
        f"v1_dongle={h.v1_via_dongle} remote_found={h.remote_device_found} "
        f"steam_input={int(h.steam_controller_input)} data_flowing={int(h.data_is_flowing)} "
        f"zombie={h.latest_session_zombie_count} read_failure={h.latest_session_read_failure_count} "
        f"pid_tail={','.join(h.game_controller_pid_values)}"
    )
    if summary.winpc_pcap:
        p = summary.winpc_pcap
        print(f"WINPC_PCAP\tsize={p.size} packets={p.deck_ip_packets} bytes={p.deck_ip_bytes} parser={p.parser}")
    print("--- WEBOS_INPUT_TAIL ---")
    for line in w.input_tail:
        print(line)
    print(f"RESULT\t{'OK' if summary.ok else 'FAIL'}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--client-ip", default=os.environ.get("SC2_CLIENT_IP") or os.environ.get("SC2_TV_HOST") or os.environ.get("SC2_TV"))
    parser.add_argument("--no-pcap-required", action="store_true",
                        help="source-log-only/review-bundle mode: report missing WinPC pcap as SKIP, not FAIL")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--summary-out", type=Path)
    args = parser.parse_args(argv)

    summary = verify(args.root, reference=args.reference, deck_ip=args.client_ip,
                     no_pcap_required=args.no_pcap_required)
    data = asdict(summary)
    if args.summary_out:
        args.summary_out.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    if args.json:
        print(json.dumps(data, indent=2, sort_keys=True))
    else:
        print_human(summary)
    return 0 if summary.ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
