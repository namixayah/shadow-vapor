/* Passes text between apps and an input method such as fcitx5, for typing Japanese and the like. */
#include <stdlib.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_input_method_v2.h>
#include <wlr/types/wlr_keyboard.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_seat.h>
#include <wlr/types/wlr_text_input_v3.h>
#include <wlr/types/wlr_virtual_keyboard_v1.h>
#include <wlr/version.h>

#include "vapor.h"

/* wlroots 0.20 renamed these. Ubuntu 26.04 has 0.19, Omarchy has 0.20. */
#if WLR_VERSION_MINOR >= 20
#define NEW_TEXT_INPUT new_text_input
#define NEW_INPUT_METHOD new_input_method
#else
#define NEW_TEXT_INPUT text_input
#define NEW_INPUT_METHOD input_method
#endif

static struct {
    struct server *server;
    struct wlr_input_method_v2 *method;
    struct wlr_surface *focused;
    struct wl_list inputs;
    struct wl_listener new_input, new_method;
    struct wl_listener commit, new_popup, grab, grab_destroy, destroy;
} self;

struct input {
    struct wl_list link;
    struct wlr_text_input_v3 *text;
    struct wl_listener enable, commit, disable, destroy;
};

struct ime_popup {
    struct wlr_scene_tree *tree;
    struct wl_listener commit, destroy;
};

static struct input *active_input(void) {
    struct input *input;
    wl_list_for_each(input, &self.inputs, link) {
        if (input->text->focused_surface && input->text->current_enabled) {
            return input;
        }
    }
    return NULL;
}

static void send_to_method(const struct input *input) {
    const struct wlr_text_input_v3 *text = input->text;
    if (text->active_features & WLR_TEXT_INPUT_V3_FEATURE_SURROUNDING_TEXT) {
        wlr_input_method_v2_send_surrounding_text(self.method, text->current.surrounding.text,
                                                  text->current.surrounding.cursor,
                                                  text->current.surrounding.anchor);
    }
    wlr_input_method_v2_send_text_change_cause(self.method, text->current.text_change_cause);
    if (text->active_features & WLR_TEXT_INPUT_V3_FEATURE_CONTENT_TYPE) {
        wlr_input_method_v2_send_content_type(self.method, text->current.content_type.hint,
                                              text->current.content_type.purpose);
    }
    wlr_input_method_v2_send_done(self.method);
}

static void handle_enable(struct wl_listener *listener, void *data) {
    struct input *input = wl_container_of(listener, input, enable);
    if (self.method) {
        wlr_input_method_v2_send_activate(self.method);
        send_to_method(input);
    }
}

static void handle_input_commit(struct wl_listener *listener, void *data) {
    struct input *input = wl_container_of(listener, input, commit);
    if (self.method && input->text->current_enabled) {
        send_to_method(input);
    }
}

static void stop_method(void) {
    if (self.method && self.method->active) {
        wlr_input_method_v2_send_deactivate(self.method);
        wlr_input_method_v2_send_done(self.method);
    }
}

static void handle_disable(struct wl_listener *listener, void *data) { stop_method(); }

static void handle_input_destroy(struct wl_listener *listener, void *data) {
    struct input *input = wl_container_of(listener, input, destroy);
    if (input->text->current_enabled) {
        stop_method();
    }
    wl_list_remove(&input->link);
    wl_list_remove(&input->enable.link);
    wl_list_remove(&input->commit.link);
    wl_list_remove(&input->disable.link);
    wl_list_remove(&input->destroy.link);
    free(input);
}

static bool same_client(const struct wlr_text_input_v3 *text, const struct wlr_surface *surface) {
    return wl_resource_get_client(text->resource) == wl_resource_get_client(surface->resource);
}

void ime_focus(struct wlr_surface *surface) {
    if (self.focused == surface) {
        return;
    }
    self.focused = surface;
    struct input *input;
    wl_list_for_each(input, &self.inputs, link) {
        if (input->text->focused_surface) {
            if (input->text->current_enabled) {
                stop_method();
            }
            wlr_text_input_v3_send_leave(input->text);
        }
        if (surface && self.method && same_client(input->text, surface)) {
            wlr_text_input_v3_send_enter(input->text, surface);
        }
    }
}

static void handle_new_input(struct wl_listener *listener, void *data) {
    struct input *input = calloc(1, sizeof(*input));
    input->text = data;
    wl_list_insert(&self.inputs, &input->link);
    listen_to(&input->text->events.enable, &input->enable, handle_enable);
    listen_to(&input->text->events.commit, &input->commit, handle_input_commit);
    listen_to(&input->text->events.disable, &input->disable, handle_disable);
    listen_to(&input->text->events.destroy, &input->destroy, handle_input_destroy);
    if (self.focused && self.method && same_client(input->text, self.focused)) {
        wlr_text_input_v3_send_enter(input->text, self.focused);
    }
}

static void handle_method_commit(struct wl_listener *listener, void *data) {
    const struct input *input = active_input();
    if (!input) {
        return;
    }
    const struct wlr_input_method_v2_state *state = &self.method->current;
    if (state->preedit.text) {
        wlr_text_input_v3_send_preedit_string(input->text, state->preedit.text,
                                              state->preedit.cursor_begin,
                                              state->preedit.cursor_end);
    }
    if (state->commit_text) {
        wlr_text_input_v3_send_commit_string(input->text, state->commit_text);
    }
    if (state->delete.before_length || state->delete.after_length) {
        wlr_text_input_v3_send_delete_surrounding_text(input->text, state->delete.before_length,
                                                       state->delete.after_length);
    }
    wlr_text_input_v3_send_done(input->text);
}

/* The list of suggestions goes just under the text being typed. */
static void handle_popup_commit(struct wl_listener *listener, void *data) {
    struct ime_popup *popup = wl_container_of(listener, popup, commit);
    const struct input *input = active_input();
    const struct window *front = stack_front(self.server);
    if (!input) {
        return;
    }
    struct wlr_box cursor = input->text->current.cursor_rectangle;
    if (front && !self.server->focused_layer) {
        cursor.x += front->box.x;
        cursor.y += front->box.y;
    }
    wlr_scene_node_set_position(&popup->tree->node, cursor.x, cursor.y + cursor.height);
}

static void handle_popup_destroy(struct wl_listener *listener, void *data) {
    struct ime_popup *popup = wl_container_of(listener, popup, destroy);
    wl_list_remove(&popup->commit.link);
    wl_list_remove(&popup->destroy.link);
    free(popup);
}

static void handle_new_popup(struct wl_listener *listener, void *data) {
    struct wlr_input_popup_surface_v2 *surface = data;
    struct ime_popup *popup = calloc(1, sizeof(*popup));
    popup->tree =
        wlr_scene_subsurface_tree_create(self.server->layers[LAYER_OVERLAY], surface->surface);
    listen_to(&surface->surface->events.commit, &popup->commit, handle_popup_commit);
    listen_to(&surface->events.destroy, &popup->destroy, handle_popup_destroy);
}

static void handle_grab_destroy(struct wl_listener *listener, void *data) {
    const struct wlr_input_method_keyboard_grab_v2 *grab = data;
    wl_list_remove(&self.grab_destroy.link);
    if (grab->keyboard) {
        wlr_seat_keyboard_notify_modifiers(self.server->seat, &grab->keyboard->modifiers);
    }
}

static void handle_grab(struct wl_listener *listener, void *data) {
    struct wlr_input_method_keyboard_grab_v2 *grab = data;
    wlr_input_method_keyboard_grab_v2_set_keyboard(grab, wlr_seat_get_keyboard(self.server->seat));
    listen_to(&grab->events.destroy, &self.grab_destroy, handle_grab_destroy);
}

/* The grab that gets this keyboard's keys first. The input method's own keyboard skips it. */
static struct wlr_input_method_keyboard_grab_v2 *grab_for(struct wlr_keyboard *keyboard) {
    if (!self.method || !self.method->keyboard_grab) {
        return NULL;
    }
    struct wlr_virtual_keyboard_v1 *own = wlr_input_device_get_virtual_keyboard(&keyboard->base);
    if (own && wl_resource_get_client(own->resource) ==
                   wl_resource_get_client(self.method->keyboard_grab->resource)) {
        return NULL;
    }
    return self.method->keyboard_grab;
}

bool ime_key(struct wlr_keyboard *keyboard, uint32_t time, uint32_t key, uint32_t state) {
    struct wlr_input_method_keyboard_grab_v2 *grab = grab_for(keyboard);
    if (!grab) {
        return false;
    }
    wlr_input_method_keyboard_grab_v2_set_keyboard(grab, keyboard);
    wlr_input_method_keyboard_grab_v2_send_key(grab, time, key, state);
    return true;
}

bool ime_modifiers(struct wlr_keyboard *keyboard) {
    struct wlr_input_method_keyboard_grab_v2 *grab = grab_for(keyboard);
    if (!grab) {
        return false;
    }
    wlr_input_method_keyboard_grab_v2_set_keyboard(grab, keyboard);
    wlr_input_method_keyboard_grab_v2_send_modifiers(grab, &keyboard->modifiers);
    return true;
}

static void handle_method_destroy(struct wl_listener *listener, void *data) {
    wl_list_remove(&self.commit.link);
    wl_list_remove(&self.new_popup.link);
    wl_list_remove(&self.grab.link);
    wl_list_remove(&self.destroy.link);
    self.method = NULL;
    struct input *input;
    wl_list_for_each(input, &self.inputs, link) {
        if (input->text->focused_surface) {
            wlr_text_input_v3_send_leave(input->text);
        }
    }
}

static void handle_new_method(struct wl_listener *listener, void *data) {
    struct wlr_input_method_v2 *method = data;
    if (self.method) {
        wlr_input_method_v2_send_unavailable(method);
        return;
    }
    self.method = method;
    listen_to(&method->events.commit, &self.commit, handle_method_commit);
    listen_to(&method->events.new_popup_surface, &self.new_popup, handle_new_popup);
    listen_to(&method->events.grab_keyboard, &self.grab, handle_grab);
    listen_to(&method->events.destroy, &self.destroy, handle_method_destroy);
    struct wlr_surface *focused = self.focused;
    self.focused = NULL;
    ime_focus(focused);
}

void ime_init(struct server *server) {
    self.server = server;
    wl_list_init(&self.inputs);
    listen_always(&wlr_text_input_manager_v3_create(server->display)->events.NEW_TEXT_INPUT,
                  &self.new_input, handle_new_input);
    listen_always(&wlr_input_method_manager_v2_create(server->display)->events.NEW_INPUT_METHOD,
                  &self.new_method, handle_new_method);
}
