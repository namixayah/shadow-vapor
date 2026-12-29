#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_layer_shell_v1.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_xdg_shell.h>
#include <wlr/xwayland.h>

#include "vapor.h"

#define MOVE_MS 450
#define GHOST_REFRESH_MS 1000

/* Where one buffer of a window sits inside the window, at full size. */
struct piece {
    int x, y, width, height;
    float alpha;
    struct wl_listener destroy;
};

/* A window that is not in front is a folder, which the shell draws. They start at the bottom right,
 * where they are the least in the way of what an app writes on top of them. */
#define FOLDER_WIDTH 128
#define FOLDER_HEIGHT 116
#define FOLDER_MARGIN 24

struct window *stack_root(struct window *window) {
    while (window->parent) {
        window = window->parent;
    }
    return window;
}

struct window *stack_front(struct server *server) {
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        const struct output *output = stack_screen(window);
        if (!output || !output->cleared) {
            return stack_root(window);
        }
    }
    return NULL;
}

struct window *stack_find(struct server *server, uint32_t id) {
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        if (window->id == id) {
            return window;
        }
    }
    return NULL;
}

struct output *stack_screen(struct window *window) {
    struct output *output = output_named(window->server, stack_root(window)->screen);
    return output ? output : output_main(window->server);
}

/* The window in front on one screen, unless that was minimized. */
static struct window *front_on(struct server *server, const struct output *output) {
    if (output && output->cleared) {
        return NULL;
    }
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        if (stack_screen(window) == output) {
            return stack_root(window);
        }
    }
    return NULL;
}

/* Vapor's own windows have no background of their own. */
static bool is_own(const struct window *window) {
    static const char own[] = "org.shadowvapor.";
    const char *id = window_app_id(window);
    return id && strncmp(id, own, sizeof(own) - 1) == 0;
}

/* From edge to edge. A maximized window also takes the place of the command line. */
struct wlr_box stack_box(struct window *window) {
    const struct output *output = stack_screen(window);
    if (!output) {
        return (struct wlr_box){.width = 960, .height = 600};
    }
    if (window->fullscreen) {
        return output->full;
    }
    struct wlr_box box = output->usable;
    if (window->maximized) {
        box.height = output->full.y + output->full.height - box.y;
    }
    if (is_own(window)) {
        box = (struct wlr_box){box.x + 8, box.y + 4, box.width - 16, box.height - 8};
    }
    return box;
}

static void destroy_piece(struct wl_listener *listener, void *data) {
    struct piece *piece = wl_container_of(listener, piece, destroy);
    wl_list_remove(&piece->destroy.link);
    free(piece);
}

static void copy_pieces(struct wlr_scene_tree *from, struct wlr_scene_tree *to, int x, int y) {
    struct wlr_scene_node *node;
    wl_list_for_each(node, &from->children, link) {
        if (!node->enabled) {
            continue;
        }
        if (node->type == WLR_SCENE_NODE_TREE) {
            copy_pieces(wlr_scene_tree_from_node(node), to, x + node->x, y + node->y);
            continue;
        }
        if (node->type != WLR_SCENE_NODE_BUFFER) {
            continue;
        }
        struct wlr_scene_buffer *source = wlr_scene_buffer_from_node(node);
        struct wlr_scene_surface *surface = wlr_scene_surface_try_from_buffer(source);
        if (!surface || !surface->surface->buffer) {
            continue;
        }
        struct wlr_scene_buffer *copy =
            wlr_scene_buffer_create(to, &surface->surface->buffer->base);
        struct piece *piece = calloc(1, sizeof(*piece));
        piece->x = x + node->x;
        piece->y = y + node->y;
        piece->width = source->dst_width;
        piece->height = source->dst_height;
        piece->alpha = source->opacity;
        copy->node.data = piece;
        listen_to(&copy->node.events.destroy, &piece->destroy, destroy_piece);
        wlr_scene_buffer_set_source_box(copy, &source->src_box);
        wlr_scene_buffer_set_transform(copy, source->transform);
    }
}

static void pose_ghost(struct window *window) {
    struct pose now = window->now;
    wlr_scene_node_set_enabled(&window->ghost->node, now.alpha > 0.01);
    wlr_scene_node_set_position(&window->ghost->node, (int)round(now.x), (int)round(now.y));
    struct wlr_scene_node *node;
    wl_list_for_each(node, &window->ghost->children, link) {
        const struct piece *piece = node->data;
        struct wlr_scene_buffer *buffer = wlr_scene_buffer_from_node(node);
        wlr_scene_node_set_position(node, (int)round(piece->x * now.scale),
                                    (int)round(piece->y * now.scale));
        wlr_scene_buffer_set_dest_size(buffer, (int)fmax(1, round(piece->width * now.scale)),
                                       (int)fmax(1, round(piece->height * now.scale)));
        wlr_scene_buffer_set_opacity(buffer, (float)now.alpha * piece->alpha);
    }
}

/* The parts of a window that are drawn, from bottom to top. */
struct part {
    struct wlr_scene_buffer *buffer;
    struct wlr_surface *surface;
    struct wlr_box box;
    bool menu;
};

#define MAX_PARTS 64
struct parts {
    struct part list[MAX_PARTS];
    int count;
};

static void add_part(struct wlr_scene_buffer *buffer, int x, int y, void *data) {
    struct parts *parts = data;
    struct wlr_scene_surface *scene = wlr_scene_surface_try_from_buffer(buffer);
    if (!scene || parts->count == MAX_PARTS) {
        return;
    }
    struct wlr_surface *surface = scene->surface;
    parts->list[parts->count++] = (struct part){
        .buffer = buffer,
        .surface = surface,
        .box = {x, y, surface->current.width, surface->current.height},
        .menu = wlr_xdg_popup_try_from_wlr_surface(wlr_surface_get_root_surface(surface)) != NULL,
    };
}

static bool is_solid(const struct part *part) {
    pixman_box32_t all = {0, 0, part->box.width, part->box.height};
    return pixman_region32_contains_rectangle(&part->surface->opaque_region, &all) ==
           PIXMAN_REGION_IN;
}

/*
 * Some apps draw several solid layers on top of each other. Each being see-through would add up to
 * a solid window again, so what a solid layer hides anyway is left out.
 */
static bool is_hidden(const struct parts *parts, int index) {
    const struct part *part = &parts->list[index];
    for (int i = index + 1; i < parts->count; i++) {
        const struct part *above = &parts->list[i];
        struct wlr_box shared;
        if (!above->menu && is_solid(above) &&
            wlr_box_intersection(&shared, &part->box, &above->box) &&
            (double)shared.width * shared.height > 0.9 * part->box.width * part->box.height) {
            return true;
        }
    }
    return false;
}

static double window_opacity(const struct window *window) {
    if (window->server->solid || window->fullscreen || is_own(window)) {
        return 1;
    }
    /* A dialog lies on top of its app, where the text underneath would shine through. */
    return window->parent ? fmax(0.94, window->server->config.opacity)
                          : window->server->config.opacity;
}

static void fade(struct window *window, double dim) {
    double opacity = window_opacity(window);
    struct parts parts = {0};
    wlr_scene_node_for_each_buffer(&window->live->node, add_part, &parts);
    for (int i = 0; i < parts.count; i++) {
        const struct part *part = &parts.list[i];
        double alpha = part->menu ? 1 : opacity;
        if (!part->menu && opacity < 1 && is_hidden(&parts, i)) {
            alpha = 0.002; /* not nothing, or the app is told that nobody sees it */
        }
        wlr_scene_buffer_set_opacity(part->buffer, (float)(alpha * dim));
    }
}

/* After the opacity changed. Windows in the distance follow within a second. */
void stack_fade(struct server *server) {
    struct window *window;
    wl_list_for_each(window, &server->windows, link) { window->dirty = true; }
    output_schedule_all(server);
}

static void make_ghost(struct window *window) {
    struct wlr_scene_tree *old = window->ghost;
    window->ghost = wlr_scene_tree_create(window->server->layers[LAYER_WINDOWS]);
    window->ghost->node.data = window;
    wlr_scene_node_set_enabled(&window->live->node, true);
    fade(window, 1);
    copy_pieces(window->live, window->ghost, 0, 0);
    if (old) {
        wlr_scene_node_place_above(&window->ghost->node, &old->node);
        wlr_scene_node_destroy(&old->node);
    }
    wlr_scene_node_set_enabled(&window->live->node, false);
    window->dirty = false;
    pose_ghost(window);
}

static void show_live(struct window *window) {
    if (window->ghost) {
        wlr_scene_node_destroy(&window->ghost->node);
        window->ghost = NULL;
    }
    wlr_scene_node_set_position(&window->live->node, window->box.x, window->box.y);
    wlr_scene_node_set_enabled(&window->live->node, true);
}

static bool is_live(struct window *window) {
    return !window->server->overview &&
           stack_root(window) == front_on(window->server, stack_screen(window));
}

static bool same_pose(struct pose a, struct pose b) {
    return fabs(a.x - b.x) < 0.5 && fabs(a.y - b.y) < 0.5 && fabs(a.scale - b.scale) < 0.001 &&
           fabs(a.alpha - b.alpha) < 0.001;
}

static void move_to(struct window *window, struct pose target) {
    if (same_pose(window->to, target)) {
        return;
    }
    window->from = window->now;
    window->to = target;
    window->moved_at = now_ms();
    window->moving = true;
    if (!window->ghost) {
        make_ghost(window);
    }
}

/* Moves every window one step. Returns whether anything is still moving. */
bool stack_animate(struct server *server) {
    bool moving = false;
    const double dim = server->focused_layer && server->focused_layer == server->console ? 0.45 : 1;
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        if (window->moving) {
            double t = fmin(1, (now_ms() - window->moved_at) / (double)MOVE_MS);
            double ease = 1 - pow(1 - t, 3);
            struct pose a = window->from;
            struct pose b = window->to;
            window->now = (struct pose){
                a.x + (b.x - a.x) * ease,
                a.y + (b.y - a.y) * ease,
                a.scale + (b.scale - a.scale) * ease,
                a.alpha + (b.alpha - a.alpha) * ease,
            };
            window->moving = t < 1;
            moving = moving || window->moving;
            pose_ghost(window);
            if (!window->moving && is_live(window)) {
                show_live(window);
                input_refresh_pointer(server);
            }
        }
        if (!window->ghost) {
            fade(window, dim);
        }
    }
    return moving;
}

static void send_frame_done(struct wlr_surface *surface, int x, int y, void *data) {
    wlr_surface_send_frame_done(surface, data);
}

/* Windows in the distance draw once a second, which keeps them alive but idle. */
int stack_refresh_ghosts(void *data) {
    struct server *server = data;
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        if (!window->ghost || window->moving) {
            continue;
        }
        if (window->dirty) {
            make_ghost(window);
        }
        wlr_surface_for_each_surface(window_surface(window), send_frame_done, &now);
    }
    wl_event_source_timer_update(server->ghost_timer, GHOST_REFRESH_MS);
    return 0;
}

static struct pose overview_pose(const struct output *output, struct wlr_box box, int index,
                                 int count) {
    struct wlr_box room = output->usable;
    int columns = count <= 2 ? (count < 1 ? 1 : count) : count <= 4 ? 2 : 3;
    int rows = (count + columns - 1) / columns;
    int column = index % columns;
    int row = index / columns;
    double cell_w = (double)room.width / columns;
    double cell_h = (double)room.height / rows;
    double scale = fmin(1, fmin(cell_w * 0.92 / box.width, cell_h * 0.92 / box.height));
    return (struct pose){
        .x = room.x + cell_w * column + (cell_w - box.width * scale) / 2,
        .y = room.y + cell_h * row + (cell_h - box.height * scale) / 2,
        .scale = scale,
        .alpha = 1,
    };
}

/* Folders keep the order in which the windows were opened. Returns the middle of one. */
static void folder_place(struct window *window, const struct output *output, int *x, int *y) {
    const struct window *front = front_on(window->server, output);
    int index = 0;
    struct window *other;
    wl_list_for_each(other, &window->server->windows, link) {
        index += !other->parent && other != front && other->id < window->id &&
                 stack_screen(other) == output;
    }
    struct wlr_box room = output->usable;
    int columns = (int)fmax(1, (room.width - 2 * FOLDER_MARGIN) / FOLDER_WIDTH);
    *x = room.x + room.width - FOLDER_MARGIN - FOLDER_WIDTH * (index % columns) - FOLDER_WIDTH / 2;
    *y = room.y + room.height - FOLDER_MARGIN - FOLDER_HEIGHT * (index / columns) -
         FOLDER_HEIGHT / 2;
}

/* Where the shell should draw the folder of a window, on its own screen. */
bool stack_folder(struct window *window, int *x, int *y) {
    const struct output *output = stack_screen(window);
    if (!output || window->parent || window->server->overview ||
        window == front_on(window->server, output)) {
        return false;
    }
    folder_place(window, output, x, y);
    *x -= output->full.x;
    *y -= output->full.y;
    return true;
}

/* The window shrinks into its folder. */
static struct pose folder_pose(struct window *window, const struct output *output) {
    int x = 0;
    int y = 0;
    folder_place(window, output, &x, &y);
    double scale = 64.0 / fmax(64, window->box.width);
    return (struct pose){x - window->box.width * scale / 2, y - window->box.height * scale / 2,
                         scale, 0};
}

static void arrange_on(struct server *server, struct output *output) {
    const struct window *front = front_on(server, output);
    struct window *window;
    int count = 0;
    wl_list_for_each(window, &server->windows, link) {
        count += !window->parent && stack_screen(window) == output;
    }
    int depth = 0;
    wl_list_for_each(window, &server->windows, link) {
        if (window->parent || stack_screen(window) != output) {
            continue;
        }
        window_configure(window, stack_box(window));
        struct pose pose = {window->box.x, window->box.y, 1, 1};
        if (server->overview) {
            pose = overview_pose(output, window->box, depth, count);
        } else if (window != front) {
            pose = folder_pose(window, output);
        }
        depth++;
        move_to(window, pose);
    }
}

void stack_arrange(struct server *server) {
    if (!output_main(server)) {
        return;
    }
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (output_in_use(output)) {
            arrange_on(server, output);
        }
    }

    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        if (!window->parent) {
            continue;
        }
        struct wlr_box over = stack_root(window)->box;
        struct wlr_box size = window_geometry(window);
        struct wlr_box box = {over.x + (over.width - size.width) / 2,
                              over.y + (over.height - size.height) / 2, size.width, size.height};
        if (window->x11) {
            window_configure(window, box);
        }
        window->box = box;
        move_to(window, (struct pose){box.x, box.y, 1, is_live(window) ? 1 : 0});
        if (!window->moving) {
            show_live(window);
            wlr_scene_node_set_enabled(&window->live->node, is_live(window));
        }
    }

    /* The command line makes room for a maximized window until it is called. */
    if (server->console) {
        const struct window *front = front_on(server, server->console->output);
        bool shown = !front || !front->maximized || server->overview ||
                     server->focused_layer == server->console;
        wlr_scene_node_set_enabled(&server->console->scene->tree->node,
                                   shown && server->console->surface->surface->mapped);
    }

    /* A fullscreen window covers the bar, but not a line that is being typed. */
    bool may_cover = !server->overview && !server->focused_layer;
    wl_list_for_each_reverse(window, &server->windows, link) {
        bool covers = may_cover && is_live(window) && stack_root(window)->fullscreen;
        struct wlr_scene_tree *home = server->layers[covers ? LAYER_FULLSCREEN : LAYER_WINDOWS];
        wlr_scene_node_reparent(&window->live->node, home);
        wlr_scene_node_raise_to_top(&window->live->node);
        if (window->ghost) {
            wlr_scene_node_reparent(&window->ghost->node, home);
            wlr_scene_node_raise_to_top(&window->ghost->node);
        }
    }
    output_schedule_all(server);
}

void stack_focus(struct server *server) {
    if (server->locked) {
        lock_focus(server);
        return;
    }
    struct window *top = NULL;
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        const struct output *output = stack_screen(window);
        top = top || (output && output->cleared) ? top : window;
        window_set_active(window, window == top && !server->focused_layer);
    }
    if (server->focused_layer) {
        input_focus_surface(server, server->focused_layer->surface->surface);
    } else {
        input_focus_surface(server, top && !server->overview ? window_surface(top) : NULL);
    }
    input_update_mode(server);
    ipc_changed(server);
}

static void to_front(struct window *window) {
    struct server *server = window->server;
    struct window *root = stack_root(window);
    struct wl_list family;
    wl_list_init(&family);
    struct window *other, *next;
    wl_list_for_each_safe(other, next, &server->windows, link) {
        if (stack_root(other) == root) {
            wl_list_remove(&other->link);
            wl_list_insert(family.prev, &other->link);
        }
    }
    wl_list_insert_list(&server->windows, &family);
    if (window != root) {
        wl_list_remove(&window->link);
        wl_list_insert(&server->windows, &window->link);
    }
}

void stack_raise(struct window *window) {
    struct server *server = window->server;
    to_front(window);
    struct output *output = stack_screen(window);
    if (output) {
        output->cleared = false;
        output_activate(output);
    }
    struct window *root = stack_root(window);
    if (root->x11) {
        wlr_xwayland_surface_set_minimized(root->x11, false);
    }
    server->overview = false;
    if (!layer_holds_keys(server)) {
        server->focused_layer = NULL;
    }
    stack_arrange(server);
    stack_focus(server);
}

void stack_add(struct window *window) {
    struct server *server = window->server;
    struct wlr_box box = stack_box(stack_root(window));
    window->now = (struct pose){box.x - box.width * 0.04, box.y - box.height * 0.04, 1.08, 0};
    window->to = (struct pose){0};
    wl_list_insert(&server->windows, &window->link);
    stack_raise(window);
}

void stack_remove(struct window *window) {
    struct server *server = window->server;
    wl_list_remove(&window->link);
    struct window *other;
    wl_list_for_each(other, &server->windows, link) {
        if (other->parent == window) {
            other->parent = window->parent;
        }
    }
    if (window->ghost) {
        wlr_scene_node_destroy(&window->ghost->node);
        window->ghost = NULL;
    }
    window->moving = false;
    stack_arrange(server);
    stack_focus(server);
}

/* Clears the screen. The windows wait as folders, and Alt+Tab brings the last one back. */
void stack_minimize(struct window *window) {
    struct server *server = window->server;
    struct output *output = stack_screen(window);
    window = stack_root(window);
    if (!output || window != front_on(server, output)) {
        return;
    }
    output->cleared = true;
    server->overview = false;
    if (window->x11) {
        wlr_xwayland_surface_set_minimized(window->x11, true);
    }
    stack_arrange(server);
    stack_focus(server);
}

void stack_send(struct window *window, struct output *output) {
    window = stack_root(window);
    snprintf(window->screen, sizeof(window->screen), "%s", output->wlr_output->name);
    stack_raise(window);
}

/* Moves the keyboard to another screen. New windows open there from now on. */
void stack_look_at(struct server *server, struct output *output) {
    struct window *front = front_on(server, output);
    if (front) {
        stack_raise(front);
    }
    output_activate(output);
}

/* Forwards is the window used last, backwards the one that has waited longest. */
void stack_cycle(struct server *server, bool backwards) {
    struct window *front = stack_front(server);
    struct window *next = NULL;
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        if (window->parent || window == front) {
            continue;
        }
        next = window;
        if (!backwards) {
            break;
        }
    }
    if (next) {
        stack_raise(next);
    }
}

void stack_set_overview(struct server *server, bool on) {
    if (server->locked || layer_holds_keys(server)) {
        return;
    }
    server->overview = on && !wl_list_empty(&server->windows);
    server->focused_layer = NULL;
    stack_arrange(server);
    stack_focus(server);
}

void stack_toggle_fullscreen(struct server *server) {
    struct window *front = stack_front(server);
    if (front) {
        window_set_fullscreen(front, !front->fullscreen);
    }
}
