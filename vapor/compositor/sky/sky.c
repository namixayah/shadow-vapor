/*
 * The moving background: a long street at night, drawn only by its lit windows.
 * It lies on top of the shell's still picture, which stays when this cannot run.
 */
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <dirent.h>
#include <math.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>
#include <wayland-egl.h>

#include "viewporter-client.h"
#include "wlr-layer-shell-unstable-v1-client.h"

#define DEPTH 64.0
#define SPEED 0.35 /* street units per second */
#define CARS 90
#define SHARPNESS 1.5 /* pixels drawn per logical pixel */
#define MAX_WIDTH 2560
#define FRAME_MS 33
#define BATTERY_FRAME_MS 66
#define POWER_CHECK_MS 5000

/* One lit window or car: where it is, its tone, how bright it is and its size. */
struct light {
    float x, y, z, tone, alpha, width, height;
};

struct screen {
    struct wl_list link;
    uint32_t name;
    struct wl_output *output;
    struct wl_surface *surface;
    struct zwlr_layer_surface_v1 *layer;
    struct wp_viewport *viewport;
    struct wl_egl_window *window;
    EGLSurface egl;
    struct wl_callback *frame;
    int width, height, pixels_x, pixels_y;
};

static struct {
    struct wl_display *display;
    struct wl_compositor *compositor;
    struct zwlr_layer_shell_v1 *layer_shell;
    struct wp_viewporter *viewporter;
    struct wl_list screens;
    EGLDisplay egl;
    EGLConfig egl_config;
    EGLContext context;
    GLuint sky, lights, street_buffer, car_buffer, street_shape, car_shape, sky_shape;
    GLint view, travel;
    struct light *street;
    size_t street_count, street_room;
    struct {
        double side, z, u;
    } cars[CARS];
    double position;
} self;

static double now_ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (double)now.tv_sec * 1000 + (double)now.tv_nsec / 1e6;
}

/* Always the same numbers, so that the street matches the still picture. */
static double chance(void) {
    static uint64_t seed = 11;
    seed = seed * 16807 % 2147483647;
    return (double)seed / 2147483647;
}

static void add_light(double x, double y, double z, double u) {
    if (self.street_count == self.street_room) {
        self.street_room = self.street_room ? self.street_room * 2 : 16384;
        self.street = realloc(self.street, self.street_room * sizeof(*self.street));
        if (!self.street) {
            abort();
        }
    }
    bool roof = u == 0.99;
    self.street[self.street_count++] = (struct light){
        .x = (float)x,
        .y = (float)y,
        .z = (float)z,
        .tone = u > 0.86 ? 1 : 0,
        .alpha = (float)(roof       ? 0.42
                         : u > 0.86 ? 1
                                    : 0.4 + u * 0.6),
        .width = 0.075F,
        .height = 0.13F,
    };
}

static void add_house(double z, int side, int lane) {
    double x = side * (3.2 + lane * 5.2 + chance() * 0.8);
    double wide = 2.6 + chance() * 1.6;
    double deep = 2.2 + chance();
    double tall = chance();
    tall = 3 + tall * chance() * 17 + lane * 2;
    double lit = 0.28 + chance() * 0.5;
    double front = z + chance() * 0.8;
    for (double y = 0; y < tall; y += 0.52) {
        for (double i = 0; i < deep; i += 0.42) {
            if (chance() < lit) {
                add_light(x, y, front + i, chance());
            }
        }
        for (double i = 0; i < wide; i += 0.46) {
            if (chance() < lit * 0.8) {
                add_light(x + side * i, y, front, chance());
            }
        }
    }
    for (double i = 0; i < wide; i += 0.16) {
        add_light(x + side * i, tall, front, 0.99);
    }
    for (double i = 0; i < deep; i += 0.16) {
        add_light(x, tall, front + i, 0.99);
    }
}

static void build_street(void) {
    for (double z = 0; z < DEPTH; z += 3.4) {
        for (int side = -1; side <= 1; side += 2) {
            for (int lane = 0; lane < 3; lane++) {
                add_house(z, side, lane);
            }
        }
    }
    for (int i = 0; i < CARS; i++) {
        self.cars[i].side = chance() < 0.5 ? -1 : 1;
        self.cars[i].z = chance() * DEPTH;
        self.cars[i].u = chance();
    }
}

static const char sky_vertex[] =
    "#version 300 es\n"
    "out vec2 at;\n"
    "void main() {\n"
    "  at = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0;\n"
    "  gl_Position = vec4(at.x * 2.0 - 1.0, 1.0 - at.y * 2.0, 0.0, 1.0);\n"
    "}\n";

static const char sky_fragment[] =
    "#version 300 es\n"
    "precision highp float;\n"
    "in vec2 at;\n"
    "out vec4 color;\n"
    "void main() {\n"
    "  float d = length((at - vec2(0.25, 0.36)) / 0.6);\n"
    "  vec3 near = vec3(11, 44, 64), middle = vec3(4, 18, 29), far = vec3(1, 5, 10);\n"
    "  vec3 c = d < 0.6 ? mix(near, middle, d / 0.6) : mix(middle, far, min(1.0, (d - 0.6) / "
    "0.4));\n"
    /* a little noise hides the steps between such dark colours */
    "  float noise = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, "
    "0.00583715))));\n"
    "  color = vec4((c + noise - 0.5) / 255.0, 1.0);\n"
    "}\n";

static const char light_vertex[] =
    "#version 300 es\n"
    "precision highp float;\n"
    "layout(location = 0) in vec3 place;\n"
    "layout(location = 1) in vec2 look;\n"
    "layout(location = 2) in vec2 size;\n"
    "uniform vec2 view;\n"
    "uniform float travel;\n"
    "flat out vec4 light;\n"
    "void main() {\n"
    "  float z = mod(place.z - travel, 64.0);\n"
    "  bool narrow = view.x < 861.0;\n"
    "  vec2 center = view * (narrow ? vec2(0.5, 0.3) : vec2(0.25, 0.27));\n"
    "  float f = view.y * 0.95 / max(z, 0.1);\n"
    "  vec2 at = center + vec2(place.x, 11.0 - place.y) * f;\n"
    /* the side where windows are read stays dark */
    "  float veil = narrow ? 0.38 : 1.0 - 0.88 * clamp((at.x / view.x - 0.255) * 14.0, 0.0, 1.0);\n"
    "  veil *= 1.0 - 0.84 * clamp((at.y - view.y + 90.0) / 70.0, 0.0, 1.0);\n"
    "  float a = min(1.0, (z - 2.0) / 5.0) * pow(1.0 - z / 64.0, 0.8) * look.y * veil;\n"
    "  vec3 tone = look.x < 0.5 ? vec3(84, 176, 226) : look.x < 1.5 ? vec3(214, 243, 255) : "
    "vec3(143, 245, 208);\n"
    "  light = vec4(tone / 255.0 * a, a);\n"
    "  at += vec2(gl_VertexID & 1, gl_VertexID >> 1) * max(vec2(1.1, 1.2), size * f);\n"
    "  gl_Position = z > 2.0 ? vec4(at.x / view.x * 2.0 - 1.0, 1.0 - at.y / view.y * 2.0, 0.0, "
    "1.0)\n"
    "                        : vec4(2.0, 2.0, 0.0, 1.0);\n"
    "}\n";

static const char light_fragment[] = "#version 300 es\n"
                                     "precision mediump float;\n"
                                     "flat in vec4 light;\n"
                                     "out vec4 color;\n"
                                     "void main() { color = light; }\n";

static GLuint make_program(const char *vertex, const char *fragment) {
    GLuint program = glCreateProgram();
    const char *sources[] = {vertex, fragment};
    for (int i = 0; i < 2; i++) {
        GLuint shader = glCreateShader(i == 0 ? GL_VERTEX_SHADER : GL_FRAGMENT_SHADER);
        glShaderSource(shader, 1, &sources[i], NULL);
        glCompileShader(shader);
        glAttachShader(program, shader);
        glDeleteShader(shader);
    }
    glLinkProgram(program);
    GLint ok = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &ok);
    if (!ok) {
        char text[1024] = "";
        glGetProgramInfoLog(program, sizeof(text), NULL, text);
        fprintf(stderr, "The background could not be prepared: %s\n", text);
        return 0;
    }
    return program;
}

static GLuint make_shape(GLuint *buffer, const struct light *lights, size_t count, GLenum usage) {
    GLuint shape;
    glGenVertexArrays(1, &shape);
    glBindVertexArray(shape);
    glGenBuffers(1, buffer);
    glBindBuffer(GL_ARRAY_BUFFER, *buffer);
    glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)(count * sizeof(*lights)), lights, usage);
    static const int sizes[] = {3, 2, 2};
    size_t offset = 0;
    for (GLuint i = 0; i < 3; i++) {
        glEnableVertexAttribArray(i);
        glVertexAttribPointer(i, sizes[i], GL_FLOAT, GL_FALSE, sizeof(*lights),
                              (const char *)NULL + offset);
        glVertexAttribDivisor(i, 1);
        offset += (size_t)sizes[i] * sizeof(float);
    }
    return shape;
}

static bool prepare_drawing(void) {
    static bool done;
    if (done) {
        return true;
    }
    self.sky = make_program(sky_vertex, sky_fragment);
    self.lights = make_program(light_vertex, light_fragment);
    if (!self.sky || !self.lights) {
        return false;
    }
    self.view = glGetUniformLocation(self.lights, "view");
    self.travel = glGetUniformLocation(self.lights, "travel");
    build_street();
    self.street_shape =
        make_shape(&self.street_buffer, self.street, self.street_count, GL_STATIC_DRAW);
    self.car_shape = make_shape(&self.car_buffer, NULL, CARS, GL_STREAM_DRAW);
    glGenVertexArrays(1, &self.sky_shape);
    free(self.street);
    glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    done = true;
    return true;
}

static void move_cars(void) {
    struct light cars[CARS];
    for (int i = 0; i < CARS; i++) {
        double side = self.cars[i].side;
        double u = self.cars[i].u;
        double z =
            fmod(self.cars[i].z - side * self.position * 6 * (0.6 + u) - self.position, DEPTH);
        cars[i] = (struct light){
            .x = (float)(side * (0.6 + u * 1.6)),
            .y = 0.2F,
            .z = (float)(z < 0 ? z + DEPTH : z),
            .tone = side > 0 ? 1 : 2,
            .alpha = 1,
            .width = 0.13F,
            .height = 0.1F,
        };
    }
    glBindBuffer(GL_ARRAY_BUFFER, self.car_buffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(cars), cars, GL_STREAM_DRAW);
}

static void handle_frame(void *data, struct wl_callback *callback, uint32_t time) {
    struct screen *screen = data;
    wl_callback_destroy(callback);
    screen->frame = NULL;
}

static const struct wl_callback_listener frame_listener = {.done = handle_frame};

static bool draw(struct screen *screen) {
    if (!eglMakeCurrent(self.egl, screen->egl, screen->egl, self.context) || !prepare_drawing()) {
        return false;
    }
    /* The compositor says when a picture is needed. A covered or dark screen costs nothing. */
    eglSwapInterval(self.egl, 0);
    move_cars();
    glViewport(0, 0, screen->pixels_x, screen->pixels_y);
    glDisable(GL_BLEND);
    glUseProgram(self.sky);
    glBindVertexArray(self.sky_shape);
    glDrawArrays(GL_TRIANGLES, 0, 3);

    glEnable(GL_BLEND);
    glUseProgram(self.lights);
    glUniform2f(self.view, (float)screen->width, (float)screen->height);
    glUniform1f(self.travel, (float)fmod(self.position, DEPTH));
    glBindVertexArray(self.street_shape);
    glDrawArraysInstanced(GL_TRIANGLE_STRIP, 0, 4, (GLsizei)self.street_count);
    glUniform1f(self.travel, 0);
    glBindVertexArray(self.car_shape);
    glDrawArraysInstanced(GL_TRIANGLE_STRIP, 0, 4, CARS);

    screen->frame = wl_surface_frame(screen->surface);
    wl_callback_add_listener(screen->frame, &frame_listener, screen);
    return eglSwapBuffers(self.egl, screen->egl);
}

static void handle_configure(void *data, struct zwlr_layer_surface_v1 *layer, uint32_t serial,
                             uint32_t width, uint32_t height) {
    struct screen *screen = data;
    zwlr_layer_surface_v1_ack_configure(layer, serial);
    if (width == 0 || height == 0 ||
        (screen->width == (int)width && screen->height == (int)height)) {
        return;
    }
    screen->width = (int)width;
    screen->height = (int)height;
    double sharpness = self.viewporter ? fmin(SHARPNESS, fmax(1, (double)MAX_WIDTH / width)) : 1;
    screen->pixels_x = (int)round(width * sharpness);
    screen->pixels_y = (int)round(height * sharpness);
    if (screen->viewport) {
        wp_viewport_set_destination(screen->viewport, (int)width, (int)height);
    }
    struct wl_region *all = wl_compositor_create_region(self.compositor);
    wl_region_add(all, 0, 0, (int)width, (int)height);
    wl_surface_set_opaque_region(screen->surface, all);
    wl_region_destroy(all);
    if (screen->window) {
        wl_egl_window_resize(screen->window, screen->pixels_x, screen->pixels_y, 0, 0);
        return;
    }
    screen->window = wl_egl_window_create(screen->surface, screen->pixels_x, screen->pixels_y);
    screen->egl = eglCreateWindowSurface(self.egl, self.egl_config,
                                         (EGLNativeWindowType)screen->window, NULL);
}

static void remove_screen(struct screen *screen) {
    if (screen->frame) {
        wl_callback_destroy(screen->frame);
    }
    if (screen->window) {
        eglMakeCurrent(self.egl, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        eglDestroySurface(self.egl, screen->egl);
        wl_egl_window_destroy(screen->window);
    }
    if (screen->viewport) {
        wp_viewport_destroy(screen->viewport);
    }
    if (screen->layer) {
        zwlr_layer_surface_v1_destroy(screen->layer);
        wl_surface_destroy(screen->surface);
    }
    wl_output_destroy(screen->output);
    wl_list_remove(&screen->link);
    free(screen);
}

static void handle_closed(void *data, struct zwlr_layer_surface_v1 *layer) { remove_screen(data); }

static const struct zwlr_layer_surface_v1_listener layer_listener = {
    .configure = handle_configure,
    .closed = handle_closed,
};

static void show_on(struct screen *screen) {
    screen->surface = wl_compositor_create_surface(self.compositor);
    screen->layer =
        zwlr_layer_shell_v1_get_layer_surface(self.layer_shell, screen->surface, screen->output,
                                              ZWLR_LAYER_SHELL_V1_LAYER_BOTTOM, "vapor-sky");
    zwlr_layer_surface_v1_add_listener(screen->layer, &layer_listener, screen);
    zwlr_layer_surface_v1_set_anchor(
        screen->layer, ZWLR_LAYER_SURFACE_V1_ANCHOR_TOP | ZWLR_LAYER_SURFACE_V1_ANCHOR_BOTTOM |
                           ZWLR_LAYER_SURFACE_V1_ANCHOR_LEFT | ZWLR_LAYER_SURFACE_V1_ANCHOR_RIGHT);
    zwlr_layer_surface_v1_set_exclusive_zone(screen->layer, -1);
    if (self.viewporter) {
        screen->viewport = wp_viewporter_get_viewport(self.viewporter, screen->surface);
    }
    /* Clicks go to whatever is underneath. */
    struct wl_region *none = wl_compositor_create_region(self.compositor);
    wl_surface_set_input_region(screen->surface, none);
    wl_region_destroy(none);
    wl_surface_commit(screen->surface);
}

static void handle_global(void *data, struct wl_registry *registry, uint32_t name,
                          const char *interface, uint32_t version) {
    if (strcmp(interface, wl_compositor_interface.name) == 0) {
        self.compositor = wl_registry_bind(registry, name, &wl_compositor_interface, 4);
    } else if (strcmp(interface, zwlr_layer_shell_v1_interface.name) == 0) {
        self.layer_shell = wl_registry_bind(registry, name, &zwlr_layer_shell_v1_interface, 1);
    } else if (strcmp(interface, wp_viewporter_interface.name) == 0) {
        self.viewporter = wl_registry_bind(registry, name, &wp_viewporter_interface, 1);
    } else if (strcmp(interface, wl_output_interface.name) == 0) {
        struct screen *screen = calloc(1, sizeof(*screen));
        if (!screen) {
            abort();
        }
        screen->name = name;
        screen->output = wl_registry_bind(registry, name, &wl_output_interface, 1);
        wl_list_insert(self.screens.prev, &screen->link);
        if (self.context) {
            show_on(screen);
        }
    }
}

static void handle_global_remove(void *data, struct wl_registry *registry, uint32_t name) {
    struct screen *screen, *next;
    wl_list_for_each_safe(screen, next, &self.screens, link) {
        if (screen->name == name) {
            remove_screen(screen);
        }
    }
}

static const struct wl_registry_listener registry_listener = {
    .global = handle_global,
    .global_remove = handle_global_remove,
};

static bool start_egl(void) {
    static const EGLint wanted[] = {EGL_SURFACE_TYPE,
                                    EGL_WINDOW_BIT,
                                    EGL_RENDERABLE_TYPE,
                                    EGL_OPENGL_ES3_BIT,
                                    EGL_RED_SIZE,
                                    8,
                                    EGL_GREEN_SIZE,
                                    8,
                                    EGL_BLUE_SIZE,
                                    8,
                                    EGL_NONE};
    static const EGLint version[] = {EGL_CONTEXT_MAJOR_VERSION, 3, EGL_NONE};
    EGLint count = 0;
    self.egl = eglGetDisplay((EGLNativeDisplayType)self.display);
    if (!eglInitialize(self.egl, NULL, NULL) || !eglBindAPI(EGL_OPENGL_ES_API) ||
        !eglChooseConfig(self.egl, wanted, &self.egl_config, 1, &count) || count == 0) {
        return false;
    }
    self.context = eglCreateContext(self.egl, self.egl_config, EGL_NO_CONTEXT, version);
    return self.context != EGL_NO_CONTEXT;
}

static bool on_battery(void) {
    static const char base[] = "/sys/class/power_supply";
    DIR *dir = opendir(base);
    if (!dir) {
        return false;
    }
    bool draining = false;
    for (struct dirent *entry = readdir(dir); entry && !draining; entry = readdir(dir)) {
        char path[512], text[32] = "";
        snprintf(path, sizeof(path), "%s/%s/status", base, entry->d_name);
        FILE *file = entry->d_name[0] == '.' ? NULL : fopen(path, "re");
        if (file) {
            draining = fgets(text, sizeof(text), file) && strncmp(text, "Discharging", 11) == 0;
            fclose(file);
        }
    }
    closedir(dir);
    return draining;
}

/* Handles what the compositor sent, waiting at most this long for it. */
static bool wait_for_events(int timeout) {
    while (wl_display_prepare_read(self.display) != 0) {
        if (wl_display_dispatch_pending(self.display) < 0) {
            return false;
        }
    }
    wl_display_flush(self.display);
    struct pollfd fd = {.fd = wl_display_get_fd(self.display), .events = POLLIN};
    if (poll(&fd, 1, timeout) > 0) {
        if (wl_display_read_events(self.display) < 0) {
            return false;
        }
    } else {
        wl_display_cancel_read(self.display);
    }
    return wl_display_dispatch_pending(self.display) >= 0;
}

static int run(void) {
    double last = now_ms(), next = last, power_at = 0;
    int pace = FRAME_MS;
    while (true) {
        double now = now_ms();
        bool ready = false;
        struct screen *screen;
        wl_list_for_each(screen, &self.screens, link) {
            ready = ready || (screen->window && !screen->frame);
        }
        if (!wait_for_events(ready ? (int)fmax(0, ceil(next - now)) : -1)) {
            return 0; /* the desktop closed */
        }
        now = now_ms();
        if (now < next || !ready) {
            continue;
        }
        if (now >= power_at) {
            pace = on_battery() ? BATTERY_FRAME_MS : FRAME_MS;
            power_at = now + POWER_CHECK_MS;
        }
        /* After a pause the street goes on where it was, without a jump. */
        self.position += SPEED * fmin(100, now - last) / 1000;
        last = now;
        next = fmax(next + pace, now + pace / 2.0);
        wl_list_for_each(screen, &self.screens, link) {
            if (screen->window && !screen->frame && !draw(screen)) {
                fprintf(stderr, "The background stopped drawing (0x%x)\n", (unsigned)eglGetError());
                return 1;
            }
        }
    }
}

int main(void) {
    if (getenv("VAPOR_STILL")) {
        return 0;
    }
    wl_list_init(&self.screens);
    self.display = wl_display_connect(NULL);
    if (!self.display) {
        fprintf(stderr, "No Wayland desktop to draw on\n");
        return 1;
    }
    wl_registry_add_listener(wl_display_get_registry(self.display), &registry_listener, NULL);
    wl_display_roundtrip(self.display);
    if (!self.compositor || !self.layer_shell) {
        fprintf(stderr, "This desktop has no place for a background\n");
        return 1;
    }
    if (!start_egl()) {
        fprintf(stderr, "The graphics driver cannot draw the moving background (0x%x)\n",
                (unsigned)eglGetError());
        return 1;
    }
    struct screen *screen;
    wl_list_for_each(screen, &self.screens, link) { show_on(screen); }
    return run();
}
