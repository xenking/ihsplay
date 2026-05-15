#include <SDL.h>
#include <lvgl.h>
#include <string.h>

#include "app.h"
#include "config.h"

#include "ui/app_ui.h"

#include "lvgl/display.h"
#include "lvgl/ext/lv_dir_focus.h"

#include "ss4s.h"

#include "backend/host_manager.h"
#include "backend/stream_manager.h"
#include "backend/input_manager.h"

#include "logging.h"
#include "logging_ext_ss4s.h"
#include "logging_ext_sdl.h"
#include "logging_ext_lvgl.h"
#include "os_info.h"

#if IHSPLAY_FEATURE_LIBCEC

#include "cec_sdl.h"

#endif

static void process_events();

static void logging_init();

static app_t *app = NULL;

static bool use_windowed();

static void configure_sdl_hints();

static void resolve_display_size(int display_index, int *width, int *height);

static void debug_log_sdl_event(const SDL_Event *event, bool intercept_by_stream);

static const char *debug_sdl_event_name(Uint32 type);

static const char *debug_sdl_button_name(Uint8 button);

static const char *debug_sdl_axis_name(Uint8 axis);

int main(int argc, char *argv[]) {
    logging_init();
    configure_sdl_hints();
    app_preinit(argc, argv);
    SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER | SDL_INIT_HAPTIC);

    SDL_version compiled_version, runtime_version;
    SDL_VERSION(&compiled_version);
    SDL_GetVersion(&runtime_version);
    commons_log_info("SDL", "Compiled with SDL %d.%d.%d, running with SDL %d.%d.%d, SDL3_VERSION=%s",
                     compiled_version.major, compiled_version.minor, compiled_version.patch,
                     runtime_version.major, runtime_version.minor, runtime_version.patch,
                     SDL_GetHint("SDL3_VERSION") != NULL ? SDL_GetHint("SDL3_VERSION") : "none");

    os_info_t os_info;
    if (os_info_get(&os_info) == 0) {
        char *str = os_info_str(&os_info);
        commons_log_info("APP", "System: %s", str);
        free(str);
    }

    app_settings_t settings;
    app_settings_init(&settings, &os_info);

    SS4S_Config ss4s_config = {
            .audioDriver = settings.audio_driver,
            .videoDriver = settings.video_driver,
            .loggingFunction = commons_ss4s_logf,
    };
    SS4S_Init(argc, argv, &ss4s_config);
    IHS_Init();
    SDL_RegisterEvents((APP_EVENT_LAST - APP_EVENT_BEGIN) + 1);
    lv_init();
    lv_dir_focus_register();

    int w = 1920, h = 1080;
    resolve_display_size(0, &w, &h);
    Uint32 fullscreen_flag;
#ifdef TARGET_WEBOS
    /*
     * webOS TV composites native app graphics at app resolution (normally
     * 1920x1080) and scales that surface to the panel. Exclusive fullscreen can
     * leave the app/video in the top-left with black around it on some TVs.
     */
    fullscreen_flag = SDL_WINDOW_FULLSCREEN_DESKTOP;
#elif IHSPLAY_FEATURE_FORCE_FULLSCREEN
    fullscreen_flag = SDL_WINDOW_FULLSCREEN_DESKTOP;
#else
    bool windowed = use_windowed();
    if (windowed) {
        w = 1920;
        h = 1080;
        fullscreen_flag = SDL_WINDOW_RESIZABLE;
    } else {
        fullscreen_flag = SDL_WINDOW_FULLSCREEN_DESKTOP;
    }
#endif
    SDL_Window *window = SDL_CreateWindow("IHSplay", SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED, w, h,
                                          SDL_WINDOW_ALLOW_HIGHDPI | fullscreen_flag);
    if (window == NULL) {
        commons_log_warn("SDL", "CreateWindow failed with flags=0x%x size=%dx%d: %s", fullscreen_flag, w, h,
                         SDL_GetError());
#ifdef TARGET_WEBOS
        fullscreen_flag = SDL_WINDOW_FULLSCREEN;
        window = SDL_CreateWindow("IHSplay", SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED, w, h,
                                  SDL_WINDOW_ALLOW_HIGHDPI | fullscreen_flag);
#endif
    }
    if (window == NULL) {
        commons_log_fatal("SDL", "CreateWindow failed: %s", SDL_GetError());
        return 1;
    }
    SDL_SetWindowFullscreen(window, fullscreen_flag);
    int actual_w = 0, actual_h = 0;
    SDL_GetWindowSize(window, &actual_w, &actual_h);
    commons_log_info("SDL", "Window requested=%dx%d actual=%dx%d flags=0x%x", w, h, actual_w, actual_h,
                     SDL_GetWindowFlags(window));
    SS4S_PostInit(argc, argv);

    lv_disp_t *disp = app_lv_disp_init(window);
    lv_disp_set_default(disp);

    app = app_create(&settings, disp);
    app->os_info = os_info;

#if IHSPLAY_FEATURE_LIBCEC
    cec_sdl_ctx_t cec;
    cec_sdl_init(&cec, "IHSplay");
#endif

    while (app->running) {
        process_events();
        uint32_t next_delay = lv_task_handler();
        SDL_Delay(stream_manager_is_active(app->stream_manager) ? 1 : next_delay);
    }
    // Drain remaining events
    process_events();

#if IHSPLAY_FEATURE_LIBCEC
    cec_sdl_deinit(&cec);
#endif

    app_destroy(app);

    app_lv_disp_deinit(disp);

    app_settings_deinit(&settings);

    SDL_DestroyWindow(window);
    IHS_Quit();

    SS4S_Quit();

    SDL_Quit();
    commons_logging_deinit();
    os_info_clear(&os_info);
    return 0;
}

static void process_events() {
    SDL_Event event;
    while (SDL_PollEvent(&event)) {
        switch (event.type) {
            case SDL_KEYUP:
            case SDL_KEYDOWN:
            case SDL_MOUSEMOTION:
            case SDL_MOUSEBUTTONDOWN:
            case SDL_MOUSEBUTTONUP:
            case SDL_MOUSEWHEEL:
            case SDL_CONTROLLERAXISMOTION:
            case SDL_CONTROLLERBUTTONDOWN:
            case SDL_CONTROLLERBUTTONUP:
            case SDL_CONTROLLERDEVICEADDED:
            case SDL_CONTROLLERDEVICEREMOVED:
            case SDL_CONTROLLERDEVICEREMAPPED:
            case SDL_CONTROLLERSENSORUPDATE: {
                bool intercept_by_stream = stream_manager_intercept_event(app->stream_manager, &event);
                debug_log_sdl_event(&event, intercept_by_stream);
                if (!intercept_by_stream) {
                    app_sdl_input_event(app, &event);
                }
                stream_manager_handle_event(app->stream_manager, &event);
                break;
            }
            case SDL_APP_WILLENTERBACKGROUND: {
#if IHSPLAY_FEATURE_FORCE_FULLSCREEN
                stream_manager_stop_active(app->stream_manager);
#endif
                break;
            }
            case SDL_APP_DIDENTERFOREGROUND: {
                lv_obj_invalidate(lv_scr_act());
                break;
            }
            case SDL_WINDOWEVENT: {
                switch (event.window.event) {
                    case SDL_WINDOWEVENT_RESIZED:
                    case SDL_WINDOWEVENT_SIZE_CHANGED:
                        commons_log_info("SDL", "Window resized to %dx%d", event.window.data1, event.window.data2);
                        app_ui_resized(app->ui, event.window.data1, event.window.data2);
                        break;
                    default:
                        break;
                }
                break;
            }
            case SDL_QUIT: {
                app_quit(app);
                break;
            }
            case APP_RUN_ON_MAIN: {
                void (*action)(app_t *, void *) = event.user.data1;
                void *data = event.user.data2;
                action(app, data);
                break;
            }
            default: {
                if (event.type > APP_UI_EVENT_BEGIN && event.type < APP_UI_EVENT_LAST) {
                    app_ui_event_data_t data = {.data1 = event.user.data1, .data2 = event.user.data2};
                    if (!app_ui_dispatch_event(app->ui, event.type, &data)) {
                        commons_log_debug("UI", "Unhandled UI event 0x%x", event.type);
                    }
                }
                break;
            }
        }
    }
}

static void logging_init() {
    commons_logging_init("ihsplay");
    lv_log_register_print_cb(commons_lv_log);
    SDL_LogSetAllPriority(SDL_LOG_PRIORITY_VERBOSE);
    SDL_LogSetOutputFunction(commons_sdl_log, NULL);
}

static bool use_windowed() {
    const char *v = SDL_getenv("IHSPLAY_WINDOWED");
    if (v == NULL) {
        return false;
    }
    return strcmp(v, "1") == 0 || strcmp(v, "true") == 0;
}

void app_ihs_log(IHS_LogLevel level, const char *tag, const char *message) {
    char app_tag[32] = "IHS.";
    strncpy(app_tag + 4, tag, 28);
    commons_log_printf((commons_log_level) level, app_tag, "%s", message);
}
#ifndef SDL_HINT_JOYSTICK_HIDAPI
#define SDL_HINT_JOYSTICK_HIDAPI "SDL_JOYSTICK_HIDAPI"
#endif

#ifndef SDL_HINT_JOYSTICK_HIDAPI_STEAM
#define SDL_HINT_JOYSTICK_HIDAPI_STEAM "SDL_JOYSTICK_HIDAPI_STEAM"
#endif

#ifndef SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS
#define SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"
#endif

static void configure_sdl_hints() {
    // Steam Controller 2 (Triton) support is provided by SDL3 HIDAPI when
    // running through sdl2-compat. Keep these hints explicit so the controller
    // is opened as an SDL game controller instead of lizard-mode mouse/keyboard.
    SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI, "1");
    SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI_STEAM, "1");
    SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
}

static void resolve_display_size(int display_index, int *width, int *height) {
    SDL_DisplayMode mode;
    if (SDL_GetCurrentDisplayMode(display_index, &mode) == 0 && mode.w > 0 && mode.h > 0) {
        *width = mode.w;
        *height = mode.h;
        commons_log_info("SDL", "Current display mode %dx%d@%d", mode.w, mode.h, mode.refresh_rate);
        return;
    }
    if (SDL_GetDesktopDisplayMode(display_index, &mode) == 0 && mode.w > 0 && mode.h > 0) {
        *width = mode.w;
        *height = mode.h;
        commons_log_info("SDL", "Desktop display mode %dx%d@%d", mode.w, mode.h, mode.refresh_rate);
        return;
    }
    SDL_Rect bounds;
    if (SDL_GetDisplayBounds(display_index, &bounds) == 0 && bounds.w > 0 && bounds.h > 0) {
        *width = bounds.w;
        *height = bounds.h;
        commons_log_info("SDL", "Display bounds %dx%d", bounds.w, bounds.h);
        return;
    }
    commons_log_warn("SDL", "Failed to resolve display size, using fallback %dx%d", *width, *height);
}

static void debug_log_sdl_event(const SDL_Event *event, bool intercept_by_stream) {
    static Uint32 last_axis_log = 0;
    static Uint32 last_sensor_log = 0;
    static Uint32 last_mouse_motion_log = 0;
    Uint32 now = SDL_GetTicks();

    switch (event->type) {
        case SDL_CONTROLLERAXISMOTION:
            if (SDL_abs(event->caxis.value) < 8000) {
                return;
            }
            if (now - last_axis_log < 250) {
                return;
            }
            last_axis_log = now;
            commons_log_info("SDL.Event",
                             "%s which=%d axis=%u(%s) value=%d intercept=%d active=%d",
                             debug_sdl_event_name(event->type), event->caxis.which, event->caxis.axis,
                             debug_sdl_axis_name(event->caxis.axis), event->caxis.value, intercept_by_stream,
                             stream_manager_is_active(app->stream_manager));
            return;
        case SDL_CONTROLLERSENSORUPDATE:
            if (!stream_manager_is_active(app->stream_manager)) {
                return;
            }
            if (now - last_sensor_log < 500) {
                return;
            }
            last_sensor_log = now;
            commons_log_debug("SDL.Event",
                              "%s which=%d sensor=%d data=%.03f,%.03f,%.03f intercept=%d active=%d",
                              debug_sdl_event_name(event->type), event->csensor.which, event->csensor.sensor,
                              event->csensor.data[0], event->csensor.data[1], event->csensor.data[2],
                              intercept_by_stream, stream_manager_is_active(app->stream_manager));
            return;
        case SDL_MOUSEMOTION:
            if (now - last_mouse_motion_log < 500) {
                return;
            }
            last_mouse_motion_log = now;
            commons_log_debug("SDL.Event",
                              "%s x=%d y=%d xrel=%d yrel=%d intercept=%d active=%d",
                              debug_sdl_event_name(event->type), event->motion.x, event->motion.y,
                              event->motion.xrel, event->motion.yrel, intercept_by_stream,
                              stream_manager_is_active(app->stream_manager));
            return;
        case SDL_CONTROLLERBUTTONDOWN:
        case SDL_CONTROLLERBUTTONUP:
            commons_log_info("SDL.Event",
                             "%s which=%d button=%u(%s) state=%u intercept=%d active=%d",
                             debug_sdl_event_name(event->type), event->cbutton.which, event->cbutton.button,
                             debug_sdl_button_name(event->cbutton.button), event->cbutton.state, intercept_by_stream,
                             stream_manager_is_active(app->stream_manager));
            return;
        case SDL_CONTROLLERDEVICEADDED:
        case SDL_CONTROLLERDEVICEREMOVED:
        case SDL_CONTROLLERDEVICEREMAPPED:
            commons_log_info("SDL.Event", "%s which=%d intercept=%d active=%d",
                             debug_sdl_event_name(event->type), event->cdevice.which, intercept_by_stream,
                             stream_manager_is_active(app->stream_manager));
            return;
        case SDL_KEYDOWN:
        case SDL_KEYUP:
            commons_log_info("SDL.Event", "%s scancode=%d sym=%d state=%u repeat=%u intercept=%d active=%d",
                             debug_sdl_event_name(event->type), event->key.keysym.scancode, event->key.keysym.sym,
                             event->key.state, event->key.repeat, intercept_by_stream,
                             stream_manager_is_active(app->stream_manager));
            return;
        case SDL_MOUSEBUTTONDOWN:
        case SDL_MOUSEBUTTONUP:
            commons_log_info("SDL.Event", "%s button=%u state=%u x=%d y=%d intercept=%d active=%d",
                             debug_sdl_event_name(event->type), event->button.button, event->button.state,
                             event->button.x, event->button.y, intercept_by_stream,
                             stream_manager_is_active(app->stream_manager));
            return;
        case SDL_MOUSEWHEEL:
            commons_log_info("SDL.Event", "%s x=%d y=%d direction=%u intercept=%d active=%d",
                             debug_sdl_event_name(event->type), event->wheel.x, event->wheel.y,
                             event->wheel.direction, intercept_by_stream,
                             stream_manager_is_active(app->stream_manager));
            return;
    }
}

static const char *debug_sdl_button_name(Uint8 button) {
    const char *name = SDL_GameControllerGetStringForButton((SDL_GameControllerButton) button);
    return name != NULL ? name : "?";
}

static const char *debug_sdl_axis_name(Uint8 axis) {
    const char *name = SDL_GameControllerGetStringForAxis((SDL_GameControllerAxis) axis);
    return name != NULL ? name : "?";
}

static const char *debug_sdl_event_name(Uint32 type) {
    switch (type) {
        case SDL_KEYUP:
            return "KEYUP";
        case SDL_KEYDOWN:
            return "KEYDOWN";
        case SDL_MOUSEMOTION:
            return "MOUSEMOTION";
        case SDL_MOUSEBUTTONDOWN:
            return "MOUSEBUTTONDOWN";
        case SDL_MOUSEBUTTONUP:
            return "MOUSEBUTTONUP";
        case SDL_MOUSEWHEEL:
            return "MOUSEWHEEL";
        case SDL_CONTROLLERAXISMOTION:
            return "CONTROLLERAXISMOTION";
        case SDL_CONTROLLERBUTTONDOWN:
            return "CONTROLLERBUTTONDOWN";
        case SDL_CONTROLLERBUTTONUP:
            return "CONTROLLERBUTTONUP";
        case SDL_CONTROLLERDEVICEADDED:
            return "CONTROLLERDEVICEADDED";
        case SDL_CONTROLLERDEVICEREMOVED:
            return "CONTROLLERDEVICEREMOVED";
        case SDL_CONTROLLERDEVICEREMAPPED:
            return "CONTROLLERDEVICEREMAPPED";
        case SDL_CONTROLLERSENSORUPDATE:
            return "CONTROLLERSENSORUPDATE";
    }
    return "UNKNOWN";
}
