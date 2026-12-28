#include <math.h>
#include <stdlib.h>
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

/* The screen that holds the windows: the first one that is turned on. */
struct output *output_main(struct server *server) {
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (output->wlr_output->enabled) {
            return output;
        }
    }
    return NULL;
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
    stack_arrange(server);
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

static void handle_new_output(struct wl_listener *listener, void *data) {
    struct server *server = self.server;
    struct wlr_output *wlr_output = data;
    wlr_output_init_render(wlr_output, server->allocator, server->renderer);

    if (!turn_on_somehow(server, wlr_output)) {
        wlr_log(WLR_ERROR, "Could not turn on screen %s", wlr_output->name);
    }

    struct output *output = calloc(1, sizeof(*output));
    output->server = server;
    output->wlr_output = wlr_output;
    listen_to(&wlr_output->events.frame, &output->frame, handle_frame);
    listen_to(&wlr_output->events.request_state, &output->request_state, handle_request_state);
    listen_to(&wlr_output->events.destroy, &output->destroy, handle_destroy);
    wl_list_insert(server->outputs.prev, &output->link);

    struct wlr_output_layout_output *place =
        wlr_output_layout_add_auto(server->output_layout, wlr_output);
    output->scene_output = wlr_scene_output_create(server->scene, wlr_output);
    wlr_scene_output_layout_add_output(server->scene_layout, place, output->scene_output);
}

static void handle_layout_change(struct wl_listener *listener, void *data) {
    struct server *server = self.server;
    struct wlr_output_configuration_v1 *config = wlr_output_configuration_v1_create();
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        wlr_output_layout_get_box(server->output_layout, output->wlr_output, &output->full);
        struct wlr_output_configuration_head_v1 *head =
            wlr_output_configuration_head_v1_create(config, output->wlr_output);
        head->state.x = output->full.x;
        head->state.y = output->full.y;
        layer_arrange(output);
    }
    wlr_output_manager_v1_set_configuration(server->output_manager, config);
    lock_resize(server);
    stack_arrange(server);
}

static void apply_configuration(struct server *server, struct wlr_output_configuration_v1 *config,
                                bool test_only) {
    size_t count = 0;
    struct wlr_backend_output_state *states =
        wlr_output_configuration_v1_build_state(config, &count);
    bool ok = states && (test_only ? wlr_backend_test(server->backend, states, count)
                                   : wlr_backend_commit(server->backend, states, count));
    if (ok && !test_only) {
        struct wlr_output_configuration_head_v1 *head;
        wl_list_for_each(head, &config->heads, link) {
            if (head->state.enabled) {
                wlr_output_layout_add(server->output_layout, head->state.output, head->state.x,
                                      head->state.y);
            } else {
                wlr_output_layout_remove(server->output_layout, head->state.output);
            }
        }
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
