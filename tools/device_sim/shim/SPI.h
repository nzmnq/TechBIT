#pragma once
#include "Arduino.h"

#define FSPI 0
#define MSBFIRST 1
#define SPI_MODE0 0
#define SPI_MODE1 1

struct SPISettings {
    SPISettings(uint32_t hz = 1000000, int = MSBFIRST, int = SPI_MODE0) : clockHz(hz) {}
    uint32_t clockHz;
};

class SPIClass {
public:
    explicit SPIClass(int) {}
    void begin(int = -1, int = -1, int = -1, int = -1) {}
    void end() {}
    void beginTransaction(const SPISettings& s) { hz_ = s.clockHz; }
    void endTransaction() {}
    uint8_t transfer(uint8_t v) {
        uint8_t rx = 0;
        g_sim->spiTransfer(g_sim->ctx, &v, &rx, 1, hz_);
        return rx;
    }
    uint16_t transfer16(uint16_t v) {
        const uint8_t tx[2] = {static_cast<uint8_t>(v >> 8), static_cast<uint8_t>(v)};
        uint8_t rx[2] = {};
        g_sim->spiTransfer(g_sim->ctx, tx, rx, 2, hz_);
        return static_cast<uint16_t>((rx[0] << 8) | rx[1]);
    }
    void writeBytes(const uint8_t* data, size_t len) { g_sim->spiTransfer(g_sim->ctx, data, nullptr, len, hz_); }

private:
    uint32_t hz_ = 1000000;
};
