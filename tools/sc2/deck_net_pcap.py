#!/usr/bin/env python3
"""Tiny Deck-side AF_PACKET pcap writer for Steam Remote Play E2E captures.

Run on Steam Deck as root, e.g.:
  sudo python3 /tmp/deck_net_pcap.py --iface wlan0 --host <winpc-ip> --out /tmp/sc2/deck-net.pcap --duration 900
"""
from __future__ import annotations

import argparse
import ipaddress
import socket
import struct
import time
from pathlib import Path

PCAP_MAGIC_USEC = 0xA1B2C3D4
DLT_EN10MB = 1
ETH_P_ALL = 0x0003
ETH_P_IP = 0x0800
ETH_P_8021Q = 0x8100
ETH_P_8021AD = 0x88A8


def ip_matches(frame: bytes, host: bytes) -> bool:
    if len(frame) < 34:
        return False
    eth_type = int.from_bytes(frame[12:14], "big")
    off = 14
    if eth_type in (ETH_P_8021Q, ETH_P_8021AD):
        if len(frame) < 38:
            return False
        eth_type = int.from_bytes(frame[16:18], "big")
        off = 18
    if eth_type != ETH_P_IP or len(frame) < off + 20:
        return False
    ihl = (frame[off] & 0x0F) * 4
    if ihl < 20 or len(frame) < off + ihl:
        return False
    src = frame[off + 12:off + 16]
    dst = frame[off + 16:off + 20]
    return src == host or dst == host


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iface", required=True)
    parser.add_argument("--host", required=True, help="remote host IPv4 to keep, e.g. WinPC")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--duration", type=float, default=900.0)
    parser.add_argument("--snaplen", type=int, default=262144)
    args = parser.parse_args()

    host = ipaddress.IPv4Address(args.host).packed
    args.out.parent.mkdir(parents=True, exist_ok=True)

    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
    sock.bind((args.iface, 0))
    sock.settimeout(1.0)

    packets = 0
    bytes_written = 0
    deadline = time.monotonic() + args.duration
    with args.out.open("wb") as f:
        f.write(struct.pack("<IHHIIII", PCAP_MAGIC_USEC, 2, 4, 0, 0, args.snaplen, DLT_EN10MB))
        while time.monotonic() < deadline:
            try:
                frame = sock.recv(args.snaplen)
            except socket.timeout:
                continue
            if not ip_matches(frame, host):
                continue
            now = time.time()
            sec = int(now)
            usec = int((now - sec) * 1_000_000)
            incl = min(len(frame), args.snaplen)
            f.write(struct.pack("<IIII", sec, usec, incl, len(frame)))
            f.write(frame[:incl])
            packets += 1
            bytes_written += incl
    print(f"deck-net-pcap out={args.out} packets={packets} bytes={bytes_written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
