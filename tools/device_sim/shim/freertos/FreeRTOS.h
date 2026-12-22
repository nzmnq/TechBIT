#pragma once
#include "../Arduino.h" // includes this file back; the guards keep the order right
typedef uint32_t TickType_t;
typedef int BaseType_t;
typedef unsigned UBaseType_t;
#define pdTRUE 1
#define pdFALSE 0
#define pdPASS 1
#define portMAX_DELAY 0xffffffffUL
#define pdMS_TO_TICKS(ms) (static_cast<TickType_t>(ms)) // configTICK_RATE_HZ = 1000
