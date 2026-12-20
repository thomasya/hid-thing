#ifndef RAYLIB_ABI_H
#define RAYLIB_ABI_H

/*
 * Minimal Raylib 5.0 ABI declarations for compiling Salamander plugins
 * without requiring a local Raylib source checkout. At runtime on llizardOS,
 * these symbols are resolved from llizardgui-host via dlopen(RTLD_NOW).
 * Define USE_SYSTEM_RAYLIB to include <raylib.h> directly instead.
 */
#ifdef USE_SYSTEM_RAYLIB
#include <raylib.h>
#else
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct Vector2 {
    float x;
    float y;
} Vector2;

typedef struct Rectangle {
    float x;
    float y;
    float width;
    float height;
} Rectangle;

typedef struct Color {
    unsigned char r;
    unsigned char g;
    unsigned char b;
    unsigned char a;
} Color;

void ClearBackground(Color color);
void DrawRectangle(int posX, int posY, int width, int height, Color color);
void DrawRectangleRounded(Rectangle rec, float roundness, int segments, Color color);
void DrawRectangleRoundedLinesEx(Rectangle rec, float roundness, int segments, float lineThick, Color color);
void DrawCircle(int centerX, int centerY, float radius, Color color);
void DrawLine(int startPosX, int startPosY, int endPosX, int endPosY, Color color);
void DrawText(const char *text, int posX, int posY, int fontSize, Color color);
int MeasureText(const char *text, int fontSize);

#ifdef __cplusplus
}
#endif
#endif /* USE_SYSTEM_RAYLIB */

#endif /* RAYLIB_ABI_H */
