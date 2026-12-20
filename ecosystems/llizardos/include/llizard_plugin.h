#ifndef LLIZARD_PLUGIN_H
#define LLIZARD_PLUGIN_H

/*
 * Matches pautown/llizard include/llizard_plugin.h ABI exactly.
 */
#include <stdbool.h>
#include "llz_sdk_input.h"

typedef enum {
    LLZ_CATEGORY_MEDIA = 0,
    LLZ_CATEGORY_UTILITIES,
    LLZ_CATEGORY_GAMES,
    LLZ_CATEGORY_INFO,
    LLZ_CATEGORY_DEBUG,
    LLZ_CATEGORY_COUNT
} LlzPluginCategory;

typedef struct LlzPluginAPI {
    const char *name;
    const char *description;
    void (*init)(int screenWidth, int screenHeight);
    void (*update)(const LlzInputState *input, float deltaTime);
    void (*draw)(void);
    void (*shutdown)(void);
    bool (*wants_close)(void);
    bool handles_back_button;
    LlzPluginCategory category;
    bool (*wants_refresh)(void);
} LlzPluginAPI;

typedef const LlzPluginAPI *(*LlzGetPluginFunc)(void);

#endif /* LLIZARD_PLUGIN_H */
