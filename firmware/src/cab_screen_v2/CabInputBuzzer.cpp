#ifdef ARDUINO

#include "CabInputBuzzer.h"

#include <Arduino.h>
#include "board_pins_cab_screen_v2.h"

namespace techbit {
namespace cabhw {

namespace {

static constexpr uint32_t kDebounceMs      = 20U;   // Spec 7: 20 ms debounce
static constexpr uint32_t kKnobLongPressMs = 3000U; // Spec 7: 3 s hold -> Service menu
static constexpr uint32_t kBtnLongPressMs  = 5000U; // Spec 7: 5 s hold -> Self-test

// 4-state Gray-code quadrature transition table
static constexpr int8_t kQuadTable[16] = {
     0, -1,  1,  0,
     1,  0,  0, -1,
    -1,  0,  0,  1,
     0,  1, -1,  0
};

volatile uint8_t g_encPrevState = 0U;
volatile int32_t g_encQuarter   = 0;

void IRAM_ATTR encoderIsr() {
    const uint8_t a = static_cast<uint8_t>(digitalRead(pins_cab_screen_v2::PIN_ENC_A) ? 1 : 0);
    const uint8_t b = static_cast<uint8_t>(digitalRead(pins_cab_screen_v2::PIN_ENC_B) ? 1 : 0);
    const uint8_t cur = static_cast<uint8_t>((a << 1) | b);
    const uint8_t idx = static_cast<uint8_t>(((g_encPrevState & 0x03U) << 2) | cur);
    g_encPrevState = cur;
    g_encQuarter  += kQuadTable[idx];
}

} // namespace

CabInputBuzzer::CabInputBuzzer()
    : knobBtn_{pins_cab_screen_v2::PIN_ENC_SW, false, false, 0U, 0U, false},
      sideBtn_{pins_cab_screen_v2::PIN_BTN, false, false, 0U, 0U, false},
      activePat_(cab::BUZ_OFF),
      lastTriggerSeq_(0U),
      patStartMs_(0U) {}

void CabInputBuzzer::begin() {
    using namespace pins_cab_screen_v2;

    pinMode(PIN_ENC_A, INPUT_PULLUP);
    pinMode(PIN_ENC_B, INPUT_PULLUP);
    pinMode(PIN_ENC_SW, INPUT_PULLUP);
    pinMode(PIN_BTN, INPUT_PULLUP);
    pinMode(PIN_BUZZER, OUTPUT);
    digitalWrite(PIN_BUZZER, LOW);
    analogReadResolution(12);

    const uint8_t a = static_cast<uint8_t>(digitalRead(PIN_ENC_A) ? 1 : 0);
    const uint8_t b = static_cast<uint8_t>(digitalRead(PIN_ENC_B) ? 1 : 0);
    g_encPrevState = static_cast<uint8_t>((a << 1) | b);
    g_encQuarter   = 0;

    attachInterrupt(digitalPinToInterrupt(PIN_ENC_A), encoderIsr, CHANGE);
    attachInterrupt(digitalPinToInterrupt(PIN_ENC_B), encoderIsr, CHANGE);
}

bool CabInputBuzzer::isButtonHeldAtBoot() const {
    return digitalRead(pins_cab_screen_v2::PIN_BTN) == LOW;
}

void CabInputBuzzer::updateButton(DebouncedBtn& b,
                                  uint32_t nowMs,
                                  uint32_t longMs,
                                  bool& shortOut,
                                  bool& longOut) {
    shortOut = false;
    longOut  = false;
    const bool isLow = (digitalRead(b.pin) == LOW);
    if (isLow != b.rawLow) {
        b.rawLow      = isLow;
        b.rawChangeMs = nowMs;
    }
    if ((nowMs - b.rawChangeMs) >= kDebounceMs && b.stableLow != b.rawLow) {
        b.stableLow = b.rawLow;
        if (b.stableLow) {
            b.pressStartMs = nowMs;
            b.longFired    = false;
        } else {
            if (!b.longFired) {
                shortOut = true;
            }
        }
    }
    if (b.stableLow && !b.longFired && (nowMs - b.pressStartMs >= longMs)) {
        b.longFired = true;
        longOut     = true;
    }
}

InputEvents CabInputBuzzer::pollInputs(uint32_t nowMs) {
    InputEvents ev{};

    // EC11E15244B2: 30 detents / 15 pulses per rev -> 2 quadrature transitions per click (spec 7)
    noInterrupts();
    const int32_t q = g_encQuarter;
    const int32_t clicks = q / 2;
    g_encQuarter = q - (clicks * 2);
    interrupts();

    if (clicks > 12) ev.knobSteps = 12;
    else if (clicks < -12) ev.knobSteps = -12;
    else ev.knobSteps = static_cast<int8_t>(clicks);

    updateButton(knobBtn_, nowMs, kKnobLongPressMs, ev.knobShortPress, ev.knobLong3s);
    updateButton(sideBtn_, nowMs, kBtnLongPressMs, ev.btnShortPress, ev.btnLong5s);
    return ev;
}

void CabInputBuzzer::setBuzzerPin(bool on) {
#if TECHBIT_ENABLE_BUZZER
    digitalWrite(pins_cab_screen_v2::PIN_BUZZER, on ? HIGH : LOW);
#else
    (void)on;
#endif
}

void CabInputBuzzer::applyBuzzerCommand(cab::BuzzerPattern pattern, uint32_t triggerSeq, uint32_t nowMs) {
    if (pattern == cab::BUZ_OFF) {
        activePat_ = cab::BUZ_OFF;
        setBuzzerPin(false);
        return;
    }
    if (triggerSeq != lastTriggerSeq_ || pattern != activePat_) {
        lastTriggerSeq_ = triggerSeq;
        activePat_      = pattern;
        patStartMs_     = nowMs;
    }
}

void CabInputBuzzer::updateBuzzer(uint32_t nowMs) {
    const uint32_t dt = nowMs - patStartMs_;
    switch (activePat_) {
        case cab::BUZ_OFF:
            setBuzzerPin(false);
            break;

        case cab::BUZ_YELLOW_ONCE:
            // Spec 6.3: Single 150 ms beep
            if (dt < 150U) {
                setBuzzerPin(true);
            } else {
                setBuzzerPin(false);
                activePat_ = cab::BUZ_OFF;
            }
            break;

        case cab::BUZ_MODULE_LOST:
            // Spec 6.3: Two 80 ms beeps (80 ON, 80 OFF, 80 ON)
            if (dt < 80U || (dt >= 160U && dt < 240U)) {
                setBuzzerPin(true);
            } else if (dt >= 240U) {
                setBuzzerPin(false);
                activePat_ = cab::BUZ_OFF;
            } else {
                setBuzzerPin(false);
            }
            break;

        case cab::BUZ_RED_CONTINUOUS: {
            // Spec 6.3: 250 ms ON, 350 ms OFF infinite until ack
            const uint32_t phase = dt % 600U;
            setBuzzerPin(phase < 250U);
            break;
        }

        case cab::BUZ_RED_REMINDER: {
            // Spec 6.3: Three 250 ms beeps (250 ON, 200 OFF) x 3
            const uint32_t cycle = dt / 450U;
            const uint32_t phase = dt % 450U;
            if (cycle < 3U) {
                setBuzzerPin(phase < 250U);
            } else {
                setBuzzerPin(false);
                activePat_ = cab::BUZ_OFF;
            }
            break;
        }
    }
}

void CabInputBuzzer::playSelfTestBeep() {
    applyBuzzerCommand(cab::BUZ_MODULE_LOST, lastTriggerSeq_ + 1U, millis());
}

float CabInputBuzzer::sampleVbusVolts() const {
    uint32_t mvSum = 0U;
    for (int i = 0; i < 4; ++i) {
        mvSum += static_cast<uint32_t>(analogReadMilliVolts(pins_cab_screen_v2::PIN_VBUS_SENSE));
    }
    const float adcV = (static_cast<float>(mvSum) * 0.25f) * 0.001f;
    return adcV / pins_cab_screen_v2::kVbusDividerRatio;
}

} // namespace cabhw
} // namespace techbit

#endif // ARDUINO
