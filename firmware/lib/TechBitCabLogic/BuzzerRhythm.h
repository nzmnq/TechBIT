#pragma once

#include <cstdint>
#include "CabState.h"

namespace techbit {
namespace cab {

// Hardware-independent active buzzer rhythm engine (Spec Section 6.3).
// Shared between `CabInputBuzzer` on ESP32-S3 and host unit tests in `native_test`.
// One-shot patterns (`BUZ_YELLOW_ONCE`, `BUZ_MODULE_LOST`, `BUZ_RED_REMINDER`) fire
// strictly ONCE per distinct `triggerSeq` so periodic 100 ms UI render calls never
// re-trigger a finished beep.
class BuzzerRhythm {
public:
    BuzzerRhythm()
        : activePat_(BUZ_OFF),
          lastTriggerSeq_(0U),
          patStartMs_(0U),
          selfTestActive_(false) {}

    void reset() {
        activePat_      = BUZ_OFF;
        lastTriggerSeq_ = 0U;
        patStartMs_     = 0U;
        selfTestActive_ = false;
    }

    void applyCommand(BuzzerPattern pattern, uint32_t triggerSeq, uint32_t nowMs) {
        if (pattern == BUZ_OFF) {
            lastTriggerSeq_ = triggerSeq;
            if (!selfTestActive_) {
                activePat_ = BUZ_OFF;
            }
            return;
        }
        const bool isContinuous = (pattern == BUZ_RED_CONTINUOUS);
        if (triggerSeq != lastTriggerSeq_ || (isContinuous && activePat_ != BUZ_RED_CONTINUOUS)) {
            selfTestActive_ = false; // Real alarm always preempts self-test chirp
            lastTriggerSeq_ = triggerSeq;
            activePat_      = pattern;
            patStartMs_     = nowMs;
        }
    }

    // Plays the 2-beep self-test chirp without altering `lastTriggerSeq_`, so an older
    // CabState one-shot pattern will not re-fire on the next render tick, and calm BUZ_OFF
    // render ticks will not cut the chirp short.
    void triggerSelfTest(uint32_t nowMs) {
        if (activePat_ == BUZ_RED_CONTINUOUS) return;
        selfTestActive_ = true;
        activePat_      = BUZ_MODULE_LOST;
        patStartMs_     = nowMs;
    }

    // Evaluates pin state at `nowMs` and automatically transitions finished one-shots to BUZ_OFF.
    bool update(uint32_t nowMs) {
        const int32_t signedDt = static_cast<int32_t>(nowMs - patStartMs_);
        const uint32_t dt = (signedDt > 0) ? static_cast<uint32_t>(signedDt) : 0U;
        switch (activePat_) {
            case BUZ_OFF:
                return false;

            case BUZ_YELLOW_ONCE:
                // Spec 6.3: Single 150 ms beep
                if (dt < 150U) {
                    return true;
                }
                activePat_ = BUZ_OFF;
                return false;

            case BUZ_MODULE_LOST:
                // Spec 6.3: Two 80 ms beeps (80 ON, 80 OFF, 80 ON)
                if (dt < 80U || (dt >= 160U && dt < 240U)) {
                    return true;
                }
                if (dt >= 240U) {
                    activePat_      = BUZ_OFF;
                    selfTestActive_ = false;
                }
                return false;

            case BUZ_RED_CONTINUOUS: {
                // Spec 6.3: 250 ms ON, 350 ms OFF infinite until ack
                const uint32_t phase = dt % 600U;
                return (phase < 250U);
            }

            case BUZ_RED_REMINDER: {
                // Spec 6.3: Three 250 ms beeps (250 ON, 200 OFF) x 3
                const uint32_t cycle = dt / 450U;
                const uint32_t phase = dt % 450U;
                if (cycle < 3U) {
                    return (phase < 250U);
                }
                activePat_ = BUZ_OFF;
                return false;
            }
        }
        return false;
    }

    BuzzerPattern activePattern() const { return activePat_; }

private:
    BuzzerPattern activePat_;
    uint32_t      lastTriggerSeq_;
    uint32_t      patStartMs_;
    bool          selfTestActive_;
};

} // namespace cab
} // namespace techbit
