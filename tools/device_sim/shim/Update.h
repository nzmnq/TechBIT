#pragma once
#include "Arduino.h"
#define U_FLASH 0
// Over-the-air update: accepted and discarded, the simulated device keeps its firmware.
struct UpdateClass {
    bool begin(size_t, int = U_FLASH) { return true; }
    size_t write(uint8_t*, size_t n) { return n; }
    bool end(bool = false) { return true; }
    void abort() {}
};
extern UpdateClass Update;
