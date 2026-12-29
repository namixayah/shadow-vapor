/*
 * The control socket. One command per line, one line of JSON back.
 * "subscribe" keeps sending the state whenever it changes.
 */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <wlr/types/wlr_output.h>
#include <wlr/util/log.h>

#include "vapor.h"

static struct {
    struct server *server;
    int fd;
    struct wl_event_source *source, *pending;
    char path[sizeof(((struct sockaddr_un *)0)->sun_path)];
} self;

struct client {
    struct wl_list link;
    int fd;
    struct wl_event_source *source;
    bool subscribed;
    size_t used;
    char buffer[512];
};

static void drop(struct client *client) {
    wl_event_source_remove(client->source);
    close(client->fd);
    wl_list_remove(&client->link);
    free(client);
}

static bool send_line(const struct client *client, const char *text) {
    size_t length = strlen(text);
    return send(client->fd, text, length, MSG_NOSIGNAL | MSG_DONTWAIT) == (ssize_t)length;
}

static void write_string(FILE *out, const char *text) {
    fputc('"', out);
    for (const unsigned char *c = (const unsigned char *)text; *c; c++) {
        if (*c == '"' || *c == '\\') {
            fprintf(out, "\\%c", *c);
        } else if (*c < 0x20) {
            fprintf(out, "\\u%04x", *c);
        } else {
            fputc(*c, out);
        }
    }
    fputc('"', out);
}

static const char *json_bool(bool value) { return value ? "true" : "false"; }

static const char *const sides[] = {"right", "left", "above", "below"};

static char *state(struct server *server) {
    char *text = NULL;
    size_t size = 0;
    FILE *out = open_memstream(&text, &size);
    if (!out) {
        return NULL;
    }
    fprintf(out,
            "{\"mode\":\"%s\",\"mouse_stays\":%s,\"console\":%s,\"overview\":%s,\"touch\":%s,"
            "\"locked\":%s,"
            "\"opacity\":%.2f,\"screens\":[",
            server->keys_only ? "keys" : "mouse", json_bool(server->mouse_stays),
            json_bool(server->console && server->focused_layer == server->console),
            json_bool(server->overview), json_bool(!server->touch_off), json_bool(server->locked),
            server->config.opacity);
    const char *comma = "";
    struct output *middle = output_main(server);
    const struct output *output;
    wl_list_for_each(output, &server->outputs, link) {
        if (output_in_use(output)) {
            fprintf(out, "%s{\"name\":", comma);
            write_string(out, output->wlr_output->name);
            fprintf(out, ",\"main\":%s,\"side\":\"%s\",\"width\":%d}", json_bool(output == middle),
                    sides[output->side], output->full.width);
            comma = ",";
        }
    }
    fputs("],\"windows\":[", out);
    comma = "";
    struct window *window;
    wl_list_for_each(window, &server->windows, link) {
        fprintf(out, "%s{\"id\":%u,\"app\":", comma, window->id);
        write_string(out, window_app_id(window));
        fputs(",\"title\":", out);
        write_string(out, window_title(window));
        const struct output *on = stack_screen(window);
        fputs(",\"screen\":", out);
        write_string(out, on ? on->wlr_output->name : "");
        fprintf(out,
                ",\"front\":%s,\"dialog\":%s,\"fullscreen\":%s,\"maximized\":%s,\"x\":%d,\"y\":%d,"
                "\"scale\":%.3f",
                json_bool(window == stack_front(server)), json_bool(window->parent),
                json_bool(window->fullscreen), json_bool(window->maximized), (int)window->to.x,
                (int)window->to.y, window->to.scale);
        int x = 0;
        int y = 0;
        if (stack_folder(window, &x, &y)) {
            fprintf(out, ",\"folder\":[%d,%d]", x, y);
        }
        fputc('}', out);
        comma = ",";
    }
    fputs("]}\n", out);
    fclose(out);
    return text;
}

static bool wanted(const char *argument, bool now) {
    if (strcmp(argument, "toggle") == 0 || !*argument) {
        return !now;
    }
    return strcmp(argument, "on") == 0;
}

/* "HDMI-A-1 left" puts that screen on the left of the main one. */
static bool place(struct server *server, const char *argument) {
    char name[32];
    char side[8];
    if (sscanf(argument, "%31s %7s", name, side) != 2) {
        return false;
    }
    struct output *output = output_named(server, name);
    for (int i = 0; output && i < 4; i++) {
        if (strcmp(side, sides[i]) == 0) {
            output->side = (enum side)i;
            return output_set_main(server, output_main(server)->wlr_output->name);
        }
    }
    return false;
}

static struct output *next_screen(struct window *window) {
    struct output *now = stack_screen(window);
    struct output *first = NULL;
    struct output *output;
    bool passed = false;
    wl_list_for_each(output, &window->server->outputs, link) {
        if (!output_in_use(output) || output == now) {
            passed = passed || output == now;
            continue;
        }
        if (passed) {
            return output;
        }
        first = first ? first : output;
    }
    return first;
}

static bool run(struct server *server, const char *command, const char *argument) {
    struct window *window =
        *argument ? stack_find(server, (uint32_t)strtoul(argument, NULL, 10)) : stack_front(server);
    if (server->locked) {
        return false;
    }
    if (strcmp(command, "activate") == 0 && window) {
        stack_raise(window);
    } else if (strcmp(command, "close") == 0 && window) {
        window_close(window);
    } else if (strcmp(command, "fullscreen") == 0 && window) {
        window_set_fullscreen(window, !window->fullscreen);
    } else if (strcmp(command, "maximize") == 0 && window) {
        window = stack_root(window);
        window_set_maximized(window, !window->maximized);
    } else if (strcmp(command, "minimize") == 0 && window) {
        stack_minimize(window);
    } else if (strcmp(command, "mouse") == 0) {
        input_keep_mouse(server, wanted(argument, server->mouse_stays));
    } else if (strcmp(command, "send") == 0 && stack_front(server)) {
        /* to the next screen, or to a named one */
        window = stack_front(server);
        struct output *to = *argument ? output_named(server, argument) : next_screen(window);
        if (!to) {
            return false;
        }
        stack_send(window, to);
    } else if (strcmp(command, "main") == 0 && *argument) {
        return output_set_main(server, argument);
    } else if (strcmp(command, "place") == 0 && *argument) {
        return place(server, argument);
    } else if (strcmp(command, "next") == 0) {
        stack_cycle(server, false);
    } else if (strcmp(command, "previous") == 0) {
        stack_cycle(server, true);
    } else if (strcmp(command, "overview") == 0) {
        stack_set_overview(server, wanted(argument, server->overview));
    } else if (strcmp(command, "console") == 0) {
        bool open = server->console && server->focused_layer == server->console;
        if (wanted(argument, open) != open) {
            layer_toggle_console(server);
        }
    } else if (strcmp(command, "touch") == 0) {
        server->touch_off = !wanted(argument, !server->touch_off);
        ipc_changed(server);
    } else if (strcmp(command, "opacity") == 0 && *argument) {
        server->config.opacity = config_opacity(argument);
        server->solid = false;
        stack_fade(server);
    } else if (strcmp(command, "exit") == 0) {
        wl_display_terminate(server->display);
    } else {
        return false;
    }
    return true;
}

static bool answer(struct client *client, char *line) {
    char *argument = strchr(line, ' ');
    if (argument) {
        *argument++ = '\0';
    } else {
        argument = line + strlen(line);
    }
    bool wants_state = strcmp(line, "state") == 0 || strcmp(line, "subscribe") == 0;
    if (!wants_state) {
        return send_line(client,
                         run(self.server, line, argument) ? "{\"ok\":true}\n" : "{\"ok\":false}\n");
    }
    client->subscribed = client->subscribed || strcmp(line, "subscribe") == 0;
    char *text = state(self.server);
    bool ok = text && send_line(client, text);
    free(text);
    return ok;
}

static int handle_client(int fd, uint32_t mask, void *data) {
    struct client *client = data;
    ssize_t got =
        read(fd, client->buffer + client->used, sizeof(client->buffer) - 1 - client->used);
    if (got <= 0) {
        if (got == 0 || (errno != EAGAIN && errno != EINTR)) {
            drop(client);
        }
        return 0;
    }
    client->used += (size_t)got;
    client->buffer[client->used] = '\0';
    char *line = client->buffer;
    for (char *end = strchr(line, '\n'); end; end = strchr(line, '\n')) {
        *end = '\0';
        if (!answer(client, line)) {
            drop(client);
            return 0;
        }
        line = end + 1;
    }
    client->used = strlen(line);
    memmove(client->buffer, line, client->used + 1);
    if (client->used == sizeof(client->buffer) - 1) {
        drop(client);
    }
    return 0;
}

static int handle_connection(int fd, uint32_t mask, void *data) {
    struct server *server = data;
    int peer = accept4(fd, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK);
    if (peer < 0) {
        return 0;
    }
    struct client *client = calloc(1, sizeof(*client));
    client->fd = peer;
    client->source =
        wl_event_loop_add_fd(server->loop, peer, WL_EVENT_READABLE, handle_client, client);
    wl_list_insert(&server->ipc_clients, &client->link);
    return 0;
}

static void tell_subscribers(struct server *server, const char *text) {
    struct client *client, *next;
    wl_list_for_each_safe(client, next, &server->ipc_clients, link) {
        if (client->subscribed && !send_line(client, text)) {
            drop(client);
        }
    }
}

static void send_state(void *data) {
    self.pending = NULL;
    char *text = state(data);
    if (text) {
        tell_subscribers(data, text);
        free(text);
    }
}

void ipc_changed(struct server *server) {
    if (!self.pending && self.server) {
        self.pending = wl_event_loop_add_idle(server->loop, send_state, server);
    }
}

void ipc_event(struct server *server, const char *name) {
    char text[64];
    snprintf(text, sizeof(text), "{\"event\":\"%s\"}\n", name);
    tell_subscribers(server, text);
}

bool ipc_init(struct server *server) {
    wl_list_init(&server->ipc_clients);
    const char *dir = getenv("XDG_RUNTIME_DIR");
    int length = snprintf(self.path, sizeof(self.path), "%s/vapor-%s.sock", dir ? dir : "",
                          getenv("WAYLAND_DISPLAY"));
    if (!dir || length >= (int)sizeof(self.path)) {
        return false;
    }
    struct sockaddr_un address = {.sun_family = AF_UNIX};
    memcpy(address.sun_path, self.path, sizeof(self.path));
    unlink(self.path);
    self.fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (self.fd < 0 || bind(self.fd, (struct sockaddr *)&address, sizeof(address)) < 0 ||
        listen(self.fd, 8) < 0) {
        wlr_log_errno(WLR_ERROR, "Could not open the control socket");
        return false;
    }
    self.server = server;
    self.source =
        wl_event_loop_add_fd(server->loop, self.fd, WL_EVENT_READABLE, handle_connection, server);
    setenv("VAPOR_SOCKET", self.path, true);
    return true;
}

void ipc_finish(struct server *server) {
    if (!self.server) {
        return;
    }
    struct client *client, *next;
    wl_list_for_each_safe(client, next, &server->ipc_clients, link) { drop(client); }
    if (self.pending) {
        wl_event_source_remove(self.pending);
    }
    wl_event_source_remove(self.source);
    close(self.fd);
    unlink(self.path);
    self.server = NULL;
}
