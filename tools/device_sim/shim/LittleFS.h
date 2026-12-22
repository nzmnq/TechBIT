#pragma once
#include "FS.h"

class LittleFsFs : public SimFs {
public:
    LittleFsFs() : SimFs(1) {}
    bool begin(bool = false, const char* = "/littlefs", uint8_t = 10, const char* = "spiffs") {
        return g_sim->fsMount(g_sim->ctx, vol_);
    }
};
extern LittleFsFs LittleFS;
