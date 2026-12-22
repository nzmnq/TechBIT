// The firmware's own LVGL configuration. Only the heap is larger: pointers take 8 bytes here, 4 on ESP32.
#pragma once
#include "../../../firmware/src/cab_screen_v2/lv_conf.h"
#undef LV_MEM_SIZE
#define LV_MEM_SIZE (512U * 1024U)
