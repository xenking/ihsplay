# Codex 5.5 xhigh — Full audit and implementation directive
# Project: ihsplay native Steam Controller 2 / Valve Triton RemoteHID support

You are iterating on ihsplay Steam Controller 2 / Triton support. Stop treating the SDL3/sdl2-compat path as the final solution. It is a useful compatibility fallback and protocol reference, but it is not native Steam Controller RemoteHID forwarding.

The target is native/raw Steam Controller 2 forwarding through Steam Remote Play RemoteHID:
- Steam host must see a Valve HID device, not an SDL/Xbox-style synthetic gamepad.
- Feature reports from the host must reach the local controller unchanged.
- Raw input reports from the local controller must reach the host unchanged.
- SDL GameController events must not duplicate the same SC2 input while native forwarding is active.

This is an audit + correction plan. Implement against the current codebase.

================================================================================
1. Current-state audit
================================================================================

Current ihsplay branch state:
- Branch sc2-sdl3-ihslib wires SDL3 + sdl2-compat and webOS SDL backport.
- It sets SDL HIDAPI hints.
- It changes ihslib control channel retransmit behavior for RemoteHID.
- It does not implement native/raw SC2/Triton provider.
- stream_manager_start_session() still adds only input_manager_get_hid_provider().
- input_manager still exposes only ihslib-hid-sdl unmanaged SDL provider.
- ihslib-hid-sdl still emits synthetic SDL controller reports, not raw Triton HID reports.

Current ihslib SDL provider limitations:
- DeviceRead() returns a zero-filled buffer.
- DeviceSendFeatureReport() returns -1.
- DeviceStartInputReports() emits a 48-byte IHS_HIDStateSDL synthetic report.
- That 48-byte SDL state is not the Triton wire report.
- Therefore, this path cannot support native SC2/Triton semantics.

Keep the existing “no retransmit for k_EStreamControlRemoteHID” change. That is correct. HID state snapshots are time-sensitive, and retransmitting stale snapshots can freeze/rewind controller state.

================================================================================
2. Critical correction: do not misread 0x83
================================================================================

Important: In the uploaded USBPcap TSV, the column containing 0x83 appears to be the USB interrupt IN endpoint, not the Triton application report type.

The Triton payload type is the first byte of the payload:
- Main controller state payload starts with 0x42.
- SDL upstream defines:
  - ID_TRITON_CONTROLLER_STATE = 0x42
  - ID_TRITON_BATTERY_STATUS = 0x43
  - ID_TRITON_CONTROLLER_STATE_BLE = 0x45
  - ID_TRITON_WIRELESS_STATUS_X = 0x46
  - ID_TRITON_WIRELESS_STATUS = 0x79

From our captures:
- Main input traffic is endpoint/source column 0x83.
- Main payload length is 54 bytes.
- Main payload first byte is 0x42.
- Timing is roughly one report per ~4ms, approximately 250Hz.

Acceptance logging should say:
  input raw: len=54 first=42 type=TRITON_CONTROLLER_STATE rate≈250Hz

Do not call 0x83 the Triton report ID in code, docs, or logs unless your backend actually returns a leading 0x83 byte. Always log what the backend returns.

================================================================================
3. Upstream sources to use
================================================================================

Use SDL upstream main as the primary protocol reference:
- libsdl-org/SDL:
  - src/joystick/hidapi/SDL_hidapi_steam_triton.c
  - src/joystick/hidapi/steam/controller_constants.h
  - src/joystick/hidapi/steam/controller_structs.h

SDL main already has a dedicated Steam Triton HIDAPI driver. It is useful for:
- device detection
- lizard mode handling
- Triton report IDs
- payload structs
- battery/wireless/status handling
- haptics/rumble output report layout
- timing assumptions

Do not copy the SDL joystick event mapping as the native RemoteHID implementation. SDL maps Triton into SDL joystick/gamepad events. ihsplay native provider must do the opposite: preserve raw HID semantics for Steam host.

Use Linux kernel hid-steam.c only as architectural reference:
- Steam Client uses hidraw directly.
- The kernel driver creates layered hidraw.
- When a hidraw client is open, it suppresses local input to avoid double input.
- raw_request is forwarded to the underlying HID device.

Do not copy Linux GPL code into ihslib/ihsplay unless licensing has been explicitly reviewed and accepted. SDL code is permissive; Linux kernel code is GPL.

================================================================================
4. Required architecture
================================================================================

Add a separate native Steam HID provider. Do not mutate ihslib-hid-sdl into a mixed raw/synthetic provider.

Proposed target layout:

core/src/hid/steam/
  CMakeLists.txt
  include/ihslib/hid/steam.h
  src/steam_hid_provider.c
  src/steam_hid_device.c
  src/steam_hid_backend.h
  src/steam_hid_backend_hidapi.c
  src/steam_hid_backend_hidraw.c   optional if hidapi is not enough
  src/steam_triton_constants.h
  src/steam_triton_reports.h

Target library:
  ihslib-hid-steam

Public API:
  IHS_HIDProvider *IHS_HIDProviderSteamCreate(void);
  void IHS_HIDProviderSteamDestroy(IHS_HIDProvider *provider);

Optional config:
  IHSPLAY_ENABLE_STEAM_NATIVE_HID=ON by default where backend is available.

Provider path prefix:
  steam://...

Example device paths:
  steam://hidapi/<stable-backend-path>
  steam://hidraw/<devnode-or-encoded-path>

Do not use sdl:// for native SC2 devices.

================================================================================
5. Backend requirements
================================================================================

Implement a backend abstraction. Do not scatter hidapi/hidraw calls across provider/device code.

Minimum backend interface:

typedef struct SteamHIDBackendDeviceInfo {
    char path[512];
    uint16_t vendor_id;
    uint16_t product_id;
    uint16_t release_number;
    int interface_number;
    uint16_t usage_page;
    uint16_t usage;
    char manufacturer[128];
    char product[128];
    char serial[128];
    bool has_feature_reports;
} SteamHIDBackendDeviceInfo;

typedef struct SteamHIDBackendOps {
    bool (*enumerate)(...);
    void *(*open)(const char *path);
    void (*close)(void *handle);

    int (*read)(void *handle, uint8_t *buf, size_t len, uint32_t timeout_ms);
    int (*write)(void *handle, const uint8_t *data, size_t len);

    int (*send_feature_report)(void *handle, const uint8_t *data, size_t len);
    int (*get_feature_report)(void *handle, uint8_t report_id, uint8_t *buf, size_t len);
} SteamHIDBackendOps;

Backend choice:
- Prefer hidapi if available and stable on target.
- On Linux/webOS, hidraw backend is acceptable if hidapi cannot open the needed interface or strips bytes unexpectedly.
- If using SDL_hid_* functions, use them only as raw HID backend calls. Do not use SDL_GameController state/events for the native provider.

================================================================================
6. Device enumeration and filtering
================================================================================

Target device:
- Vendor ID: 0x28DE
- Product ID: 0x1304
- Product string: Steam Controller / Steam Controller 2 / Valve Triton depending on actual backend metadata

Do not hardcode a single interface until logs prove it.

Windows USBPcap manifest shows a composite device:
- USB\VID_28DE&PID_1304
- multiple interfaces: MI_00, MI_02, MI_03, MI_04, MI_05, MI_06
- mouse/keyboard/vendor-defined collections on controller slot interfaces
- serial-like instance: FXB99605002CD

SDL upstream has Proteus/Nereid dongle logic for controller interfaces 2..5. Use that as a pattern, not as a blind hardcode.

Provider must:
1. Enumerate all VID_28DE PID_1304 candidates.
2. Log every candidate:
   - path
   - interface_number
   - usage_page
   - usage
   - product
   - serial
   - whether feature reports are available
3. Prefer feature-capable vendor/controller interfaces.
4. Avoid lizard-mode mouse/keyboard collections.
5. If multiple candidates remain, try open/read probe:
   - open candidate
   - optionally send lizard-off
   - read for a short bounded interval
   - select the interface producing Triton payloads:
     - first byte 0x42 for main state
     - or 0x43/0x45/0x46/0x79 for other Triton reports
6. Do not expose mouse/keyboard lizard collections as native SC2 devices.

CHIDDeviceInfo for native SC2:
- path = steam://...
- vendor_id = 0x28DE
- product_id = 0x1304
- serial_number = backend serial if available
- product_string = "Steam Controller" unless backend provides better
- interface_number = actual selected interface
- is_generic_gamepad = false
- is_generic_joystick = false
- usage_page/usage = backend values if available

Do not advertise SC2 as a generic gamepad in native path.

================================================================================
7. Device operations
================================================================================

Implement all IHS_HIDDeviceClass operations for native Steam provider.

open:
- open backend handle
- initialize mutex/thread state
- clear last_report
- send local lizard-mode-off feature report
- start lizard refresh timer state
- do not start read thread until DeviceStartInputReports unless needed for probing

close:
- stop read thread
- join thread
- close backend handle
- clear ownership state
- release duplicate suppression flag

write:
- pass bytes exactly to backend write
- no mutation
- log first byte and length at debug/verbose level

read:
- pass through backend read
- return exactly what backend returns
- do not zero-fill
- do not synthesize

sendFeatureReport:
- pass bytes exactly to backend send_feature_report
- preserve first byte report ID
- feature reports are expected to start with 0x01 or 0x02 in our captures
- log: report_id=data[0], command=data[1] if len >= 2, len, rc
- do not strip report ID
- do not prepend another report ID

getFeatureReport:
- preserve report ID semantics
- host request passes report_number bytes and length
- use report_number[0] as report ID
- return bytes exactly as backend returns
- ensure dest contains the exact report buffer expected by RemoteHID

startInputReports:
- start read loop/thread once
- read raw reports from backend
- for every valid report, call IHS_HIDDeviceReportAddFull(device, data, len)
- initially send full reports only; no delta compression for M1
- store latest report for requestFullReport
- log rate counters, not every packet

requestFullReport:
- if latest report exists, send it through IHS_HIDDeviceReportAddFull
- if no latest report exists, attempt one bounded read or return 0

requestDisconnect:
- implement backend close or feature/output disconnect if host requests it
- for M1, safe close with logging is acceptable

================================================================================
8. Lizard mode
================================================================================

On native open/start, send local lizard-mode-off:

uint8_t report[64] = {0};
report[0] = 0x01;  // feature report id
report[1] = 0x87;  // ID_SET_SETTINGS_VALUES
report[2] = 0x03;  // length = one ControllerSetting
report[3] = 0x09;  // SETTING_LIZARD_MODE
report[4] = 0x00;  // LIZARD_MODE_OFF low byte
report[5] = 0x00;  // LIZARD_MODE_OFF high byte

Send exactly 64 bytes.

Refresh:
- Repeat lizard-off every 3000 ms while device is open and native provider owns it.
- SDL upstream does the same style of refresh.
- Do not spam faster unless captures prove it is required.
- Log success/failure:
  SteamHID: lizard off sent len=64 rc=64 bytes=01 87 03 09 00 00 ...

Important:
- Local lizard-off is allowed because it prevents local mouse/keyboard emulation.
- Host-origin feature reports must still be passed through unchanged.
- Do not interpret or drop host feature reports.

================================================================================
9. Duplicate suppression
================================================================================

This is mandatory.

The current app opens SDL GameController devices and forwards SDL controller events via IHS_HIDHandleSDLEvent(). If SC2 is also forwarded through native provider, host receives duplicate or conflicting input.

Implement one of these strategies:

Preferred:
- Detect VID_28DE PID_1304 in input_manager_sdl_gamepad_added().
- If native Steam provider is enabled and owns/recognizes the device, do not add that SDL controller to the normal SDL controller list used by ihslib-hid-sdl.
- Log:
  Input: suppressing SDL duplicate for native Steam HID vid=28de pid=1304 instance_id=...

Alternative:
- Allow SDL controller for local UI only when not streaming.
- On stream start/native ownership, close/remove it from the SDL RemoteHID list.
- During streaming, IHS_HIDHandleSDLEvent() must ignore that SDL instance ID.
- On stream stop, restore SDL handling if needed.

Do not allow active stream to forward the same physical SC2 through:
- steam:// native provider
- sdl:// synthetic provider
- lizard-mode mouse/keyboard events

Linux hid-steam does this conceptually: when a hidraw client is active, local input is suppressed to avoid double input. Mirror the idea.

================================================================================
10. Wire provider into ihsplay
================================================================================

input_manager:
- own two providers:
  - SDL fallback provider
  - native Steam provider
- expose:
  IHS_HIDProvider *input_manager_get_hid_provider(...)
  IHS_HIDProvider *input_manager_get_steam_hid_provider(...)
- destroy both safely

stream_manager_start_session:
- add native Steam provider before SDL provider

Pseudo:

IHS_HIDProvider *steam = input_manager_get_steam_hid_provider(manager->app->input_manager);
if (steam != NULL) {
    IHS_SessionHIDAddProvider(session, steam);
}

IHS_SessionHIDAddProvider(session, input_manager_get_hid_provider(manager->app->input_manager));

Ordering matters:
- Native provider first.
- SDL provider remains fallback for normal controllers.

target_link_libraries:
- app must link ihslib-hid-steam in addition to ihslib-hid-sdl when enabled.

================================================================================
11. SDL path status
================================================================================

Do not delete the SDL3/sdl2-compat path. Keep it as fallback/compatibility path.

But do not present it as native support.

If keeping the SDL fallback path:
- release-3.4.8 is behind SDL main for Triton fixes.
- SDL main has newer Triton code, including a 2026-05-14 rumble fix:
  - hardware safety timeout around 50ms
  - resend rumble every 40ms
- Consider bumping IHSPLAY_SDL3_REVISION to a specific SDL commit/tag that includes the latest Triton fixes, or cherry-pick only the relevant SDL patches into SDL-webOS backport.

This is secondary. Native provider is the primary fix.

================================================================================
12. RemoteHID correctness
================================================================================

RemoteHID already supports the operations we need:
- DeviceOpen
- DeviceClose
- DeviceWrite
- DeviceRead
- DeviceSendFeatureReport
- DeviceGetFeatureReport
- DeviceStartInputReports
- DeviceRequestFullReport
- DeviceDisconnect
- DeviceInputReports

Therefore do not invent a custom protocol.

Expected native data path:

Steam host
  -> RemoteHID DeviceSendFeatureReport
  -> ihslib native Steam provider
  -> local SC2 backend send_feature_report

local SC2 backend read
  -> native Steam provider read thread
  -> IHS_HIDDeviceReportAddFull
  -> RemoteHID DeviceInputReports
  -> Steam host

================================================================================
13. Logging requirements
================================================================================

Add structured logs. Without these logs, the iteration is not reviewable.

At startup/enumeration:
- SteamHID: backend=hidapi/hidraw enabled=1
- SteamHID: candidate path=... vid=28de pid=1304 iface=... usage_page=... usage=... product=... serial=...
- SteamHID: selected path=... reason=triton_payload_detected/feature_capable/etc

On open:
- SteamHID: open path=... vid=28de pid=1304 iface=...
- SteamHID: device info path=steam://... generic_gamepad=false generic_joystick=false

Feature reports:
- SteamHID: send feature len=64 report_id=01 cmd=87 rc=64
- SteamHID: get feature report_id=02 requested_len=64 rc=...

Input:
- SteamHID: input first report len=54 first=42
- SteamHID: input rate reports_per_sec=... last_len=54 last_first=42
- SteamHID: input other first=43/45/46/79 len=...

Duplicate suppression:
- Input: suppressed SDL duplicate vid=28de pid=1304 instance_id=...
- Input: forwarding normal SDL controller instance_id=... path=sdl://...

RemoteHID:
- HID: provider steam added
- HID: provider sdl fallback added
- HID: DeviceOpen steam://... vid=28de pid=1304
- HID: DeviceStartInputReports steam://... length=...
- HID: DeviceInputReports steam://... full_report_len=...

Do not log every 4ms input report individually. Use first-report log and periodic counters.

================================================================================
14. Acceptance criteria
================================================================================

M1 is not “controller appears in SDL”. M1 is native raw forwarding.

M1 passes only if logs prove all of this:

1. Native provider enumerates SC2:
   - vid=28de
   - pid=1304
   - path starts with steam://
   - not sdl://

2. RemoteHID device list contains native Steam device:
   - vendor_id=0x28DE
   - product_id=0x1304
   - is_generic_gamepad=false
   - is_generic_joystick=false

3. DeviceOpen is for steam:// device, not only sdl://.

4. Lizard mode off is sent:
   - len=64
   - bytes start: 01 87 03 09 00 00
   - rc indicates success

5. DeviceStartInputReports starts real read loop.

6. First main input report:
   - len around 54
   - first byte 0x42
   - periodic rate roughly 250 reports/sec or ~4ms interval

7. Host feature reports are passed through:
   - preserve report ID 0x01 or 0x02
   - preserve command byte
   - no strip/prepend bug

8. SDL duplicate suppressed:
   - no same VID/PID device forwarded through sdl:// while native steam:// is active
   - no double input

9. Existing generic controllers still work through SDL provider.

10. k_EStreamControlRemoteHID retransmit remains disabled.

================================================================================
15. Non-goals / do not do
================================================================================

Do not:
- Keep trying to fix SC2 by only changing SDL GameController mappings.
- Claim native support if the device is still sdl:// and 48-byte synthetic.
- Send 48-byte IHS_HIDStateSDL as Triton.
- Treat USBPcap endpoint 0x83 as the Triton report type.
- Strip feature report IDs 0x01/0x02.
- Prepend duplicate feature report IDs.
- Hardcode one interface without enumeration logs.
- Forward SC2 simultaneously through steam:// and sdl://.
- Copy Linux GPL code directly into ihslib/ihsplay.
- Rely on retransmission for HID input snapshots.
- Add broad speculative changes without logs proving each stage.

================================================================================
16. Suggested implementation milestones
================================================================================

M0 — Audit and instrumentation
- Add logs to prove current provider path.
- Show current DeviceOpen is sdl:// and synthetic.
- Show SDL provider DeviceStartInputReports emits 48 bytes.
- Confirm duplicate risk.

M1 — Native provider skeleton
- Add ihslib-hid-steam target.
- Add steam.h public API.
- Implement provider enumeration and DeviceOpen metadata.
- No input yet.
- Acceptance: RemoteHID sees steam:// VID_28DE PID_1304.

M2 — Feature passthrough and lizard off
- Implement sendFeatureReport/getFeatureReport.
- Send local lizard-off on open.
- Refresh every 3000ms.
- Acceptance: logs show 01 87 03 09 00 00 rc success.

M3 — Raw input read loop
- Implement startInputReports read thread.
- Forward full reports only.
- Acceptance: first input len≈54 first=42, periodic rate logs.

M4 — Duplicate suppression
- Suppress SC2 from SDL fallback while native provider owns it.
- Acceptance: no sdl:// for VID_28DE PID_1304 during stream.

M5 — Host validation
- Capture RemoteHID traffic.
- Compare with reference captures:
  - device identity
  - feature report flow
  - input report length/type/rate
- Confirm Steam host classifies controller correctly.

M6 — Rumble/output reports
- Implement write passthrough.
- Use SDL upstream as reference for Triton haptic output report:
  - ID_OUT_REPORT_HAPTIC_RUMBLE = 0x80
  - 10-byte output report
  - resend every 40ms while active due to ~50ms hardware safety timeout
- This is not required for M1.

================================================================================
17. Files likely to change
================================================================================

ihslib:
- CMakeLists.txt
- src/hid/CMakeLists.txt
- src/hid/steam/CMakeLists.txt
- src/hid/steam/include/ihslib/hid/steam.h
- src/hid/steam/src/steam_hid_provider.c
- src/hid/steam/src/steam_hid_device.c
- src/hid/steam/src/steam_hid_backend.h
- src/hid/steam/src/steam_hid_backend_hidapi.c
- src/hid/steam/src/steam_triton_constants.h
- src/hid/steam/src/steam_triton_reports.h

ihsplay:
- CMakeLists.txt
- app/backend/input_manager.h
- app/backend/input_manager.c
- app/backend/stream/stream_manager.c
- possibly app/main.c for config/logging only

Docs:
- docs/steam-controller-2.md
  - update wording:
    - SDL3 path = fallback/compatibility
    - native steam:// provider = actual native path
    - include validation commands/log examples

================================================================================
18. What to return after implementation
================================================================================

Return:
1. Files changed.
2. Build command used.
3. Run command/env used.
4. Exact logs proving:
   - native enumeration
   - DeviceOpen steam://
   - lizard off
   - input len/first/rate
   - duplicate suppression
5. Any unresolved blocker:
   - backend cannot open interface
   - permissions issue
   - feature report rc failure
   - input read returns unexpected leading byte
6. Do not just say “implemented support”. Show evidence.

================================================================================
Final verdict
================================================================================

The current SDL3/sdl2-compat branch is a useful fallback and protocol research step, but it is not native SC2/Triton RemoteHID support.

The next iteration must implement ihslib-hid-steam as a raw HID provider, wire it before ihslib-hid-sdl, preserve feature reports, forward raw input reports, disable lizard mode locally, and suppress SDL duplicate input.

M1 success is:
  steam:// VID_28DE PID_1304 opens through RemoteHID
  lizard-off feature report succeeds
  raw input reports len≈54 first=42 flow to host
  no duplicate sdl:// SC2 forwarding
