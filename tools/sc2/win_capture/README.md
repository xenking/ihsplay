# SC2 Windows USBPcap capture

Use this to capture the real host-facing Steam Controller 2 / Triton USB HID traffic
from the Windows PC.

Requirements on WinPC:

- Wireshark installed with USBPcap enabled.
- PowerShell launched as Administrator.

Example:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
powershell -ExecutionPolicy Bypass -File .\capture_sc2_usbpcap.ps1 -Label steam-native -Seconds 60
```

The script captures all `\\.\USBPcapN` root hubs with `-A --inject-descriptors`,
zips the resulting `.pcapng` files, and optionally uploads the zip:

```powershell
powershell -ExecutionPolicy Bypass -File .\capture_sc2_usbpcap.ps1 `
  -Label steam-native `
  -Seconds 60 `
  -UploadUrl http://<dev-host>:8765/sc2-steam-native.zip
```

Button timing protocol:

1. idle 5s
2. press/release A
3. press/release B
4. press/release X
5. press/release Y
6. dpad up/right/down/left
7. LB/RB
8. LT half/full, RT half/full
9. left stick up/right/down/left
10. right stick up/right/down/left

Use ~1 second gaps.
