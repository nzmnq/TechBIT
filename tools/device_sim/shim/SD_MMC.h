#pragma once
#include "FS.h"

enum sdcard_type_t { CARD_NONE, CARD_MMC, CARD_SD, CARD_SDHC };

class SdMmcFs : public SimFs {
public:
    SdMmcFs() : SimFs(0) {}
    bool setPins(int, int, int) { return true; }
    bool begin(const char* = "/sdcard", bool = false, bool = false, int = 20000) {
        ok_ = g_sim->fsMount(g_sim->ctx, vol_);
        return ok_;
    }
    sdcard_type_t cardType() { return ok_ ? CARD_SDHC : CARD_NONE; }
    uint64_t totalBytes() { return 32ULL * 1024 * 1024 * 1024; }

private:
    bool ok_ = false;
};
extern SdMmcFs SD_MMC;
