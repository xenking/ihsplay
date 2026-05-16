#!/usr/bin/env python3
"""Start/stop webOS ihsplay SC2 capture plus WinPC host pcap/logs.

This is the counterpart to sc2_reference_capture.py. It captures the broken
path we need to compare against the native Steam Deck reference.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve()
IHSPLAY = SCRIPT.parents[2]
CURRENT = Path("/tmp/sc2-webos-current.json")
APP_ID = "org.mariotaku.ihsplay"
DEFAULT_TV = os.environ.get("SC2_TV_HOST") or os.environ.get("SC2_TV")
DEFAULT_TV_KEY = Path(os.environ["SC2_TV_KEY"]).expanduser() if os.environ.get("SC2_TV_KEY") else None
DEFAULT_CLIENT_IP = os.environ.get("SC2_CLIENT_IP") or DEFAULT_TV
DEFAULT_WIN_IP = os.environ.get("SC2_WIN_IP")


def run(cmd: str, *, check: bool = True, quiet: bool = False) -> subprocess.CompletedProcess[str]:
    if not quiet:
        print(f"+ {cmd}", flush=True)
    return subprocess.run(["bash", "-lc", cmd], text=True, check=check)


def ps_encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode()


def tv_ssh_cmd(args: argparse.Namespace, command: str) -> str:
    tv = require_arg(args, "tv", "--tv", "SC2_TV_HOST/SC2_TV")
    key = require_arg(args, "key", "--key", "SC2_TV_KEY")
    opts = " ".join([
        "-o BatchMode=yes",
        "-o ConnectTimeout=8",
        "-o StrictHostKeyChecking=no",
        "-o HostKeyAlgorithms=+ssh-rsa",
        "-o PubkeyAcceptedAlgorithms=+ssh-rsa",
    ])
    return (
        f"ssh -i {shlex.quote(str(Path(key).expanduser()))} -p {int(args.port)} {opts} "
        f"prisoner@{shlex.quote(tv)} {shlex.quote(command)}"
    )


def tv_scp_cmd(args: argparse.Namespace, remote: str, local: Path) -> str:
    tv = require_arg(args, "tv", "--tv", "SC2_TV_HOST/SC2_TV")
    key = require_arg(args, "key", "--key", "SC2_TV_KEY")
    opts = " ".join([
        "-o BatchMode=yes",
        "-o ConnectTimeout=8",
        "-o StrictHostKeyChecking=no",
        "-o HostKeyAlgorithms=+ssh-rsa",
        "-o PubkeyAcceptedAlgorithms=+ssh-rsa",
    ])
    return (
        f"scp -q -i {shlex.quote(str(Path(key).expanduser()))} -P {int(args.port)} {opts} "
        f"prisoner@{shlex.quote(tv)}:{shlex.quote(remote)} {shlex.quote(str(local))}"
    )


def require_arg(args: argparse.Namespace, name: str, flag: str, env: str) -> str:
    value = getattr(args, name, None)
    if value is None or str(value) == "":
        raise SystemExit(f"{flag} or {env} required")
    return str(value)


def capture_marker(meta: dict, phase: str) -> str:
    return f"=== sc2-capture-{phase} name={meta['ts']} epoch={time.time():.3f} ==="


def tv_prepare_clean(args: argparse.Namespace, meta: dict) -> None:
    remote = rf"""
set +e
luna-send-pub -n 1 luna://com.webos.applicationManager/close '{{"id":"{APP_ID}"}}' >/tmp/sc2-close-app.out 2>&1
luna-send-pub -n 1 luna://com.webos.applicationManager/closeByAppId '{{"id":"{APP_ID}"}}' >>/tmp/sc2-close-app.out 2>&1
luna-send -n 1 luna://com.webos.applicationManager/closeByAppId '{{"id":"{APP_ID}"}}' >>/tmp/sc2-close-app.out 2>&1
killall ihsplay >/dev/null 2>&1
pkill -f ihsplay >/dev/null 2>&1
sleep 2
: > /tmp/ihsplay-debug.log
chmod 666 /tmp/ihsplay-debug.log >/dev/null 2>&1
"""
    run(tv_ssh_cmd(args, f"sh -lc {shlex.quote(remote)}"), check=False)


def tv_mark_capture(args: argparse.Namespace, meta: dict, phase: str) -> None:
    marker = capture_marker(meta, phase)
    remote = f"test -w /tmp/ihsplay-debug.log && printf '%s\\n' {shlex.quote(marker)} >> /tmp/ihsplay-debug.log || true"
    run(tv_ssh_cmd(args, f"sh -lc {shlex.quote(remote)}"), check=False)


def tv_capture_sidecar(args: argparse.Namespace, local: Path, meta: dict, phase: str) -> None:
    """Write a sidecar capture marker.

    Do not rely on writing markers into /tmp/ihsplay-debug.log: ihsplay opens
    that file with truncation on launch. This sidecar survives that startup
    truncate and lets the verifier tell clean captures from dirty ones.
    """
    tv_dir = local / "tv"
    tv_dir.mkdir(parents=True, exist_ok=True)
    remote_path = f"/tmp/sc2-capture-{phase}.json"
    local_path = tv_dir / f"capture-{phase}.json"
    fmt = (
        "{"
        f"\"ts\":{json.dumps(meta['ts'])},"
        f"\"phase\":{json.dumps(phase)},"
        f"\"clean\":{json.dumps(bool(meta.get('clean')))},"
        f"\"local_epoch\":{time.time():.3f},"
        f"\"local_iso\":{json.dumps(time.strftime('%Y-%m-%dT%H:%M:%S%z'))},"
        "\"remote_epoch\":\"%s\","
        "\"remote_iso\":\"%s\","
        "\"remote_uptime\":\"%s\","
        "\"log_bytes\":\"%s\""
        "}\\n"
    )
    remote = rf"""
set +e
log=/tmp/ihsplay-debug.log
epoch=$(date +%s 2>/dev/null || echo 0)
iso=$(date -Iseconds 2>/dev/null || date 2>/dev/null || echo unknown)
uptime=$(cut -d' ' -f1 /proc/uptime 2>/dev/null || echo 0)
if [ -r "$log" ]; then bytes=$(wc -c < "$log" 2>/dev/null || echo 0); else bytes=0; fi
printf {shlex.quote(fmt)} "$epoch" "$iso" "$uptime" "$bytes" > {shlex.quote(remote_path)}
"""
    run(tv_ssh_cmd(args, f"sh -lc {shlex.quote(remote)}"), check=False)
    if run(tv_scp_cmd(args, remote_path, local_path), check=False, quiet=True).returncode != 0:
        local_path.write_text(json.dumps({
            "ts": meta["ts"],
            "phase": phase,
            "clean": bool(meta.get("clean")),
            "local_epoch": time.time(),
            "remote_error": "sidecar-scp-failed",
        }, indent=2) + "\n")


def tv_snapshot(args: argparse.Namespace, local: Path, phase: str) -> None:
    tv_dir = local / "tv"
    tv_dir.mkdir(parents=True, exist_ok=True)
    log_out = tv_dir / f"ihsplay-{phase}.log"
    dev_out = tv_dir / f"tv-device-{phase}.txt"
    remote = rf"""
set +e
echo "phase={phase}"
date
echo "--- app processes"
ps w | grep -E 'ihsplay|{APP_ID}' | grep -v grep
echo "--- log file"
ls -lh /tmp/ihsplay-debug.log
echo "--- hidraw"
ls -l /dev/hidraw* 2>/dev/null
for h in /sys/class/hidraw/hidraw*/device/uevent; do echo "--- $h"; cat "$h" 2>/dev/null; done
echo "--- input"
ls -l /dev/input/event* 2>/dev/null
for n in /sys/class/input/event*/device/name; do echo "--- $n"; cat "$n" 2>/dev/null; done
echo "--- net"
ifconfig 2>/dev/null || ip addr 2>/dev/null
"""
    run(tv_ssh_cmd(args, f"sh -lc {shlex.quote(remote)} > /tmp/sc2-tv-device-{phase}.txt 2>&1"), check=False)
    run(tv_scp_cmd(args, f"/tmp/sc2-tv-device-{phase}.txt", dev_out), check=False)
    run(tv_scp_cmd(args, "/tmp/ihsplay-debug.log", log_out), check=False)
    if not log_out.exists():
        log_out.write_text("")


def win_start(args: argparse.Namespace, ts: str) -> None:
    script = rf"""
$dir = 'C:\Temp\{ts}'
Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $dir | Out-Null
Set-Content -Path 'C:\Temp\sc2-webos-current.txt' -Value $dir
$captureStart = [ordered]@{{ ts = '{ts}'; phase = 'start'; local_epoch = '{time.time():.3f}'; win_time = (Get-Date).ToString('o'); dir = $dir }}
$captureStart | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 (Join-Path $dir 'capture-start.json')
"ts={ts}" | Out-File "$dir\win-device-before.txt"
Get-Date | Out-File "$dir\win-device-before.txt" -Append
Get-Process steam,steamwebhelper -ErrorAction SilentlyContinue | Select-Object ProcessName,Id,SessionId,StartTime | Format-Table -AutoSize | Out-File "$dir\win-device-before.txt" -Append
& 'C:\Program Files\Wireshark\dumpcap.exe' -D | Out-File "$dir\win-dumpcap-interfaces.txt"
$logbase = 'C:\Program Files (x86)\Steam\logs'
foreach ($f in @('controller.txt','streaming_log.txt','remote_connections.txt')) {{
  $src = Join-Path $logbase $f
  if (Test-Path $src) {{ Copy-Item $src (Join-Path $dir ("win-" + $f.Replace('.txt','-before.txt'))) -Force }}
}}
$pcap = Join-Path $dir 'winpc-ethernet-all.pcapng'
$cmd = 'cmd.exe /c ""C:\Program Files\Wireshark\dumpcap.exe" -i {int(args.win_iface)} -a duration:{int(args.duration)} -w "' + $pcap + '" > "' + (Join-Path $dir 'dumpcap.out.txt') + '" 2> "' + (Join-Path $dir 'dumpcap.err.txt') + '""'
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{{ CommandLine = $cmd }}
$r | Format-List | Out-File (Join-Path $dir 'win-dumpcap-cim.txt')
Write-Host "dir=$dir pid=$($r.ProcessId) result=$($r.ReturnValue)"
Start-Sleep -Seconds 2
Get-Process dumpcap -ErrorAction SilentlyContinue | Select-Object Id,SessionId,StartTime | Format-Table -AutoSize
Get-Item $pcap -ErrorAction SilentlyContinue | Select-Object FullName,Length | Format-Table -AutoSize
"""
    run(f"ssh {shlex.quote(args.winpc)} \"powershell -NoProfile -EncodedCommand {ps_encoded(script)}\"")


def win_stop(args: argparse.Namespace, ts: str) -> None:
    script = rf"""
$dir = 'C:\Temp\{ts}'
Get-Process dumpcap -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
$captureStop = [ordered]@{{ ts = '{ts}'; phase = 'stop'; local_epoch = '{time.time():.3f}'; win_time = (Get-Date).ToString('o'); dir = $dir }}
$captureStop | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 (Join-Path $dir 'capture-stop.json')
$logbase = 'C:\Program Files (x86)\Steam\logs'
foreach ($f in @('controller.txt','streaming_log.txt','remote_connections.txt')) {{
  $src = Join-Path $logbase $f
  if (Test-Path $src) {{ Copy-Item $src (Join-Path $dir ("win-" + $f.Replace('.txt','-after.txt'))) -Force }}
}}
"ts={ts}" | Out-File "$dir\win-device-after.txt"
Get-Date | Out-File "$dir\win-device-after.txt" -Append
Get-Process steam,steamwebhelper,dumpcap -ErrorAction SilentlyContinue | Select-Object ProcessName,Id,SessionId,StartTime | Format-Table -AutoSize | Out-File "$dir\win-device-after.txt" -Append
Get-ChildItem $dir | Select-Object Name,Length,LastWriteTime | Sort-Object Name | Format-Table -AutoSize | Out-String -Width 220 | Write-Output
"""
    run(f"ssh {shlex.quote(args.winpc)} \"powershell -NoProfile -EncodedCommand {ps_encoded(script)}\"", check=False)


def cmd_start(args: argparse.Namespace) -> int:
    require_arg(args, "tv", "--tv", "SC2_TV_HOST/SC2_TV")
    require_arg(args, "key", "--key", "SC2_TV_KEY")
    require_arg(args, "client_ip", "--client-ip", "SC2_CLIENT_IP/SC2_TV_HOST")
    require_arg(args, "win_ip", "--win-ip", "SC2_WIN_IP")
    ts = args.name or f"sc2-webos-{time.strftime('%Y%m%d-%H%M%S')}"
    local = Path(args.local or f"/tmp/{ts}-local")
    start_epoch = time.time()
    meta = {
        "ts": ts,
        "local": str(local),
        "tv": args.tv,
        "winpc": args.winpc,
        "client_ip": args.client_ip,
        "win_ip": args.win_ip,
        "duration": args.duration,
        "start_epoch": start_epoch,
        "start_iso": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(start_epoch)),
        "clean": bool(args.clean),
    }
    CURRENT.write_text(json.dumps(meta, indent=2) + "\n")
    run(f"rm -rf {shlex.quote(str(local))} && mkdir -p {shlex.quote(str(local / 'tv'))} {shlex.quote(str(local / 'winpc'))}")
    (local / "capture-meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    if args.clean:
        tv_prepare_clean(args, meta)
    else:
        tv_mark_capture(args, meta, "start")
    tv_capture_sidecar(args, local, meta, "start")
    tv_snapshot(args, local, "before")
    win_start(args, ts)
    print(json.dumps(meta, indent=2))
    print("STARTED. Launch/connect ihsplay now, perform sequence, then run stop.")
    return 0


def load_meta(args: argparse.Namespace) -> dict:
    if args.name:
        ts = args.name
        local = Path(args.local or f"/tmp/{ts}-local")
        meta_path = local / "capture-meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text())
            meta["local"] = str(local)
            meta["tv"] = args.tv or meta.get("tv")
            meta["winpc"] = args.winpc or meta.get("winpc")
            meta["client_ip"] = args.client_ip or meta.get("client_ip")
            meta["win_ip"] = args.win_ip or meta.get("win_ip")
            meta["duration"] = args.duration or meta.get("duration")
            return meta
        return {
            "ts": ts,
            "local": str(local),
            "tv": args.tv,
            "winpc": args.winpc,
            "client_ip": args.client_ip,
            "win_ip": args.win_ip,
            "duration": args.duration,
        }
    return json.loads(CURRENT.read_text())


def cmd_stop(args: argparse.Namespace) -> int:
    meta = load_meta(args)
    ts = meta["ts"]
    local = Path(meta["local"])
    tv_mark_capture(args, meta, "stop")
    tv_capture_sidecar(args, local, meta, "stop")
    tv_snapshot(args, local, "after")
    win_stop(args, ts)
    run(f"rm -rf {shlex.quote(str(local / 'winpc'))} && mkdir -p {shlex.quote(str(local / 'winpc'))}")
    run(f"scp -q -r {shlex.quote(args.winpc)}:/C:/Temp/{shlex.quote(ts)}/ {shlex.quote(str(local / 'winpc'))}", check=False)
    nested = local / "winpc" / ts
    if nested.exists():
        run(f"mv {shlex.quote(str(nested))}/* {shlex.quote(str(local / 'winpc'))}/ 2>/dev/null || true; rmdir {shlex.quote(str(nested))} 2>/dev/null || true", check=False)
    print(f"LOCAL {local}")
    verifier = IHSPLAY / "tools/sc2/sc2_webos_verify.py"
    ref = f"--reference {shlex.quote(args.reference)}" if args.reference else ""
    client_ip = meta.get("client_ip") or args.client_ip
    client = f"--client-ip {shlex.quote(client_ip)}" if client_ip else ""
    run(
        f"python3 {shlex.quote(str(verifier))} {shlex.quote(str(local))} {ref} "
        f"{client} "
        f"--summary-out {shlex.quote(str(local / 'webos-summary.json'))}",
        check=False,
    )
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    verifier = IHSPLAY / "tools/sc2/sc2_webos_verify.py"
    ref = f"--reference {shlex.quote(args.reference)}" if args.reference else ""
    client = f"--client-ip {shlex.quote(args.client_ip)}" if args.client_ip else ""
    return run(
        f"python3 {shlex.quote(str(verifier))} {shlex.quote(args.root)} {ref} "
        f"{client}",
        check=False,
    ).returncode


def add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--tv", default=DEFAULT_TV)
    p.add_argument("--port", type=int, default=9922)
    p.add_argument("--key", type=Path, default=DEFAULT_TV_KEY)
    p.add_argument("--winpc", default="winpc")
    p.add_argument("--client-ip", default=DEFAULT_CLIENT_IP)
    p.add_argument("--win-ip", default=DEFAULT_WIN_IP)
    p.add_argument("--win-iface", type=int, default=1)
    p.add_argument("--duration", type=float, default=900.0)
    p.add_argument("--reference", default="/tmp/sc2-ref-20260515-192744-local")
    p.add_argument("--name")
    p.add_argument("--local")
    p.add_argument("--clean", action=argparse.BooleanOptionalAction, default=True,
                   help="close ihsplay and reset /tmp/ihsplay-debug.log before before-snapshot")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, func in (("start", cmd_start), ("stop", cmd_stop)):
        p = sub.add_parser(name)
        add_common(p)
        p.set_defaults(func=func)
    p = sub.add_parser("verify")
    p.add_argument("root")
    p.add_argument("--reference", default="/tmp/sc2-ref-20260515-192744-local")
    p.add_argument("--client-ip", default=DEFAULT_CLIENT_IP)
    p.set_defaults(func=cmd_verify)
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
