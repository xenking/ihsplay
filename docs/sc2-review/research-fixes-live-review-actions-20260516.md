# SC2 live-review actions — 2026-05-16

Source review copied to:

- `docs/sc2-review/research-fixes-live-review-20260516.md`

## Implemented

### P0 repo sync gate

Local basis verified before changes:

- ihsplay HEAD: `6f23575f3c096aa35c66b8611b9d9b960b8842dc`
- core HEAD: `3a521371cae3bc10022d3ff1d65973802e2babb4`
- both branches still ahead of origin by 3; no push done in this step.
- untracked `.grepaiignore` left untouched.

### P1 active-stream SteamHID probe elimination

Core changes:

- provider now caches the opened native SteamHID candidate;
- `ProviderEnumerate()` returns `active_cache` while `activeOpenCount > 0`;
- `ProviderFindCandidate()` uses exact active cache/no-probe path while active;
- idle UI count probes only while no stream device is open;
- probe enumeration no longer falls back to receiver-only/puck-only selected device;
- logs now expose `enumerate source=probe_initial|active_cache|no_probe_idle`.

Expected live gate:

- after `open backend=hidapi`, verifier must see `steam_probe_after_open=0`.

### P3 verifier side-effect gate

Verifier now parses/reports:

- `steam_probe_after_open`
- `steam_active_cache`
- `steam_count_active`
- `steam_request_fallback_any`
- `steam_request_no_report`

Native SteamHID verifier now requires `SteamControllerInput=1`; `Data is flowing` alone is no longer enough for native mode.

### P4 RequestFullReport fallback visibility

`DeviceRequestFullReport()` now logs:

- normal state queue as INFO;
- latest-any fallback as WARN with `fallback_any=1`;
- missing report as WARN with `no_report=1`.

Verifier emits a non-fatal warning if fallback/no-report appears.

### UI/settings updates

- Settings now has explicit back button.
- Framerate choices: `30/60/80/90/100/120 FPS`.
- Bitrate choices: `30/45/60/80/100/120/150/200 Mbps`.
- Added HDR request toggle; currently maps to HEVC/HDR capability/log path, not full HDR metadata pipeline.
- Native SC2 SDL controller is kept open for local ihsplay UI/overlay only, while still suppressed from RemoteHID SDL fallback. This should restore controller navigation/exit inside ihsplay without duplicating streamed input.

## Verification

Commands run:

```bash
git diff --check -- . ':!core'
git -C core diff --check
python3 -m py_compile tools/sc2/*.py tools/debug/*.py
./tools/sc2/sc2_pipeline.py webos-verify-unit-test
./tools/sc2/sc2_pipeline.py triton-replay-test
./tools/sc2/sc2_pipeline.py core-test
./tools/sc2/sc2_pipeline.py build-ipk
```

Results:

- webOS verifier unit: `RESULT OK`
- triton replay/source smoke: OK
- core tests: 14/14 passed plus triton replay
- webOS IPK build: OK
- IPK: `dist/org.mariotaku.ihsplay_0.0.0_arm.ipk`
- IPK sha256: `f1a093fc24afe54b725f566ff093162d0c74691de9d825359a4d5951cae79b6c`

## Still needs live proof

Next live gate must prove:

- `steam_probe_after_open=0`
- `SteamControllerInput=1`
- `overflow=0`
- no zombie/read-failure loop
- controller works in ihsplay UI/settings and can exit stream/overlay
- audio survives reconnect/disconnect

Then run 3x lifecycle/audio reconnect gate.
