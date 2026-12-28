#include <stdlib.h>
#include <string.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_fractional_scale_v1.h>
#include <wlr/types/wlr_layer_shell_v1.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_xdg_shell.h>

#include "vapor.h"

#define CONSOLE_NAMESPACE "vapor-console"

static struct {
    struct server *server;
    struct wl_listener new_surface;
} self;

static enum layer scene_layer(enum zwlr_layer_shell_v1_layer layer) {
    switch (layer) {
    case ZWLR_LAYER_SHELL_V1_LAYER_BACKGROUND:
        return LAYER_BACKGROUND;
    case ZWLR_LAYER_SHELL_V1_LAYER_BOTTOM:
        return LAYER_BOTTOM;
    case ZWLR_LAYER_SHELL_V1_LAYER_TOP:
        return LAYER_TOP;
    default:
        return LAYER_OVERLAY;
    }
}

static void arrange_pass(struct output *output, struct wlr_box *usable, bool exclusive) {
    struct layer_surface *layer;
    wl_list_for_each(layer, &output->server->layer_surfaces, link) {
        if (layer->output == output && layer->surface->initialized &&
            (layer->surface->current.exclusive_zone > 0) == exclusive) {
            wlr_scene_layer_surface_v1_configure(layer->scene, &output->full, usable);
        }
    }
}

void layer_arrange(struct output *output) {
    struct wlr_box usable = output->full;
    arrange_pass(output, &usable, true);
    arrange_pass(output, &usable, false);
    if (!wlr_box_equal(&usable, &output->usable)) {
        output->usable = usable;
        stack_arrange(output->server);
    }
}

/* The bar and the panels move to the main screen. What belongs to a screen that is gone closes. */
void layer_screens_changed(struct server *server) {
    struct output *middle = output_main(server);
    struct layer_surface *layer, *next;
    wl_list_for_each_safe(layer, next, &server->layer_surfaces, link) {
        if (layer->output && !output_in_use(layer->output)) {
            layer->output = NULL;
        }
        if (!layer->output) {
            layer->surface->output = NULL;
        }
        if (layer->anywhere && middle && layer->output != middle) {
            layer->output = middle;
            layer->surface->output = middle->wlr_output;
        } else if (!layer->output && !layer->anywhere && !layer->closing) {
            layer->closing = true;
            layer->surface->output = NULL;
            wlr_layer_surface_v1_destroy(layer->surface);
        }
    }
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (output_in_use(output)) {
            layer_arrange(output);
        }
    }
}

struct layer_surface *layer_from(struct server *server, struct wlr_surface *surface) {
    struct wlr_layer_surface_v1 *found =
        wlr_layer_surface_v1_try_from_wlr_surface(wlr_surface_get_root_surface(surface));
    struct layer_surface *layer;
    wl_list_for_each(layer, &server->layer_surfaces, link) {
        if (layer->surface == found) {
            return layer;
        }
    }
    return NULL;
}

static bool wants_all_keys(const struct layer_surface *layer) {
    return layer->surface->surface->mapped &&
           layer->surface->current.layer >= ZWLR_LAYER_SHELL_V1_LAYER_TOP &&
           layer->surface->current.keyboard_interactive ==
               ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_EXCLUSIVE;
}

/* A question such as a password stays in front until it is answered. */
bool layer_holds_keys(const struct server *server) {
    return server->focused_layer && wants_all_keys(server->focused_layer);
}

void layer_focus(struct server *server, struct layer_surface *layer) {
    if (layer && layer->surface->current.keyboard_interactive ==
                     ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_NONE) {
        return;
    }
    if (server->focused_layer == layer || (layer && layer != server->focused_layer &&
                                           !wants_all_keys(layer) && layer_holds_keys(server))) {
        return;
    }
    server->focused_layer = layer;
    server->overview = server->overview && !layer;
    stack_arrange(server);
    stack_focus(server);
    output_schedule_all(server);
}

void layer_toggle_console(struct server *server) {
    if (server->locked || layer_holds_keys(server) || !server->console ||
        !server->console->surface->surface->mapped) {
        return;
    }
    layer_focus(server, server->focused_layer ? NULL : server->console);
}

static void handle_map(struct wl_listener *listener, void *data) {
    struct layer_surface *layer = wl_container_of(listener, layer, map);
    if (wants_all_keys(layer)) {
        layer_focus(layer->server, layer);
    }
}

static void handle_unmap(struct wl_listener *listener, void *data) {
    struct layer_surface *layer = wl_container_of(listener, layer, unmap);
    if (layer->server->focused_layer == layer) {
        layer_focus(layer->server, NULL);
    }
}

static void handle_commit(struct wl_listener *listener, void *data) {
    struct layer_surface *layer = wl_container_of(listener, layer, commit);
    const struct wlr_layer_surface_v1_state *state = &layer->surface->current;
    if (!layer->output) {
        return;
    }
    if (layer->surface->initial_commit) {
        wlr_fractional_scale_v1_notify_scale(layer->surface->surface,
                                             layer->output->wlr_output->scale);
        wlr_surface_set_preferred_buffer_scale(layer->surface->surface,
                                               (int32_t)(layer->output->wlr_output->scale + 0.99F));
    }
    if (layer->surface->initial_commit || state->committed) {
        wlr_scene_node_reparent(&layer->scene->tree->node,
                                layer->server->layers[scene_layer(state->layer)]);
        layer_arrange(layer->output);
        if (wants_all_keys(layer)) {
            layer_focus(layer->server, layer);
        } else if (layer->server->focused_layer == layer &&
                   state->keyboard_interactive ==
                       ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_NONE) {
            layer_focus(layer->server, NULL);
        }
    }
}

static void handle_new_popup(struct wl_listener *listener, void *data) {
    struct layer_surface *layer = wl_container_of(listener, layer, new_popup);
    popup_create(layer->server, data, layer->scene->tree);
}

static void handle_destroy(struct wl_listener *listener, void *data) {
    struct layer_surface *layer = wl_container_of(listener, layer, destroy);
    struct output *output = layer->output;
    if (layer->server->console == layer) {
        layer->server->console = NULL;
    }
    wl_list_remove(&layer->link);
    wl_list_remove(&layer->map.link);
    wl_list_remove(&layer->unmap.link);
    wl_list_remove(&layer->commit.link);
    wl_list_remove(&layer->new_popup.link);
    wl_list_remove(&layer->destroy.link);
    free(layer);
    if (output) {
        layer_arrange(output);
    }
}

static void handle_new_surface(struct wl_listener *listener, void *data) {
    struct server *server = self.server;
    struct wlr_layer_surface_v1 *surface = data;
    bool asked = surface->output != NULL;
    struct output *output = asked ? output_from(server, surface->output) : output_main(server);
    if (!output) {
        wlr_layer_surface_v1_destroy(surface);
        return;
    }
    surface->output = output->wlr_output;

    struct layer_surface *layer = calloc(1, sizeof(*layer));
    layer->server = server;
    layer->output = output;
    layer->anywhere = !asked;
    layer->surface = surface;
    layer->scene = wlr_scene_layer_surface_v1_create(
        server->layers[scene_layer(surface->pending.layer)], surface);
    if (strcmp(surface->namespace, CONSOLE_NAMESPACE) == 0) {
        server->console = layer;
    }
    wl_list_insert(server->layer_surfaces.prev, &layer->link);
    listen_to(&surface->surface->events.map, &layer->map, handle_map);
    listen_to(&surface->surface->events.unmap, &layer->unmap, handle_unmap);
    listen_to(&surface->surface->events.commit, &layer->commit, handle_commit);
    listen_to(&surface->events.new_popup, &layer->new_popup, handle_new_popup);
    listen_to(&surface->events.destroy, &layer->destroy, handle_destroy);
}

void layer_init(struct server *server) {
    self.server = server;
    wl_list_init(&server->layer_surfaces);
    listen_always(&wlr_layer_shell_v1_create(server->display, 5)->events.new_surface,
                  &self.new_surface, handle_new_surface);
}
