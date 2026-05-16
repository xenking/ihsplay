param(
    [string]$Label = "sc2",
    [int]$Seconds = 45,
    [string]$UploadUrl = "",
    [int]$MaxUSBPcap = 8
)

$ErrorActionPreference = "Stop"

function Find-USBPcap {
    $candidates = @(
        "$env:ProgramFiles\USBPcap\USBPcapCMD.exe",
        "${env:ProgramFiles(x86)}\USBPcap\USBPcapCMD.exe",
        "$env:ProgramFiles\Wireshark\extcap\USBPcapCMD.exe",
        "${env:ProgramFiles(x86)}\Wireshark\extcap\USBPcapCMD.exe"
    )
    foreach ($p in $candidates) {
        if ($p -and (Test-Path $p)) {
            return $p
        }
    }
    throw "USBPcapCMD.exe not found. Install Wireshark and enable USBPcap during install."
}

function Print-SC2Devices {
    Write-Host ""
    Write-Host "=== Present Valve/Steam/Triton-ish PnP devices ==="
    Get-PnpDevice -PresentOnly |
        Where-Object {
            $_.InstanceId -match "VID_28DE|Valve|Steam|Triton|Neptune|HIDClass"
        } |
        Select-Object Class, FriendlyName, InstanceId, Status |
        Format-Table -AutoSize
}

$usbpcap = Find-USBPcap
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$safeLabel = ($Label -replace "[^A-Za-z0-9_.-]", "_")
$outDir = Join-Path $env:TEMP "sc2-usbpcap-$safeLabel-$stamp"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

Print-SC2Devices

Write-Host ""
Write-Host "USBPcap: $usbpcap"
Write-Host "Output:  $outDir"
Write-Host "Label:   $safeLabel"
Write-Host "Seconds: $Seconds"
Write-Host ""
Write-Host "Capturing all USBPcap root hubs. Start pressing buttons when countdown starts."
Write-Host "Use 1 second gaps between actions."

$procs = @()
for ($i = 1; $i -le $MaxUSBPcap; $i++) {
    $dev = "\\.\USBPcap$i"
    $pcap = Join-Path $outDir "$safeLabel-usbpcap$i.pcapng"
    $args = @("-d", $dev, "-A", "--inject-descriptors", "-o", $pcap)
    try {
        $p = Start-Process -FilePath $usbpcap -ArgumentList $args -WindowStyle Hidden -PassThru
        Start-Sleep -Milliseconds 300
        if ($p.HasExited) {
            Remove-Item -Force -ErrorAction SilentlyContinue $pcap
        } else {
            $procs += $p
            Write-Host "Started $dev -> $pcap"
        }
    } catch {
        Write-Host "Skip ${dev}: $($_.Exception.Message)"
    }
}

if ($procs.Count -eq 0) {
    throw "No USBPcap capture process started. Run this PowerShell as Administrator."
}

Write-Host ""
for ($left = $Seconds; $left -gt 0; $left--) {
    Write-Progress -Activity "SC2 USB capture: $safeLabel" -Status "$left sec left" -PercentComplete ((($Seconds - $left) / [Math]::Max(1, $Seconds)) * 100)
    Start-Sleep -Seconds 1
}
Write-Progress -Activity "SC2 USB capture: $safeLabel" -Completed

Write-Host ""
Write-Host "Stopping capture..."
foreach ($p in $procs) {
    try {
        if (-not $p.HasExited) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    } catch {
    }
}

Start-Sleep -Milliseconds 500

$manifest = Join-Path $outDir "$safeLabel-manifest.txt"
@(
    "label=$safeLabel",
    "stamp=$stamp",
    "computer=$env:COMPUTERNAME",
    "user=$env:USERNAME",
    "usbpcap=$usbpcap",
    "seconds=$Seconds",
    "started_processes=$($procs.Count)",
    "",
    "PnP devices:",
    (Get-PnpDevice -PresentOnly |
        Where-Object { $_.InstanceId -match "VID_28DE|Valve|Steam|Triton|Neptune|HIDClass" } |
        Select-Object Class, FriendlyName, InstanceId, Status |
        Format-Table -AutoSize | Out-String)
) | Set-Content -Encoding UTF8 $manifest

$zip = "$outDir.zip"
Compress-Archive -Path (Join-Path $outDir "*") -DestinationPath $zip -Force

Write-Host ""
Write-Host "ZIP: $zip"

if ($UploadUrl) {
    Write-Host "Uploading to $UploadUrl"
    & curl.exe -X PUT --data-binary "@$zip" "$UploadUrl"
    Write-Host ""
    Write-Host "Upload done"
}
