#pragma once

#include <cstdint>
#include "CabState.h"

namespace techbit {
namespace cabhw {

struct InputEvents {
    int8_t knobSteps;
    bool   knobShortPress;
    bool   knobLong3s;
    bool   btnShortPress;
    bool   btnLong5s;
};

// Hardware driver for EC11E15244B2 rotary encoder (interrupt-driven half-cycle detent decoder),
// knob switch, tactile button (5 ms poll, 20 ms debounce), active buzzer TMB12A05 rhythms,
// and VBUS_SENSE ADC1 divider.
class CabInputBuzzer {
public:
    CabInputBuzzer();

    void begin();
    bool isButtonHeldAtBoot() const;

    // Call every ~5 ms from the UI task
    InputEvents pollInputs(uint32_t nowMs);

    // Non-blocking active buzzer rhythm engine (Spec Section 6.3)
    void applyBuzzerCommand(cab::BuzzerPattern pattern, uint32_t triggerSeq, uint32_t nowMs);
    void updateBuzzer(uint32_t nowMs);
    void playSelfTestBeep();

    // Reads VBUS via 100k/100k divider on GPIO4 (ADC1)
    float sampleVbusVolts() const;

private:
    struct DebouncedBtn {
        int      pin;
        bool     stableLow;
        bool     rawLow;
        uint32_t rawChangeMs;
        uint32_t pressStartMs;
        bool     longFired;
    };

    void updateButton(DebouncedBtn& b, uint32_t nowMs, uint32_t longMs,
                      bool& shortOut, bool& longOut);
    void setBuzzerPin(bool on);

    DebouncedBtn       knobBtn_;
    DebouncedBtn       sideBtn_;

    cab::BuzzerPattern activePat_;
    uint32_t           lastTriggerSeq_;
    uint32_t           patStartMs_;
};

} // namespace cabhw
} // namespace techbit
