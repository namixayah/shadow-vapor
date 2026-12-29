#include <stdio.h>
#include <stdlib.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_foreign_toplevel_management_v1.h>
#include <wlr/types/wlr_fractional_scale_v1.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_server_decoration.h>
#include <wlr/types/wlr_xdg_activation_v1.h>
#include <wlr/types/wlr_xdg_decoration_v1.h>
#include <wlr/types/wlr_xdg_shell.h>
#include <wlr/util/edges.h>
#include <wlr/util/log.h>
#include <wlr/xwayland.h>
#include <xcb/xcb_icccm.h>

#include "vapor.h"

static struct {
    struct server *server;
    struct wl_listener new_toplevel, new_decoration, activate, new_x11, x11_ready;
} self;

struct popup {
    struct server *server;
    struct wlr_xdg_popup *popup;
    struct wlr_scene_tree *tree;
    struct wl_listener commit, new_popup, destroy;
};

struct x11_menu {
    struct server *server;
    struct wlr_xwayland_surface *surface;
    struct wlr_scene_tree *tree;
    struct wl_listener associate, dissociate, map, unmap, request_configure, set_geometry, destroy;
};

struct wlr_surface *window_surface(const struct window *window) {
    return window->xdg ? window->xdg->base->surface : window->x11->surface;
}

const char *window_title(const struct window *window) {
    const char *title = window->xdg ? window->xdg->title : window->x11->title;
    return title ? title : "";
}

const char *window_app_id(const struct window *window) {
    const char *id = window->xdg ? window->xdg->app_id : window->x11->class;
    return id ? id : "";
}

struct wlr_box window_geometry(const struct window *window) {
    if (window->xdg) {
        return window->xdg->base->geometry;
    }
    return (struct wlr_box){.width = window->x11->width, .height = window->x11->height};
}

void window_configure(struct window *window, struct wlr_box box) {
    if (window->xdg) {
        if (window->xdg->base->initialized &&
            (box.width != window->box.width || box.height != window->box.height)) {
            wlr_xdg_toplevel_set_size(window->xdg, box.width, box.height);
        }
    } else if (!wlr_box_equal(&box, &window->box)) {
        wlr_xwayland_surface_configure(window->x11, (int16_t)box.x, (int16_t)box.y,
                                       (uint16_t)box.width, (uint16_t)box.height);
    }
    window->box = box;
}

void window_set_active(struct window *window, bool active) {
    if (window->xdg) {
        if (window->xdg->base->initialized) {
            wlr_xdg_toplevel_set_activated(window->xdg, active);
        }
    } else {
        wlr_xwayland_surface_activate(window->x11, active);
        if (active) {
            wlr_xwayland_surface_restack(window->x11, NULL, XCB_STACK_MODE_ABOVE);
        }
    }
    if (window->foreign) {
        wlr_foreign_toplevel_handle_v1_set_activated(window->foreign, active);
    }
}

void window_close(struct window *window) {
    if (window->xdg) {
        wlr_xdg_toplevel_send_close(window->xdg);
    } else {
        wlr_xwayland_surface_close(window->x11);
    }
}

static struct window *find_parent(struct window *window) {
    struct window *other;
    wl_list_for_each(other, &window->server->windows, link) {
        if (window->xdg ? other->xdg && other->xdg == window->xdg->parent
                        : other->x11 && other->x11 == window->x11->parent) {
            return other;
        }
    }
    return NULL;
}

/* Without an output it opens on the screen that was used last. */
static void choose_screen(struct window *window, struct output *output) {
    if (!output) {
        output = output_named(window->server, window->server->active_screen);
    }
    if (!output) {
        output = output_main(window->server);
    }
    if (output) {
        snprintf(window->screen, sizeof(window->screen), "%s", output->wlr_output->name);
    }
}

static void handle_foreign_activate(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, foreign_activate);
    stack_raise(window);
}

static void handle_foreign_close(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, foreign_close);
    window_close(window);
}

static void handle_foreign_maximize(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, foreign_maximize);
    const struct wlr_foreign_toplevel_handle_v1_maximized_event *event = data;
    window_set_maximized(window, event->maximized);
}

static void handle_foreign_minimize(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, foreign_minimize);
    const struct wlr_foreign_toplevel_handle_v1_minimized_event *event = data;
    if (event->minimized) {
        stack_minimize(window);
    } else {
        stack_raise(window);
    }
}

static void handle_foreign_fullscreen(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, foreign_fullscreen);
    const struct wlr_foreign_toplevel_handle_v1_fullscreen_event *event = data;
    struct output *output = event->output ? output_from(window->server, event->output) : NULL;
    if (output) {
        choose_screen(window, output);
    }
    window_set_fullscreen(window, event->fullscreen);
}

static void handle_map(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, map);
    struct server *server = window->server;
    window->live = wlr_scene_tree_create(server->layers[LAYER_WINDOWS]);
    window->live->node.data = window;
    if (window->xdg) {
        window->xdg->base->data = wlr_scene_xdg_surface_create(window->live, window->xdg->base);
    } else {
        wlr_scene_subsurface_tree_create(window->live, window->x11->surface);
        window->fullscreen = window->x11->fullscreen;
    }
    if (!window->screen[0]) {
        choose_screen(window, NULL);
    }
    window->mapped = true;
    window->parent = find_parent(window);
    if (window->x11 && !window->parent) {
        window->maximized = true;
        wlr_xwayland_surface_set_maximized(window->x11, true, true);
    }
    window->foreign = wlr_foreign_toplevel_handle_v1_create(server->foreign_toplevels);
    wlr_foreign_toplevel_handle_v1_set_title(window->foreign, window_title(window));
    wlr_foreign_toplevel_handle_v1_set_app_id(window->foreign, window_app_id(window));
    wlr_foreign_toplevel_handle_v1_set_maximized(window->foreign, window->maximized);
    listen_to(&window->foreign->events.request_activate, &window->foreign_activate,
              handle_foreign_activate);
    listen_to(&window->foreign->events.request_close, &window->foreign_close, handle_foreign_close);
    listen_to(&window->foreign->events.request_maximize, &window->foreign_maximize,
              handle_foreign_maximize);
    listen_to(&window->foreign->events.request_minimize, &window->foreign_minimize,
              handle_foreign_minimize);
    listen_to(&window->foreign->events.request_fullscreen, &window->foreign_fullscreen,
              handle_foreign_fullscreen);
    stack_add(window);
}

static void handle_unmap(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, unmap);
    window->mapped = false;
    wl_list_remove(&window->foreign_activate.link);
    wl_list_remove(&window->foreign_close.link);
    wl_list_remove(&window->foreign_maximize.link);
    wl_list_remove(&window->foreign_minimize.link);
    wl_list_remove(&window->foreign_fullscreen.link);
    wlr_foreign_toplevel_handle_v1_destroy(window->foreign);
    window->foreign = NULL;
    stack_remove(window);
    wlr_scene_node_destroy(&window->live->node);
    window->live = NULL;
    if (window->xdg) {
        window->xdg->base->data = NULL;
    }
    window->box = (struct wlr_box){0};
    window->screen[0] = '\0';
}

static void handle_commit(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, commit);
    window->dirty = true;
    if (window->xdg && window->xdg->base->initial_commit) {
        struct wlr_output *asked = window->xdg->requested.fullscreen_output;
        choose_screen(window, asked ? output_from(window->server, asked) : NULL);
        const struct output *output = output_named(window->server, window->screen);
        if (output) {
            wlr_fractional_scale_v1_notify_scale(window->xdg->base->surface,
                                                 output->wlr_output->scale);
            wlr_surface_set_preferred_buffer_scale(window->xdg->base->surface,
                                                   (int32_t)(output->wlr_output->scale + 0.99F));
        }
        wlr_xdg_toplevel_set_wm_capabilities(window->xdg,
                                             WLR_XDG_TOPLEVEL_WM_CAPABILITIES_FULLSCREEN |
                                                 WLR_XDG_TOPLEVEL_WM_CAPABILITIES_MAXIMIZE |
                                                 WLR_XDG_TOPLEVEL_WM_CAPABILITIES_MINIMIZE);
        if (window->xdg->parent) {
            wlr_xdg_toplevel_set_size(window->xdg, 0, 0);
            return;
        }
        wlr_xdg_toplevel_set_tiled(window->xdg,
                                   WLR_EDGE_TOP | WLR_EDGE_BOTTOM | WLR_EDGE_LEFT | WLR_EDGE_RIGHT);
        window->fullscreen = window->xdg->requested.fullscreen;
        window->maximized = true; /* an app gets the whole screen until it is made smaller */
        wlr_xdg_toplevel_set_fullscreen(window->xdg, window->fullscreen);
        wlr_xdg_toplevel_set_maximized(window->xdg, window->maximized);
        window_configure(window, stack_box(window));
    } else if (window->mapped && window->parent) {
        struct wlr_box size = window_geometry(window);
        if (size.width != window->box.width || size.height != window->box.height) {
            stack_arrange(window->server);
        }
    }
}

static void handle_request_fullscreen(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, request_fullscreen);
    bool wanted = window->xdg ? window->xdg->requested.fullscreen : window->x11->fullscreen;
    if (window->mapped) {
        struct wlr_output *asked = window->xdg ? window->xdg->requested.fullscreen_output : NULL;
        if (wanted && asked && output_from(window->server, asked)) {
            choose_screen(window, output_from(window->server, asked));
        }
        window_set_fullscreen(window, wanted);
    } else if (window->xdg && window->xdg->base->initialized) {
        wlr_xdg_surface_schedule_configure(window->xdg->base);
    }
}

static void handle_request_minimize(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, request_minimize);
    const struct wlr_xwayland_minimize_event *event = window->x11 ? data : NULL;
    if (window->mapped && (!event || event->minimize)) {
        stack_minimize(window);
    }
}

static void handle_request_maximize(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, request_maximize);
    bool wanted = window->xdg ? window->xdg->requested.maximized
                              : window->x11->maximized_horz && window->x11->maximized_vert;
    if (window->mapped) {
        window_set_maximized(window, wanted);
    } else if (window->xdg && window->xdg->base->initialized) {
        wlr_xdg_surface_schedule_configure(window->xdg->base);
    }
}

static void handle_set_title(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, set_title);
    if (window->foreign) {
        wlr_foreign_toplevel_handle_v1_set_title(window->foreign, window_title(window));
        ipc_changed(window->server);
    }
}

static void handle_set_app_id(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, set_app_id);
    if (window->foreign) {
        wlr_foreign_toplevel_handle_v1_set_app_id(window->foreign, window_app_id(window));
        input_update_mode(window->server);
        ipc_changed(window->server);
    }
}

static void handle_set_parent(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, set_parent);
    if (window->mapped) {
        window->parent = find_parent(window);
        stack_arrange(window->server);
    }
}

void window_set_fullscreen(struct window *window, bool fullscreen) {
    window->fullscreen = fullscreen;
    if (window->xdg) {
        wlr_xdg_toplevel_set_fullscreen(window->xdg, fullscreen);
    } else {
        wlr_xwayland_surface_set_fullscreen(window->x11, fullscreen);
    }
    wlr_foreign_toplevel_handle_v1_set_fullscreen(window->foreign, fullscreen);
    stack_arrange(window->server);
    ipc_changed(window->server);
}

/* Fills everything below the bar. Dialogs keep the size they chose. */
void window_set_maximized(struct window *window, bool maximized) {
    if (window->xdg) {
        maximized = maximized && !window->parent;
        wlr_xdg_toplevel_set_maximized(window->xdg, maximized);
    } else {
        wlr_xwayland_surface_set_maximized(window->x11, maximized, maximized);
    }
    window->maximized = maximized;
    if (maximized && window->fullscreen) {
        window_set_fullscreen(window, false);
    }
    wlr_foreign_toplevel_handle_v1_set_maximized(window->foreign, maximized);
    stack_arrange(window->server);
    ipc_changed(window->server);
}

static struct window *window_create(struct server *server) {
    struct window *window = calloc(1, sizeof(*window));
    window->server = server;
    window->id = ++server->next_window_id;
    return window;
}

static void handle_xdg_destroy(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, destroy);
    wl_list_remove(&window->map.link);
    wl_list_remove(&window->unmap.link);
    wl_list_remove(&window->commit.link);
    wl_list_remove(&window->destroy.link);
    wl_list_remove(&window->new_popup.link);
    wl_list_remove(&window->request_fullscreen.link);
    wl_list_remove(&window->request_maximize.link);
    wl_list_remove(&window->request_minimize.link);
    wl_list_remove(&window->set_title.link);
    wl_list_remove(&window->set_app_id.link);
    wl_list_remove(&window->set_parent.link);
    free(window);
}

/* Menus and tooltips. An app waits for an answer to each one, and stands still without it. */
static void handle_new_popup(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, new_popup);
    struct wlr_xdg_popup *popup = data;
    if (window->live) {
        popup_create(window->server, popup, window->live);
    } else {
        wlr_xdg_popup_destroy(popup);
    }
}

static void handle_new_toplevel(struct wl_listener *listener, void *data) {
    struct wlr_xdg_toplevel *toplevel = data;
    struct window *window = window_create(self.server);
    window->xdg = toplevel;
    listen_to(&toplevel->base->surface->events.map, &window->map, handle_map);
    listen_to(&toplevel->base->surface->events.unmap, &window->unmap, handle_unmap);
    listen_to(&toplevel->base->surface->events.commit, &window->commit, handle_commit);
    listen_to(&toplevel->base->events.new_popup, &window->new_popup, handle_new_popup);
    listen_to(&toplevel->events.destroy, &window->destroy, handle_xdg_destroy);
    listen_to(&toplevel->events.request_fullscreen, &window->request_fullscreen,
              handle_request_fullscreen);
    listen_to(&toplevel->events.request_minimize, &window->request_minimize,
              handle_request_minimize);
    listen_to(&toplevel->events.request_maximize, &window->request_maximize,
              handle_request_maximize);
    listen_to(&toplevel->events.set_title, &window->set_title, handle_set_title);
    listen_to(&toplevel->events.set_app_id, &window->set_app_id, handle_set_app_id);
    listen_to(&toplevel->events.set_parent, &window->set_parent, handle_set_parent);
}

static void handle_popup_commit(struct wl_listener *listener, void *data) {
    struct popup *popup = wl_container_of(listener, popup, commit);
    if (!popup->popup->base->initial_commit) {
        return;
    }
    int x = 0;
    int y = 0;
    wlr_scene_node_coords(&popup->tree->node.parent->node, &x, &y);
    const struct output *output = output_at(popup->server, x, y);
    if (output) {
        struct wlr_box room = output->full;
        room.x -= x;
        room.y -= y;
        wlr_xdg_popup_unconstrain_from_box(popup->popup, &room);
    }
    wlr_xdg_surface_schedule_configure(popup->popup->base);
}

static void handle_nested_popup(struct wl_listener *listener, void *data) {
    struct popup *popup = wl_container_of(listener, popup, new_popup);
    popup_create(popup->server, data, popup->tree);
}

static void handle_popup_destroy(struct wl_listener *listener, void *data) {
    struct popup *popup = wl_container_of(listener, popup, destroy);
    wl_list_remove(&popup->commit.link);
    wl_list_remove(&popup->new_popup.link);
    wl_list_remove(&popup->destroy.link);
    free(popup);
}

void popup_create(struct server *server, struct wlr_xdg_popup *popup,
                  struct wlr_scene_tree *parent) {
    struct popup *item = calloc(1, sizeof(*item));
    item->server = server;
    item->popup = popup;
    item->tree = wlr_scene_xdg_surface_create(parent, popup->base);
    listen_to(&popup->base->surface->events.commit, &item->commit, handle_popup_commit);
    listen_to(&popup->base->events.new_popup, &item->new_popup, handle_nested_popup);
    listen_to(&popup->events.destroy, &item->destroy, handle_popup_destroy);
}

/* Windows draw no title bar of their own, and we draw none for them. */
static void handle_decoration_mode(struct wl_listener *listener, void *data) {
    struct wlr_xdg_toplevel_decoration_v1 *decoration = data;
    if (decoration->toplevel->base->initialized) {
        wlr_xdg_toplevel_decoration_v1_set_mode(decoration,
                                                WLR_XDG_TOPLEVEL_DECORATION_V1_MODE_SERVER_SIDE);
    }
}

struct decoration {
    struct wlr_xdg_toplevel_decoration_v1 *decoration;
    struct wl_listener request_mode, commit, destroy;
};

static void handle_decoration_commit(struct wl_listener *listener, void *data) {
    struct decoration *item = wl_container_of(listener, item, commit);
    if (item->decoration->toplevel->base->initial_commit) {
        handle_decoration_mode(NULL, item->decoration);
    }
}

static void handle_decoration_destroy(struct wl_listener *listener, void *data) {
    struct decoration *item = wl_container_of(listener, item, destroy);
    wl_list_remove(&item->request_mode.link);
    wl_list_remove(&item->commit.link);
    wl_list_remove(&item->destroy.link);
    free(item);
}

static void handle_new_decoration(struct wl_listener *listener, void *data) {
    struct wlr_xdg_toplevel_decoration_v1 *decoration = data;
    struct decoration *item = calloc(1, sizeof(*item));
    item->decoration = decoration;
    listen_to(&decoration->events.request_mode, &item->request_mode, handle_decoration_mode);
    listen_to(&decoration->toplevel->base->surface->events.commit, &item->commit,
              handle_decoration_commit);
    listen_to(&decoration->events.destroy, &item->destroy, handle_decoration_destroy);
    handle_decoration_mode(NULL, decoration);
}

static void handle_activate(struct wl_listener *listener, void *data) {
    const struct wlr_xdg_activation_v1_request_activate_event *event = data;
    struct window *window;
    wl_list_for_each(window, &self.server->windows, link) {
        /* A token without a seat did not come from a key press or a click. */
        if (window_surface(window) == event->surface && event->token->seat) {
            stack_raise(window);
            return;
        }
    }
}

static void handle_menu_map(struct wl_listener *listener, void *data) {
    struct x11_menu *menu = wl_container_of(listener, menu, map);
    menu->tree = wlr_scene_subsurface_tree_create(menu->server->layers[LAYER_X11_MENUS],
                                                  menu->surface->surface);
    wlr_scene_node_set_position(&menu->tree->node, menu->surface->x, menu->surface->y);
    if (wlr_xwayland_surface_override_redirect_wants_focus(menu->surface)) {
        input_focus_surface(menu->server, menu->surface->surface);
    }
}

static void handle_menu_unmap(struct wl_listener *listener, void *data) {
    struct x11_menu *menu = wl_container_of(listener, menu, unmap);
    wlr_scene_node_destroy(&menu->tree->node);
    menu->tree = NULL;
    stack_focus(menu->server);
}

static void handle_menu_geometry(struct wl_listener *listener, void *data) {
    struct x11_menu *menu = wl_container_of(listener, menu, set_geometry);
    if (menu->tree) {
        wlr_scene_node_set_position(&menu->tree->node, menu->surface->x, menu->surface->y);
    }
}

static void handle_menu_configure(struct wl_listener *listener, void *data) {
    struct x11_menu *menu = wl_container_of(listener, menu, request_configure);
    const struct wlr_xwayland_surface_configure_event *event = data;
    wlr_xwayland_surface_configure(menu->surface, event->x, event->y, event->width, event->height);
}

static void handle_menu_associate(struct wl_listener *listener, void *data) {
    struct x11_menu *menu = wl_container_of(listener, menu, associate);
    listen_to(&menu->surface->surface->events.map, &menu->map, handle_menu_map);
    listen_to(&menu->surface->surface->events.unmap, &menu->unmap, handle_menu_unmap);
}

static void handle_menu_dissociate(struct wl_listener *listener, void *data) {
    struct x11_menu *menu = wl_container_of(listener, menu, dissociate);
    wl_list_remove(&menu->map.link);
    wl_list_remove(&menu->unmap.link);
}

static void handle_menu_destroy(struct wl_listener *listener, void *data) {
    struct x11_menu *menu = wl_container_of(listener, menu, destroy);
    wl_list_remove(&menu->associate.link);
    wl_list_remove(&menu->dissociate.link);
    wl_list_remove(&menu->request_configure.link);
    wl_list_remove(&menu->set_geometry.link);
    wl_list_remove(&menu->destroy.link);
    free(menu);
}

static void handle_associate(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, associate);
    listen_to(&window->x11->surface->events.map, &window->map, handle_map);
    listen_to(&window->x11->surface->events.unmap, &window->unmap, handle_unmap);
    listen_to(&window->x11->surface->events.commit, &window->commit, handle_commit);
}

static void handle_dissociate(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, dissociate);
    wl_list_remove(&window->map.link);
    wl_list_remove(&window->unmap.link);
    wl_list_remove(&window->commit.link);
}

static void handle_request_configure(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, request_configure);
    const struct wlr_xwayland_surface_configure_event *event = data;
    if (window->mapped && !window->parent) {
        wlr_xwayland_surface_configure(window->x11, (int16_t)window->box.x, (int16_t)window->box.y,
                                       (uint16_t)window->box.width, (uint16_t)window->box.height);
    } else {
        wlr_xwayland_surface_configure(window->x11, event->x, event->y, event->width,
                                       event->height);
    }
}

static void handle_request_activate(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, request_activate);
    if (window->mapped) {
        stack_raise(window);
    }
}

static void handle_x11_destroy(struct wl_listener *listener, void *data) {
    struct window *window = wl_container_of(listener, window, destroy);
    wl_list_remove(&window->associate.link);
    wl_list_remove(&window->dissociate.link);
    wl_list_remove(&window->destroy.link);
    wl_list_remove(&window->request_configure.link);
    wl_list_remove(&window->request_activate.link);
    wl_list_remove(&window->request_fullscreen.link);
    wl_list_remove(&window->request_maximize.link);
    wl_list_remove(&window->request_minimize.link);
    wl_list_remove(&window->set_title.link);
    wl_list_remove(&window->set_app_id.link);
    wl_list_remove(&window->set_parent.link);
    free(window);
}

static void handle_new_x11(struct wl_listener *listener, void *data) {
    struct wlr_xwayland_surface *surface = data;
    if (surface->override_redirect) {
        struct x11_menu *menu = calloc(1, sizeof(*menu));
        menu->server = self.server;
        menu->surface = surface;
        listen_to(&surface->events.associate, &menu->associate, handle_menu_associate);
        listen_to(&surface->events.dissociate, &menu->dissociate, handle_menu_dissociate);
        listen_to(&surface->events.request_configure, &menu->request_configure,
                  handle_menu_configure);
        listen_to(&surface->events.set_geometry, &menu->set_geometry, handle_menu_geometry);
        listen_to(&surface->events.destroy, &menu->destroy, handle_menu_destroy);
        return;
    }
    struct window *window = window_create(self.server);
    window->x11 = surface;
    listen_to(&surface->events.associate, &window->associate, handle_associate);
    listen_to(&surface->events.dissociate, &window->dissociate, handle_dissociate);
    listen_to(&surface->events.destroy, &window->destroy, handle_x11_destroy);
    listen_to(&surface->events.request_configure, &window->request_configure,
              handle_request_configure);
    listen_to(&surface->events.request_activate, &window->request_activate,
              handle_request_activate);
    listen_to(&surface->events.request_fullscreen, &window->request_fullscreen,
              handle_request_fullscreen);
    listen_to(&surface->events.request_minimize, &window->request_minimize,
              handle_request_minimize);
    listen_to(&surface->events.request_maximize, &window->request_maximize,
              handle_request_maximize);
    listen_to(&surface->events.set_title, &window->set_title, handle_set_title);
    listen_to(&surface->events.set_class, &window->set_app_id, handle_set_app_id);
    listen_to(&surface->events.set_parent, &window->set_parent, handle_set_parent);
}

static void handle_x11_ready(struct wl_listener *listener, void *data) {
    wlr_xwayland_set_seat(self.server->xwayland, self.server->seat);
}

void window_init(struct server *server) {
    self.server = server;
    struct wlr_xdg_shell *shell = wlr_xdg_shell_create(server->display, 6);
    listen_always(&shell->events.new_toplevel, &self.new_toplevel, handle_new_toplevel);
    listen_always(
        &wlr_xdg_decoration_manager_v1_create(server->display)->events.new_toplevel_decoration,
        &self.new_decoration, handle_new_decoration);
    wlr_server_decoration_manager_set_default_mode(
        wlr_server_decoration_manager_create(server->display),
        WLR_SERVER_DECORATION_MANAGER_MODE_SERVER);
    listen_always(&wlr_xdg_activation_v1_create(server->display)->events.request_activate,
                  &self.activate, handle_activate);
    server->foreign_toplevels = wlr_foreign_toplevel_manager_v1_create(server->display);

    server->xwayland = wlr_xwayland_create(server->display, server->compositor, true);
    if (!server->xwayland) {
        wlr_log(WLR_ERROR, "Xwayland is missing, so older X11 apps will not open");
        return;
    }
    setenv("DISPLAY", server->xwayland->display_name, true);
    listen_always(&server->xwayland->events.new_surface, &self.new_x11, handle_new_x11);
    listen_always(&server->xwayland->events.ready, &self.x11_ready, handle_x11_ready);
}
