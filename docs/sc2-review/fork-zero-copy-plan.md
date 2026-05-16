# Fork / zero-copy architecture decision

Date: 2026-05-16.

## Decision

We will own forks of every streaming/input dependency that blocks the target product.

Upstream compatibility is useful, but secondary. The target is a reliable webOS Steam Remote Play client for our hardware path:
- native Steam Controller 2 / Triton RemoteHID passthrough;
- stable LG webOS NDL/SMP audio/video lifecycle;
- high-bitrate 2K/4K HDR streaming;
- low-latency startup/reconnect;
- zero-copy or single-copy video submit path where webOS APIs allow it.

No more “patch only the app and hope vendored libs fit”. Cross-library API changes are allowed and expected.

## Owned forks / responsibility

Already in play:
- `xenking/ihsplay` — app, settings, stream manager, webOS packaging, review docs.
- `xenking/ihslib` — Steam/IHS protocol, RemoteHID, video channel assembly, data/control flow.
- `xenking/ss4s` — webOS media abstraction, NDL/SMP backends, HDR/audio/video lifecycle.
- `xenking/SDL-webOS` — webOS SDL platform and Steam/Triton HID backports where needed.
- `xenking/commons-c` — logging/helpers used across the stack.

Likely fork/own if needed:
- `sdl2-compat` or local SDL shim code if build/link compatibility blocks native Triton behavior.
- Any small Moonlight/Aurora-derived media helper if we decide to import code instead of reimplement ideas.

Reference-only unless we explicitly port:
- `GuiDev1994/moonlight-tv` / Aurora — use for webOS performance ideas, NDL/HDR/AV1/bitrate/stats patterns.
- Upstream SDL main — source of truth for Steam Triton behavior.

## Why this is necessary

SC2 proved the boundary problem:
- SDL GameController/Xbox-style translation was the wrong layer.
- Synthetic RemoteHID topology looked plausible but still failed.
- Native `steam://hidapi` raw Valve HID passthrough fixed semantic input.

The same applies to media:
- Zero-copy cannot be solved cleanly inside `ihsplay` alone.
- Current stack crosses at least `ihslib -> ihsplay -> ss4s -> webOS NDL/SMP`.
- Buffer ownership, lifetime, frame flags, PTS/HDR metadata, and backpressure need one aligned design across all layers.

## Current video data path

Main code paths:
- `core/src/session/channels/video/ch_data_video.c`
  - receives Steam video data;
  - decrypts into temporary/plain buffers;
  - stores partial frames;
  - appends partials into an `IHS_Buffer`;
  - calls `SubmitFrame`.
- `app/backend/stream/stream_media.c`
  - receives completed frame callback;
  - calls `SS4S_PlayerVideoFeed(...)`.
- `third_party/ss4s/include/ss4s/video.h`
  - public video feed API.
- `third_party/ss4s/modules/webos/ndl/webos5/ndl_video.c`
  - NDL direct video submit.
- `third_party/ss4s/modules/webos/smp/src/smp_video.c`
  - SMP fallback path.

Current problem:
- We already avoid some app-level copies by passing the completed frame pointer down.
- True zero-copy is blocked earlier: partial frame assembly/decrypt can copy into contiguous `IHS_Buffer`.
- NDL likely wants a contiguous byte buffer for `NDL_DirectVideoPlay`, so realistic first target is **single-copy network/decrypt -> final submit buffer**, not magical socket-to-decoder zero-copy.

## Zero-copy / single-copy target design

### M0 — measure before surgery

Add counters/timestamps around:
- bytes copied in video decrypt/partial assembly;
- partial-frame count and total assembled bytes;
- frame size max/p95;
- `SS4S_PlayerVideoFeed` submit time;
- NDL/SMP submit result/latency;
- stream overflow/backpressure during connect.

Acceptance:
- per-session logs show where copy/backlog cost lives;
- startup AV glitch can be correlated with video/control/input pressure.

### M1 — low-risk media API hardening

In `ihsplay` / `ss4s`:
- pass `FRAME_START | FRAME_END` for whole frames;
- keep keyframe flag;
- add near-buffer-limit warnings;
- add bitrate/decode/submit stats;
- throttle duplicate IDR/keyframe requests during startup.

Acceptance:
- no behavior regression;
- better logs for frozen/corrupt startup.

### M2 — own frame object in `ihslib`

Introduce an explicit frame object, not naked `IHS_Buffer` callback:

```c
typedef struct IHS_VideoFrame {
    uint8_t *data;
    size_t size;
    size_t capacity;
    uint64_t frameNumber;
    uint64_t pts;
    uint32_t flags;
    void (*release)(struct IHS_VideoFrame *frame, void *userdata);
    void *userdata;
} IHS_VideoFrame;
```

Then wire video callbacks to pass frame ownership/lifetime explicitly.

Acceptance:
- tests replay existing captures into `IHS_VideoFrame`;
- old callback can stay as compatibility wrapper temporarily;
- no frame is freed before SS4S submit completes.

### M3 — buffer pool / allocator contract

Add allocator hooks so app/media backend can provide final submit buffers:
- `ihsplay`/`ss4s` creates a pool sized for target max frame size;
- `ihslib` writes decrypted/assembled bytes directly into pool buffers;
- pool recycles after `SS4S`/NDL submit returns or after backend release callback.

Acceptance:
- partial frames append directly into final frame buffer;
- decrypt writes into final frame buffer where crypto API allows it;
- copy counter drops to one copy or zero extra assembly copy.

### M4 — `ss4s` frame-feed API

Add a new API instead of overloading old feed:

```c
typedef struct SS4S_VideoFrame {
    const uint8_t *data;
    size_t size;
    uint64_t pts;
    uint32_t flags;
    void (*release)(void *userdata);
    void *userdata;
} SS4S_VideoFrame;

int SS4S_PlayerVideoFeedFrame(SS4S_Player *player, const SS4S_VideoFrame *frame);
```

Backend capabilities decide what is possible:
- contiguous buffer feed for NDL today;
- optional scatter-gather only if webOS backend supports it;
- PTS/HDR metadata extension after baseline is stable.

Acceptance:
- old `SS4S_PlayerVideoFeed` remains compatibility wrapper;
- NDL/SMP implement same lifecycle contract;
- reconnect/stop drains and releases all frames.

### M5 — webOS-specific zero-copy research branch

Research actual LG webOS NDL/SMP capabilities:
- can NDL import external handles or only byte pointers?
- does `NDL_DirectVideoPlay` copy internally?
- can PTS pacing from Aurora reduce startup/freeze without poisoning audio?
- can direct media buffers be preallocated/pinned?

Acceptance:
- source-backed answer with exact API constraints;
- if NDL only accepts byte pointer, product target becomes “single-copy into final NDL feed buffer”.

## Test strategy

Required tests:
- unit/replay tests for `IHS_VideoFrame` assembly and release;
- capture replay for encrypted + partial + keyframe frames;
- SS4S fake backend asserting frame flags/lifetime;
- startup stress: connect/disconnect loop, no leaked frames, no TV audio poison;
- 2K/120 and 4K/HDR bitrate ladder runs;
- SC2 native input still passes while video path changes.

Do not regress:
- native `steam://hidapi` SC2 path;
- no Xbox fallback;
- no local IPs/passwords/keys in committed tools/docs;
- no PR/MR until review iterations finish.

## Near-term action order

1. Keep current SC2 native success baseline intact.
2. Port only low-risk Moonlight/Aurora media hardening first: frame flags, stats, startup IDR/backpressure logging.
3. Add copy/backpressure instrumentation.
4. Design and implement `IHS_VideoFrame` behind compatibility wrappers.
5. Extend `ss4s` API after `ihslib` frame ownership is proven.
6. Only then optimize NDL/SMP backend specifics.
