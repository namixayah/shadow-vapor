#include <execinfo.h>
#include <getopt.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <wlr/backend.h>
#include <wlr/render/allocator.h>
#include <wlr/render/wlr_renderer.h>
#include <wlr/types/wlr_alpha_modifier_v1.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_cursor.h>
#include <wlr/types/wlr_data_control_v1.h>
#include <wlr/types/wlr_data_device.h>
#include <wlr/types/wlr_drm.h>
#include <wlr/types/wlr_export_dmabuf_v1.h>
#include <wlr/types/wlr_ext_data_control_v1.h>
#include <wlr/types/wlr_ext_image_capture_source_v1.h>
#include <wlr/types/wlr_ext_image_copy_capture_v1.h>
#include <wlr/types/wlr_fractional_scale_v1.h>
#include <wlr/types/wlr_linux_dmabuf_v1.h>
#include <wlr/types/wlr_linux_drm_syncobj_v1.h>
#include <wlr/types/wlr_output_layout.h>
#include <wlr/types/wlr_presentation_time.h>
#include <wlr/types/wlr_primary_selection_v1.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_screencopy_v1.h>
#include <wlr/types/wlr_security_context_v1.h>
#include <wlr/types/wlr_single_pixel_buffer_v1.h>
#include <wlr/types/wlr_subcompositor.h>
#include <wlr/types/wlr_viewporter.h>
#include <wlr/types/wlr_xcursor_manager.h>
#include <wlr/types/wlr_xdg_foreign_registry.h>
#include <wlr/types/wlr_xdg_foreign_v1.h>
#include <wlr/types/wlr_xdg_foreign_v2.h>
#include <wlr/types/wlr_xdg_output_v1.h>
#include <wlr/util/log.h>
#include <wlr/xwayland.h>

#include "vapor.h"

static struct {
    struct server server;
    struct wlr_security_context_manager_v1 *security;
    struct wl_listener renderer_lost;
    struct wl_event_source *graphics_timer;
    int graphics_tries; /* 0 while the graphics work */
} self;

#define GRAPHICS_TRIES 20

static void handle_renderer_lost(struct wl_listener *listener, void *data);

uint32_t now_ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint32_t)(now.tv_sec * 1000 + now.tv_nsec / 1000000);
}

void listen_to(struct wl_signal *signal, struct wl_listener *listener, wl_notify_func_t notify) {
    listener->notify = notify;
    wl_signal_add(signal, listener);
}

#define MAX_LISTENERS 64
static struct wl_listener *always[MAX_LISTENERS];
static size_t always_count;

void listen_always(struct wl_signal *signal, struct wl_listener *listener,
                   wl_notify_func_t notify) {
    listen_to(signal, listener, notify);
    if (always_count == MAX_LISTENERS) {
        abort();
    }
    always[always_count++] = listener;
}

/* Started twice removed, so that a finished program never needs collecting. */
void spawn(const char *command) {
    pid_t child = fork();
    if (child < 0) {
        wlr_log_errno(WLR_ERROR, "Could not start \"%s\"", command);
        return;
    }
    if (child == 0) {
        sigset_t none;
        sigemptyset(&none);
        sigprocmask(SIG_SETMASK, &none, NULL);
        setsid();
        if (fork() == 0) {
            execl("/bin/sh", "sh", "-c", command, (char *)NULL);
            _exit(127);
        }
        _exit(0);
    }
    waitpid(child, NULL, 0);
}

/* Sandboxed apps cannot read the screen, the clipboard or the keyboard behind the user's back. */
static bool global_filter(const struct wl_client *client, const struct wl_global *global,
                          void *data) {
    static const char *const allowed[] = {
        "wl_compositor",
        "wl_subcompositor",
        "wl_shm",
        "wl_seat",
        "wl_output",
        "wl_drm",
        "wl_data_device_manager",
        "xdg_wm_base",
        "zwp_linux_dmabuf_v1",
        "wp_viewporter",
        "wp_fractional_scale_manager_v1",
        "wp_presentation",
        "wp_cursor_shape_manager_v1",
        "wp_single_pixel_buffer_manager_v1",
        "wp_linux_drm_syncobj_manager_v1",
        "wp_alpha_modifier_v1",
        "zwp_primary_selection_device_manager_v1",
        "zxdg_decoration_manager_v1",
        "xdg_activation_v1",
        "zxdg_output_manager_v1",
        "zwp_pointer_constraints_v1",
        "zwp_relative_pointer_manager_v1",
        "zwp_pointer_gestures_v1",
        "zwp_idle_inhibit_manager_v1",
        "zxdg_exporter_v2",
        "zxdg_importer_v2",
        "org_kde_kwin_server_decoration_manager",
    };
    if (!wlr_security_context_manager_v1_lookup_client(self.security, client)) {
        return true;
    }
    const char *name = wl_global_get_interface(global)->name;
    for (size_t i = 0; i < sizeof(allowed) / sizeof(*allowed); i++) {
        if (strcmp(name, allowed[i]) == 0) {
            return true;
        }
    }
    return false;
}

static int handle_signal(int number, void *data) {
    wl_display_terminate(data);
    return 0;
}

static bool restart_graphics(struct server *server) {
    struct wlr_renderer *renderer = wlr_renderer_autocreate(server->backend);
    struct wlr_allocator *allocator =
        renderer ? wlr_allocator_autocreate(server->backend, renderer) : NULL;
    if (!allocator) {
        if (renderer) {
            wlr_renderer_destroy(renderer);
        }
        return false;
    }
    struct wlr_renderer *old_renderer = server->renderer;
    struct wlr_allocator *old_allocator = server->allocator;
    server->renderer = renderer;
    server->allocator = allocator;
    wl_list_remove(&self.renderer_lost.link);
    listen_to(&renderer->events.lost, &self.renderer_lost, handle_renderer_lost);
    wlr_compositor_set_renderer(server->compositor, renderer);
    struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        wlr_output_init_render(output->wlr_output, allocator, renderer);
    }
    wlr_allocator_destroy(old_allocator);
    wlr_renderer_destroy(old_renderer);
    output_schedule_all(server);
    return true;
}

static int handle_graphics_timer(void *data) {
    struct server *server = data;
    if (restart_graphics(server)) {
        wlr_log(WLR_INFO, "The graphics driver is back");
        self.graphics_tries = 0;
    } else if (++self.graphics_tries < GRAPHICS_TRIES) {
        wl_event_source_timer_update(self.graphics_timer, 500);
    } else {
        wlr_log(WLR_ERROR, "The graphics driver did not come back");
        wl_display_terminate(server->display);
    }
    return 0;
}

/* The graphics chip restarted, as some do after sleep or when the power changes. The renderer is
 * still in use by the caller, so it can only be replaced a moment later. */
static void handle_renderer_lost(struct wl_listener *listener, void *data) {
    if (self.graphics_tries == 0) {
        wlr_log(WLR_ERROR, "The graphics driver was reset");
        self.graphics_tries = 1;
        wl_event_source_timer_update(self.graphics_timer, 1);
    }
}

/* Writes where it went wrong to the log, which vapor-report shows. */
static void handle_crash(int number) {
    static const char text[] = "Vapor crashed at:\n";
    void *frames[48];
    int count = backtrace(frames, 48);
    if (write(STDERR_FILENO, text, sizeof(text) - 1) > 0) {
        backtrace_symbols_fd(frames, count, STDERR_FILENO);
    }
    raise(number); /* SA_RESETHAND is set, so this time it ends the program */
}

static void watch_for_crashes(void) {
    void *frame[1];
    backtrace(frame, 1); /* loads what it needs now, because a crash is too late for that */
    struct sigaction action = {.sa_handler = handle_crash, .sa_flags = (int)SA_RESETHAND};
    static const int numbers[] = {SIGSEGV, SIGABRT, SIGBUS, SIGFPE, SIGILL};
    for (size_t i = 0; i < sizeof(numbers) / sizeof(*numbers); i++) {
        sigaction(numbers[i], &action, NULL);
    }
}

static void create_globals(struct server *server) {
    struct wl_display *display = server->display;
    server->compositor = wlr_compositor_create(display, 6, server->renderer);
    wlr_subcompositor_create(display);
    wlr_data_device_manager_create(display);
    wlr_primary_selection_v1_device_manager_create(display);
    wlr_data_control_manager_v1_create(display);
    wlr_ext_data_control_manager_v1_create(display, 1);
    wlr_viewporter_create(display);
    wlr_single_pixel_buffer_manager_v1_create(display);
    wlr_fractional_scale_manager_v1_create(display, 1);
    wlr_alpha_modifier_v1_create(display);
    wlr_presentation_create(display, server->backend, 2);
    wlr_screencopy_manager_v1_create(display);
    wlr_export_dmabuf_manager_v1_create(display);
    wlr_ext_image_copy_capture_manager_v1_create(display, 1);
    wlr_ext_output_image_capture_source_manager_v1_create(display, 1);
    struct wlr_xdg_foreign_registry *registry = wlr_xdg_foreign_registry_create(display);
    wlr_xdg_foreign_v1_create(display, registry);
    wlr_xdg_foreign_v2_create(display, registry);
    self.security = wlr_security_context_manager_v1_create(display);
    wl_display_set_global_filter(display, global_filter, NULL);

    wlr_renderer_init_wl_shm(server->renderer, display);
    if (wlr_renderer_get_texture_formats(server->renderer, WLR_BUFFER_CAP_DMABUF)) {
        wlr_drm_create(display, server->renderer);
        wlr_scene_set_linux_dmabuf_v1(
            server->scene, wlr_linux_dmabuf_v1_create_with_renderer(display, 5, server->renderer));
    }
    int drm = wlr_renderer_get_drm_fd(server->renderer);
    if (drm >= 0 && server->renderer->features.timeline && server->backend->features.timeline) {
        wlr_linux_drm_syncobj_manager_v1_create(display, 1, drm);
    }
}

static bool start(struct server *server) {
    server->display = wl_display_create();
    server->loop = wl_display_get_event_loop(server->display);
    server->backend = wlr_backend_autocreate(server->loop, &server->session);
    if (!server->backend) {
        wlr_log(WLR_ERROR, "No screen or seat to run on. Is another desktop using this terminal?");
        return false;
    }
    server->renderer = wlr_renderer_autocreate(server->backend);
    server->allocator =
        server->renderer ? wlr_allocator_autocreate(server->backend, server->renderer) : NULL;
    if (!server->allocator) {
        wlr_log(WLR_ERROR, "Could not start the graphics driver");
        return false;
    }
    self.graphics_timer = wl_event_loop_add_timer(server->loop, handle_graphics_timer, server);
    listen_to(&server->renderer->events.lost, &self.renderer_lost, handle_renderer_lost);

    wl_list_init(&server->windows);
    server->scene = wlr_scene_create();
    for (int i = 0; i < LAYER_COUNT; i++) {
        server->layers[i] = wlr_scene_tree_create(&server->scene->tree);
    }
    /* Shown until the shell draws the city: a dark blue screen means the graphics work. */
    static const float backdrop[4] = {0.01f, 0.09f, 0.14f, 1};
    struct wlr_scene_rect *rect =
        wlr_scene_rect_create(server->layers[LAYER_BACKGROUND], 24000, 24000, backdrop);
    wlr_scene_node_set_position(&rect->node, -8000, -8000);
    create_globals(server);
    output_init(server);
    input_init(server);
    ime_init(server);
    layer_init(server);
    lock_init(server);
    wlr_xdg_output_manager_v1_create(server->display, server->output_layout);

    const char *socket = wl_display_add_socket_auto(server->display);
    if (!socket) {
        wlr_log(WLR_ERROR, "XDG_RUNTIME_DIR is not set or cannot be written to");
        return false;
    }
    setenv("WAYLAND_DISPLAY", socket, true);
    window_init(server);
    if (!ipc_init(server) || !wlr_backend_start(server->backend)) {
        return false;
    }
    server->ghost_timer = wl_event_loop_add_timer(server->loop, stack_refresh_ghosts, server);
    stack_refresh_ghosts(server);
    wl_event_loop_add_signal(server->loop, SIGINT, handle_signal, server->display);
    wl_event_loop_add_signal(server->loop, SIGTERM, handle_signal, server->display);
    signal(SIGPIPE, SIG_IGN);
    return true;
}

static void stop(struct server *server) {
    ipc_finish(server);
    wl_display_destroy_clients(server->display);
    for (size_t i = 0; i < always_count; i++) {
        wl_list_remove(&always[i]->link);
    }
    wl_list_remove(&self.renderer_lost.link);
    if (server->xwayland) {
        wlr_xwayland_destroy(server->xwayland);
    }
    wlr_xcursor_manager_destroy(server->cursor_theme);
    wlr_cursor_destroy(server->cursor);
    wlr_backend_destroy(server->backend);
    wl_display_destroy(server->display);
    wlr_scene_node_destroy(&server->scene->tree.node);
    wlr_allocator_destroy(server->allocator);
    wlr_renderer_destroy(server->renderer);
    config_finish(&server->config);
}

int main(int argc, char *argv[]) {
    static const struct option options[] = {
        {"startup", required_argument, NULL, 's'},
        {"debug", no_argument, NULL, 'd'},
        {"version", no_argument, NULL, 'v'},
        {"help", no_argument, NULL, 'h'},
        {0},
    };
    const char *startup = NULL;
    enum wlr_log_importance level = WLR_INFO;
    int option = 0;
    while ((option = getopt_long(argc, argv, "s:dvh", options, NULL)) != -1) {
        switch (option) {
        case 's':
            startup = optarg;
            break;
        case 'd':
            level = WLR_DEBUG;
            break;
        case 'v':
            puts("vapor " VAPOR_VERSION);
            return 0;
        default:
            puts("vapor [--startup COMMAND] [--debug] [--version]");
            return option == 'h' ? 0 : 2;
        }
    }

    struct server *server = &self.server;
    wlr_log_init(level, NULL);
    watch_for_crashes();
    config_load(&server->config);
    if (!start(server)) {
        return 1;
    }
    spawn(startup ? startup : server->config.startup);
    wl_display_run(server->display);
    stop(server);
    return 0;
}
