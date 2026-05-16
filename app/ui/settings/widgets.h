#pragma once

#include <lvgl.h>
#include <stdbool.h>

lv_obj_t *settings_select_create(lv_obj_t *parent, const char *name, const char *options);

lv_obj_t *settings_toggle_create(lv_obj_t *parent, const char *name, bool checked);
