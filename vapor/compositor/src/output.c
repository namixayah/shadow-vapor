#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wlr/backend.h>
#include <wlr/render/allocator.h>
#include <wlr/types/wlr_gamma_control_v1.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_output_layout.h>
#include <wlr/types/wlr_output_management_v1.h>
#include <wlr/types/wlr_output_power_management_v1.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/util/log.h>

#include "vapor.h"

static struct {
    struct server *server;
    struct wl_listener new_output, layout_change, manager_apply, manager_test, power_mode;
    bool arranging;
} self;

struct output *output_from(struct server *server, struct wlr_output *wlr_output) {
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (output->wlr_output == wlr_output) {
            return output;
        }
    }
    return NULL;
}

bool output_in_use(const struct output *output) {
    return wlr_output_layout_get(output->server->output_layout, output->wlr_output) != NULL;
}

struct output *output_named(struct server *server, const char *name) {
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (output_in_use(output) && strcmp(output->wlr_output->name, name) == 0) {
            return output;
        }
    }
    return NULL;
}

/* The laptop's own screen, or else the first one. */
struct output *output_panel(struct server *server) {
    struct output *first = NULL;
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (!output_in_use(output)) {
            continue;
        }
        if (strncmp(output->wlr_output->name, "eDP", 3) == 0) {
            return output;
        }
        first = first ? first : output;
    }
    return first;
}

/* The screen with the bar and the command line. */
struct output *output_main(struct server *server) {
    struct output *output = output_named(server, server->main_screen);
    return output ? output : output_panel(server);
}

struct output *output_at(struct server *server, double x, double y) {
    struct wlr_output *found = wlr_output_layout_output_at(server->output_layout, x, y);
    return found ? output_from(server, found) : NULL;
}

struct output *output_beside(struct server *server, struct output *from, enum side side) {
    static const enum wlr_direction ways[] = {WLR_DIRECTION_RIGHT, WLR_DIRECTION_LEFT,
                                              WLR_DIRECTION_UP, WLR_DIRECTION_DOWN};
    struct wlr_output *found = wlr_output_layout_adjacent_output(
        server->output_layout, ways[side], from->wlr_output, from->full.x + from->full.width / 2.0,
        from->full.y + from->full.height / 2.0);
    return found ? output_from(server, found) : NULL;
}

void output_activate(struct output *output) {
    snprintf(output->server->active_screen, sizeof(output->server->active_screen), "%s",
             output->wlr_output->name);
}

void output_schedule_all(struct server *server) {
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        wlr_output_schedule_frame(output->wlr_output);
    }
}

/* Text should be about the same size everywhere, in steps of a quarter. */
static double choose_scale(const struct wlr_output *output, int width) {
    if (output->phys_width <= 0) {
        return 1;
    }
    double dpi = width / (output->phys_width / 25.4);
    return fmin(3, fmax(1, round(dpi / 120 * 4) / 4));
}

static void handle_frame(struct wl_listener *listener, void *data) {
    struct output *output = wl_container_of(listener, output, frame);
    bool moving = stack_animate(output->server);
    bool drawn = wlr_scene_output_commit(output->scene_output, NULL);
    if (drawn != output->drawn) {
        wlr_log(drawn ? WLR_INFO : WLR_ERROR, "Screen %s %s", output->wlr_output->name,
                drawn ? "shows a picture" : "could not be drawn");
        output->drawn = drawn;
    }
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    wlr_scene_output_send_frame_done(output->scene_output, &now);
    if (moving) {
        output_schedule_all(output->server);
    }
}

static void handle_request_state(struct wl_listener *listener, void *data) {
    struct output *output = wl_container_of(listener, output, request_state);
    const struct wlr_output_event_request_state *event = data;
    wlr_output_commit_state(output->wlr_output, event->state);
}

static void never_dark(struct server *server);
static void screens_changed(struct server *server);

static void handle_destroy(struct wl_listener *listener, void *data) {
    struct output *output = wl_container_of(listener, output, destroy);
    struct server *server = output->server;
    wl_list_remove(&output->frame.link);
    wl_list_remove(&output->request_state.link);
    wl_list_remove(&output->destroy.link);
    wl_list_remove(&output->link);
    struct layer_surface *layer;
    wl_list_for_each(layer, &server->layer_surfaces, link) {
        if (layer->output == output) {
            layer->output = NULL;
        }
    }
    free(output);
    never_dark(server);
    screens_changed(server);
}

static bool turn_on(struct server *server, struct wlr_output *wlr_output,
                    struct wlr_output_mode *mode) {
    struct wlr_output_state state;
    wlr_output_state_init(&state);
    wlr_output_state_set_enabled(&state, true);
    if (mode) {
        wlr_output_state_set_mode(&state, mode);
    }
    double scale = server->config.scale;
    if (scale <= 0) {
        scale = choose_scale(wlr_output, mode ? mode->width : wlr_output->width);
    }
    wlr_output_state_set_scale(&state, (float)scale);
    bool ok = wlr_output_commit_state(wlr_output, &state);
    wlr_output_state_finish(&state);
    if (mode) {
        wlr_log(ok ? WLR_INFO : WLR_ERROR, "Screen %s %s %dx%d at %d mHz", wlr_output->name,
                ok ? "uses" : "refused", mode->width, mode->height, mode->refresh);
    }
    return ok;
}

/* Some drivers refuse the best mode of a screen, so the others get a try. */
static bool turn_on_somehow(struct server *server, struct wlr_output *wlr_output) {
    struct wlr_output_mode *best = wlr_output_preferred_mode(wlr_output);
    if (turn_on(server, wlr_output, best)) {
        return true;
    }
    struct wlr_output_mode *mode;
    wl_list_for_each(mode, &wlr_output->modes, link) {
        if (mode != best && turn_on(server, wlr_output, mode)) {
            return true;
        }
    }
    return false;
}

/* Puts a screen in use. Its place next to the others follows in arrange_screens(). */
static void add_to_layout(struct output *output) {
    struct server *server = output->server;
    struct wlr_output_layout_output *place =
        wlr_output_layout_add_auto(server->output_layout, output->wlr_output);
    wlr_scene_output_layout_add_output(server->scene_layout, place, output->scene_output);
}

/* When the last screen in use is unplugged, one that was turned off comes back on. */
static void never_dark(struct server *server) {
    if (output_main(server)) {
        return;
    }
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (turn_on_somehow(server, output->wlr_output)) {
            add_to_layout(output);
            return;
        }
    }
}

static void handle_new_output(struct wl_listener *listener, void *data) {
    struct server *server = self.server;
    struct wlr_output *wlr_output = data;
    wlr_output_init_render(wlr_output, server->allocator, server->renderer);

    struct output *output = calloc(1, sizeof(*output));
    output->server = server;
    output->wlr_output = wlr_output;
    listen_to(&wlr_output->events.frame, &output->frame, handle_frame);
    listen_to(&wlr_output->events.request_state, &output->request_state, handle_request_state);
    listen_to(&wlr_output->events.destroy, &output->destroy, handle_destroy);
    wl_list_insert(server->outputs.prev, &output->link);
    output->scene_output = wlr_scene_output_create(server->scene, wlr_output);

    if (turn_on_somehow(server, wlr_output)) {
        add_to_layout(output);
    } else {
        wlr_log(WLR_ERROR, "Could not turn on screen %s", wlr_output->name);
    }
}

/* The main screen is the middle, and the others line up on their side of it without gaps. */
static void arrange_screens(struct server *server) {
    struct output *middle = output_main(server);
    if (!middle) {
        return;
    }
    int width = 0;
    int height = 0;
    wlr_output_effective_resolution(middle->wlr_output, &width, &height);
    int left = 0;
    int top = 0;
    int right = width;
    int bottom = height;
    middle->full = (struct wlr_box){0, 0, width, height};
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (output == middle || !output_in_use(output)) {
            continue;
        }
        wlr_output_effective_resolution(output->wlr_output, &width, &height);
        struct wlr_box box = {.width = width, .height = height};
        switch (output->side) {
        case SIDE_RIGHT:
            box.x = right;
            right += width;
            break;
        case SIDE_LEFT:
            left -= width;
            box.x = left;
            break;
        case SIDE_ABOVE:
            top -= height;
            box.y = top;
            break;
        case SIDE_BELOW:
            box.y = bottom;
            bottom += height;
            break;
        }
        output->full = box;
    }
    /* X11 apps cannot be anywhere below zero. */
    wl_list_for_each(output, &server->outputs, link) {
        if (output_in_use(output)) {
            wlr_output_layout_add(server->output_layout, output->wlr_output, output->full.x - left,
                                  output->full.y - top);
        }
    }
}

static void screens_changed(struct server *server) {
    if (self.arranging) {
        return;
    }
    self.arranging = true;
    arrange_screens(server);
    self.arranging = false;

    struct wlr_output_configuration_v1 *config = wlr_output_configuration_v1_create();
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        wlr_output_layout_get_box(server->output_layout, output->wlr_output, &output->full);
        struct wlr_output_configuration_head_v1 *head =
            wlr_output_configuration_head_v1_create(config, output->wlr_output);
        head->state.enabled = output_in_use(output);
        head->state.x = output->full.x;
        head->state.y = output->full.y;
    }
    wlr_output_manager_v1_set_configuration(server->output_manager, config);
    layer_screens_changed(server);
    input_map_panel(server);
    lock_resize(server);
    stack_arrange(server);
    ipc_changed(server);
}

static void handle_layout_change(struct wl_listener *listener, void *data) {
    screens_changed(self.server);
}

bool output_set_main(struct server *server, const char *name) {
    if (!output_named(server, name)) {
        return false;
    }
    snprintf(server->main_screen, sizeof(server->main_screen), "%s", name);
    screens_changed(server);
    return true;
}

/* Someone asked for a place in pixels. What counts is which side of the main screen that is. */
static void choose_side(struct output *output, int x, int y) {
    const struct output *middle = output_main(output->server);
    if (!middle || output == middle || (x == output->full.x && y == output->full.y)) {
        return;
    }
    int width = 0;
    int height = 0;
    wlr_output_effective_resolution(output->wlr_output, &width, &height);
    double dx = x + width / 2.0 - (middle->full.x + middle->full.width / 2.0);
    double dy = y + height / 2.0 - (middle->full.y + middle->full.height / 2.0);
    if (fabs(dx) / (width + middle->full.width) >= fabs(dy) / (height + middle->full.height)) {
        output->side = dx < 0 ? SIDE_LEFT : SIDE_RIGHT;
    } else {
        output->side = dy < 0 ? SIDE_ABOVE : SIDE_BELOW;
    }
}

static void apply_configuration(struct server *server, struct wlr_output_configuration_v1 *config,
                                bool test_only) {
    size_t count = 0;
    struct wlr_backend_output_state *states =
        wlr_output_configuration_v1_build_state(config, &count);
    bool any = false;
    const struct wlr_output_configuration_head_v1 *asked;
    wl_list_for_each(asked, &config->heads, link) {
        struct output *output = output_from(server, asked->state.output);
        any = any || asked->state.enabled;
        /* Before anything changes, because the places are meant for the screens as they are now. */
        if (!test_only && asked->state.enabled && output_in_use(output)) {
            choose_side(output, asked->state.x, asked->state.y);
        }
    }
    /* Turning off every screen would leave no way to turn one on again. */
    bool ok = any && states &&
              (test_only ? wlr_backend_test(server->backend, states, count)
                         : wlr_backend_commit(server->backend, states, count));
    if (ok && !test_only) {
        struct wlr_output_configuration_head_v1 *head;
        wl_list_for_each(head, &config->heads, link) {
            struct output *output = output_from(server, head->state.output);
            if (head->state.enabled) {
                if (!output_in_use(output)) {
                    add_to_layout(output);
                }
            } else {
                wlr_output_layout_remove(server->output_layout, head->state.output);
            }
        }
        screens_changed(server);
    }
    for (size_t i = 0; states && i < count; i++) {
        wlr_output_state_finish(&states[i].base);
    }
    free(states);
    if (ok) {
        wlr_output_configuration_v1_send_succeeded(config);
    } else {
        wlr_output_configuration_v1_send_failed(config);
    }
    wlr_output_configuration_v1_destroy(config);
}

static void handle_manager_apply(struct wl_listener *listener, void *data) {
    apply_configuration(self.server, data, false);
}

static void handle_manager_test(struct wl_listener *listener, void *data) {
    apply_configuration(self.server, data, true);
}

static void handle_power_mode(struct wl_listener *listener, void *data) {
    const struct wlr_output_power_v1_set_mode_event *event = data;
    struct wlr_output_state state;
    wlr_output_state_init(&state);
    wlr_output_state_set_enabled(&state, event->mode == ZWLR_OUTPUT_POWER_V1_MODE_ON);
    wlr_output_commit_state(event->output, &state);
    wlr_output_state_finish(&state);
}

void output_init(struct server *server) {
    self.server = server;
    wl_list_init(&server->outputs);
    server->output_layout = wlr_output_layout_create(server->display);
    server->scene_layout = wlr_scene_attach_output_layout(server->scene, server->output_layout);
    server->output_manager = wlr_output_manager_v1_create(server->display);
    wlr_scene_set_gamma_control_manager_v1(server->scene,
                                           wlr_gamma_control_manager_v1_create(server->display));
    listen_always(&server->backend->events.new_output, &self.new_output, handle_new_output);
    listen_always(&server->output_layout->events.change, &self.layout_change, handle_layout_change);
    listen_always(&server->output_manager->events.apply, &self.manager_apply, handle_manager_apply);
    listen_always(&server->output_manager->events.test, &self.manager_test, handle_manager_test);
    listen_always(&wlr_output_power_manager_v1_create(server->display)->events.set_mode,
                  &self.power_mode, handle_power_mode);
}
