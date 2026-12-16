#pragma once

#include <cstdint>
#include "VibrationDSP.h"

namespace techbit {

// Synchronized dual PCM1808 (24-bit stereo I2S slave, MD0=MD1=FMT=0) acquisition driver
// for TechBIT main_module_v2 rev A (4 wheels: Axle 1 on I2S0 Master, Axle 2 on I2S1 Slave).
//
// Hardware rules enforced from `origin/scheme:docs/comm-node-v2-spec.md`:
//  - fs = 32 kHz hardware I2S (MCLK = 256 * fs = 8.192 MHz), boxcar-decimated 3:1 -> 10,666.7 Hz
//    so 256-pt FFT bin width is ~41.67 Hz (directly matching VibrationDSP frequency bands!).
//  - When board is powered by USB only (VIN_SENSE < 4.5 V), PCM1808 has no 5 V AVDD:
//    stopAndGroundClocks() holds MCLK/BCK/LRCK strictly LOW to prevent phantom back-powering.
//  - Supports DIAG_1K (GPIO6) 1 kHz ~33 mV excitation pulse for knock-sensor open-circuit check.
class Pcm1808DualI2s {
public:
    static constexpr uint32_t kHwSampleRateHz  = 32000U;
    static constexpr uint8_t  kDecimation      = 3U;
    static constexpr float    kEffSampleRateHz = static_cast<float>(kHwSampleRateHz) / static_cast<float>(kDecimation);

    Pcm1808DualI2s();
    ~Pcm1808DualI2s();

    // Starts both I2S controllers (call ONLY when 5V_MOD / AVDD is powered!).
    bool begin();

    // Safely uninstalls I2S and drives MCLK/BCK/LRCK LOW (call on USB-only or PFAIL!).
    void stopAndGroundClocks();

    bool isRunning() const { return running_; }

    // Captures one synchronized 256-sample decimated frame (~24 ms) across all 4 wheels
    // (outMv[0]=1L, [1]=1R, [2]=2L, [3]=2R), centered around 0 mV, plus clipping flags.
    bool captureFourWheelFrame(float outMv[4][dsp::kDspFftSize], bool outClipped[4]);

    // Drives 1 kHz square wave on GPIO6 (DIAG_1K) while capturing one frame to test
    // whether each knock sensor + MCP6022 charge amplifier path responds (~33 mV tone).
    bool runDiag1kCheck(float outTone1kMv[4]);

private:
    bool running_;
};

} // namespace techbit
