// A pretend touchscreen, for testing without one. Preload it into vapor, then write lines such as
// "down 700 60" and "up" to the pipe named in $FAKE_TOUCH. Positions are out of 1000.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <wayland-server-core.h>
#include <wlr/backend.h>
#include <wlr/interfaces/wlr_touch.h>

static struct wl_event_loop *loop;
static struct wlr_touch touch;
static const struct wlr_touch_impl impl = {.name = "fake-touch"};

static uint32_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint32_t)(t.tv_sec * 1000 + t.tv_nsec / 1000000);
}

static int line(int fd, uint32_t mask, void *data) {
    (void)mask, (void)data;
    char text[256];
    ssize_t size = read(fd, text, sizeof(text) - 1);
    if (size <= 0) {
        return 0;
    }
    text[size] = 0;
    char *rest = text;
    for (char *one; (one = strsep(&rest, "\n"));) {
        double x = 0, y = 0;
        if (sscanf(one, "down %lf %lf", &x, &y) == 2) {
            struct wlr_touch_down_event event = {&touch, now(), 0, x / 1000, y / 1000};
            wl_signal_emit_mutable(&touch.events.down, &event);
        } else if (sscanf(one, "move %lf %lf", &x, &y) == 2) {
            struct wlr_touch_motion_event event = {&touch, now(), 0, x / 1000, y / 1000};
            wl_signal_emit_mutable(&touch.events.motion, &event);
        } else if (strcmp(one, "up") == 0) {
            struct wlr_touch_up_event event = {&touch, now(), 0};
            wl_signal_emit_mutable(&touch.events.up, &event);
        } else {
            continue;
        }
        wl_signal_emit_mutable(&touch.events.frame, NULL);
    }
    return 0;
}

struct wlr_backend *wlr_backend_autocreate(struct wl_event_loop *from,
                                           struct wlr_session **session) {
    loop = from;
    struct wlr_backend *(*real)(struct wl_event_loop *, struct wlr_session **) =
        dlsym(RTLD_NEXT, "wlr_backend_autocreate");
    return real(from, session);
}

bool wlr_backend_start(struct wlr_backend *backend) {
    bool (*real)(struct wlr_backend *) = dlsym(RTLD_NEXT, "wlr_backend_start");
    static bool added;
    bool started = real(backend);
    const char *path = getenv("FAKE_TOUCH");
    // wlroots starts each backend inside the main one through here too.
    if (started && !added && path) {
        added = true;
        wlr_touch_init(&touch, &impl, "fake-touch");
        wl_signal_emit_mutable(&backend->events.new_input, &touch.base);
        wl_event_loop_add_fd(loop, open(path, O_RDWR | O_CLOEXEC), WL_EVENT_READABLE, line, NULL);
    }
    return started;
}
