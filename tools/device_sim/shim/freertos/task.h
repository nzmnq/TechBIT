#pragma once
#include "FreeRTOS.h"
typedef void* TaskHandle_t;
inline void vTaskDelay(TickType_t ticks) { delay(ticks); }
inline BaseType_t xTaskCreatePinnedToCore(void (*fn)(void*), const char* name, uint32_t, void* arg, UBaseType_t prio,
                                          TaskHandle_t*, BaseType_t) {
    g_sim->taskCreate(g_sim->ctx, name, fn, arg, static_cast<int>(prio));
    return pdPASS;
}
