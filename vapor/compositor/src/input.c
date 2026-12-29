#include <libinput.h>
#include <stdlib.h>
#include <wlr/backend/libinput.h>
#include <wlr/backend/session.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_cursor.h>
#include <wlr/types/wlr_cursor_shape_v1.h>
#include <wlr/types/wlr_data_device.h>
#include <wlr/types/wlr_idle_inhibit_v1.h>
#include <wlr/types/wlr_idle_notify_v1.h>
#include <wlr/types/wlr_input_device.h>
#include <wlr/types/wlr_keyboard.h>
#include <wlr/types/wlr_layer_shell_v1.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_pointer.h>
#include <wlr/types/wlr_pointer_constraints_v1.h>
#include <wlr/types/wlr_pointer_gestures_v1.h>
#include <wlr/types/wlr_primary_selection.h>
#include <wlr/types/wlr_relative_pointer_v1.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_seat.h>
#include <wlr/types/wlr_tablet_tool.h>
#include <wlr/types/wlr_touch.h>
#include <wlr/types/wlr_virtual_keyboard_v1.h>
#include <wlr/types/wlr_virtual_pointer_v1.h>
#include <wlr/types/wlr_xcursor_manager.h>
#include <wlr/util/log.h>
#include <wlr/util/region.h>

#include "vapor.h"

#define BTN_LEFT 0x110
#define SWIPE_DISTANCE 120
#define MAX_HELD 16
#define REPEAT_DELAY 400
#define REPEAT_RATE 30

struct keyboard {
    struct wl_list link;
    struct server *server;
    struct wlr_keyboard *wlr;
    struct wl_listener key, modifiers, destroy;
};

static struct {
    struct server *server;
    struct wl_listener new_input, new_virtual_keyboard, new_virtual_pointer;
    struct wl_listener motion, motion_absolute, button, axis, frame;
    struct wl_listener swipe_begin, swipe_update, swipe_end, pinch_begin, pinch_update, pinch_end;
    struct wl_listener hold_begin, hold_end;
    struct wl_listener touch_down, touch_up, touch_motion, touch_cancel, touch_frame;
    struct wl_listener tablet_axis, tablet_tip;
    struct wl_listener set_cursor, set_shape, set_selection, set_primary, request_drag, start_drag;
    struct wl_listener drag_destroy;
    struct wl_listener new_constraint, new_inhibitor;
    struct wlr_scene_tree *drag_icon;
    struct wl_event_source *repeat;
    const struct bind *repeating;
    uint32_t held[MAX_HELD]; /* key codes that a shortcut used up */
    int devices_touch;
    struct wl_list panel_devices; /* panel_device.link */
} self;

static void activity(void) {
    wlr_idle_notifier_v1_notify_activity(self.server->idle_notifier, self.server->seat);
}

/* The surface under a point, and the window it belongs to if there is one. */
static struct wlr_surface *surface_at(double x, double y, double *sx, double *sy,
                                      struct window **window) {
    *window = NULL;
    struct wlr_scene_node *node = wlr_scene_node_at(&self.server->scene->tree.node, x, y, sx, sy);
    if (!node || node->type != WLR_SCENE_NODE_BUFFER) {
        return NULL;
    }
    for (struct wlr_scene_tree *tree = node->parent; tree; tree = tree->node.parent) {
        if (tree->node.data) {
            *window = tree->node.data;
            break;
        }
    }
    struct wlr_scene_surface *surface =
        wlr_scene_surface_try_from_buffer(wlr_scene_buffer_from_node(node));
    return surface ? surface->surface : NULL;
}

/* Brings what was clicked or tapped to the front. Returns whether the press is used up. */
static bool press(struct wlr_surface *surface, struct window *window, double x, double y) {
    struct server *server = self.server;
    if (server->locked) {
        return false;
    }
    if (window) {
        bool distant = !surface || server->overview;
        if (distant || server->focused_layer || window != stack_front(server)) {
            stack_raise(window);
        }
        return distant;
    }
    if (server->overview) {
        stack_set_overview(server, false);
        return true;
    }
    struct layer_surface *layer = surface ? layer_from(server, surface) : NULL;
    struct output *output = output_at(server, x, y);
    if (output && (!layer || layer->surface->current.layer < ZWLR_LAYER_SHELL_V1_LAYER_TOP)) {
        output_activate(output);
    }
    if (layer) {
        layer_focus(server, layer);
    }
    return false;
}

static void set_constraint(struct wlr_surface *surface) {
    struct server *server = self.server;
    struct wlr_pointer_constraint_v1 *wanted =
        surface ? wlr_pointer_constraints_v1_constraint_for_surface(server->constraints, surface,
                                                                    server->seat)
                : NULL;
    if (server->constraint == wanted) {
        return;
    }
    struct wlr_pointer_constraint_v1 *old = server->constraint;
    server->constraint = wanted;
    if (old) {
        wlr_pointer_constraint_v1_send_deactivated(old);
    }
    if (wanted) {
        wlr_pointer_constraint_v1_send_activated(wanted);
    }
}

static void point(uint32_t time) {
    struct server *server = self.server;
    if (server->keys_only) {
        wlr_seat_pointer_notify_clear_focus(server->seat);
        return;
    }
    double sx = 0;
    double sy = 0;
    struct window *window = NULL;
    struct wlr_surface *surface =
        surface_at(server->cursor->x, server->cursor->y, &sx, &sy, &window);
    if (!surface || (server->overview && window)) {
        wlr_cursor_set_xcursor(server->cursor, server->cursor_theme,
                               window ? "pointer" : "default");
        wlr_seat_pointer_notify_clear_focus(server->seat);
        return;
    }
    wlr_seat_pointer_notify_enter(server->seat, surface, sx, sy);
    wlr_seat_pointer_notify_motion(server->seat, time, sx, sy);
}

void input_refresh_pointer(struct server *server) { point(now_ms()); }

void input_focus_surface(struct server *server, struct wlr_surface *surface) {
    struct wlr_seat *seat = server->seat;
    if (seat->keyboard_state.focused_surface == surface) {
        return;
    }
    if (!surface) {
        wlr_seat_keyboard_notify_clear_focus(seat);
    } else {
        struct wlr_keyboard *keyboard = wlr_seat_get_keyboard(seat);
        if (keyboard) {
            wlr_seat_keyboard_notify_enter(seat, surface, keyboard->keycodes,
                                           keyboard->num_keycodes, &keyboard->modifiers);
        } else {
            wlr_seat_keyboard_notify_enter(seat, surface, NULL, 0, NULL);
        }
    }
    set_constraint(surface);
    ime_focus(surface);
}

/* The mouse is off while something that only needs typing is in front. */
void input_update_mode(struct server *server) {
    const struct window *front = stack_front(server);
    bool typing = front && config_is_typing_app(&server->config, window_app_id(front));
    bool keys_only = !server->locked && !server->overview && !server->mouse_stays &&
                     (server->focused_layer || typing);
    if (keys_only != server->keys_only) {
        server->keys_only = keys_only;
        if (keys_only) {
            wlr_cursor_unset_image(server->cursor);
        } else {
            wlr_cursor_set_xcursor(server->cursor, server->cursor_theme, "default");
        }
    }
    point(now_ms());
}

static void move_pointer(struct wlr_input_device *device, uint32_t time, double dx, double dy,
                         double raw_dx, double raw_dy) {
    struct server *server = self.server;
    activity();
    if (server->keys_only) {
        return;
    }
    wlr_relative_pointer_manager_v1_send_relative_motion(
        server->relative_pointer, server->seat, (uint64_t)time * 1000, dx, dy, raw_dx, raw_dy);
    struct wlr_pointer_constraint_v1 *constraint = server->constraint;
    if (constraint && constraint->surface == server->seat->pointer_state.focused_surface) {
        if (constraint->type == WLR_POINTER_CONSTRAINT_V1_LOCKED) {
            return;
        }
        double sx = server->seat->pointer_state.sx;
        double sy = server->seat->pointer_state.sy;
        double to_x = sx;
        double to_y = sy;
        if (wlr_region_confine(&constraint->region, sx, sy, sx + dx, sy + dy, &to_x, &to_y)) {
            dx = to_x - sx;
            dy = to_y - sy;
        }
    }
    wlr_cursor_move(server->cursor, device, dx, dy);
    if (self.drag_icon) {
        wlr_scene_node_set_position(&self.drag_icon->node, (int)server->cursor->x,
                                    (int)server->cursor->y);
    }
    point(time);
}

static void handle_motion(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_motion_event *event = data;
    move_pointer(&event->pointer->base, event->time_msec, event->delta_x, event->delta_y,
                 event->unaccel_dx, event->unaccel_dy);
}

static void handle_motion_absolute(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_motion_absolute_event *event = data;
    double x = 0;
    double y = 0;
    wlr_cursor_absolute_to_layout_coords(self.server->cursor, &event->pointer->base, event->x,
                                         event->y, &x, &y);
    double dx = x - self.server->cursor->x;
    double dy = y - self.server->cursor->y;
    move_pointer(&event->pointer->base, event->time_msec, dx, dy, dx, dy);
}

static void click(uint32_t time, uint32_t button, enum wl_pointer_button_state state) {
    struct server *server = self.server;
    activity();
    server->super_alone = false;
    if (server->keys_only) {
        if (state == WL_POINTER_BUTTON_STATE_PRESSED) {
            ipc_event(server, "mouse-is-off");
        }
        return;
    }
    if (state == WL_POINTER_BUTTON_STATE_PRESSED) {
        double sx = 0;
        double sy = 0;
        struct window *window = NULL;
        struct wlr_surface *surface =
            surface_at(server->cursor->x, server->cursor->y, &sx, &sy, &window);
        if (press(surface, window, server->cursor->x, server->cursor->y)) {
            return;
        }
    }
    wlr_seat_pointer_notify_button(server->seat, time, button, state);
}

static void handle_button(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_button_event *event = data;
    click(event->time_msec, event->button, event->state);
}

static void handle_axis(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_axis_event *event = data;
    struct server *server = self.server;
    activity();
    if (server->keys_only) {
        return;
    }
    wlr_seat_pointer_notify_axis(server->seat, event->time_msec, event->orientation, event->delta,
                                 event->delta_discrete, event->source, event->relative_direction);
}

static void handle_frame(struct wl_listener *listener, void *data) {
    wlr_seat_pointer_notify_frame(self.server->seat);
}

/* Three fingers sideways changes window, three fingers up shows them all. */
static void handle_swipe_begin(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_swipe_begin_event *event = data;
    struct server *server = self.server;
    activity();
    server->swipe_fingers = (int)event->fingers;
    server->swipe_dx = 0;
    server->swipe_dy = 0;
    if (event->fingers < 3) {
        wlr_pointer_gestures_v1_send_swipe_begin(server->gestures, server->seat, event->time_msec,
                                                 event->fingers);
    }
}

static void handle_swipe_update(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_swipe_update_event *event = data;
    struct server *server = self.server;
    server->swipe_dx += event->dx;
    server->swipe_dy += event->dy;
    if (event->fingers < 3) {
        wlr_pointer_gestures_v1_send_swipe_update(server->gestures, server->seat, event->time_msec,
                                                  event->dx, event->dy);
    }
}

static void handle_swipe_end(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_swipe_end_event *event = data;
    struct server *server = self.server;
    if (server->swipe_fingers < 3) {
        wlr_pointer_gestures_v1_send_swipe_end(server->gestures, server->seat, event->time_msec,
                                               event->cancelled);
    } else if (!event->cancelled && !server->locked) {
        if (server->swipe_dy < -SWIPE_DISTANCE || server->swipe_dy > SWIPE_DISTANCE) {
            stack_set_overview(server, server->swipe_dy < 0);
        } else if (server->swipe_dx < -SWIPE_DISTANCE || server->swipe_dx > SWIPE_DISTANCE) {
            stack_cycle(server, server->swipe_dx > 0);
        }
    }
    server->swipe_fingers = 0;
}

static void handle_pinch_begin(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_pinch_begin_event *event = data;
    wlr_pointer_gestures_v1_send_pinch_begin(self.server->gestures, self.server->seat,
                                             event->time_msec, event->fingers);
}

static void handle_pinch_update(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_pinch_update_event *event = data;
    wlr_pointer_gestures_v1_send_pinch_update(self.server->gestures, self.server->seat,
                                              event->time_msec, event->dx, event->dy, event->scale,
                                              event->rotation);
}

static void handle_pinch_end(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_pinch_end_event *event = data;
    wlr_pointer_gestures_v1_send_pinch_end(self.server->gestures, self.server->seat,
                                           event->time_msec, event->cancelled);
}

static void handle_hold_begin(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_hold_begin_event *event = data;
    wlr_pointer_gestures_v1_send_hold_begin(self.server->gestures, self.server->seat,
                                            event->time_msec, event->fingers);
}

static void handle_hold_end(struct wl_listener *listener, void *data) {
    const struct wlr_pointer_hold_end_event *event = data;
    wlr_pointer_gestures_v1_send_hold_end(self.server->gestures, self.server->seat,
                                          event->time_msec, event->cancelled);
}

/* Touch keeps working while the mouse is off, so there is always a way out by hand. */
static void handle_touch_down(struct wl_listener *listener, void *data) {
    const struct wlr_touch_down_event *event = data;
    struct server *server = self.server;
    if (server->touch_off && !server->locked) {
        return;
    }
    activity();
    double x = 0;
    double y = 0;
    double sx = 0;
    double sy = 0;
    wlr_cursor_absolute_to_layout_coords(server->cursor, &event->touch->base, event->x, event->y,
                                         &x, &y);
    struct window *window = NULL;
    struct wlr_surface *surface = surface_at(x, y, &sx, &sy, &window);
    if (!press(surface, window, x, y) && surface) {
        wlr_seat_touch_notify_down(server->seat, surface, event->time_msec, event->touch_id, sx,
                                   sy);
    }
}

static void handle_touch_up(struct wl_listener *listener, void *data) {
    const struct wlr_touch_up_event *event = data;
    if (wlr_seat_touch_get_point(self.server->seat, event->touch_id)) {
        wlr_seat_touch_notify_up(self.server->seat, event->time_msec, event->touch_id);
    }
}

static void handle_touch_motion(struct wl_listener *listener, void *data) {
    const struct wlr_touch_motion_event *event = data;
    struct server *server = self.server;
    struct wlr_touch_point *touch = wlr_seat_touch_get_point(server->seat, event->touch_id);
    if (!touch) {
        return;
    }
    activity();
    double x = 0;
    double y = 0;
    double sx = 0;
    double sy = 0;
    wlr_cursor_absolute_to_layout_coords(server->cursor, &event->touch->base, event->x, event->y,
                                         &x, &y);
    struct window *window = NULL;
    if (surface_at(x, y, &sx, &sy, &window) == touch->surface) {
        wlr_seat_touch_notify_motion(server->seat, event->time_msec, event->touch_id, sx, sy);
    }
}

static void handle_touch_cancel(struct wl_listener *listener, void *data) {
    const struct wlr_touch_cancel_event *event = data;
    struct wlr_touch_point *touch = wlr_seat_touch_get_point(self.server->seat, event->touch_id);
    if (touch) {
        wlr_seat_touch_notify_cancel(self.server->seat, touch->client);
    }
}

static void handle_touch_frame(struct wl_listener *listener, void *data) {
    wlr_seat_touch_notify_frame(self.server->seat);
}

/* A pen works as a mouse. */
static void handle_tablet_axis(struct wl_listener *listener, void *data) {
    const struct wlr_tablet_tool_axis_event *event = data;
    bool has_x = event->updated_axes & WLR_TABLET_TOOL_AXIS_X;
    bool has_y = event->updated_axes & WLR_TABLET_TOOL_AXIS_Y;
    if (!has_x && !has_y) {
        return;
    }
    double x = 0;
    double y = 0;
    wlr_cursor_absolute_to_layout_coords(self.server->cursor, &event->tablet->base,
                                         has_x ? event->x : -1, has_y ? event->y : -1, &x, &y);
    double dx = x - self.server->cursor->x;
    double dy = y - self.server->cursor->y;
    move_pointer(&event->tablet->base, event->time_msec, dx, dy, dx, dy);
    wlr_seat_pointer_notify_frame(self.server->seat);
}

static void handle_tablet_tip(struct wl_listener *listener, void *data) {
    const struct wlr_tablet_tool_tip_event *event = data;
    click(event->time_msec, BTN_LEFT,
          event->state == WLR_TABLET_TOOL_TIP_DOWN ? WL_POINTER_BUTTON_STATE_PRESSED
                                                   : WL_POINTER_BUTTON_STATE_RELEASED);
    wlr_seat_pointer_notify_frame(self.server->seat);
}

/* A way out when the mouse is off and should not be. The command line and the overview close too.
 */
void input_keep_mouse(struct server *server, bool stays) {
    server->mouse_stays = stays;
    if (stays && !layer_holds_keys(server)) {
        server->focused_layer = NULL;
        server->overview = false;
        stack_arrange(server);
    }
    stack_focus(server);
    if (stays) {
        wlr_seat_pointer_end_grab(server->seat);
        wlr_cursor_set_xcursor(server->cursor, server->cursor_theme, "default");
    }
    input_refresh_pointer(server);
}

/* Super and an arrow: up and down for the size, left and right for the screen. */
static bool arrow_shortcut(struct server *server, xkb_keysym_t sym, bool send) {
    struct window *front = stack_front(server);
    if (sym == XKB_KEY_Up || sym == XKB_KEY_Down) {
        if (send) {
            return false;
        }
        if (!front) {
            stack_cycle(server, false);
        } else if (sym == XKB_KEY_Up) {
            window_set_maximized(front, true);
        } else if (front->fullscreen) {
            window_set_fullscreen(front, false);
        } else if (front->maximized) {
            window_set_maximized(front, false);
        } else {
            stack_minimize(front);
        }
        return true;
    }
    if (sym != XKB_KEY_Left && sym != XKB_KEY_Right) {
        return false;
    }
    struct output *from = output_named(server, server->active_screen);
    from = from ? from : output_main(server);
    if (!from) {
        return true;
    }
    /* A screen above or below is reached with the same keys. */
    bool left = sym == XKB_KEY_Left;
    struct output *to = output_beside(server, from, left ? SIDE_LEFT : SIDE_RIGHT);
    to = to ? to : output_beside(server, from, left ? SIDE_ABOVE : SIDE_BELOW);
    if (to && send && front) {
        stack_send(front, to);
    } else if (to) {
        stack_look_at(server, to);
        wlr_cursor_warp(server->cursor, NULL, to->full.x + to->full.width / 2.0,
                        to->full.y + to->full.height / 2.0);
        input_refresh_pointer(server);
    }
    return true;
}

static bool window_shortcut(struct server *server, uint32_t mods, xkb_keysym_t sym) {
    if (mods == WLR_MODIFIER_ALT || mods == (WLR_MODIFIER_ALT | WLR_MODIFIER_SHIFT)) {
        if (sym == XKB_KEY_Tab || sym == XKB_KEY_ISO_Left_Tab) {
            stack_cycle(server, mods & WLR_MODIFIER_SHIFT);
            return true;
        }
    }
    if (mods == (WLR_MODIFIER_LOGO | WLR_MODIFIER_SHIFT)) {
        if (arrow_shortcut(server, sym, true)) {
            return true;
        }
        if (sym == XKB_KEY_t) {
            server->touch_off = !server->touch_off;
            ipc_changed(server);
            return true;
        }
        if (sym == XKB_KEY_o) {
            server->solid = !server->solid;
            stack_fade(server);
            return true;
        }
        if (sym == XKB_KEY_e) {
            wl_display_terminate(server->display);
            return true;
        }
    }
    if (mods != WLR_MODIFIER_LOGO) {
        return false;
    }
    if (arrow_shortcut(server, sym, false)) {
        return true;
    }
    if (sym >= XKB_KEY_1 && sym <= XKB_KEY_9) {
        int index = (int)(sym - XKB_KEY_1);
        struct window *window;
        wl_list_for_each(window, &server->windows, link) {
            if (!window->parent && index-- == 0) {
                stack_raise(window);
                break;
            }
        }
        return true;
    }
    struct window *front = stack_front(server);
    switch (sym) {
    case XKB_KEY_Tab:
        stack_set_overview(server, !server->overview);
        return true;
    case XKB_KEY_space:
        layer_toggle_console(server);
        return true;
    case XKB_KEY_f:
        stack_toggle_fullscreen(server);
        return true;
    case XKB_KEY_m:
        input_keep_mouse(server, !server->mouse_stays);
        return true;
    case XKB_KEY_q:
        if (front) {
            window_close(front);
        }
        return true;
    default:
        return false;
    }
}

static int handle_repeat(void *data) {
    if (self.repeating) {
        spawn(self.repeating->command);
        wl_event_source_timer_update(self.repeat, 1000 / REPEAT_RATE * 3);
    }
    return 0;
}

static bool shortcut(struct server *server, uint32_t mods, xkb_keysym_t sym) {
    if (sym >= XKB_KEY_XF86Switch_VT_1 && sym <= XKB_KEY_XF86Switch_VT_12) {
        if (server->session) {
            wlr_session_change_vt(server->session, sym - XKB_KEY_XF86Switch_VT_1 + 1);
        }
        return true;
    }
    const struct bind *bind;
    wl_list_for_each(bind, &server->config.binds, link) {
        if (bind->mods == mods && bind->sym == sym) {
            /* Only volume, brightness and media keys work on the lock screen. */
            if (server->locked && mods != 0) {
                return true;
            }
            spawn(bind->command);
            if (mods == 0 && sym != XKB_KEY_Print) {
                self.repeating = bind;
                wl_event_source_timer_update(self.repeat, REPEAT_DELAY);
            }
            return true;
        }
    }
    return !server->locked && window_shortcut(server, mods, sym);
}

static bool release_held(uint32_t code) {
    for (int i = 0; i < MAX_HELD; i++) {
        if (self.held[i] == code) {
            self.held[i] = 0;
            return true;
        }
    }
    return false;
}

static void hold(uint32_t code) {
    for (int i = 0; i < MAX_HELD; i++) {
        if (self.held[i] == 0) {
            self.held[i] = code;
            return;
        }
    }
}

static void send_key(struct keyboard *keyboard, const struct wlr_keyboard_key_event *event) {
    struct wlr_seat *seat = keyboard->server->seat;
    if (!keyboard->server->locked &&
        ime_key(keyboard->wlr, event->time_msec, event->keycode, event->state)) {
        return;
    }
    wlr_seat_set_keyboard(seat, keyboard->wlr);
    wlr_seat_keyboard_notify_key(seat, event->time_msec, event->keycode, event->state);
}

static void handle_key(struct wl_listener *listener, void *data) {
    struct keyboard *keyboard = wl_container_of(listener, keyboard, key);
    const struct wlr_keyboard_key_event *event = data;
    struct server *server = keyboard->server;
    uint32_t code = event->keycode + 8;
    activity();

    const uint32_t locks = WLR_MODIFIER_CAPS | WLR_MODIFIER_MOD2;
    uint32_t mods = wlr_keyboard_get_modifiers(keyboard->wlr) & ~locks;
    xkb_keysym_t shown = xkb_state_key_get_one_sym(keyboard->wlr->xkb_state, code);
    bool is_super = shown == XKB_KEY_Super_L || shown == XKB_KEY_Super_R;

    if (event->state == WL_KEYBOARD_KEY_STATE_RELEASED) {
        self.repeating = NULL;
        bool alone = is_super && server->super_alone;
        server->super_alone = false;
        if (release_held(code)) {
            return;
        }
        send_key(keyboard, event);
        if (alone) {
            layer_toggle_console(server);
        }
        return;
    }

    server->super_alone = is_super && (mods & ~(uint32_t)WLR_MODIFIER_LOGO) == 0;
    /* Shortcuts go by the letter on the key, whatever Shift does to it. */
    xkb_layout_index_t layout = xkb_state_key_get_layout(keyboard->wlr->xkb_state, code);
    const xkb_keysym_t *plain = NULL;
    int count = xkb_keymap_key_get_syms_by_level(keyboard->wlr->keymap, code, layout, 0, &plain);
    if (shortcut(server, mods, shown) ||
        (count == 1 && plain[0] != shown && shortcut(server, mods, plain[0]))) {
        hold(code);
        return;
    }
    send_key(keyboard, event);
}

static void handle_modifiers(struct wl_listener *listener, void *data) {
    struct keyboard *keyboard = wl_container_of(listener, keyboard, modifiers);
    if (!keyboard->server->locked && ime_modifiers(keyboard->wlr)) {
        return;
    }
    wlr_seat_set_keyboard(keyboard->server->seat, keyboard->wlr);
    wlr_seat_keyboard_notify_modifiers(keyboard->server->seat, &keyboard->wlr->modifiers);
}

static void update_capabilities(void) {
    uint32_t caps = WL_SEAT_CAPABILITY_POINTER;
    if (!wl_list_empty(&self.server->keyboards)) {
        caps |= WL_SEAT_CAPABILITY_KEYBOARD;
    }
    if (self.devices_touch > 0) {
        caps |= WL_SEAT_CAPABILITY_TOUCH;
    }
    wlr_seat_set_capabilities(self.server->seat, caps);
}

static void handle_keyboard_destroy(struct wl_listener *listener, void *data) {
    struct keyboard *keyboard = wl_container_of(listener, keyboard, destroy);
    wl_list_remove(&keyboard->link);
    wl_list_remove(&keyboard->key.link);
    wl_list_remove(&keyboard->modifiers.link);
    wl_list_remove(&keyboard->destroy.link);
    free(keyboard);
    update_capabilities();
}

static void add_keyboard(struct wlr_keyboard *wlr, bool virtual_device) {
    struct server *server = self.server;
    struct keyboard *keyboard = calloc(1, sizeof(*keyboard));
    keyboard->server = server;
    keyboard->wlr = wlr;
    if (!virtual_device) {
        struct xkb_context *context = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
        struct xkb_rule_names names = {.layout = server->config.layout,
                                       .variant = server->config.variant,
                                       .options = server->config.options};
        struct xkb_keymap *keymap =
            xkb_keymap_new_from_names(context, &names, XKB_KEYMAP_COMPILE_NO_FLAGS);
        if (!keymap) {
            wlr_log(WLR_ERROR, "Unknown keyboard layout \"%s\", using the default", names.layout);
            keymap = xkb_keymap_new_from_names(context, NULL, XKB_KEYMAP_COMPILE_NO_FLAGS);
        }
        wlr_keyboard_set_keymap(wlr, keymap);
        xkb_keymap_unref(keymap);
        xkb_context_unref(context);
        wlr_keyboard_set_repeat_info(wlr, REPEAT_RATE, REPEAT_DELAY);
    }
    listen_to(&wlr->events.key, &keyboard->key, handle_key);
    listen_to(&wlr->events.modifiers, &keyboard->modifiers, handle_modifiers);
    listen_to(&wlr->base.events.destroy, &keyboard->destroy, handle_keyboard_destroy);
    wl_list_insert(&server->keyboards, &keyboard->link);
    wlr_seat_set_keyboard(server->seat, wlr);
    /* A window that was focused before there was a keyboard still needs its keys. */
    struct wlr_surface *focused = server->seat->keyboard_state.focused_surface;
    if (focused) {
        wlr_seat_keyboard_notify_enter(server->seat, focused, wlr->keycodes, wlr->num_keycodes,
                                       &wlr->modifiers);
    }
    update_capabilities();
}

static void set_up_libinput(struct wlr_input_device *device) {
    if (!wlr_input_device_is_libinput(device)) {
        return;
    }
    struct libinput_device *handle = wlr_libinput_get_device_handle(device);
    bool touchpad = libinput_device_config_tap_get_finger_count(handle) > 0;
    if (!touchpad) {
        return;
    }
    libinput_device_config_tap_set_enabled(handle, self.server->config.tap
                                                       ? LIBINPUT_CONFIG_TAP_ENABLED
                                                       : LIBINPUT_CONFIG_TAP_DISABLED);
    if (libinput_device_config_scroll_has_natural_scroll(handle)) {
        libinput_device_config_scroll_set_natural_scroll_enabled(
            handle, self.server->config.natural_scroll);
    }
    if (libinput_device_config_dwt_is_available(handle)) {
        libinput_device_config_dwt_set_enabled(handle, LIBINPUT_CONFIG_DWT_ENABLED);
    }
}

struct panel_device {
    struct wl_list link;
    struct wlr_input_device *device;
    struct wl_listener destroy;
};

/* The touchscreen and pen belong to the laptop's own screen, wherever the bar is. */
void input_map_panel(struct server *server) {
    struct output *panel = output_panel(server);
    const struct panel_device *item;
    wl_list_for_each(item, &self.panel_devices, link) {
        wlr_cursor_map_input_to_output(server->cursor, item->device,
                                       panel ? panel->wlr_output : NULL);
    }
}

static void handle_panel_device_destroy(struct wl_listener *listener, void *data) {
    struct panel_device *item = wl_container_of(listener, item, destroy);
    wl_list_remove(&item->link);
    wl_list_remove(&item->destroy.link);
    free(item);
}

static void map_to_panel(struct wlr_input_device *device) {
    struct panel_device *item = calloc(1, sizeof(*item));
    item->device = device;
    wl_list_insert(&self.panel_devices, &item->link);
    listen_to(&device->events.destroy, &item->destroy, handle_panel_device_destroy);
    input_map_panel(self.server);
}

static void add_device(struct wlr_input_device *device) {
    switch (device->type) {
    case WLR_INPUT_DEVICE_KEYBOARD:
        add_keyboard(wlr_keyboard_from_input_device(device), false);
        return;
    case WLR_INPUT_DEVICE_TOUCH:
        self.devices_touch++;
        wlr_cursor_attach_input_device(self.server->cursor, device);
        map_to_panel(device);
        break;
    case WLR_INPUT_DEVICE_TABLET:
        wlr_cursor_attach_input_device(self.server->cursor, device);
        map_to_panel(device);
        break;
    case WLR_INPUT_DEVICE_POINTER:
        wlr_cursor_attach_input_device(self.server->cursor, device);
        set_up_libinput(device);
        break;
    default:
        return;
    }
    update_capabilities();
}

static void handle_new_input(struct wl_listener *listener, void *data) { add_device(data); }

static void handle_new_virtual_keyboard(struct wl_listener *listener, void *data) {
    struct wlr_virtual_keyboard_v1 *keyboard = data;
    add_keyboard(&keyboard->keyboard, true);
}

static void handle_new_virtual_pointer(struct wl_listener *listener, void *data) {
    const struct wlr_virtual_pointer_v1_new_pointer_event *event = data;
    add_device(&event->new_pointer->pointer.base);
}

static bool may_set_cursor(struct wlr_seat_client *client) {
    return !self.server->keys_only && self.server->seat->pointer_state.focused_client == client;
}

static void handle_set_cursor(struct wl_listener *listener, void *data) {
    const struct wlr_seat_pointer_request_set_cursor_event *event = data;
    if (may_set_cursor(event->seat_client)) {
        wlr_cursor_set_surface(self.server->cursor, event->surface, event->hotspot_x,
                               event->hotspot_y);
    }
}

static void handle_set_shape(struct wl_listener *listener, void *data) {
    const struct wlr_cursor_shape_manager_v1_request_set_shape_event *event = data;
    if (event->device_type == WLR_CURSOR_SHAPE_MANAGER_V1_DEVICE_TYPE_POINTER &&
        may_set_cursor(event->seat_client)) {
        wlr_cursor_set_xcursor(self.server->cursor, self.server->cursor_theme,
                               wlr_cursor_shape_v1_name(event->shape));
    }
}

static void handle_set_selection(struct wl_listener *listener, void *data) {
    const struct wlr_seat_request_set_selection_event *event = data;
    wlr_seat_set_selection(self.server->seat, event->source, event->serial);
}

static void handle_set_primary(struct wl_listener *listener, void *data) {
    const struct wlr_seat_request_set_primary_selection_event *event = data;
    wlr_seat_set_primary_selection(self.server->seat, event->source, event->serial);
}

static void handle_request_drag(struct wl_listener *listener, void *data) {
    const struct wlr_seat_request_start_drag_event *event = data;
    struct wlr_seat *seat = self.server->seat;
    struct wlr_touch_point *touch = NULL;
    if (wlr_seat_validate_pointer_grab_serial(seat, event->origin, event->serial)) {
        wlr_seat_start_pointer_drag(seat, event->drag, event->serial);
    } else if (wlr_seat_validate_touch_grab_serial(seat, event->origin, event->serial, &touch)) {
        wlr_seat_start_touch_drag(seat, event->drag, event->serial, touch);
    } else {
        wlr_data_source_destroy(event->drag->source);
    }
}

static void handle_drag_destroy(struct wl_listener *listener, void *data) {
    wl_list_remove(&self.drag_destroy.link);
    self.drag_icon = NULL;
    point(now_ms());
}

static void handle_start_drag(struct wl_listener *listener, void *data) {
    struct wlr_drag *drag = data;
    if (drag->icon) {
        self.drag_icon = wlr_scene_drag_icon_create(self.server->layers[LAYER_OVERLAY], drag->icon);
        wlr_scene_node_set_position(&self.drag_icon->node, (int)self.server->cursor->x,
                                    (int)self.server->cursor->y);
        listen_to(&drag->icon->events.destroy, &self.drag_destroy, handle_drag_destroy);
    }
}

struct constraint {
    struct wlr_pointer_constraint_v1 *constraint;
    struct wl_listener destroy;
};

static void handle_constraint_destroy(struct wl_listener *listener, void *data) {
    struct constraint *item = wl_container_of(listener, item, destroy);
    if (self.server->constraint == item->constraint) {
        self.server->constraint = NULL;
    }
    wl_list_remove(&item->destroy.link);
    free(item);
}

static void handle_new_constraint(struct wl_listener *listener, void *data) {
    struct constraint *item = calloc(1, sizeof(*item));
    item->constraint = data;
    listen_to(&item->constraint->events.destroy, &item->destroy, handle_constraint_destroy);
    if (item->constraint->surface == self.server->seat->keyboard_state.focused_surface) {
        set_constraint(item->constraint->surface);
    }
}

/* A video that is playing keeps the screen on. */
static void handle_inhibitor_destroy(struct wl_listener *listener, void *data) {
    wl_list_remove(&listener->link);
    free(listener);
    bool others =
        !wl_list_empty(&self.server->idle_inhibit->inhibitors) &&
        self.server->idle_inhibit->inhibitors.next->next != &self.server->idle_inhibit->inhibitors;
    wlr_idle_notifier_v1_set_inhibited(self.server->idle_notifier, others);
}

static void handle_new_inhibitor(struct wl_listener *listener, void *data) {
    struct wlr_idle_inhibitor_v1 *inhibitor = data;
    struct wl_listener *destroy = calloc(1, sizeof(*destroy));
    listen_to(&inhibitor->events.destroy, destroy, handle_inhibitor_destroy);
    wlr_idle_notifier_v1_set_inhibited(self.server->idle_notifier, true);
}

void input_init(struct server *server) {
    self.server = server;
    wl_list_init(&server->keyboards);
    wl_list_init(&self.panel_devices);
    struct wl_display *display = server->display;
    server->seat = wlr_seat_create(display, "seat0");
    server->cursor = wlr_cursor_create();
    wlr_cursor_attach_output_layout(server->cursor, server->output_layout);
    server->cursor_theme = wlr_xcursor_manager_create(NULL, 24);
    wlr_cursor_set_xcursor(server->cursor, server->cursor_theme, "default");
    server->idle_notifier = wlr_idle_notifier_v1_create(display);
    server->idle_inhibit = wlr_idle_inhibit_v1_create(display);
    server->constraints = wlr_pointer_constraints_v1_create(display);
    server->relative_pointer = wlr_relative_pointer_manager_v1_create(display);
    server->gestures = wlr_pointer_gestures_v1_create(display);
    self.repeat = wl_event_loop_add_timer(server->loop, handle_repeat, NULL);

    struct wlr_cursor *cursor = server->cursor;
    struct wlr_seat *seat = server->seat;
    const struct {
        struct wl_signal *signal;
        struct wl_listener *listener;
        wl_notify_func_t notify;
    } table[] = {
        {&server->backend->events.new_input, &self.new_input, handle_new_input},
        {&wlr_virtual_keyboard_manager_v1_create(display)->events.new_virtual_keyboard,
         &self.new_virtual_keyboard, handle_new_virtual_keyboard},
        {&wlr_virtual_pointer_manager_v1_create(display)->events.new_virtual_pointer,
         &self.new_virtual_pointer, handle_new_virtual_pointer},
        {&cursor->events.motion, &self.motion, handle_motion},
        {&cursor->events.motion_absolute, &self.motion_absolute, handle_motion_absolute},
        {&cursor->events.button, &self.button, handle_button},
        {&cursor->events.axis, &self.axis, handle_axis},
        {&cursor->events.frame, &self.frame, handle_frame},
        {&cursor->events.swipe_begin, &self.swipe_begin, handle_swipe_begin},
        {&cursor->events.swipe_update, &self.swipe_update, handle_swipe_update},
        {&cursor->events.swipe_end, &self.swipe_end, handle_swipe_end},
        {&cursor->events.pinch_begin, &self.pinch_begin, handle_pinch_begin},
        {&cursor->events.pinch_update, &self.pinch_update, handle_pinch_update},
        {&cursor->events.pinch_end, &self.pinch_end, handle_pinch_end},
        {&cursor->events.hold_begin, &self.hold_begin, handle_hold_begin},
        {&cursor->events.hold_end, &self.hold_end, handle_hold_end},
        {&cursor->events.touch_down, &self.touch_down, handle_touch_down},
        {&cursor->events.touch_up, &self.touch_up, handle_touch_up},
        {&cursor->events.touch_motion, &self.touch_motion, handle_touch_motion},
        {&cursor->events.touch_cancel, &self.touch_cancel, handle_touch_cancel},
        {&cursor->events.touch_frame, &self.touch_frame, handle_touch_frame},
        {&cursor->events.tablet_tool_axis, &self.tablet_axis, handle_tablet_axis},
        {&cursor->events.tablet_tool_tip, &self.tablet_tip, handle_tablet_tip},
        {&seat->events.request_set_cursor, &self.set_cursor, handle_set_cursor},
        {&wlr_cursor_shape_manager_v1_create(display, 1)->events.request_set_shape, &self.set_shape,
         handle_set_shape},
        {&seat->events.request_set_selection, &self.set_selection, handle_set_selection},
        {&seat->events.request_set_primary_selection, &self.set_primary, handle_set_primary},
        {&seat->events.request_start_drag, &self.request_drag, handle_request_drag},
        {&seat->events.start_drag, &self.start_drag, handle_start_drag},
        {&server->constraints->events.new_constraint, &self.new_constraint, handle_new_constraint},
        {&server->idle_inhibit->events.new_inhibitor, &self.new_inhibitor, handle_new_inhibitor},
    };
    for (size_t i = 0; i < sizeof(table) / sizeof(*table); i++) {
        listen_always(table[i].signal, table[i].listener, table[i].notify);
    }
    update_capabilities();
}
