#pragma once

#include <cmath>
#include <cstdint>

// ============================================================================
// NIST ITS-90 Type-K Thermocouple Linearization + ADS1118 Conversion Helpers
// Zero-heap, pure C++17 (runs identically on ESP32-S3 and native unit tests).
//
// Hardware calibration matched to `origin/scheme:scripts/gen_main_module_v2.py`:
//  - ADS1118 PGA = +/-0.256 V -> 7.8125 uV / LSB
//  - Input filter 2 x 1 kOhm + 1M/2M/2M bias introduces -0.28% scale error
//    -> compensated by kAds1118SeriesRScaleFactor = 1.0028f
//  - Open thermocouple wire drives differential input to ~+0.46 V (full scale)
//    -> raw >= 32000 or raw <= -32000 flags open circuit!
//  - Internal temperature sensor: 14-bit left-justified in 16-bit word,
//    0.03125 C / LSB (for Cold-Junction Compensation).
// ============================================================================

namespace techbit {
namespace sensors {

static constexpr float   kAds1118UvPerLsbFs0256     = 7.8125f;  // 256000 uV / 32768
static constexpr float   kAds1118SeriesRScaleFactor = 1.0028f;  // +0.28% compensation for 2x 1 kOhm
static constexpr int16_t kAds1118OpenCircuitThresh  = 32000;    // Full-scale saturation = broken wire
static constexpr float   kAds1118TempDegPerLsb      = 0.03125f; // 1/32 C per 14-bit count

// Decodes ADS1118 16-bit internal temperature register (upper 14 bits, signed two's complement).
inline float ads1118InternalTempC(uint16_t rawWord) {
    // Arithmetic shift right of signed 16-bit preserves sign for negative temperatures (-40..0 C)
    const int16_t signedRaw = static_cast<int16_t>(rawWord);
    const int16_t counts14  = static_cast<int16_t>(signedRaw >> 2);
    return static_cast<float>(counts14) * kAds1118TempDegPerLsb;
}

// True when ADS1118 differential reading hits +/- full scale due to open-circuit bias resistors.
inline bool isAds1118ThermocoupleOpen(int16_t rawAdc) {
    return (rawAdc >= kAds1118OpenCircuitThresh) || (rawAdc <= -kAds1118OpenCircuitThresh);
}

// Converts ADS1118 differential code (+/-0.256 V FSR) to thermocouple microvolts.
inline float ads1118RawToMicrovolts(int16_t rawAdc, float scaleFactor = kAds1118SeriesRScaleFactor) {
    return static_cast<float>(rawAdc) * kAds1118UvPerLsbFs0256 * scaleFactor;
}

// Forward NIST ITS-90 Type-K polynomial: Temperature (C) -> EMF (uV)
// Accurate for Cold-Junction Compensation over -40..+150 C (valid -270..+1372 C).
inline float typeKTempCToMicrovolts(float tempC) {
    const double t = static_cast<double>(tempC);
    if (t < 0.0) {
        // ITS-90 Type-K negative range (-270..0 C), output in mV -> multiply by 1000 for uV
        static constexpr double c[11] = {
             0.0,
             0.394501280250e-1,
             0.236223735980e-4,
            -0.328589067840e-6,
            -0.499048287770e-8,
            -0.675090591730e-10,
            -0.574103274280e-12,
            -0.310888728940e-14,
            -0.104516093650e-16,
            -0.198892668780e-19,
            -0.163226974860e-22
        };
        double mv = c[10];
        for (int i = 9; i >= 0; --i) {
            mv = mv * t + c[i];
        }
        return static_cast<float>(mv * 1000.0);
    }

    // ITS-90 Type-K positive range (0..1372 C) + magnetic ordering exponential term
    static constexpr double c[10] = {
        -0.176004136860e-1,
         0.389212049750e-1,
         0.185587700320e-4,
        -0.994575928740e-7,
         0.318409457190e-9,
        -0.560728448890e-12,
         0.560750590590e-15,
        -0.320207200030e-18,
         0.971511471520e-22,
        -0.121047212750e-25
    };
    double mv = c[9];
    for (int i = 8; i >= 0; --i) {
        mv = mv * t + c[i];
    }
    const double d = t - 126.9686;
    mv += 0.118597600000 * std::exp(-0.118343200000e-3 * d * d);
    return static_cast<float>(mv * 1000.0);
}

// Inverse NIST ITS-90 Type-K polynomial: Total EMF (uV) -> Temperature (C)
// Covers -200..0 C and 0..+500 C (well beyond wheel brake/bearing operating range).
inline float typeKMicrovoltsToTempC(float totalUv) {
    const double e = static_cast<double>(totalUv) * 1e-3; // Convert uV -> mV
    if (e < 0.0) {
        // Inverse range -5.891..0 mV (-200..0 C)
        static constexpr double d[9] = {
             0.0,
             2.5173462e1,
            -1.1662878,
            -1.0833638,
            -8.9773540e-1,
            -3.7342377e-1,
            -8.6632643e-2,
            -1.0450598e-2,
            -5.1920577e-4
        };
        double t = d[8];
        for (int i = 7; i >= 0; --i) {
            t = t * e + d[i];
        }
        return static_cast<float>(t);
    }

    if (e <= 20.644) {
        // Inverse range 0..20.644 mV (0..500 C), accuracy +/-0.05 C
        static constexpr double d[10] = {
             0.0,
             2.508355e1,
             7.860106e-2,
            -2.503131e-1,
             8.315270e-2,
            -1.228034e-2,
             9.804036e-4,
            -4.413030e-5,
             1.057734e-6,
            -1.052755e-8
        };
        double t = d[9];
        for (int i = 8; i >= 0; --i) {
            t = t * e + d[i];
        }
        return static_cast<float>(t);
    }

    // Upper range 20.644..54.886 mV (500..1372 C) — brake fire extreme
    static constexpr double d[7] = {
        -1.318058e2,
         4.830222e1,
        -1.646031,
         5.464731e-2,
        -9.650715e-4,
         8.802193e-6,
        -3.110810e-8
    };
    double t = d[6];
    for (int i = 5; i >= 0; --i) {
        t = t * e + d[i];
    }
    return static_cast<float>(t);
}

// End-to-end helper: ADS1118 raw differential code + ADS1118 internal CJC temp -> calibrated C.
inline float computeTypeKTemperatureC(int16_t rawAdc, float cjcTempC, bool& openCircuit) {
    if (isAds1118ThermocoupleOpen(rawAdc)) {
        openCircuit = true;
        return 25.0f; // Safe nominal fallback; RuleEngine & Display honor FLAG_*_OPEN
    }
    openCircuit = false;
    const float tcUv  = ads1118RawToMicrovolts(rawAdc);
    const float cjcUv = typeKTempCToMicrovolts(cjcTempC);
    const float tempC = typeKMicrovoltsToTempC(tcUv + cjcUv);
    if (tempC < -55.0f || tempC > 650.0f) {
        openCircuit = true;
        return 25.0f;
    }
    return tempC;
}

} // namespace sensors
} // namespace techbit
