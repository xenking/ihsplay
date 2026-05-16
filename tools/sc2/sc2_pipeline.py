#!/usr/bin/env python3
"""SC2/ihsplay local debug pipeline: TV logs, analysis, build, install."""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve()
IHSPLAY = SCRIPT.parents[2]
CORE = IHSPLAY / "core"
DEFAULT_SDL = IHSPLAY.parent / "SDL-webOS"
DEFAULT_TOOLS = Path("/tmp/webos-build-tools")
DEFAULT_KEY = Path(os.environ["SC2_TV_KEY"]).expanduser() if os.environ.get("SC2_TV_KEY") else None
DEFAULT_TV = os.environ.get("SC2_TV_HOST") or os.environ.get("SC2_TV")
DEFAULT_CLIENT_IP = os.environ.get("SC2_CLIENT_IP") or DEFAULT_TV
DEFAULT_DECK_IP = os.environ.get("SC2_DECK_IP")
DEFAULT_WIN_IP = os.environ.get("SC2_WIN_IP")
APP_ID = "org.mariotaku.ihsplay"
IPK = IHSPLAY / "dist/org.mariotaku.ihsplay_0.0.0_arm.ipk"
DEFAULT_CAPTURE_FIXTURE = IHSPLAY / "tools/debug/fixtures/sc2_triton_webos_capture_20260514.jsonl"

HID_FLOOD_RATE_PER_S = 30.0
HID_FLOOD_ABS_COUNT = 500

INPUT_PATTERNS = (
    "SC2.RAW",
    "CONTROLLERBUTTON",
    "CONTROLLERAXISMOTION",
    "Native Triton",
    "Send input reports",
)
COUNT_PATTERNS = (
    "Frames window overflow",
    "packet window overflow",
    "CONTROLLERBUTTONDOWN",
    "CONTROLLERBUTTONUP",
    "CONTROLLERAXISMOTION",
    "CONTROLLERTOUCH",
    "SC2.RAW",
    "Native Triton initial neutral report",
    "Native Triton button down report",
    "Native Triton button up report",
    "Native Triton axis event report",
    "Native Triton queue report",
    "Send input reports",
    "Change state to STOPPED",
    "Stopping Video channel",
    "Segmentation fault",
    "abort",
)


def run(cmd: str, *, cwd: Path | None = None, quiet: bool = False, check: bool = True) -> subprocess.CompletedProcess[str]:
    if not quiet:
        print(f"+ {cmd}", flush=True)
    return subprocess.run(["bash", "-lc", cmd], cwd=str(cwd or IHSPLAY), text=True, check=check)


def require_arg(args: argparse.Namespace, name: str, flag: str, env: str) -> str:
    value = getattr(args, name, None)
    if value is None or str(value) == "":
        raise SystemExit(f"{flag} or {env} required")
    return str(value)


def require_tv_args(args: argparse.Namespace) -> tuple[str, Path]:
    tv = require_arg(args, "tv", "--tv", "SC2_TV_HOST/SC2_TV")
    key = require_arg(args, "key", "--key", "SC2_TV_KEY")
    return tv, Path(key).expanduser()


def tv_ssh(args: argparse.Namespace, remote_cmd: str) -> None:
    tv, key = require_tv_args(args)
    ssh_opts = " ".join([
        "-o BatchMode=yes",
        "-o ConnectTimeout=8",
        "-o StrictHostKeyChecking=no",
        "-o HostKeyAlgorithms=+ssh-rsa",
        "-o PubkeyAcceptedAlgorithms=+ssh-rsa",
    ])
    cmd = (
        f"ssh -i {shlex.quote(str(key))} -p {int(args.port)} {ssh_opts} "
        f"prisoner@{shlex.quote(tv)} {shlex.quote(remote_cmd)}"
    )
    run(cmd, quiet=getattr(args, "quiet", False))


def cmd_enable_autostart(args: argparse.Namespace) -> int:
    tv_ssh(args, "touch /tmp/ihsplay-autostart")
    print("enabled /tmp/ihsplay-autostart")
    return 0


def cmd_disable_autostart(args: argparse.Namespace) -> int:
    tv_ssh(args, "rm -f /tmp/ihsplay-autostart")
    print("disabled /tmp/ihsplay-autostart")
    return 0


def pull_log(args: argparse.Namespace) -> Path:
    tv, key = require_tv_args(args)
    out = Path(args.out) if args.out else Path(f"/tmp/ihsplay-tv-{time.strftime('%Y%m%d-%H%M%S')}.log")
    ssh_opts = " ".join([
        "-o BatchMode=yes",
        "-o ConnectTimeout=8",
        "-o StrictHostKeyChecking=no",
        "-o HostKeyAlgorithms=+ssh-rsa",
        "-o PubkeyAcceptedAlgorithms=+ssh-rsa",
    ])
    cmd = (
        f"scp -i {shlex.quote(str(key))} -P {int(args.port)} {ssh_opts} "
        f"prisoner@{shlex.quote(tv)}:/tmp/ihsplay-debug.log {shlex.quote(str(out))} >/dev/null"
    )
    run(cmd, quiet=args.quiet)
    print(out)
    return out


def last_session(lines: list[str]) -> tuple[int, list[str]]:
    starts = [i for i, line in enumerate(lines) if "=== ihsplay log start" in line]
    start = starts[-1] if starts else 0
    return start, lines[start:]


def line_time(line: str) -> float | None:
    m = re.search(r"\[(\d+\.\d+)\]", line)
    return float(m.group(1)) if m else None


def compact_input(line: str) -> str:
    m = re.search(
        r"\[(\d+\.\d+)\].*(CONTROLLERBUTTON(?:DOWN|UP).*button=\d+\([^)]*\)|"
        r"CONTROLLERAXISMOTION.*axis=\d+\([^)]*\).*value=-?\d+|"
        r"SC2\.RAW.*?seq=\d+ buttons=0x[0-9a-fA-F]+.*?lt=-?\d+ rt=-?\d+ lx=-?\d+ ly=-?\d+ rx=-?\d+ ry=-?\d+|"
        r"Native Triton.*|Send input reports.*)",
        line,
    )
    if m:
        return f"[{m.group(1)}] {m.group(2)}"
    return line[:240]


def analyze_path(path: Path, *, window: float | None = None, tail: int = 80) -> int:
    lines = path.read_text(errors="replace").splitlines()
    start, sub = last_session(lines)
    times = [t for t in (line_time(line) for line in sub) if t is not None]
    last_t = max(times) if times else None
    scoped = sub
    if window is not None and last_t is not None:
        scoped = [line for line in sub if (line_time(line) is not None and line_time(line) >= last_t - window)]

    print(f"LOG {path}")
    print(f"session_start_line {start + 1}")
    print(f"last_time {last_t if last_t is not None else '?'}")
    if window is not None:
        print(f"window_s {window}")
    for token in COUNT_PATTERNS:
        print(f"{token}: {sum(token in line for line in scoped)}")

    input_lines = [(i, line) for i, line in enumerate(scoped, start=start + 1) if any(p in line for p in INPUT_PATTERNS)]
    button_axis = sum(("CONTROLLERBUTTON" in line or "CONTROLLERAXISMOTION" in line) for _, line in input_lines)
    active_button_axis = sum((("CONTROLLERBUTTON" in line or "CONTROLLERAXISMOTION" in line) and "active=1" in line and "intercept=1" in line) for _, line in input_lines)
    native_axis_reports = sum("Native Triton axis event report" in line for line in scoped)
    native_input_reports = sum("Native Triton " in line and " report total=" in line for line in scoped)
    scoped_times = [t for t in (line_time(line) for line in scoped) if t is not None]
    duration = max(scoped_times) - min(scoped_times) if len(scoped_times) >= 2 else 0.0
    hid_rate = native_input_reports / duration if duration > 0 else float(native_input_reports)
    hid_flood = native_input_reports > HID_FLOOD_ABS_COUNT or hid_rate > HID_FLOOD_RATE_PER_S
    overflows = sum(("Frames window overflow" in line or "packet window overflow" in line) for line in scoped)
    crashes = sum(("Segmentation fault" in line or " abort" in line or "Change state to STOPPED" in line) for line in scoped)
    print(f"ACTIVE_CONTROLLER_EVENTS: {active_button_axis}")
    print(f"NATIVE_INPUT_REPORTS: {native_input_reports}")
    print(f"NATIVE_AXIS_REPORTS: {native_axis_reports}")
    print(f"NATIVE_INPUT_RATE_PER_S: {hid_rate:.2f}")
    print(f"HID_FLOOD {'yes' if hid_flood else 'no'}")
    print(f"PHANTOM_INPUT_CANDIDATE {'yes' if active_button_axis else 'no'}")
    print(f"STREAM_BAD {'yes' if overflows or crashes else 'no'}")
    print("--- input_tail ---")
    for i, line in input_lines[-tail:]:
        print(f"{i}: {compact_input(line)}")
    return 2 if overflows or crashes or hid_flood else (1 if active_button_axis else 0)


def cmd_analyze(args: argparse.Namespace) -> int:
    path = Path(args.log) if args.log else pull_log(args)
    return analyze_path(path, window=args.window, tail=args.tail)


def cmd_watch_idle(args: argparse.Namespace) -> int:
    final_rc = 0
    for idx in range(args.samples):
        if idx:
            time.sleep(args.interval)
        path = pull_log(args)
        print(f"--- sample {idx + 1}/{args.samples} ---")
        rc = analyze_path(path, window=args.window, tail=args.tail)
        final_rc = max(final_rc, rc)
    return final_rc


def cmd_verify_capture(args: argparse.Namespace) -> int:
    capture = Path(getattr(args, "capture", None) or DEFAULT_CAPTURE_FIXTURE)
    run(f"python3 {shlex.quote(str(IHSPLAY / 'tools/debug/sc2_verify_capture.py'))} {shlex.quote(str(capture))}")
    return 0


def cmd_e2e_verify(args: argparse.Namespace) -> int:
    root = Path(args.root)
    flags = "--require-triple" if args.require_triple else ""
    summary = f"--summary-out {shlex.quote(str(args.summary_out))}" if args.summary_out else ""
    return run(
        f"python3 {shlex.quote(str(IHSPLAY / 'tools/sc2/sc2_e2e_verify.py'))} "
        f"{shlex.quote(str(root))} {flags} {summary}",
        quiet=args.quiet,
        check=False,
    ).returncode


def cmd_audit_capture(args: argparse.Namespace) -> int:
    return run(
        f"python3 {shlex.quote(str(IHSPLAY / 'tools/sc2/sc2_audit_capture.py'))} "
        f"{shlex.quote(str(args.root))}",
        quiet=args.quiet,
        check=False,
    ).returncode


def cmd_reference_capture(args: argparse.Namespace) -> int:
    deck_ip = require_arg(args, "deck_ip", "--deck-ip", "SC2_DECK_IP")
    win_ip = require_arg(args, "win_ip", "--win-ip", "SC2_WIN_IP")
    cmd = [
        "python3",
        shlex.quote(str(IHSPLAY / "tools/sc2/sc2_reference_capture.py")),
        shlex.quote(args.ref_cmd),
        "--deck", shlex.quote(args.deck),
        "--winpc", shlex.quote(args.winpc),
        "--deck-ip", shlex.quote(deck_ip),
        "--win-ip", shlex.quote(win_ip),
        "--deck-iface", shlex.quote(args.deck_iface),
        "--win-iface", str(args.win_iface),
        "--duration", str(args.duration),
    ]
    if args.name:
        cmd.extend(["--name", shlex.quote(args.name)])
    return run(" ".join(cmd), quiet=args.quiet).returncode


def cmd_webos_capture(args: argparse.Namespace) -> int:
    tv, key = require_tv_args(args)
    client_ip = require_arg(args, "client_ip", "--client-ip", "SC2_CLIENT_IP/SC2_TV_HOST")
    win_ip = require_arg(args, "win_ip", "--win-ip", "SC2_WIN_IP")
    cmd = [
        "python3",
        shlex.quote(str(IHSPLAY / "tools/sc2/sc2_webos_capture.py")),
        shlex.quote(args.webos_cmd),
        "--tv", shlex.quote(tv),
        "--port", str(args.port),
        "--key", shlex.quote(str(key)),
        "--winpc", shlex.quote(args.winpc),
        "--client-ip", shlex.quote(client_ip),
        "--win-ip", shlex.quote(win_ip),
        "--win-iface", str(args.win_iface),
        "--duration", str(args.duration),
        "--reference", shlex.quote(args.reference),
    ]
    if args.name:
        cmd.extend(["--name", shlex.quote(args.name)])
    if args.local:
        cmd.extend(["--local", shlex.quote(args.local)])
    if getattr(args, "clean", True) is False:
        cmd.append("--no-clean")
    return run(" ".join(cmd), quiet=args.quiet, check=False).returncode


def cmd_capture_log(args: argparse.Namespace) -> int:
    log = Path(args.log) if args.log else pull_log(args)
    out = Path(args.capture or f"/tmp/ihsplay-sc2-capture-{time.strftime('%Y%m%d-%H%M%S')}.jsonl")
    run(
        f"python3 {shlex.quote(str(IHSPLAY / 'tools/debug/sc2_capture_to_json.py'))} "
        f"{shlex.quote(str(log))} > {shlex.quote(str(out))}"
    )
    print(out)
    if args.verify:
        class VerifyArgs:
            capture = str(out)

        return cmd_verify_capture(VerifyArgs())
    return 0


def cmd_core_test(args: argparse.Namespace) -> int:
    cmd = r'''
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 update -qq >/dev/null
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 install -y -qq --no-install-recommends ca-certificates build-essential cmake pkg-config libsdl2-dev libprotobuf-c-dev protobuf-c-compiler libmbedtls-dev zlib1g-dev >/tmp/apt.log
cmake -S /src -B /tmp/build -DCMAKE_BUILD_TYPE=Debug >/tmp/cmake.log
cmake --build /tmp/build -j2 >/tmp/build.log
ctest --test-dir /tmp/build --output-on-failure
'''
    run(f"docker run --rm --platform linux/amd64 -v {shlex.quote(str(CORE))}:/src:ro ubuntu:24.04 bash -lc {shlex.quote(cmd)}")
    run(
        f"python3 {shlex.quote(str(IHSPLAY / 'tools/sc2/sc2_triton_replay_test.py'))} "
        f"--reference {shlex.quote('/tmp/sc2-ref-20260515-192744-local')}"
    )
    return 0


def cmd_triton_replay_test(args: argparse.Namespace) -> int:
    cmd = [
        "python3",
        shlex.quote(str(IHSPLAY / "tools/sc2/sc2_triton_replay_test.py")),
        "--reference", shlex.quote(args.reference),
    ]
    if args.webos_log:
        cmd.extend(["--webos-log", shlex.quote(args.webos_log)])
    return run(" ".join(cmd), check=False).returncode


def cmd_webos_verify_unit_test(args: argparse.Namespace) -> int:
    return run(f"python3 {shlex.quote(str(IHSPLAY / 'tools/sc2/sc2_webos_verify_unit_test.py'))}",
               check=False).returncode


def cmd_build_ipk(args: argparse.Namespace) -> int:
    build = Path(args.build_dir)
    log = Path(str(build) + ".log")
    run(f"rm -rf {shlex.quote(str(build))} {shlex.quote(str(log))} && mkdir -p {shlex.quote(str(build))}")
    inner = r'''
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 update -qq >/dev/null
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 install -y -qq --no-install-recommends ca-certificates build-essential cmake pkg-config git file xz-utils /tools/ares-package.deb /tools/webosbrew-toolbox-gen-manifest_0.1.4-1_amd64.deb >/tmp/apt.log
mkdir -p /tmp/arm-webos-linux-gnueabi_sdk-buildroot
tar -xzf /tools/arm-webos-linux-gnueabi_sdk-buildroot.tar.gz -C /tmp/arm-webos-linux-gnueabi_sdk-buildroot --strip-components=1
cd /src
CI=1 TOOLCHAIN_FILE=/tmp/arm-webos-linux-gnueabi_sdk-buildroot/usr/share/buildroot/toolchainfile.cmake CMAKE_BINARY_DIR=/build ./tools/webos/easy_build.sh -DCMAKE_BUILD_TYPE=Release -DSDL2_BACKPORT_SOURCE_DIR=/sdl-webos
'''
    cmd = (
        f"docker run --rm --platform linux/amd64 "
        f"-v {shlex.quote(str(IHSPLAY))}:/src "
        f"-v {shlex.quote(str(args.sdl))}:/sdl-webos:ro "
        f"-v {shlex.quote(str(build))}:/build "
        f"-v {shlex.quote(str(args.tools))}:/tools:ro "
        f"ubuntu:24.04 bash -lc {shlex.quote(inner)} >{shlex.quote(str(log))} 2>&1"
    )
    run(cmd)
    run(f"sha256sum {shlex.quote(str(IPK))} && tail -40 {shlex.quote(str(log))}")
    return 0


def cmd_install_launch(args: argparse.Namespace) -> int:
    if getattr(args, "autostart", False):
        cmd_enable_autostart(args)
    inner = rf'''
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 update -qq >/dev/null
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 install -y -qq --no-install-recommends ca-certificates /tools/ares-install_0.1.5-1_amd64.deb /tools/ares-launch_0.1.2-1_amd64.deb >/tmp/apt.log
HOME=/root ares-launch -d tv-wired -c {APP_ID} || true
HOME=/root ares-install -d tv-wired /dist/{IPK.name}
sleep 1
HOME=/root ares-launch -d tv-wired {APP_ID}
'''
    cmd = (
        f"docker run --rm --platform linux/amd64 "
        f"-v {shlex.quote(str(args.tools))}:/tools:ro "
        f"-v {shlex.quote(str(Path.home() / '.webos'))}:/root/.webos:ro "
        f"-v {shlex.quote(str(Path.home() / '.ssh'))}:/root/.ssh:ro "
        f"-v {shlex.quote(str(IPK.parent))}:/dist:ro "
        f"ubuntu:24.04 bash -lc {shlex.quote(inner)}"
    )
    run(cmd)
    return 0


def cmd_launch(args: argparse.Namespace) -> int:
    if getattr(args, "autostart", False):
        cmd_enable_autostart(args)
    inner = rf'''
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 update -qq >/dev/null
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 install -y -qq --no-install-recommends ca-certificates /tools/ares-launch_0.1.2-1_amd64.deb >/tmp/apt.log
HOME=/root ares-launch -d tv-wired {APP_ID}
'''
    cmd = (
        f"docker run --rm --platform linux/amd64 "
        f"-v {shlex.quote(str(args.tools))}:/tools:ro "
        f"-v {shlex.quote(str(Path.home() / '.webos'))}:/root/.webos:ro "
        f"-v {shlex.quote(str(Path.home() / '.ssh'))}:/root/.ssh:ro "
        f"ubuntu:24.04 bash -lc {shlex.quote(inner)}"
    )
    run(cmd)
    return 0


def cmd_close(args: argparse.Namespace) -> int:
    inner = rf'''
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 update -qq >/dev/null
apt-get -o Acquire::ForceIPv4=true -o Acquire::Retries=2 -o Acquire::http::Timeout=20 install -y -qq --no-install-recommends ca-certificates /tools/ares-launch_0.1.2-1_amd64.deb >/tmp/apt.log
HOME=/root ares-launch -d tv-wired -c {APP_ID} || true
'''
    cmd = (
        f"docker run --rm --platform linux/amd64 "
        f"-v {shlex.quote(str(args.tools))}:/tools:ro "
        f"-v {shlex.quote(str(Path.home() / '.webos'))}:/root/.webos:ro "
        f"-v {shlex.quote(str(Path.home() / '.ssh'))}:/root/.ssh:ro "
        f"ubuntu:24.04 bash -lc {shlex.quote(inner)}"
    )
    run(cmd)
    return 0


def cmd_all(args: argparse.Namespace) -> int:
    cmd_verify_capture(args)
    cmd_core_test(args)
    cmd_build_ipk(args)
    cmd_install_launch(args)
    time.sleep(3)
    return cmd_analyze(args)


def cmd_stream_smoke(args: argparse.Namespace) -> int:
    cmd_install_launch(args)
    time.sleep(args.delay)
    return cmd_watch_idle(args)


def add_tv_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--tv", default=DEFAULT_TV)
    p.add_argument("--port", type=int, default=int(os.environ.get("SC2_TV_PORT", "9922")))
    p.add_argument("--key", type=Path, default=DEFAULT_KEY)
    p.add_argument("--out")
    p.add_argument("--quiet", action="store_true")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdl", type=Path, default=Path(os.environ.get("SC2_SDL_WEBOS", DEFAULT_SDL)))
    parser.add_argument("--tools", type=Path, default=Path(os.environ.get("SC2_WEBOS_TOOLS", DEFAULT_TOOLS)))
    parser.add_argument("--build-dir", default=os.environ.get("SC2_BUILD_DIR", "/tmp/ihsplay-webos-build-sc2-pipeline"))
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pull-log")
    add_tv_args(p)
    p.set_defaults(func=lambda a: 0 if pull_log(a) else 1)

    p = sub.add_parser("analyze-log")
    add_tv_args(p)
    p.add_argument("log", nargs="?")
    p.add_argument("--window", type=float)
    p.add_argument("--tail", type=int, default=80)
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("watch-idle")
    add_tv_args(p)
    p.add_argument("--window", type=float, default=10.0)
    p.add_argument("--interval", type=float, default=5.0)
    p.add_argument("--samples", type=int, default=3)
    p.add_argument("--tail", type=int, default=80)
    p.set_defaults(func=cmd_watch_idle)

    p = sub.add_parser("verify-capture")
    p.add_argument("capture", nargs="?")
    p.set_defaults(func=cmd_verify_capture)

    p = sub.add_parser("e2e-verify")
    p.add_argument("root")
    p.add_argument("--require-triple", action="store_true")
    p.add_argument("--summary-out", type=Path)
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_e2e_verify)

    p = sub.add_parser("audit")
    p.add_argument("root")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_audit_capture)

    for name, ref_cmd in (("reference-start", "start"), ("reference-stop", "stop")):
        p = sub.add_parser(name)
        p.add_argument("--deck", default="deck")
        p.add_argument("--winpc", default="winpc")
        p.add_argument("--deck-ip", default=DEFAULT_DECK_IP)
        p.add_argument("--win-ip", default=DEFAULT_WIN_IP)
        p.add_argument("--deck-iface", default="wlan0")
        p.add_argument("--win-iface", type=int, default=1)
        p.add_argument("--duration", type=float, default=900.0)
        p.add_argument("--name")
        p.add_argument("--quiet", action="store_true")
        p.set_defaults(func=cmd_reference_capture, ref_cmd=ref_cmd)

    for name, webos_cmd in (("webos-start", "start"), ("webos-stop", "stop")):
        p = sub.add_parser(name)
        add_tv_args(p)
        p.add_argument("--winpc", default="winpc")
        p.add_argument("--client-ip", default=DEFAULT_CLIENT_IP)
        p.add_argument("--win-ip", default=DEFAULT_WIN_IP)
        p.add_argument("--win-iface", type=int, default=1)
        p.add_argument("--duration", type=float, default=900.0)
        p.add_argument("--reference", default="/tmp/sc2-ref-20260515-192744-local")
        p.add_argument("--name")
        p.add_argument("--local")
        p.add_argument("--clean", action=argparse.BooleanOptionalAction, default=True,
                       help="for webos-start: close app and truncate /tmp/ihsplay-debug.log before capture")
        p.set_defaults(func=cmd_webos_capture, webos_cmd=webos_cmd)

    p = sub.add_parser("webos-verify")
    p.add_argument("root")
    p.add_argument("--reference", default="/tmp/sc2-ref-20260515-192744-local")
    p.add_argument("--client-ip", default=DEFAULT_CLIENT_IP)
    p.add_argument("--no-pcap-required", action="store_true")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=lambda a: run(
        f"python3 {shlex.quote(str(IHSPLAY / 'tools/sc2/sc2_webos_verify.py'))} "
        f"{shlex.quote(a.root)} --reference {shlex.quote(a.reference)}"
        + (f" --client-ip {shlex.quote(a.client_ip)}" if a.client_ip else "")
        + (" --no-pcap-required" if a.no_pcap_required else ""),
        quiet=a.quiet,
        check=False,
    ).returncode)

    p = sub.add_parser("capture-log")
    add_tv_args(p)
    p.add_argument("log", nargs="?")
    p.add_argument("--capture")
    p.add_argument("--verify", action="store_true")
    p.set_defaults(func=cmd_capture_log)

    sub.add_parser("core-test").set_defaults(func=cmd_core_test)

    p = sub.add_parser("triton-replay-test")
    p.add_argument("--reference", default="/tmp/sc2-ref-20260515-192744-local")
    p.add_argument("--webos-log")
    p.set_defaults(func=cmd_triton_replay_test)

    sub.add_parser("webos-verify-unit-test").set_defaults(func=cmd_webos_verify_unit_test)

    sub.add_parser("build-ipk").set_defaults(func=cmd_build_ipk)

    p = sub.add_parser("install-launch")
    add_tv_args(p)
    p.add_argument("--autostart", action="store_true")
    p.set_defaults(func=cmd_install_launch)

    p = sub.add_parser("launch")
    add_tv_args(p)
    p.add_argument("--autostart", action="store_true")
    p.set_defaults(func=cmd_launch)

    p = sub.add_parser("close")
    add_tv_args(p)
    p.set_defaults(func=cmd_close)

    p = sub.add_parser("stream-smoke")
    add_tv_args(p)
    p.set_defaults(autostart=True)
    p.add_argument("--no-autostart", action="store_false", dest="autostart")
    p.add_argument("--delay", type=float, default=10.0)
    p.add_argument("--window", type=float, default=10.0)
    p.add_argument("--interval", type=float, default=5.0)
    p.add_argument("--samples", type=int, default=3)
    p.add_argument("--tail", type=int, default=80)
    p.set_defaults(func=cmd_stream_smoke)

    p = sub.add_parser("enable-autostart")
    add_tv_args(p)
    p.set_defaults(func=cmd_enable_autostart)

    p = sub.add_parser("disable-autostart")
    add_tv_args(p)
    p.set_defaults(func=cmd_disable_autostart)

    p = sub.add_parser("all")
    add_tv_args(p)
    p.add_argument("log", nargs="?")
    p.add_argument("--window", type=float)
    p.add_argument("--tail", type=int, default=80)
    p.add_argument("--autostart", action="store_true")
    p.set_defaults(func=cmd_all)

    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
