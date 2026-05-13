# Steam Controller 2 / Triton support

IHSplay uses the Steam Remote Play protocol directly. Controller forwarding is
implemented through `ihslib`'s SDL HID provider, which consumes SDL controller
events and sends `k_EStreamControlRemoteHID` reports to the Steam host.

## What this branch wires

- `core` submodule points at `xenking/ihslib` branch
  `sc2-sdl3-compat-base`.
- `third_party/commons` points at `xenking/commons-c` branch
  `sc2-sdl3-compat-base` so nested helpers reuse the SDL provider selected by
  IHSplay.
- `third_party/ss4s` points at `xenking/ss4s` branch
  `sc2-sdl3-compat-base` for the same SDL-provider reuse.
- Native webOS builds use `xenking/SDL-webOS` branch `sc2-triton-backport`,
  which backports SDL3's Steam Controller Triton HIDAPI driver into the webOS
  SDL2 fork.
- `ihslib` queues `k_EStreamControlRemoteHID` without retransmission. HID input
  reports are state snapshots; retrying stale reports can freeze or rewind
  controller state.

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

## Expected SC2 limits

SDL3 currently exposes useful SC2/Triton basics, but this is still not full Steam
Input semantics. Expected supported path: buttons, paddles, sticks, triggers,
motion, battery, and limited touchpad. Full Steam virtual keyboard / complete
Steam Input profile behavior is not guaranteed.

Physical TV runtime testing is still required: off-device webOS packaging and ELF
checks can verify installability, but not LG TV Bluetooth/USB HID behavior or
Steam Remote Play input forwarding.
