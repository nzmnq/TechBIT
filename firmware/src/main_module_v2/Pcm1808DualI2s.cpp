#include "Pcm1808DualI2s.h"

#include <Arduino.h>
#include <cmath>
#include <cstring>

#include "driver/gpio.h"
#include "driver/i2s.h"
#include "esp32-hal-ledc.h"

#include "board_pins_v2.h"

namespace techbit {

namespace {

// PCM1808 full-scale input is ~3.0 Vpp (0.6 * VCC = 3.0 Vpp @ AVDD = 5.0 V -> +/-1500 mV peak).
// I2S 32-bit slot holds 24-bit signed sample left-aligned -> shift right by 8 -> range [-8388608..+8388607].
static constexpr float   kPcm1808PeakMv     = 1500.0f;
static constexpr float   kPcm1808MvPerCount = kPcm1808PeakMv / 8388608.0f;
static constexpr int32_t kPcm1808ClipThresh = 8050000; // ~96% full-scale clipping guard

static constexpr uint8_t kDiagLedcChannel   = 2;
static constexpr uint8_t kDiagLedcResBits   = 8;

// One capture = 256 decimated samples * 3 hardware samples = 768 stereo frames per I2S port
static constexpr size_t kHwFramesPerCapture = static_cast<size_t>(dsp::kDspFftSize) * Pcm1808DualI2s::kDecimation;

} // namespace

Pcm1808DualI2s::Pcm1808DualI2s() : running_(false) {}

Pcm1808DualI2s::~Pcm1808DualI2s() {
    stopAndGroundClocks();
}

void Pcm1808DualI2s::stopAndGroundClocks() {
    if (running_) {
        i2s_driver_uninstall(I2S_NUM_1);
        i2s_driver_uninstall(I2S_NUM_0);
        running_ = false;
    }

    // Hold MCLK, BCK, LRCK, and DIAG_1K strictly LOW when PCM1808 has no 5 V power
    pinMode(pins_v2::PIN_I2S_MCLK, OUTPUT);
    pinMode(pins_v2::PIN_I2S_BCK, OUTPUT);
    pinMode(pins_v2::PIN_I2S_LRCK, OUTPUT);
    pinMode(pins_v2::PIN_DIAG_1K, OUTPUT);
    digitalWrite(pins_v2::PIN_I2S_MCLK, LOW);
    digitalWrite(pins_v2::PIN_I2S_BCK, LOW);
    digitalWrite(pins_v2::PIN_I2S_LRCK, LOW);
    digitalWrite(pins_v2::PIN_DIAG_1K, LOW);
}

bool Pcm1808DualI2s::begin() {
    if (running_) return true;

    pinMode(pins_v2::PIN_DIAG_1K, OUTPUT);
    digitalWrite(pins_v2::PIN_DIAG_1K, LOW);

    // 1. I2S_NUM_1 (Axle 2: 2L / 2R) configured as SLAVE RX first so clocks are synced once I2S0 starts
    i2s_config_t cfgSlave{};
    cfgSlave.mode                 = static_cast<i2s_mode_t>(I2S_MODE_SLAVE | I2S_MODE_RX);
    cfgSlave.sample_rate          = kHwSampleRateHz;
    cfgSlave.bits_per_sample      = I2S_BITS_PER_SAMPLE_32BIT;
    cfgSlave.channel_format       = I2S_CHANNEL_FMT_RIGHT_LEFT;
    cfgSlave.communication_format = I2S_COMM_FORMAT_STAND_I2S;
    cfgSlave.intr_alloc_flags     = ESP_INTR_FLAG_LEVEL1;
    cfgSlave.dma_buf_count        = 4;
    cfgSlave.dma_buf_len          = 256; // 256 stereo 32-bit frames = 2048 bytes (< 4092 limit)
    cfgSlave.use_apll             = false;
    cfgSlave.tx_desc_auto_clear   = false;
    cfgSlave.fixed_mclk           = 0;
    cfgSlave.mclk_multiple        = I2S_MCLK_MULTIPLE_256;
    cfgSlave.bits_per_chan        = I2S_BITS_PER_CHAN_32BIT;

    if (i2s_driver_install(I2S_NUM_1, &cfgSlave, 0, nullptr) != ESP_OK) {
        stopAndGroundClocks();
        return false;
    }

    i2s_pin_config_t pinsSlave{};
    pinsSlave.mck_io_num   = I2S_PIN_NO_CHANGE;
    pinsSlave.bck_io_num   = pins_v2::PIN_I2S2_BCK;
    pinsSlave.ws_io_num    = pins_v2::PIN_I2S2_LRCK;
    pinsSlave.data_out_num = I2S_PIN_NO_CHANGE;
    pinsSlave.data_in_num  = pins_v2::PIN_I2S2_DIN;
    if (i2s_set_pin(I2S_NUM_1, &pinsSlave) != ESP_OK) {
        i2s_driver_uninstall(I2S_NUM_1);
        stopAndGroundClocks();
        return false;
    }

    // 2. I2S_NUM_0 (Axle 1: 1L / 1R) configured as MASTER RX generating MCLK=256*fs, BCK, LRCK
    i2s_config_t cfgMaster = cfgSlave;
    cfgMaster.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_RX);

    if (i2s_driver_install(I2S_NUM_0, &cfgMaster, 0, nullptr) != ESP_OK) {
        i2s_driver_uninstall(I2S_NUM_1);
        stopAndGroundClocks();
        return false;
    }

    i2s_pin_config_t pinsMaster{};
    pinsMaster.mck_io_num   = pins_v2::PIN_I2S_MCLK;
    pinsMaster.bck_io_num   = pins_v2::PIN_I2S_BCK;
    pinsMaster.ws_io_num    = pins_v2::PIN_I2S_LRCK;
    pinsMaster.data_out_num = I2S_PIN_NO_CHANGE;
    pinsMaster.data_in_num  = pins_v2::PIN_I2S_DIN1;
    if (i2s_set_pin(I2S_NUM_0, &pinsMaster) != ESP_OK) {
        i2s_driver_uninstall(I2S_NUM_0);
        i2s_driver_uninstall(I2S_NUM_1);
        stopAndGroundClocks();
        return false;
    }

    // Minimum GPIO drive strength per spec Section 19 to minimize I2S clock radiation
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_I2S_MCLK), GPIO_DRIVE_CAP_0);
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_I2S_BCK), GPIO_DRIVE_CAP_0);
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_I2S_LRCK), GPIO_DRIVE_CAP_0);

    running_ = true;
    return true;
}

bool Pcm1808DualI2s::captureFourWheelFrame(float outMv[4][dsp::kDspFftSize], bool outClipped[4]) {
    if (!running_) return false;

    for (int ch = 0; ch < 4; ++ch) {
        outClipped[ch] = false;
    }

    // Flush stale DMA buffers before starting synchronized window
    // i2s_zero_dma_buffer() only wipes the buffers: those already queued would still be read, as zeros.
    static int32_t stale[256 * 2];
    size_t dropped = 0;
    while (i2s_read(I2S_NUM_0, stale, sizeof(stale), &dropped, 0) == ESP_OK && dropped == sizeof(stale)) {}
    while (i2s_read(I2S_NUM_1, stale, sizeof(stale), &dropped, 0) == ESP_OK && dropped == sizeof(stale)) {}

    // Read in small 96-frame chunks (96 * 2 * 4 = 768 bytes) so zero heap allocation is needed
    static constexpr size_t kChunkFrames = 96; // Divides 768 evenly (8 chunks = 768 frames = 256 decimated pts)
    int32_t raw0[kChunkFrames * 2];
    int32_t raw1[kChunkFrames * 2];

    double acc[4]     = {0.0, 0.0, 0.0, 0.0};
    double dcSum[4]   = {0.0, 0.0, 0.0, 0.0};
    uint8_t decCount  = 0;
    uint16_t outIdx   = 0;

    for (size_t done = 0; done < kHwFramesPerCapture && outIdx < dsp::kDspFftSize; done += kChunkFrames) {
        size_t bytes0 = 0;
        size_t bytes1 = 0;
        const size_t wantBytes = kChunkFrames * 2U * sizeof(int32_t);

        const esp_err_t e0 = i2s_read(I2S_NUM_0, raw0, wantBytes, &bytes0, pdMS_TO_TICKS(40));
        const esp_err_t e1 = i2s_read(I2S_NUM_1, raw1, wantBytes, &bytes1, pdMS_TO_TICKS(40));
        if (e0 != ESP_OK || bytes0 < wantBytes) {
            return false;
        }
        const bool haveAxle2 = (e1 == ESP_OK && bytes1 >= wantBytes);

        for (size_t f = 0; f < kChunkFrames && outIdx < dsp::kDspFftSize; ++f) {
            // I2S_CHANNEL_FMT_RIGHT_LEFT delivers [R, L] or [L, R] depending on IDF slot order;
            // extract 24-bit signed values via arithmetic shift right by 8.
            const int32_t s1L = raw0[f * 2U] >> 8;
            const int32_t s1R = raw0[f * 2U + 1U] >> 8;
            const int32_t s2L = haveAxle2 ? (raw1[f * 2U] >> 8) : 0;
            const int32_t s2R = haveAxle2 ? (raw1[f * 2U + 1U] >> 8) : 0;

            const int32_t vals[4] = {s1L, s1R, s2L, s2R};
            for (int c = 0; c < 4; ++c) {
                if (vals[c] >= kPcm1808ClipThresh || vals[c] <= -kPcm1808ClipThresh) {
                    outClipped[c] = true;
                }
                acc[c] += static_cast<double>(vals[c]) * static_cast<double>(kPcm1808MvPerCount);
            }

            ++decCount;
            if (decCount >= kDecimation) {
                const float invDec = 1.0f / static_cast<float>(kDecimation);
                for (int c = 0; c < 4; ++c) {
                    const float mv = static_cast<float>(acc[c]) * invDec;
                    outMv[c][outIdx] = mv;
                    dcSum[c] += static_cast<double>(mv);
                    acc[c] = 0.0;
                }
                decCount = 0;
                ++outIdx;
            }
        }
    }

    if (outIdx < dsp::kDspFftSize) {
        return false;
    }

    // Remove residual DC offset per channel so FFT bin 0 is strictly 0
    for (int c = 0; c < 4; ++c) {
        const float meanMv = static_cast<float>(dcSum[c] / static_cast<double>(dsp::kDspFftSize));
        for (uint16_t n = 0; n < dsp::kDspFftSize; ++n) {
            outMv[c][n] -= meanMv;
        }
    }

    return true;
}

bool Pcm1808DualI2s::runDiag1kCheck(float outTone1kMv[4]) {
    for (int c = 0; c < 4; ++c) outTone1kMv[c] = 0.0f;
    if (!running_) return false;

    // Generate 1 kHz 50% duty square wave on GPIO6 (DIAG_1K -> ~33 mV at MCP6022 + input)
    ledcSetup(kDiagLedcChannel, 1000, kDiagLedcResBits);
    ledcAttachPin(pins_v2::PIN_DIAG_1K, kDiagLedcChannel);
    ledcWrite(kDiagLedcChannel, 128);
    delay(25); // Allow RC settling

    static float frameMv[4][dsp::kDspFftSize];
    bool clipped[4] = {};
    const bool ok = captureFourWheelFrame(frameMv, clipped);

    ledcWrite(kDiagLedcChannel, 0);
    ledcDetachPin(pins_v2::PIN_DIAG_1K);
    pinMode(pins_v2::PIN_DIAG_1K, OUTPUT);
    digitalWrite(pins_v2::PIN_DIAG_1K, LOW);

    if (!ok) return false;

    // Goertzel-style single-bin 1 kHz magnitude estimate for each wheel
    const float omega = 2.0f * 3.14159265358979323846f * 1000.0f / kEffSampleRateHz;
    for (int c = 0; c < 4; ++c) {
        float re = 0.0f, im = 0.0f;
        for (uint16_t n = 0; n < dsp::kDspFftSize; ++n) {
            const float ang = omega * static_cast<float>(n);
            re += frameMv[c][n] * std::cos(ang);
            im -= frameMv[c][n] * std::sin(ang);
        }
        outTone1kMv[c] = (2.0f / static_cast<float>(dsp::kDspFftSize)) * std::sqrt(re * re + im * im);
    }
    return true;
}

} // namespace techbit
