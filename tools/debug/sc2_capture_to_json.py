#!/usr/bin/env python3
"""Extract SC2 raw/SDL input capture lines from webOS ihsplay logs.

Usage:
  python3 tools/debug/sc2_capture_to_json.py /tmp/ihsplay-debug.log > sc2-capture.jsonl
"""

from __future__ import annotations

import errno
import json
import re
import sys
from pathlib import Path


TS_RE = re.compile(r"^\[(?P<t>[0-9]+\.[0-9]+)\]")
RAW_RE = re.compile(
    r"SC2\.RAW .*?product=0x(?P<product>[0-9a-fA-F]+) "
    r"report=0x(?P<report>[0-9a-fA-F]+) len=(?P<len>\d+) seq=(?P<seq>\d+) "
    r"buttons=0x(?P<buttons>[0-9a-fA-F]+) lt=(?P<lt>-?\d+) rt=(?P<rt>-?\d+) "
    r"lx=(?P<lx>-?\d+) ly=(?P<ly>-?\d+) rx=(?P<rx>-?\d+) ry=(?P<ry>-?\d+) "
    r"lpx=(?P<lpx>-?\d+) lpy=(?P<lpy>-?\d+) lp=(?P<lp>\d+) "
    r"rpx=(?P<rpx>-?\d+) rpy=(?P<rpy>-?\d+) rp=(?P<rp>\d+) hex=(?P<hex>[0-9a-fA-F ]+)"
)
SDL_BUTTON_RE = re.compile(
    r"SDL\.Event.*CONTROLLERBUTTON(?P<dir>DOWN|UP) which=(?P<which>-?\d+) "
    r"button=(?P<button>\d+)\((?P<name>[^)]*)\) state=(?P<state>\d+) "
    r"intercept=(?P<intercept>\d+) active=(?P<active>\d+)"
)
SDL_AXIS_RE = re.compile(
    r"SDL\.Event.*CONTROLLERAXISMOTION which=(?P<which>-?\d+) "
    r"axis=(?P<axis>\d+)\((?P<name>[^)]*)\) value=(?P<value>-?\d+) "
    r"intercept=(?P<intercept>\d+) active=(?P<active>\d+)"
)


def timestamp(line: str) -> float | None:
    match = TS_RE.search(line)
    return float(match.group("t")) if match else None


def parse_line(line: str) -> dict | None:
    ts = timestamp(line)
    if match := RAW_RE.search(line):
        data = match.groupdict()
        return {
            "t": ts,
            "type": "sc2_raw",
            "product": int(data["product"], 16),
            "report": int(data["report"], 16),
            "len": int(data["len"]),
            "seq": int(data["seq"]),
            "buttons": int(data["buttons"], 16),
            "lt": int(data["lt"]),
            "rt": int(data["rt"]),
            "lx": int(data["lx"]),
            "ly": int(data["ly"]),
            "rx": int(data["rx"]),
            "ry": int(data["ry"]),
            "lpx": int(data["lpx"]),
            "lpy": int(data["lpy"]),
            "lp": int(data["lp"]),
            "rpx": int(data["rpx"]),
            "rpy": int(data["rpy"]),
            "rp": int(data["rp"]),
            "hex": data["hex"].strip(),
        }
    if match := SDL_BUTTON_RE.search(line):
        data = match.groupdict()
        return {
            "t": ts,
            "type": "sdl_button",
            "direction": data["dir"].lower(),
            "which": int(data["which"]),
            "button": int(data["button"]),
            "name": data["name"],
            "state": int(data["state"]),
            "intercept": bool(int(data["intercept"])),
            "active": bool(int(data["active"])),
        }
    if match := SDL_AXIS_RE.search(line):
        data = match.groupdict()
        return {
            "t": ts,
            "type": "sdl_axis",
            "which": int(data["which"]),
            "axis": int(data["axis"]),
            "name": data["name"],
            "value": int(data["value"]),
            "intercept": bool(int(data["intercept"])),
            "active": bool(int(data["active"])),
        }
    return None


def add_relative_ms(items):
    first_t: float | None = None
    for item in items:
        t = item.pop("t", None)
        if t is not None:
            if first_t is None:
                first_t = t
            item["dt_ms"] = int(round((t - first_t) * 1000.0))
        yield item


def iter_lines(paths: list[str]):
    if not paths:
        yield from sys.stdin
        return
    for arg in paths:
        yield from Path(arg).read_text(errors="replace").splitlines()


def main() -> int:
    try:
        items = (item for line in iter_lines(sys.argv[1:]) if (item := parse_line(line)) is not None)
        for item in add_relative_ms(items):
            print(json.dumps(item, sort_keys=True))
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except OSError:
            pass
        return 0
    except OSError as exc:
        if exc.errno == errno.EPIPE:
            return 0
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
