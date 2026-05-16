#!/usr/bin/env python3
"""Start/stop native Steam Deck SC2 Remote Play triple capture.

Captures:
  1) Deck USB raw puck traffic via usbmon (Bus 001 + aggregate)
  2) Deck network pcap via tools/sc2/deck_net_pcap.py (requires sudo NOPASSWD)
  3) WinPC Ethernet pcap via Wireshark dumpcap
  4) Steam logs before/after on both sides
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
CURRENT = Path("/tmp/sc2-reference-current.json")
DEFAULT_DECK_IP = os.environ.get("SC2_DECK_IP")
DEFAULT_WIN_IP = os.environ.get("SC2_WIN_IP")


def require_arg(args: argparse.Namespace, name: str, flag: str, env: str) -> str:
    value = getattr(args, name, None)
    if value is None or str(value) == "":
        raise SystemExit(f"{flag} or {env} required")
    return str(value)


def run(cmd: str, *, check: bool = True, quiet: bool = False) -> subprocess.CompletedProcess[str]:
    if not quiet:
        print(f"+ {cmd}", flush=True)
    return subprocess.run(["bash", "-lc", cmd], text=True, check=check)


def ps_encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode()


def ssh(host: str, command: str, *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(f"ssh {shlex.quote(host)} {shlex.quote(command)}", check=check)


def scp(src: str, dst: str, *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(f"scp -q -r {shlex.quote(src)} {shlex.quote(dst)}", check=check)


def deck_start(args: argparse.Namespace, ts: str) -> None:
    deck_dir = f"/tmp/{ts}"
    scp(str(IHSPLAY / "tools/sc2/deck_net_pcap.py"), f"{args.deck}:/tmp/deck_net_pcap.py")
    remote = f"""
set -eu
TS={shlex.quote(ts)}
DIR={shlex.quote(deck_dir)}
mkdir -p "$DIR"
ln -sfn "$DIR" /tmp/sc2-reference-current
LOGBASE="$HOME/.steam/steam/logs"
[ -d "$HOME/.local/share/Steam/logs" ] && LOGBASE="$HOME/.local/share/Steam/logs"
for f in controller.txt streaming_log.txt remote_connections.txt; do
  [ -f "$LOGBASE/$f" ] && cp "$LOGBASE/$f" "$DIR/deck-${{f%.txt}}-before.txt" || true
done
{{
  echo "ts=$TS"
  date
  ip route get {shlex.quote(args.win_ip)} || true
  lsusb -d 28de:1304 || true
  lsusb -t || true
  for h in /sys/class/hidraw/hidraw*/device/uevent; do echo "--- $h"; cat "$h" 2>/dev/null || true; done
}} > "$DIR/deck-device-before.txt" 2>&1
systemctl --user stop "sc2-usbmon1-$TS.service" "sc2-usbmon0-$TS.service" "sc2-deck-net-$TS.service" 2>/dev/null || true
rm -f "$DIR"/deck-usbmon-*.txt "$DIR"/deck-net.pcap "$DIR"/*.err
systemd-run --user --collect --unit="sc2-usbmon1-$TS" /bin/bash -lc "timeout {int(args.duration)} cat /sys/kernel/debug/usb/usbmon/1u > '$DIR/deck-usbmon-1u.txt' 2> '$DIR/deck-usbmon-1u.err'"
systemd-run --user --collect --unit="sc2-usbmon0-$TS" /bin/bash -lc "timeout {int(args.duration)} cat /sys/kernel/debug/usb/usbmon/0u > '$DIR/deck-usbmon-0u.txt' 2> '$DIR/deck-usbmon-0u.err'"
systemd-run --user --collect --unit="sc2-deck-net-$TS" /usr/bin/sudo -n /usr/bin/python3 /tmp/deck_net_pcap.py --iface {shlex.quote(args.deck_iface)} --host {shlex.quote(args.win_ip)} --out "$DIR/deck-net.pcap" --duration {float(args.duration)}
sleep 1
systemctl --user --no-pager --full status "sc2-usbmon1-$TS.service" "sc2-usbmon0-$TS.service" "sc2-deck-net-$TS.service" | sed -n '1,120p'
ls -lh "$DIR" | sed -n '1,120p'
"""
    ssh(args.deck, f"bash -lc {shlex.quote(remote)}")


def win_start(args: argparse.Namespace, ts: str) -> None:
    script = rf"""
$dir = 'C:\Temp\{ts}'
Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $dir | Out-Null
Set-Content -Path 'C:\Temp\sc2-reference-current.txt' -Value $dir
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


def cmd_start(args: argparse.Namespace) -> int:
    require_arg(args, "deck_ip", "--deck-ip", "SC2_DECK_IP")
    require_arg(args, "win_ip", "--win-ip", "SC2_WIN_IP")
    ts = args.name or f"sc2-ref-{time.strftime('%Y%m%d-%H%M%S')}"
    meta = {
        "ts": ts,
        "deck": args.deck,
        "winpc": args.winpc,
        "deck_ip": args.deck_ip,
        "win_ip": args.win_ip,
        "duration": args.duration,
        "local": f"/tmp/{ts}-local",
    }
    CURRENT.write_text(json.dumps(meta, indent=2) + "\n")
    deck_start(args, ts)
    win_start(args, ts)
    print(json.dumps(meta, indent=2))
    print("STARTED. Launch Steam Remote Play now, then run stop when done.")
    return 0


def load_meta(args: argparse.Namespace) -> dict:
    if args.name:
        return {
            "ts": args.name,
            "deck": args.deck,
            "winpc": args.winpc,
            "deck_ip": args.deck_ip,
            "win_ip": args.win_ip,
            "local": f"/tmp/{args.name}-local",
        }
    return json.loads(CURRENT.read_text())


def deck_stop(args: argparse.Namespace, ts: str) -> None:
    deck_dir = f"/tmp/{ts}"
    remote = f"""
set -eu
TS={shlex.quote(ts)}
DIR={shlex.quote(deck_dir)}
systemctl --user stop "sc2-usbmon1-$TS.service" "sc2-usbmon0-$TS.service" "sc2-deck-net-$TS.service" 2>/dev/null || true
LOGBASE="$HOME/.steam/steam/logs"
[ -d "$HOME/.local/share/Steam/logs" ] && LOGBASE="$HOME/.local/share/Steam/logs"
for f in controller.txt streaming_log.txt remote_connections.txt; do
  [ -f "$LOGBASE/$f" ] && cp "$LOGBASE/$f" "$DIR/deck-${{f%.txt}}-after.txt" || true
done
{{
  echo "ts=$TS"
  date
  lsusb -d 28de:1304 || true
  systemctl --user --no-pager --full status "sc2-usbmon1-$TS.service" "sc2-usbmon0-$TS.service" "sc2-deck-net-$TS.service" 2>&1 | sed -n '1,160p' || true
}} > "$DIR/deck-device-after.txt" 2>&1
ls -lh "$DIR" | sed -n '1,160p'
"""
    ssh(args.deck, f"bash -lc {shlex.quote(remote)}", check=False)


def win_stop(args: argparse.Namespace, ts: str) -> None:
    script = rf"""
$dir = 'C:\Temp\{ts}'
Get-Process dumpcap -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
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


def cmd_stop(args: argparse.Namespace) -> int:
    meta = load_meta(args)
    ts = meta["ts"]
    deck_stop(args, ts)
    win_stop(args, ts)
    local = Path(meta.get("local") or f"/tmp/{ts}-local")
    run(f"rm -rf {shlex.quote(str(local))} && mkdir -p {shlex.quote(str(local / 'winpc'))}")
    scp(f"{args.deck}:/tmp/{ts}", str(local / "deck"), check=False)
    scp(f"{args.winpc}:/C:/Temp/{ts}/", str(local / "winpc"), check=False)
    # If scp copied nested folder under winpc, flatten common case.
    nested = local / "winpc" / ts
    if nested.exists():
        run(f"mv {shlex.quote(str(nested))}/* {shlex.quote(str(local / 'winpc'))}/ 2>/dev/null || true; rmdir {shlex.quote(str(nested))} 2>/dev/null || true", check=False)
    print(f"LOCAL {local}")
    verifier = IHSPLAY / "tools/sc2/sc2_e2e_verify.py"
    run(f"python3 {shlex.quote(str(verifier))} {shlex.quote(str(local))} --require-triple --summary-out {shlex.quote(str(local / 'e2e-summary.json'))}", check=False)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    root = Path(args.root)
    verifier = IHSPLAY / "tools/sc2/sc2_e2e_verify.py"
    return run(f"python3 {shlex.quote(str(verifier))} {shlex.quote(str(root))} --require-triple", check=False).returncode


def add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--deck", default="deck")
    p.add_argument("--winpc", default="winpc")
    p.add_argument("--deck-ip", default=DEFAULT_DECK_IP)
    p.add_argument("--win-ip", default=DEFAULT_WIN_IP)
    p.add_argument("--deck-iface", default="wlan0")
    p.add_argument("--win-iface", type=int, default=1)
    p.add_argument("--duration", type=float, default=900.0)
    p.add_argument("--name")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    add_common(p)
    p.set_defaults(func=cmd_start)
    p = sub.add_parser("stop")
    add_common(p)
    p.set_defaults(func=cmd_stop)
    p = sub.add_parser("verify")
    p.add_argument("root")
    p.set_defaults(func=cmd_verify)
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
