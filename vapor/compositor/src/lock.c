#include <stdlib.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_session_lock_v1.h>

#include "vapor.h"

static struct {
    struct server *server;
    struct wl_listener new_lock, new_surface, unlock, destroy;
} self;

struct lock_surface {
    struct wlr_session_lock_surface_v1 *surface;
    struct wl_listener map, destroy;
};

void lock_focus(struct server *server) {
    struct wlr_session_lock_surface_v1 *surface;
    if (server->lock) {
        wl_list_for_each(surface, &server->lock->surfaces, link) {
            if (surface->surface->mapped) {
                input_focus_surface(server, surface->surface);
                return;
            }
        }
    }
    input_focus_surface(server, NULL);
}

/* The cover stays up without a lock screen, so a crashed one never shows the desktop. */
void lock_resize(struct server *server) {
    static const float black[4] = {0.004F, 0.02F, 0.04F, 1};
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (!server->locked) {
            if (output->lock_cover) {
                wlr_scene_node_destroy(&output->lock_cover->node);
                output->lock_cover = NULL;
            }
            continue;
        }
        if (!output_in_use(output)) {
            continue;
        }
        if (!output->lock_cover) {
            output->lock_cover = wlr_scene_rect_create(server->layers[LAYER_LOCK], 0, 0, black);
            wlr_scene_node_lower_to_bottom(&output->lock_cover->node);
        }
        wlr_scene_rect_set_size(output->lock_cover, output->full.width, output->full.height);
        wlr_scene_node_set_position(&output->lock_cover->node, output->full.x, output->full.y);
    }
    struct wlr_session_lock_surface_v1 *surface;
    if (server->lock) {
        wl_list_for_each(surface, &server->lock->surfaces, link) {
            struct output *on = output_from(server, surface->output);
            if (on) {
                wlr_session_lock_surface_v1_configure(surface, (uint32_t)on->full.width,
                                                      (uint32_t)on->full.height);
            }
        }
    }
}

static void handle_surface_map(struct wl_listener *listener, void *data) {
    lock_focus(self.server);
}

static void handle_surface_destroy(struct wl_listener *listener, void *data) {
    struct lock_surface *item = wl_container_of(listener, item, destroy);
    wl_list_remove(&item->map.link);
    wl_list_remove(&item->destroy.link);
    free(item);
}

static void handle_new_surface(struct wl_listener *listener, void *data) {
    struct wlr_session_lock_surface_v1 *surface = data;
    struct output *output = output_from(self.server, surface->output);
    struct wlr_scene_tree *tree =
        wlr_scene_subsurface_tree_create(self.server->layers[LAYER_LOCK], surface->surface);
    if (output) {
        wlr_scene_node_set_position(&tree->node, output->full.x, output->full.y);
        wlr_session_lock_surface_v1_configure(surface, (uint32_t)output->full.width,
                                              (uint32_t)output->full.height);
    }
    struct lock_surface *item = calloc(1, sizeof(*item));
    item->surface = surface;
    listen_to(&surface->surface->events.map, &item->map, handle_surface_map);
    listen_to(&surface->events.destroy, &item->destroy, handle_surface_destroy);
}

static void handle_unlock(struct wl_listener *listener, void *data) { self.server->locked = false; }

static void handle_lock_destroy(struct wl_listener *listener, void *data) {
    wl_list_remove(&self.new_surface.link);
    wl_list_remove(&self.unlock.link);
    wl_list_remove(&self.destroy.link);
    self.server->lock = NULL;
    lock_resize(self.server);
    stack_focus(self.server);
}

static void handle_new_lock(struct wl_listener *listener, void *data) {
    struct wlr_session_lock_v1 *lock = data;
    if (self.server->lock) {
        wlr_session_lock_v1_destroy(lock);
        return;
    }
    self.server->lock = lock;
    self.server->locked = true;
    listen_to(&lock->events.new_surface, &self.new_surface, handle_new_surface);
    listen_to(&lock->events.unlock, &self.unlock, handle_unlock);
    listen_to(&lock->events.destroy, &self.destroy, handle_lock_destroy);
    lock_resize(self.server);
    stack_focus(self.server);
    wlr_session_lock_v1_send_locked(lock);
}

void lock_init(struct server *server) {
    self.server = server;
    listen_always(&wlr_session_lock_manager_v1_create(server->display)->events.new_lock,
                  &self.new_lock, handle_new_lock);
}
