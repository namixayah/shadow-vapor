#ifndef VAPOR_H
#define VAPOR_H

#include <stdbool.h>
#include <stdint.h>
#include <wayland-server-core.h>
#include <wlr/util/box.h>
#include <xkbcommon/xkbcommon.h>

struct wlr_surface;
struct wlr_keyboard;
struct wlr_output;
struct wlr_scene_tree;
struct wlr_xdg_popup;

/* Drawing order, back to front. */
enum layer {
    LAYER_BACKGROUND,
    LAYER_BOTTOM,
    LAYER_WINDOWS,
    LAYER_TOP,
    LAYER_FULLSCREEN,
    LAYER_OVERLAY,
    LAYER_X11_MENUS,
    LAYER_LOCK,
    LAYER_COUNT,
};

struct pose {
    double x, y, scale, alpha;
};

struct bind {
    struct wl_list link;
    uint32_t mods;
    xkb_keysym_t sym;
    char *command;
};

struct config {
    char *layout, *variant, *options;
    char *typing_apps; /* space separated app ids that work without a mouse */
    char *startup;
    bool natural_scroll, tap;
    double opacity; /* of apps that draw a solid background */
    double scale;   /* 0 chooses one from the screen's size */
    struct wl_list binds;
};

struct server {
    struct wl_display *display;
    struct wl_event_loop *loop;
    struct wlr_session *session;
    struct wlr_backend *backend;
    struct wlr_renderer *renderer;
    struct wlr_allocator *allocator;
    struct wlr_compositor *compositor;
    struct wlr_scene *scene;
    struct wlr_scene_output_layout *scene_layout;
    struct wlr_scene_tree *layers[LAYER_COUNT];
    struct wlr_output_layout *output_layout;
    struct wlr_xwayland *xwayland;
    struct wlr_seat *seat;
    struct wlr_cursor *cursor;
    struct wlr_xcursor_manager *cursor_theme;
    struct wlr_idle_notifier_v1 *idle_notifier;
    struct wlr_idle_inhibit_manager_v1 *idle_inhibit;
    struct wlr_pointer_constraints_v1 *constraints;
    struct wlr_pointer_constraint_v1 *constraint;
    struct wlr_relative_pointer_manager_v1 *relative_pointer;
    struct wlr_pointer_gestures_v1 *gestures;
    struct wlr_foreign_toplevel_manager_v1 *foreign_toplevels;
    struct wlr_output_manager_v1 *output_manager;
    struct wlr_session_lock_v1 *lock;

    struct config config;
    struct wl_list outputs;   /* output.link */
    char main_screen[32];     /* the chosen one for the bar and the command line, or empty */
    char active_screen[32];   /* where new windows open */
    struct wl_list windows;   /* window.link, front window first */
    struct wl_list keyboards; /* keyboard.link */
    struct wl_list layer_surfaces;
    struct wl_list ipc_clients;

    struct layer_surface *console;       /* the search and command line */
    struct layer_surface *focused_layer; /* has the keyboard instead of a window */
    struct wl_event_source *ghost_timer;
    uint32_t next_window_id;
    bool locked, overview, touch_off, keys_only;
    bool mouse_stays; /* asked for with a key, for when the mouse is needed after all */
    bool solid;       /* apps are not see-through for now */
    bool super_alone; /* Super was pressed and nothing else since */
    int swipe_fingers;
    double swipe_dx, swipe_dy;
};

enum side { SIDE_RIGHT, SIDE_LEFT, SIDE_ABOVE, SIDE_BELOW };

struct output {
    struct wl_list link;
    struct server *server;
    struct wlr_output *wlr_output;
    struct wlr_scene_output *scene_output;
    struct wlr_box full, usable;
    struct wlr_scene_rect *lock_cover;
    struct wl_listener frame, request_state, destroy;
    enum side side; /* of the main screen */
    bool cleared;   /* the window in front was minimized, so all of them are folders */
    bool drawn;
};

struct window {
    struct wl_list link;
    struct server *server;
    uint32_t id;
    struct wlr_xdg_toplevel *xdg; /* one of these two is set */
    struct wlr_xwayland_surface *x11;
    struct window *parent;
    char screen[32]; /* where it belongs. It waits on the main screen while that one is gone. */
    struct wlr_scene_tree *live;  /* the real window */
    struct wlr_scene_tree *ghost; /* a scaled copy, while it is moving or in the distance */
    struct wlr_foreign_toplevel_handle_v1 *foreign;
    struct wlr_box box;
    struct pose from, to, now;
    uint32_t moved_at;
    bool mapped, fullscreen, maximized, moving, dirty;

    struct wl_listener map, unmap, commit, destroy;
    struct wl_listener new_popup, request_fullscreen, request_maximize, request_minimize, set_title,
        set_app_id, set_parent;
    struct wl_listener associate, dissociate, request_configure, request_activate;
    struct wl_listener foreign_activate, foreign_close, foreign_maximize, foreign_minimize,
        foreign_fullscreen;
};

struct layer_surface {
    struct wl_list link;
    struct server *server;
    struct output *output;
    bool closing;
    bool anywhere; /* it asked for no screen, so it goes where the main screen is */
    struct wlr_layer_surface_v1 *surface;
    struct wlr_scene_layer_surface_v1 *scene;
    struct wl_listener map, unmap, commit, new_popup, destroy;
};

/* config.c */
void config_load(struct config *config);
void config_finish(struct config *config);
double config_opacity(const char *text);
bool config_is_typing_app(const struct config *config, const char *app_id);

/* output.c */
void output_init(struct server *server);
struct output *output_main(struct server *server);
struct output *output_panel(struct server *server);
struct output *output_from(struct server *server, struct wlr_output *wlr_output);
bool output_in_use(const struct output *output);
struct output *output_named(struct server *server, const char *name);
struct output *output_at(struct server *server, double x, double y);
struct output *output_beside(struct server *server, struct output *from, enum side side);
void output_activate(struct output *output);
bool output_set_main(struct server *server, const char *name);
void output_schedule_all(struct server *server);

/* input.c */
void input_init(struct server *server);
void input_focus_surface(struct server *server, struct wlr_surface *surface);
void input_update_mode(struct server *server);
void input_refresh_pointer(struct server *server);
void input_map_panel(struct server *server);
void input_keep_mouse(struct server *server, bool stays);

/* ime.c */
void ime_init(struct server *server);
void ime_focus(struct wlr_surface *surface);
bool ime_key(struct wlr_keyboard *keyboard, uint32_t time, uint32_t key, uint32_t state);
bool ime_modifiers(struct wlr_keyboard *keyboard);

/* window.c */
void window_init(struct server *server);
struct wlr_surface *window_surface(const struct window *window);
const char *window_title(const struct window *window);
const char *window_app_id(const struct window *window);
struct wlr_box window_geometry(const struct window *window);
void window_configure(struct window *window, struct wlr_box box);
void window_set_fullscreen(struct window *window, bool fullscreen);
void window_set_maximized(struct window *window, bool maximized);
void window_set_active(struct window *window, bool active);
void window_close(struct window *window);
void popup_create(struct server *server, struct wlr_xdg_popup *popup,
                  struct wlr_scene_tree *parent);

/* stack.c */
struct window *stack_front(struct server *server);
struct window *stack_find(struct server *server, uint32_t id);
struct window *stack_root(struct window *window);
struct output *stack_screen(struct window *window);
struct wlr_box stack_box(struct window *window);
void stack_minimize(struct window *window);
bool stack_folder(struct window *window, int *x, int *y);
void stack_send(struct window *window, struct output *output);
void stack_look_at(struct server *server, struct output *output);
void stack_add(struct window *window);
void stack_remove(struct window *window);
void stack_raise(struct window *window);
void stack_cycle(struct server *server, bool backwards);
void stack_set_overview(struct server *server, bool on);
void stack_toggle_fullscreen(struct server *server);
void stack_arrange(struct server *server);
void stack_fade(struct server *server);
bool stack_animate(struct server *server);
void stack_focus(struct server *server);
int stack_refresh_ghosts(void *data);

/* layer.c */
void layer_init(struct server *server);
void layer_arrange(struct output *output);
void layer_screens_changed(struct server *server);
void layer_focus(struct server *server, struct layer_surface *layer);
bool layer_holds_keys(const struct server *server);
void layer_toggle_console(struct server *server);
struct layer_surface *layer_from(struct server *server, struct wlr_surface *surface);

/* lock.c */
void lock_init(struct server *server);
void lock_resize(struct server *server);
void lock_focus(struct server *server);

/* ipc.c */
bool ipc_init(struct server *server);
void ipc_finish(struct server *server);
void ipc_changed(struct server *server);
void ipc_event(struct server *server, const char *name);

/* main.c */
uint32_t now_ms(void);
void spawn(const char *command);
void listen_to(struct wl_signal *signal, struct wl_listener *listener, wl_notify_func_t notify);
/* for listeners that stay until the compositor stops */
void listen_always(struct wl_signal *signal, struct wl_listener *listener, wl_notify_func_t notify);

#endif
