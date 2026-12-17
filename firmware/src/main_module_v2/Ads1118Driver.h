#pragma once

#include <cstdint>

class SPIClass;

namespace techbit {

// Dual ADS1118IDGS SPI Mode 1 driver for TechBIT main_module_v2 rev A (4 Type-K thermocouples).
// Exact channel map from `origin/scheme:scripts/gen_main_module_v2.py`:
//   U106 (CS_L = GPIO10): AIN0/1 = 2L (Axle 2 Left),  AIN2/3 = 1L (Axle 1 Left)
//   U108 (CS_R = GPIO14): AIN0/1 = 1R (Axle 1 Right), AIN2/3 = 2R (Axle 2 Right)
//
// IMPORTANT PCB RULE: call readAllWheels() strictly BETWEEN PCM1808 I2S vibration windows
// because SPI_SCK crosses the vibration AFE trace!
struct FourWheelTempsV2 {
    float tempC[4];        // [0]=1L, [1]=1R, [2]=2L, [3]=2R
    bool  openCircuit[4];  // true if thermocouple wire is broken / missing
    float cjcLeftC;        // Internal cold-junction temperature of U106 (left side)
    float cjcRightC;       // Internal cold-junction temperature of U108 (right side)
    bool  chipLeftOk;
    bool  chipRightOk;
};

class Ads1118Driver {
public:
    Ads1118Driver();
    ~Ads1118Driver();

    bool begin();

    // Polls CJC + all 4 Type-K thermocouple channels (~40 ms total, zero heap allocation).
    bool readAllWheels(FourWheelTempsV2& out);

    // Puts SPI pins LOW / CS HIGH cleanly before sleep or PFAIL.
    void end();

private:
    bool readSingleShot(int csPin, uint16_t configWord, uint16_t& outRaw);
    uint16_t transfer16(int csPin, uint16_t txWord);

    SPIClass* spi_;
    bool      ready_;
};

} // namespace techbit
