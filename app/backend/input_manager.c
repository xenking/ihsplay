#include "logging.h"
#include "input_manager.h"

#include <assert.h>

#include "ihslib/hid/sdl.h"
#include "ihslib/hid/steam.h"

static void insert_controller(array_list_t *list, SDL_JoystickID id, SDL_GameController *controller);

static void remove_controller_at(array_list_t *list, size_t index);

static int controller_list_index(const array_list_t *list, SDL_JoystickID id);

static int js_count(void *context);

static int js_index(SDL_JoystickID instance_id, void *context);

static SDL_JoystickID js_instance_id(int index, void *context);

static SDL_GameController *js_controller(int index, void *context);

static int instance_id_compar(const void *id, const void *item);

static const IHS_HIDProviderSDLDeviceList hid_device_list = {
        .count = js_count,
        .index = js_index,
        .instanceId = js_instance_id,
        .controller = js_controller,
};

input_manager_t *input_manager_create() {
    input_manager_t *manager = calloc(1, sizeof(input_manager_t));
    array_list_init(&manager->controllers, sizeof(opened_controller_t), 8);
    array_list_init(&manager->native_ui_controllers, sizeof(opened_controller_t), 2);
    manager->steam_hid_provider = IHS_HIDProviderSteamCreate();
    manager->hid_provider = IHS_HIDProviderSDLCreateUnmanaged(&hid_device_list, manager);
    return manager;
}

void input_manager_destroy(input_manager_t *manager) {
    IHS_HIDProviderSDLDestroy(manager->hid_provider);
    IHS_HIDProviderSteamDestroy(manager->steam_hid_provider);
    for (int i = 0, j = array_list_size(&manager->controllers); i < j; i++) {
        opened_controller_t *controller = array_list_get(&manager->controllers, i);
        SDL_GameControllerClose(controller->controller);
    }
    for (int i = 0, j = array_list_size(&manager->native_ui_controllers); i < j; i++) {
        opened_controller_t *controller = array_list_get(&manager->native_ui_controllers, i);
        SDL_GameControllerClose(controller->controller);
    }
    array_list_deinit(&manager->native_ui_controllers);
    array_list_deinit(&manager->controllers);
    free(manager);
}

IHS_HIDProvider *input_manager_get_hid_provider(input_manager_t *manager) {
    return manager->hid_provider;
}

IHS_HIDProvider *input_manager_get_steam_hid_provider(input_manager_t *manager) {
    return manager->steam_hid_provider;
}

void input_manager_sdl_gamepad_added(input_manager_t *manager, int which) {
    SDL_GameController *controller = SDL_GameControllerOpen(which);
    if (controller == NULL) {
        commons_log_error("Input", "Failed to open gamepad #%d: %s", which, SDL_GetError());
        return;
    }
    SDL_Joystick *joystick = SDL_GameControllerGetJoystick(controller);
    SDL_JoystickID id = SDL_JoystickInstanceID(joystick);
    uint16_t vendor = SDL_JoystickGetVendor(joystick);
    uint16_t product = SDL_JoystickGetProduct(joystick);
    if (IHS_HIDProviderSteamSuppressesSDLDevice(vendor, product)) {
        commons_log_info("Input",
                         "suppressing SDL HID duplicate for native Steam HID, keeping SDL controller for UI/overlay vid=%04x pid=%04x instance_id=%d path=%s",
                         vendor, product, id,
                         SDL_GameControllerPath(controller) != NULL ? SDL_GameControllerPath(controller) : "(null)");
        insert_controller(&manager->native_ui_controllers, id, controller);
        return;
    }
    insert_controller(&manager->controllers, id, controller);
    commons_log_info("Input",
                     "Gamepad index=%d instance=%d name=%s controller=%s type=%d vendor=0x%04x product=0x%04x path=%s added",
                     which, id,
                     SDL_JoystickName(joystick) != NULL ? SDL_JoystickName(joystick) : "(null)",
                     SDL_GameControllerName(controller) != NULL ? SDL_GameControllerName(controller) : "(null)",
                     SDL_GameControllerGetType(controller),
                     SDL_JoystickGetVendor(joystick),
                     SDL_JoystickGetProduct(joystick),
                     SDL_GameControllerPath(controller) != NULL ? SDL_GameControllerPath(controller) : "(null)");
}

void input_manager_sdl_gamepad_removed(input_manager_t *manager, SDL_JoystickID which) {
    commons_log_info("Input", "Removing gamepad, instance_id: #%d.", which);
    int index = controller_list_index(&manager->controllers, which);
    if (index >= 0) {
        opened_controller_t *controller = array_list_get(&manager->controllers, index);
        SDL_GameControllerClose(controller->controller);
        remove_controller_at(&manager->controllers, index);
        commons_log_info("Input", "Gamepad #%d removed.", which);
        return;
    }
    index = controller_list_index(&manager->native_ui_controllers, which);
    if (index >= 0) {
        opened_controller_t *controller = array_list_get(&manager->native_ui_controllers, index);
        SDL_GameControllerClose(controller->controller);
        remove_controller_at(&manager->native_ui_controllers, index);
        commons_log_info("Input", "Native Steam HID UI controller #%d removed.", which);
        return;
    }
    commons_log_info("Input", "Gamepad #%d was not tracked.", which);
}

size_t input_manager_sdl_gamepad_count(const input_manager_t *manager) {
    return array_list_size(&manager->controllers);
}

size_t input_manager_gamepad_count(const input_manager_t *manager) {
    return input_manager_sdl_gamepad_count(manager) +
           IHS_HIDProviderSteamConnectedCount(manager->steam_hid_provider);
}

void input_manager_ignore_next_mouse_movement(input_manager_t *manager) {
    manager->ignore_next_mouse_movement = true;
}

bool input_manager_get_and_reset_mouse_movement(input_manager_t *manager) {
    bool ignore = manager->ignore_next_mouse_movement;
    manager->ignore_next_mouse_movement = false;
    return ignore;
}

static void insert_controller(array_list_t *list, SDL_JoystickID id, SDL_GameController *controller) {
    int insert_after;
    for (insert_after = (int) (array_list_size(list) - 1); insert_after >= 0; insert_after--) {
        opened_controller_t *item = array_list_get(list, insert_after);
        if (id >= item->id) {
            break;
        }
    }
    opened_controller_t *new_item = array_list_add(list, insert_after + 1);
    new_item->id = id;
    new_item->controller = controller;
}

static void remove_controller_at(array_list_t *list, size_t index) {
    array_list_remove(list, (int) index);
}

static int controller_list_index(const array_list_t *list, SDL_JoystickID id) {
    return array_list_bsearch(list, &id, instance_id_compar);
}

static int js_count(void *context) {
    input_manager_t *manager = context;
    return (int) array_list_size(&manager->controllers);
}

static int js_index(SDL_JoystickID instance_id, void *context) {
    input_manager_t *manager = context;
    for (int i = 0, j = array_list_size(&manager->controllers); i < j; i++) {
        opened_controller_t *item = array_list_get(&manager->controllers, i);
        if (item->id == instance_id) {
            return i;
        }
    }
    return -1;
}

static SDL_JoystickID js_instance_id(int index, void *context) {
    input_manager_t *manager = context;
    opened_controller_t *item = array_list_get(&manager->controllers, index);
    if (item == NULL) {
        return -1;
    }
    return item->id;
}

static SDL_GameController *js_controller(int index, void *context) {
    input_manager_t *manager = context;
    opened_controller_t *item = array_list_get(&manager->controllers, index);
    if (item == NULL) {
        return NULL;
    }
    return item->controller;
}

static int instance_id_compar(const void *id, const void *item) {
    return *((SDL_JoystickID *) id) - ((const opened_controller_t *) item)->id;
}
