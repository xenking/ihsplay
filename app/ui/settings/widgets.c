#include "widgets.h"

lv_obj_t *settings_select_create(lv_obj_t *parent, const char *name, const char *options) {
    lv_obj_t *item = lv_obj_create(parent);
    lv_obj_remove_style_all(item);
    lv_obj_set_width(item, LV_PCT(100));
    lv_obj_set_height(item, LV_SIZE_CONTENT);
    lv_obj_clear_flag(item, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_layout(item, LV_LAYOUT_FLEX);
    lv_obj_set_flex_flow(item, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(item, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_ver(item, LV_DPX(4), 0);

    lv_obj_t *dropdown = lv_dropdown_create(item);
    if (options != NULL) {
        lv_dropdown_set_options(dropdown, options);
    }
    lv_obj_set_width(dropdown, LV_PCT(45));

    lv_obj_t *label = lv_label_create(item);
    lv_label_set_text(label, name);
    lv_obj_move_to_index(label, 0);

    return item;
}

lv_obj_t *settings_toggle_create(lv_obj_t *parent, const char *name, bool checked) {
    lv_obj_t *item = lv_obj_create(parent);
    lv_obj_remove_style_all(item);
    lv_obj_set_width(item, LV_PCT(100));
    lv_obj_set_height(item, LV_SIZE_CONTENT);
    lv_obj_clear_flag(item, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_layout(item, LV_LAYOUT_FLEX);
    lv_obj_set_flex_flow(item, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(item, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_ver(item, LV_DPX(4), 0);

    lv_obj_t *sw = lv_checkbox_create(item);
    lv_checkbox_set_text(sw, "");
    if (checked) {
        lv_obj_add_state(sw, LV_STATE_CHECKED);
    }

    lv_obj_t *label = lv_label_create(item);
    lv_label_set_text(label, name);
    lv_obj_move_to_index(label, 0);

    return item;
}
