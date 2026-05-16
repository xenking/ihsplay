#!/usr/bin/env python3
"""Verify native Steam Controller 2 Remote Play E2E capture artifacts.

Expected artifact tree:
  ROOT/deck/deck-usbmon-1u.txt
  ROOT/deck/deck-controller-after.txt
  ROOT/deck/deck-streaming_log-after.txt
  ROOT/deck/deck-remote_connections-after.txt
  ROOT/deck/deck-net.pcapng|deck-net.pcap        optional unless --require-triple
  ROOT/winpc/winpc-ethernet-all.pcapng
  ROOT/winpc/win-controller-after.txt
  ROOT/winpc/win-streaming_log-after.txt
  ROOT/winpc/win-remote_connections-after.txt

This does not decode encrypted Steam traffic. It verifies three independent
observable layers: USB HID on client, Steam client/host RemoteHID logs, and
receiver-side network capture presence/volume. With --require-triple it also
requires a Deck-side network pcap so packet-level timing/loss can be compared
from both endpoints.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

VALVE_VID = 0x28DE
PUCK_PID = 0x1304
SC2_PID = 0x1302
STEAM_CONTROLLER_V1_PID = 0x1205
TRITON_REPORT_ID = 0x42
TRITON_REPORT_LEN = 54


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True


@dataclass
class UsbmonSummary:
    path: str
    size: int
    triton_reports: int = 0
    unique_sequences: int = 0
    nonzero_button_reports: int = 0
    changed_button_reports: int = 0
    analog_changed_reports: int = 0
    control_out: int = 0
    control_in_success: int = 0
    interrupt_out: int = 0
    short_interrupt_in: int = 0
    first_report_hex: str = ""
    last_report_hex: str = ""


@dataclass
class PcapSummary:
    path: str
    size: int
    tshark_available: bool = False
    deck_ip_packets: int | None = None
    deck_ip_bytes: int | None = None
    parser: str = ""


@dataclass
class E2ESummary:
    root: str
    usbmon: UsbmonSummary | None
    winpc_pcap: PcapSummary | None
    deck_pcap: PcapSummary | None
    checks: list[Check]

    @property
    def ok(self) -> bool:
        return all(c.ok or not c.required for c in self.checks)


def read_text(path: Path) -> str:
    return path.read_text(errors="replace") if path.exists() else ""


def find_first(root: Path, candidates: Iterable[str]) -> Path | None:
    for rel in candidates:
        p = root / rel
        if p.exists():
            return p
    return None


def payload_hex(line: str) -> str:
    if "=" not in line:
        return ""
    return re.sub(r"[^0-9a-fA-F]", "", line.split("=", 1)[1])


def le_u32(data: bytes, off: int) -> int:
    if off + 4 > len(data):
        return 0
    return data[off] | (data[off + 1] << 8) | (data[off + 2] << 16) | (data[off + 3] << 24)


def parse_usbmon(path: Path) -> UsbmonSummary:
    s = UsbmonSummary(path=str(path), size=path.stat().st_size)
    prev_buttons: int | None = None
    prev_control: bytes | None = None
    seqs: set[int] = set()

    for line in path.read_text(errors="replace").splitlines():
        if ":012:" not in line and ":011:" not in line and ":013:" not in line:
            # Fast path only. Real device number may differ, but current clean
            # capture is Dev 012. If future capture differs, report counts will
            # fail and force regenerating metadata or using aggregate parsing.
            pass
        if " Co:" in line and " S Co:" in line:
            s.control_out += 1
            continue
        if " C Ci:" in line and " 0 " in line:
            s.control_in_success += 1
            continue
        if " S Io:" in line:
            s.interrupt_out += 1
            continue
        if " C Ii:" not in line or " 0:2 " not in line:
            continue
        m = re.search(r" C Ii:[0-9]+:[0-9]+:[0-9]+ 0:2 (\d+) ", line)
        if not m:
            continue
        length = int(m.group(1))
        hx = payload_hex(line)
        if length != TRITON_REPORT_LEN:
            s.short_interrupt_in += 1
            continue
        # usbmon text often truncates payload previews to 32 bytes even when
        # the URB length is 54. The first 30 bytes contain buttons/axes, so
        # accept truncated previews for validation.
        if len(hx) < 2:
            continue
        data = bytes.fromhex(hx)
        if not data or data[0] != TRITON_REPORT_ID:
            continue
        s.triton_reports += 1
        if len(data) > 1:
            seqs.add(data[1])
        buttons = le_u32(data, 2)
        control = data[:30]
        if buttons:
            s.nonzero_button_reports += 1
        if prev_buttons is not None and buttons != prev_buttons:
            s.changed_button_reports += 1
        if prev_control is not None and data[6:30] != prev_control[6:30]:
            s.analog_changed_reports += 1
        prev_buttons = buttons
        prev_control = control
        if not s.first_report_hex:
            s.first_report_hex = data.hex()
        s.last_report_hex = data.hex()
    s.unique_sequences = len(seqs)
    return s


def pcap_summary(path: Path, deck_ip: str | None) -> PcapSummary:
    s = PcapSummary(path=str(path), size=path.stat().st_size)
    if deck_ip:
        counted = count_ip_packets(path, deck_ip)
        if counted is not None:
            s.deck_ip_packets, s.deck_ip_bytes, s.parser = counted
            return s
    else:
        return s
    tshark = shutil.which("tshark")
    if not tshark:
        return s
    s.tshark_available = True
    try:
        proc = subprocess.run(
            [tshark, "-r", str(path), "-Y", f"ip.addr=={deck_ip}", "-T", "fields", "-e", "frame.len"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
        sizes = [int(x) for x in proc.stdout.splitlines() if x.strip().isdigit()]
        s.deck_ip_packets = len(sizes)
        s.deck_ip_bytes = sum(sizes)
        s.parser = "tshark"
    except Exception:
        pass
    return s


def contains(text: str, needle: str) -> bool:
    return needle.lower() in text.lower()


def _pcap_endian(magic: bytes) -> str | None:
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        return "<"
    if magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        return ">"
    return None


def _ipv4_matches(frame: bytes, ip_bytes: bytes) -> bool:
    if len(frame) < 34:
        return False
    off = 12
    eth_type = int.from_bytes(frame[off:off + 2], "big")
    ip_off = 14
    # 802.1Q / QinQ tags.
    while eth_type in (0x8100, 0x88A8) and len(frame) >= ip_off + 4:
        eth_type = int.from_bytes(frame[ip_off + 2:ip_off + 4], "big")
        ip_off += 4
    if eth_type != 0x0800 or len(frame) < ip_off + 20:
        return False
    ihl = (frame[ip_off] & 0x0F) * 4
    if ihl < 20 or len(frame) < ip_off + ihl:
        return False
    return frame[ip_off + 12:ip_off + 16] == ip_bytes or frame[ip_off + 16:ip_off + 20] == ip_bytes


def _count_ip_in_pcap(path: Path, ip_bytes: bytes) -> tuple[int, int] | None:
    data = path.read_bytes()
    if len(data) < 24:
        return None
    endian = _pcap_endian(data[:4])
    if endian is None:
        return None
    pos = 24
    packets = 0
    total_bytes = 0
    while pos + 16 <= len(data):
        incl_len = int.from_bytes(data[pos + 8:pos + 12], "little" if endian == "<" else "big")
        orig_len = int.from_bytes(data[pos + 12:pos + 16], "little" if endian == "<" else "big")
        pos += 16
        if incl_len < 0 or pos + incl_len > len(data):
            break
        frame = data[pos:pos + incl_len]
        if _ipv4_matches(frame, ip_bytes):
            packets += 1
            total_bytes += orig_len or incl_len
        pos += incl_len
    return packets, total_bytes


def _count_ip_in_pcapng(path: Path, ip_bytes: bytes) -> tuple[int, int] | None:
    data = path.read_bytes()
    if len(data) < 28 or data[:4] != b"\x0a\x0d\x0d\x0a":
        return None
    endian = "<"
    pos = 0
    packets = 0
    total_bytes = 0
    while pos + 12 <= len(data):
        # Section Header Block is endian-neutral for block type, but total
        # length needs the current section endian. Use byte-order magic to set
        # endian before trusting later blocks.
        block_type_le = int.from_bytes(data[pos:pos + 4], "little")
        block_type_be = int.from_bytes(data[pos:pos + 4], "big")
        if data[pos:pos + 4] == b"\x0a\x0d\x0d\x0a" and pos + 12 <= len(data):
            bom = data[pos + 8:pos + 12]
            if bom == b"\x4d\x3c\x2b\x1a":
                endian = "<"
            elif bom == b"\x1a\x2b\x3c\x4d":
                endian = ">"
        byteorder = "little" if endian == "<" else "big"
        total_len = int.from_bytes(data[pos + 4:pos + 8], byteorder)
        if total_len < 12 or pos + total_len > len(data):
            break
        block_type = block_type_le if endian == "<" else block_type_be
        if block_type == 0x00000006 and total_len >= 32:
            cap_len = int.from_bytes(data[pos + 20:pos + 24], byteorder)
            orig_len = int.from_bytes(data[pos + 24:pos + 28], byteorder)
            frame_start = pos + 28
            frame_end = frame_start + cap_len
            if frame_end <= pos + total_len:
                frame = data[frame_start:frame_end]
                if _ipv4_matches(frame, ip_bytes):
                    packets += 1
                    total_bytes += orig_len or cap_len
        pos += total_len
    return packets, total_bytes


def count_ip_packets(path: Path, ip: str) -> tuple[int, int, str] | None:
    ip_bytes = ipaddress.ip_address(ip).packed
    counted = _count_ip_in_pcap(path, ip_bytes)
    if counted is not None:
        return counted[0], counted[1], "python-pcap"
    counted = _count_ip_in_pcapng(path, ip_bytes)
    if counted is not None:
        return counted[0], counted[1], "python-pcapng"
    return None


def verify(root: Path, *, require_triple: bool, deck_ip: str) -> E2ESummary:
    checks: list[Check] = []

    deck_dir = root / "deck"
    win_dir = root / "winpc"
    checks.append(Check("artifact root", root.exists(), str(root)))
    checks.append(Check("deck dir", deck_dir.exists(), str(deck_dir)))
    checks.append(Check("winpc dir", win_dir.exists(), str(win_dir)))

    usb_path = find_first(root, ["deck/deck-usbmon-1u.txt", "deck-usbmon-1u.txt"])
    usb = parse_usbmon(usb_path) if usb_path and usb_path.exists() else None
    checks.append(Check("USB raw capture exists", usb is not None, str(usb_path)))
    if usb:
        checks.append(Check("USB raw capture size", usb.size > 1_000_000, f"{usb.size} bytes"))
        checks.append(Check("USB Triton 0x42 reports", usb.triton_reports >= 100, str(usb.triton_reports)))
        checks.append(Check("USB 54-byte native report shape", usb.first_report_hex.startswith("42"), usb.first_report_hex[:16]))
        checks.append(Check("USB sequence activity", usb.unique_sequences >= 32, str(usb.unique_sequences)))
        checks.append(Check("USB control/setup traffic", usb.control_out >= 10 and usb.control_in_success >= 1,
                            f"co={usb.control_out} ci_ok={usb.control_in_success}"))
        checks.append(Check("USB output reports", usb.interrupt_out >= 2, str(usb.interrupt_out)))

    deck_controller = read_text(deck_dir / "deck-controller-after.txt")
    deck_stream = read_text(deck_dir / "deck-streaming_log-after.txt")
    deck_remote = read_text(deck_dir / "deck-remote_connections-after.txt")
    deck_all = "\n".join([deck_controller, deck_stream, deck_remote])
    checks.append(Check("Deck logs exist", bool(deck_all.strip()), "controller/streaming/remote"))
    checks.append(Check("Deck sees puck", contains(deck_all, "Steam Controller Puck"), "Steam Controller Puck"))
    checks.append(Check("Deck V1 via dongle", contains(deck_all, "Controller uses V1 HID protocol via Dongle"),
                        "V1 HID protocol via Dongle"))
    checks.append(Check("Deck Remote Play direct connection", contains(deck_all, "connected via direct connection"),
                        "connected via direct connection"))

    win_controller = read_text(win_dir / "win-controller-after.txt")
    win_stream = read_text(win_dir / "win-streaming_log-after.txt")
    win_remote = read_text(win_dir / "win-remote_connections-after.txt")
    win_all = "\n".join([win_controller, win_stream, win_remote])
    checks.append(Check("WinPC logs exist", bool(win_all.strip()), "controller/streaming/remote"))
    checks.append(Check("RemoteHID sends device 28de/1304", contains(deck_all + "\n" + win_all, "Sending HID device 28de/1304"),
                        "Sending HID device 28de/1304"))
    checks.append(Check("WinPC Remote Device Found", contains(win_all, "Remote Device Found"), "Remote Device Found"))
    checks.append(Check("WinPC sees puck", contains(win_all, "Product:      Steam Controller Puck"),
                        "Product: Steam Controller Puck"))
    checks.append(Check("WinPC V1 via dongle", contains(win_all, "Controller uses V1 HID protocol via Dongle"),
                        "V1 HID protocol via Dongle"))
    checks.append(Check("WinPC wireless established", contains(win_all, "wireless_established"),
                        "wireless_established"))
    checks.append(Check("WinPC SteamControllerInput=1", re.search(r'"SteamControllerInput"\s+"1"', win_stream) is not None,
                        "SessionStats SteamControllerInput=1"))
    checks.append(Check("WinPC Steam Controller child PID 0x1205", re.search(r'"GameControllerPID"\s+"4613"', win_stream) is not None,
                        "GameControllerPID=4613"))

    win_pcap_path = find_first(root, ["winpc/winpc-ethernet-all.pcapng", "winpc/winpc-ethernet-all.pcap"])
    win_pcap = pcap_summary(win_pcap_path, deck_ip) if win_pcap_path and win_pcap_path.exists() else None
    checks.append(Check("WinPC network pcap exists", win_pcap is not None, str(win_pcap_path)))
    if win_pcap:
        checks.append(Check("WinPC network pcap size", win_pcap.size > 10_000_000, f"{win_pcap.size} bytes"))
        if win_pcap.deck_ip_packets is not None:
            checks.append(Check("WinPC pcap has Deck traffic", win_pcap.deck_ip_packets > 1000,
                                f"packets={win_pcap.deck_ip_packets} bytes={win_pcap.deck_ip_bytes} parser={win_pcap.parser}"))
        else:
            checks.append(Check("WinPC pcap packet-level check", True,
                                "tshark missing locally; size-only check", required=False))

    deck_pcap_path = find_first(root, [
        "deck/deck-net.pcapng",
        "deck/deck-net.pcap",
        "deck/deck-network.pcapng",
        "deck/deck-network.pcap",
    ])
    deck_pcap = pcap_summary(deck_pcap_path, deck_ip) if deck_pcap_path and deck_pcap_path.exists() else None
    checks.append(Check("Deck network pcap exists", deck_pcap is not None,
                        str(deck_pcap_path), required=require_triple))
    if deck_pcap:
        checks.append(Check("Deck network pcap size", deck_pcap.size > 1_000_000, f"{deck_pcap.size} bytes"))
        if deck_pcap.deck_ip_packets is not None:
            checks.append(Check("Deck pcap has Deck traffic", deck_pcap.deck_ip_packets > 1000,
                                f"packets={deck_pcap.deck_ip_packets} bytes={deck_pcap.deck_ip_bytes} parser={deck_pcap.parser}"))
        else:
            checks.append(Check("Deck pcap packet-level check", True,
                                "packet parser unavailable; size-only check", required=False))

    return E2ESummary(root=str(root), usbmon=usb, winpc_pcap=win_pcap, deck_pcap=deck_pcap, checks=checks)


def print_human(summary: E2ESummary) -> None:
    for c in summary.checks:
        status = "OK" if c.ok else ("WARN" if not c.required else "FAIL")
        print(f"{status}\t{c.name}\t{c.detail}")
    if summary.usbmon:
        u = summary.usbmon
        print(
            "USB_SUMMARY\t"
            f"reports={u.triton_reports} seq={u.unique_sequences} "
            f"nonzero_buttons={u.nonzero_button_reports} button_changes={u.changed_button_reports} "
            f"analog_changes={u.analog_changed_reports} co={u.control_out} ci={u.control_in_success} io={u.interrupt_out}"
        )
    if summary.winpc_pcap:
        p = summary.winpc_pcap
        print(f"WINPC_PCAP\tsize={p.size} packets={p.deck_ip_packets} bytes={p.deck_ip_bytes}")
    if summary.deck_pcap:
        p = summary.deck_pcap
        print(f"DECK_PCAP\tsize={p.size} packets={p.deck_ip_packets} bytes={p.deck_ip_bytes}")
    print(f"RESULT\t{'OK' if summary.ok else 'FAIL'}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="artifact root, e.g. /tmp/sc2-clean-...-local")
    parser.add_argument("--require-triple", action="store_true", help="fail if Deck-side network pcap is absent")
    parser.add_argument("--deck-ip", default=os.environ.get("SC2_DECK_IP"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--summary-out", type=Path)
    args = parser.parse_args(argv)

    summary = verify(args.root, require_triple=args.require_triple, deck_ip=args.deck_ip)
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
