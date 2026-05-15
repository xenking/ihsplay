#include <stdlib.h>
#include <assert.h>
#include <unistd.h>

#include "app.h"
#include "ui/app_ui.h"
#include "backend/host_manager.h"
#include "backend/stream_manager.h"
#include "backend/input_manager.h"
#include "util/client_info.h"

static bool debug_autostart_enabled();

app_t *app_create(app_settings_t *settings, void *disp) {
    assert(settings != NULL);
    assert(disp != NULL);
    app_t *app = calloc(1, sizeof(app_t));
    app->settings = settings;
    app->main_thread_id = SDL_ThreadID();
    app->running = true;
    app->debug_autostart_stream = debug_autostart_enabled();
    bool client_info_loaded = client_info_load(&app->client_info);
    assert(client_info_loaded);
    app->input_manager = input_manager_create();
    app->host_manager = host_manager_create(app);
    app->stream_manager = stream_manager_create(app);
    app->ui = app_ui_create(app, (lv_disp_t *) disp);
    app_ui_created(app->ui);
    return app;
}

static bool debug_autostart_enabled() {
    const char *env = SDL_getenv("IHSPLAY_AUTOSTART_STREAM");
    if (env != NULL && env[0] != '\0' && SDL_strcasecmp(env, "0") != 0 &&
        SDL_strcasecmp(env, "false") != 0 && SDL_strcasecmp(env, "no") != 0) {
        return true;
    }
    return access("/tmp/ihsplay-autostart", F_OK) == 0;
}

void app_destroy(app_t *app) {
    app_ui_destroy(app->ui);
    stream_manager_destroy(app->stream_manager);
    host_manager_destroy(app->host_manager);
    input_manager_destroy(app->input_manager);
    client_info_clear(&app->client_info);
    free(app);
}

void app_quit(app_t *app) {
    stream_manager_stop_active(app->stream_manager);
    app->running = false;
}

void app_assert_main_thread(app_t *app) {
    assert(app->main_thread_id == SDL_ThreadID());
}
