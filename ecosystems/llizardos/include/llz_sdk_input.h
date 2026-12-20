#ifndef LLZ_SDK_INPUT_H
#define LLZ_SDK_INPUT_H

/*
 * Matches pautown/llizard sdk/include/llz_sdk_input.h ABI exactly.
 */
#include <stdbool.h>
#include "raylib_abi.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    bool backPressed;
    bool backReleased;
    bool backDown;
    bool backHold;
    float backHoldTime;
    bool backClick;
    bool selectPressed;
    bool selectDown;
    bool selectHold;
    float selectHoldTime;
    bool upPressed;
    bool downPressed;
    bool screenshotPressed;
    bool displayModeNext;
    bool styleCyclePressed;

    bool button1Pressed;
    bool button1Down;
    bool button1Hold;
    float button1HoldTime;

    bool button2Pressed;
    bool button2Down;
    bool button2Hold;
    float button2HoldTime;

    bool button3Pressed;
    bool button3Down;
    bool button3Hold;
    float button3HoldTime;

    bool button4Pressed;
    bool button4Down;
    bool button4Hold;
    float button4HoldTime;

    bool button5Pressed;
    bool button5Down;
    bool button5Hold;
    float button5HoldTime;

    bool button6Pressed;
    bool button6Down;
    bool button6Hold;
    float button6HoldTime;

    bool playPausePressed;
    float scrollDelta;
    Vector2 mousePos;
    bool mousePressed;
    bool mouseJustPressed;
    bool mouseJustReleased;
    bool tap;
    bool doubleTap;
    bool doubleClick;
    bool hold;
    bool longPress;
    Vector2 tapPosition;
    Vector2 holdPosition;
    bool dragActive;
    Vector2 dragStart;
    Vector2 dragCurrent;
    Vector2 dragDelta;
    Vector2 swipeDelta;
    Vector2 swipeStart;
    Vector2 swipeEnd;
    bool swipeLeft;
    bool swipeRight;
    bool swipeUp;
    bool swipeDown;
} LlzInputState;

#ifdef __cplusplus
}
#endif

#endif /* LLZ_SDK_INPUT_H */
