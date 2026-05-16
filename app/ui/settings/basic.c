#include "app.h"
#include "basic.h"
#include "widgets.h"

#include "config.h"
#include "ui/app_ui.h"

typedef struct basic_fragment {
    lv_fragment_t base;
    app_t *app;
} basic_fragment;

static void resolution_changed(lv_event_t *e);

static void framerate_changed(lv_event_t *e);

static void bitrate_changed(lv_event_t *e);

static void hdr_changed(lv_event_t *e);

static void constructor(lv_fragment_t *self, void *arg) {
    basic_fragment *fragment = (basic_fragment *) self;
    fragment->app = ((app_ui_fragment_args_t *) arg)->app;
}

static void destructor(lv_fragment_t *self) {

}

static lv_obj_t *create_obj(lv_fragment_t *self, lv_obj_t *container) {
    basic_fragment *fragment = (basic_fragment *) self;
    lv_obj_t *list = lv_obj_create(container);
    lv_obj_remove_style_all(list);
    lv_obj_set_size(list, LV_PCT(100), LV_PCT(100));
    lv_obj_set_layout(list, LV_LAYOUT_FLEX);
    lv_obj_set_flex_flow(list, LV_FLEX_FLOW_ROW_WRAP);
    lv_obj_set_style_pad_ver(list, LV_DPX(15), 0);
    lv_obj_set_style_pad_hor(list, LV_DPX(20), 0);
    lv_obj_set_style_pad_gap(list, LV_DPX(10), 0);

    lv_obj_t *resolution = settings_select_create(list, "Resolution", "3840x2160 (4K)\n2560x1440\n1920x1080");
    lv_obj_add_event_cb(lv_obj_get_child(resolution, 1), resolution_changed, LV_EVENT_VALUE_CHANGED, fragment->app);
    if (fragment->app->settings->stream_width == 2560) {
        lv_dropdown_set_selected(lv_obj_get_child(resolution, 1), 1);
    } else if (fragment->app->settings->stream_width == 1920) {
        lv_dropdown_set_selected(lv_obj_get_child(resolution, 1), 2);
    }

    lv_obj_t *framerate = settings_select_create(list, "Framerate", "30 FPS\n60 FPS\n80 FPS\n90 FPS\n100 FPS\n120 FPS");
    lv_obj_add_event_cb(lv_obj_get_child(framerate, 1), framerate_changed, LV_EVENT_VALUE_CHANGED, fragment->app);
    if (fragment->app->settings->stream_framerate == 30) {
        lv_dropdown_set_selected(lv_obj_get_child(framerate, 1), 0);
    } else if (fragment->app->settings->stream_framerate == 80) {
        lv_dropdown_set_selected(lv_obj_get_child(framerate, 1), 2);
    } else if (fragment->app->settings->stream_framerate == 90) {
        lv_dropdown_set_selected(lv_obj_get_child(framerate, 1), 3);
    } else if (fragment->app->settings->stream_framerate == 100) {
        lv_dropdown_set_selected(lv_obj_get_child(framerate, 1), 4);
    } else if (fragment->app->settings->stream_framerate == 120) {
        lv_dropdown_set_selected(lv_obj_get_child(framerate, 1), 5);
    } else {
        lv_dropdown_set_selected(lv_obj_get_child(framerate, 1), 1);
    }

    lv_obj_t *bitrate = settings_select_create(list, "Bitrate",
                                               "200 Mbps\n150 Mbps\n120 Mbps\n100 Mbps\n80 Mbps\n60 Mbps\n45 Mbps\n30 Mbps");
    lv_obj_add_event_cb(lv_obj_get_child(bitrate, 1), bitrate_changed, LV_EVENT_VALUE_CHANGED, fragment->app);
    if (fragment->app->settings->stream_bitrate_kbps == 200000) {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 0);
    } else if (fragment->app->settings->stream_bitrate_kbps == 150000) {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 1);
    } else if (fragment->app->settings->stream_bitrate_kbps == 120000) {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 2);
    } else if (fragment->app->settings->stream_bitrate_kbps == 100000) {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 3);
    } else if (fragment->app->settings->stream_bitrate_kbps == 80000) {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 4);
    } else if (fragment->app->settings->stream_bitrate_kbps == 60000) {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 5);
    } else if (fragment->app->settings->stream_bitrate_kbps == 45000) {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 6);
    } else {
        lv_dropdown_set_selected(lv_obj_get_child(bitrate, 1), 7);
    }

    lv_obj_t *hdr = settings_toggle_create(list, "HDR10 / HEVC Main10 request", fragment->app->settings->stream_hdr);
    lv_obj_add_event_cb(lv_obj_get_child(hdr, 1), hdr_changed, LV_EVENT_VALUE_CHANGED, fragment->app);

    settings_select_create(list, "Audio Backend", "Auto");
    settings_select_create(list, "Video Decoder", "Auto");
    return list;
}

static void resolution_changed(lv_event_t *e) {
    app_t *app = lv_event_get_user_data(e);
    switch (lv_dropdown_get_selected(lv_event_get_target(e))) {
        case 0:
            app->settings->stream_width = 3840;
            app->settings->stream_height = 2160;
            break;
        case 1:
            app->settings->stream_width = 2560;
            app->settings->stream_height = 1440;
            break;
        default:
            app->settings->stream_width = 1920;
            app->settings->stream_height = 1080;
            break;
    }
}

static void framerate_changed(lv_event_t *e) {
    app_t *app = lv_event_get_user_data(e);
    switch (lv_dropdown_get_selected(lv_event_get_target(e))) {
        case 0:
            app->settings->stream_framerate = 30;
            break;
        case 1:
            app->settings->stream_framerate = 60;
            break;
        case 2:
            app->settings->stream_framerate = 80;
            break;
        case 3:
            app->settings->stream_framerate = 90;
            break;
        case 4:
            app->settings->stream_framerate = 100;
            break;
        case 5:
            app->settings->stream_framerate = 120;
            break;
        default:
            app->settings->stream_framerate = 60;
            break;
    }
}

static void bitrate_changed(lv_event_t *e) {
    app_t *app = lv_event_get_user_data(e);
    switch (lv_dropdown_get_selected(lv_event_get_target(e))) {
        case 0:
            app->settings->stream_bitrate_kbps = 200000;
            break;
        case 1:
            app->settings->stream_bitrate_kbps = 150000;
            break;
        case 2:
            app->settings->stream_bitrate_kbps = 120000;
            break;
        case 3:
            app->settings->stream_bitrate_kbps = 100000;
            break;
        case 4:
            app->settings->stream_bitrate_kbps = 80000;
            break;
        case 5:
            app->settings->stream_bitrate_kbps = 60000;
            break;
        case 6:
            app->settings->stream_bitrate_kbps = 45000;
            break;
        case 7:
            app->settings->stream_bitrate_kbps = 30000;
            break;
        default:
            app->settings->stream_bitrate_kbps = 30000;
            break;
    }
}

static void hdr_changed(lv_event_t *e) {
    app_t *app = lv_event_get_user_data(e);
    app->settings->stream_hdr = lv_obj_has_state(lv_event_get_target(e), LV_STATE_CHECKED);
}

static void obj_created(lv_fragment_t *self, lv_obj_t *obj) {

}

static void obj_will_delete(lv_fragment_t *self, lv_obj_t *obj) {

}

static void obj_deleted(lv_fragment_t *self, lv_obj_t *obj) {

}

const lv_fragment_class_t settings_basic_fragment_class = {
        .constructor_cb = constructor,
        .destructor_cb = destructor,
        .create_obj_cb = create_obj,
        .obj_created_cb = obj_created,
        .obj_will_delete_cb = obj_will_delete,
        .obj_deleted_cb = obj_deleted,
        .instance_size = sizeof(basic_fragment),
};
