# Steam Controller 2 / Triton support

IHSplay uses the Steam Remote Play protocol directly.

Steam Controller 2 / Triton primary path is native raw Valve HID passthrough:

- provider path: `steam://hidapi/...`;
- device: Valve `28de:1304` puck/receiver;
- backend: raw `SDL_hid_*` hidapi only, not SDL GameController state;
- input: raw reports are forwarded through `k_EStreamControlRemoteHID`;
- feature reports pass through unchanged.

SDL3 / sdl2-compat / SDL-webOS Triton code is fallback/reference material for
Triton protocol behavior. It is not the primary SC2 forwarding path anymore.

## What this branch wires

- `core` submodule points at `xenking/ihslib` branch
  `sc2-sdl3-compat-base`.
- `third_party/commons` points at `xenking/commons-c` branch
  `sc2-sdl3-compat-base` so nested helpers reuse the SDL provider selected by
  IHSplay.
- `third_party/ss4s` points at `xenking/ss4s` branch
  `sc2-sdl3-compat-base` for media lifecycle fixes and the same SDL-provider
  reuse.
- Native webOS builds use `xenking/SDL-webOS` branch `sc2-triton-backport`,
  which backports SDL3's Steam Controller Triton HIDAPI driver into the webOS
  SDL2 fork.
- `ihslib-hid-steam` opens SC2 through `steam://hidapi/...`, disables lizard
  mode, suppresses duplicate SDL forwarding for Valve Triton devices, and sends
  latest raw HID state through RemoteHID.
- `ihslib` queues `k_EStreamControlRemoteHID` without retransmission. HID input
  reports are state snapshots; retrying stale reports can freeze or rewind
  controller state.
- SteamHID raw input is last-wins with conservative gating: non-state reports
  pass immediately; all reports pass immediately until host output `Write(...)`
  is observed; changed `0x42 len=54` state reports pass immediately; unchanged
  state repeats are paceable. Startup default is 60 Hz, steady default is
  immediate (`0` Hz). Env overrides:
  `IHSPLAY_STEAM_HID_STARTUP_HZ`, `IHSPLAY_STEAM_HID_STEADY_HZ`,
  `IHSPLAY_STEAM_HID_STARTUP_MS`, `IHSPLAY_STEAM_HID_IMMEDIATE=1`.

## Desktop/Linux SC2 build path

Linux/macOS builds can enable Moonlight-style SDL3 runtime support while keeping
the SDL2 source API:

```bash
cmake -S . -B build-sdl3-compat -DIHSPLAY_USE_SDL3_COMPAT=ON
cmake --build build-sdl3-compat -j
```

This builds:

- SDL `release-3.4.8`
- `sdl2-compat` `release-2.32.68`

The top-level build also forces bundled `ss4s`/`commons-c` modules to reuse the
selected SDL provider. Without that, nested `pkg_check_modules(SDL2 ...)` calls
can silently relink the app against the system SDL2 and bypass the SDL3-backed
runtime.

## Native webOS SC2 build path

For TV packages, `ExternalSDL2BackportForWebOS.cmake` supports either:

- `SDL2_BACKPORT_REPOSITORY` + `SDL2_BACKPORT_REVISION` for reproducible remote
  builds; default is `https://github.com/xenking/SDL-webOS.git` at
  `sc2-triton-backport`.
- `SDL2_BACKPORT_SOURCE_DIR` for local dirty-tree/package smoke builds.

CI-style local package build example:

```bash
CI=1 \
TOOLCHAIN_FILE=/tmp/arm-webos-linux-gnueabi_sdk-buildroot/usr/share/buildroot/toolchainfile.cmake \
CMAKE_BINARY_DIR=/tmp/ihsplay-webos-build \
./tools/webos/easy_build.sh \
  -DCMAKE_BUILD_TYPE=Release \
  -DSDL2_BACKPORT_SOURCE_DIR=/path/to/SDL-webOS
```

## Validation

Useful success log examples:

```text
SteamHID selected reason=...
Message ... Open(path=steam://hidapi/...)
SteamHID lizard off sent reason=open len=64 rc=64 bytes=01 87 03 09 00 00
SteamHID input first report len=54 first=42 type=controller_state paced=1
SteamHID input rate raw_reports_read_per_sec=... raw_state_per_sec=... raw_nonstate_per_sec=... remote_reports_sent_per_sec=... remote_state_per_sec=... remote_nonstate_per_sec=... dropped_by_pacing_per_sec=... host_output_seen=...
HID RemoteHID telemetry messages_per_sec=... bytes_per_sec=...
```

Pipeline:

```bash
./tools/sc2/sc2_pipeline.py triton-replay-test
./tools/sc2/sc2_pipeline.py core-test
SC2_CLIENT_IP=<tv-ip> ./tools/sc2/sc2_pipeline.py webos-verify /tmp/<capture-root>
./tools/sc2/sc2_pipeline.py build-ipk
```

Native-mode verifier success criteria:

- `steam://` device opened;
- lizard-off succeeds;
- first raw report is `len=54 first=42`;
- RemoteHID input reports are sent;
- host logs show `Data is flowing` or `SteamControllerInput=1`;
- no duplicate `sdl://` forwarding for the same Valve Triton device.

## Known SC2 limits

- Startup AV corruption/black/lag is still under investigation. Current pass
  preserves native input first, then paces only state reports after host output
  if configured/active.
- Pad/touch behavior is not fully confirmed.
- Input latency is being optimized; do not reintroduce stale HID retransmit or
  backlog replay.
- Full Steam virtual keyboard / complete Steam Input profile behavior is not
  guaranteed.

Physical TV runtime testing is still required: off-device webOS packaging and ELF
checks can verify installability, but not LG TV Bluetooth/USB HID behavior or
Steam Remote Play input forwarding.
