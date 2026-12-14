#pragma once

#include <cstdint>

namespace techbit {

// Continuous ADC1 DMA sampler for the unified ESP32-C3 Axle Node. Scans only the channels the board
// really has (see board_pins.h): Left Vib (GPIO2) always, Right Vib (GPIO3) when
// TECHBIT_NODE_HAS_RIGHT_VIB=1, Left/Right NTC (GPIO0/GPIO4) when TECHBIT_NODE_HAS_NTC=1,
// in one hardware DMA stream without channel switching glitches.
class MultiAdcDmaSampler {
public:
    MultiAdcDmaSampler();
    ~MultiAdcDmaSampler();

    bool begin(uint32_t perChannelRateHz = 10000);
    void end();

    // Reads `sampleCount` samples per vibration channel while updating the smoothed raw NTC counts.
    // Channels that are compiled out are not sampled: `outVibRight` is then left untouched and the
    // NTC raw values stay at their mid-scale default.
    bool readAxleFrame(uint16_t* outVibLeft,
                       uint16_t* outVibRight,
                       uint16_t sampleCount,
                       uint32_t timeoutMs = 100);

    float    mvPerCount() const { return mvPerCount_; }
    uint16_t tempLeftRaw() const { return tempLeftRaw_; }
    uint16_t tempRightRaw() const { return tempRightRaw_; }
    uint32_t overflowCount() const { return overflowCount_; } // DMA ring overflows recovered so far

private:
    bool     initialized_;
    float    mvPerCount_;
    uint16_t tempLeftRaw_;
    uint16_t tempRightRaw_;
    uint32_t overflowCount_;
    void*    handle_;
};

} // namespace techbit
