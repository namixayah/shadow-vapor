#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wlr/types/wlr_keyboard.h>
#include <wlr/util/log.h>

#include "vapor.h"

static const char *const default_binds[] = {
    "Super+Return vapor-term",
    "Super+l loginctl lock-session",
    "Print grim \"$(xdg-user-dir PICTURES)/$(date +%F-%H%M%S).png\"",
    "XF86AudioRaiseVolume wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+",
    "XF86AudioLowerVolume wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-",
    "XF86AudioMute wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle",
    "XF86AudioMicMute wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle",
    "XF86MonBrightnessUp brightnessctl set 5%+",
    "XF86MonBrightnessDown brightnessctl set 5%-",
    "XF86AudioPlay playerctl play-pause",
    "XF86AudioNext playerctl next",
    "XF86AudioPrev playerctl previous",
};

static void replace(char **field, const char *value) {
    free(*field);
    *field = strdup(value);
}

static uint32_t modifier(const char *name) {
    if (strcasecmp(name, "super") == 0) {
        return WLR_MODIFIER_LOGO;
    }
    if (strcasecmp(name, "ctrl") == 0) {
        return WLR_MODIFIER_CTRL;
    }
    if (strcasecmp(name, "alt") == 0) {
        return WLR_MODIFIER_ALT;
    }
    if (strcasecmp(name, "shift") == 0) {
        return WLR_MODIFIER_SHIFT;
    }
    return 0;
}

/* "Super+Shift+x command", where a later line for the same keys wins */
static bool add_bind(struct config *config, const char *text) {
    size_t length = strcspn(text, " \t");
    const char *command = text + length + strspn(text + length, " \t");
    char *keys = strndup(text, length);
    uint32_t mods = 0;
    xkb_keysym_t sym = XKB_KEY_NoSymbol;
    char *save = NULL;
    for (char *part = strtok_r(keys, "+", &save); part; part = strtok_r(NULL, "+", &save)) {
        uint32_t mod = modifier(part);
        mods |= mod;
        if (mod == 0) {
            sym = xkb_keysym_from_name(part, XKB_KEYSYM_CASE_INSENSITIVE);
        }
    }
    free(keys);
    if (sym == XKB_KEY_NoSymbol) {
        return false;
    }
    struct bind *bind = calloc(1, sizeof(*bind));
    bind->mods = mods;
    bind->sym = xkb_keysym_to_lower(sym);
    bind->command = strdup(command);
    wl_list_insert(&config->binds, &bind->link);
    return true;
}

/* Below a third, nothing can be read. */
double config_opacity(const char *text) {
    double value = strtod(text, NULL);
    return value < 0.3 ? 0.3 : value > 1 ? 1 : value;
}

static bool set(struct config *config, const char *key, const char *value) {
    if (strcmp(key, "bind") == 0) {
        return add_bind(config, value);
    }
    if (strcmp(key, "layout") == 0) {
        replace(&config->layout, value);
    } else if (strcmp(key, "variant") == 0) {
        replace(&config->variant, value);
    } else if (strcmp(key, "options") == 0) {
        replace(&config->options, value);
    } else if (strcmp(key, "typing-apps") == 0) {
        replace(&config->typing_apps, value);
    } else if (strcmp(key, "startup") == 0) {
        replace(&config->startup, value);
    } else if (strcmp(key, "natural-scroll") == 0) {
        config->natural_scroll = strcmp(value, "on") == 0;
    } else if (strcmp(key, "tap") == 0) {
        config->tap = strcmp(value, "on") == 0;
    } else if (strcmp(key, "opacity") == 0) {
        config->opacity = config_opacity(value);
    } else if (strcmp(key, "scale") == 0) {
        config->scale = strtod(value, NULL);
    } else {
        return false;
    }
    return true;
}

static FILE *open_config(void) {
    char path[4096];
    const char *file = getenv("VAPOR_CONFIG");
    if (file) {
        return fopen(file, "re");
    }
    const char *base = getenv("XDG_CONFIG_HOME");
    const char *home = getenv("HOME");
    if (base && *base) {
        snprintf(path, sizeof(path), "%s/vapor/vapor.conf", base);
    } else {
        snprintf(path, sizeof(path), "%s/.config/vapor/vapor.conf", home ? home : "");
    }
    FILE *stream = fopen(path, "re");
    return stream ? stream : fopen("/etc/vapor/vapor.conf", "re");
}

void config_load(struct config *config) {
    wl_list_init(&config->binds);
    config->typing_apps = strdup("foot footclient org.shadowvapor.Shell");
    config->startup = strdup("vapor-shell");
    config->opacity = 0.7;
    config->tap = true;
    config->natural_scroll = true;
    for (size_t i = 0; i < sizeof(default_binds) / sizeof(*default_binds); i++) {
        add_bind(config, default_binds[i]);
    }

    FILE *stream = open_config();
    if (!stream) {
        return;
    }
    char *line = NULL;
    size_t size = 0;
    for (int number = 1; getline(&line, &size, stream) >= 0; number++) {
        char *key = line + strspn(line, " \t");
        key[strcspn(key, "\n")] = '\0';
        if (*key == '\0' || *key == '#') {
            continue;
        }
        char *value = key + strcspn(key, " \t");
        if (*value) {
            *value++ = '\0';
            value += strspn(value, " \t");
        }
        if (!set(config, key, value)) {
            wlr_log(WLR_ERROR, "vapor.conf line %d: \"%s %s\" is not a setting", number, key,
                    value);
        }
    }
    free(line);
    fclose(stream);
}

void config_finish(struct config *config) {
    struct bind *bind, *next;
    wl_list_for_each_safe(bind, next, &config->binds, link) {
        free(bind->command);
        free(bind);
    }
    free(config->layout);
    free(config->variant);
    free(config->options);
    free(config->typing_apps);
    free(config->startup);
}

bool config_is_typing_app(const struct config *config, const char *app_id) {
    if (!app_id || !*app_id) {
        return false;
    }
    size_t length = strlen(app_id);
    for (const char *at = config->typing_apps; (at = strstr(at, app_id)); at += length) {
        bool starts = at == config->typing_apps || at[-1] == ' ';
        if (starts && (at[length] == '\0' || at[length] == ' ')) {
            return true;
        }
    }
    return false;
}
