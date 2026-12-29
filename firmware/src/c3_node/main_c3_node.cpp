#include <Arduino.h>
#include <Preferences.h>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include "esp_system.h"

#include "CanBusManager.h"
#include "MultiAdcDmaSampler.h"
#include "VibrationDSP.h"
#include "board_pins.h"
#include "can_protocol_v2.h"
#include "techbit_config.h"

#if ENABLE_SHT40
#include "Sht40Sensor.h"
#endif

using namespace techbit;

namespace {

MultiAdcDmaSampler  g_adc;
dsp::VibrationDSP   g_dsp;
CanBusManager       g_can;
#if ENABLE_SHT40
Sht40Sensor         g_sht40;
#endif
Preferences         g_prefs;

enum C3LogMode : uint8_t {
    LOG_FEATURES = 0, // Compact processed ML features only (cloud / minimal)
    LOG_FFT      = 1, // Processed ML features + 32-band FFT spectrum (default STO)
    LOG_RAW      = 2, // Processed ML features + FFT32 + raw 12-bit 9 kHz ADC frame (base64)
};

uint32_t  g_nodeId24     = 0;
char      g_nodeName[12] = "C3_000000";
uint8_t   g_savedSlot    = 0; // 0 = unassigned, 1..5 = T1/T2/P1..P3
bool      g_serialJson   = true;
C3LogMode g_logMode      = LOG_FFT;
uint32_t  g_serialPeriodMs = 200;

const char* logModeName(C3LogMode mode) {
    switch (mode) {
        case LOG_FEATURES: return "features";
        case LOG_RAW:      return "raw";
        case LOG_FFT:
        default:           return "fft";
    }
}

size_t encodeBase64U16(const uint16_t* samples, size_t sampleCount, char* out, size_t outCap) {
    static constexpr char kB64[] =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    const size_t byteLen = sampleCount * 2U;
    const size_t needed  = ((byteLen + 2U) / 3U) * 4U;
    if (outCap <= needed) return 0;

    size_t outPos = 0;
    size_t i = 0;
    auto byteAt = [samples](size_t idx) -> uint8_t {
        const uint16_t v = samples[idx >> 1U];
        return (idx & 1U) ? static_cast<uint8_t>((v >> 8U) & 0xFFU)
                          : static_cast<uint8_t>(v & 0xFFU);
    };

    while (i < byteLen) {
        const uint32_t b0 = byteAt(i++);
        const bool hasB1  = (i < byteLen);
        const uint32_t b1 = hasB1 ? byteAt(i++) : 0U;
        const bool hasB2  = (i < byteLen);
        const uint32_t b2 = hasB2 ? byteAt(i++) : 0U;
        const uint32_t triple = (b0 << 16U) | (b1 << 8U) | b2;

        out[outPos++] = kB64[(triple >> 18U) & 0x3FU];
        out[outPos++] = kB64[(triple >> 12U) & 0x3FU];
        out[outPos++] = hasB1 ? kB64[(triple >> 6U) & 0x3FU] : '=';
        out[outPos++] = hasB2 ? kB64[triple & 0x3FU] : '=';
    }
    out[outPos] = '\0';
    return outPos;
}

uint16_t g_rawLeft[kDspFftSize];
#if TECHBIT_NODE_HAS_RIGHT_VIB
uint16_t g_rawRight[kDspFftSize];
#endif

struct C3BurstEntry {
    uint16_t vibLeftX100;
    uint16_t tempLeftX10;
};
C3BurstEntry g_burstRing[kC3BurstRingFrames];
uint8_t      g_burstHead  = 0;
uint8_t      g_burstCount = 0;

// This board build has no right-side sensor of any kind (single piezo on GPIO2)
constexpr bool kRightSideAbsent = !TECHBIT_NODE_HAS_RIGHT_VIB && !TECHBIT_NODE_HAS_NTC;

uint8_t  g_txSeq        = 0;
uint32_t g_lastAdcFrameMs = 0;
uint32_t g_lastReportMs = 0;
uint32_t g_lastJsonMs   = 0;
uint32_t g_lastHbMs     = 0;
uint32_t g_identUntilMs = 0;
uint32_t g_lastBlinkMs  = 0;
bool     g_ledOn        = false;
char     g_cmdBuf[128];
size_t   g_cmdLen       = 0;

// Window accumulators (right-side accumulators compiled only when a 2nd piezo exists)
float    g_rmsSqL    = 0.0f;
float    g_rmsMvSqL  = 0.0f;
float    g_peakL     = 0.0f;
float    g_crestL    = 1.0f;
float    g_kurtSumL  = 0.0f;
float    g_hfSumL    = 0.0f;
float    g_lowSumL   = 0.0f;
float    g_tonalSumL = 0.0f;
float    g_dcOffsetL = 1650.0f;
uint16_t g_domHzL    = 0;
bool     g_clipL     = false;
float    g_spec32L[32] = {};
#if TECHBIT_NODE_HAS_RIGHT_VIB
float    g_rmsSqR    = 0.0f;
float    g_rmsMvSqR  = 0.0f;
float    g_peakR     = 0.0f;
float    g_crestR    = 1.0f;
float    g_kurtSumR  = 0.0f;
float    g_hfSumR    = 0.0f;
float    g_lowSumR   = 0.0f;
float    g_tonalSumR = 0.0f;
float    g_dcOffsetR = 1650.0f;
uint16_t g_domHzR    = 0;
bool     g_clipR     = false;
float    g_spec32R[32] = {};
#endif
uint16_t g_winCount  = 0;

// Precomputed bin index bounds for 32-band spectrum downsampling (zero ceil/floor per frame)
uint16_t g_specStart[32] = {};
uint16_t g_specEnd[32]   = {};

void setLed(bool on) {
#if !ENABLE_SHT40
    // On ESP32-C3 SuperMini, GPIO8 is wired to BOTH the blue LED and I2C SDA.
    g_ledOn = on;
    digitalWrite(PIN_STATUS_LED, STATUS_LED_ACTIVE_LOW ? (on ? LOW : HIGH) : (on ? HIGH : LOW));
#else
    (void)on;
#endif
}

void initSpectrum32Lut(uint16_t halfSize, float sampleRateHz) {
    const float binWidth = sampleRateHz / static_cast<float>(halfSize * 2U);
    constexpr float kBucketWidthHz = 140.0f; // 32 * 140 = 4480 Hz (~Nyquist of 10 kSPS)
    for (uint8_t b = 0; b < 32; ++b) {
        uint16_t kStart = static_cast<uint16_t>(std::ceil((b * kBucketWidthHz) / binWidth));
        uint16_t kEnd   = static_cast<uint16_t>(std::floor(((b + 1U) * kBucketWidthHz) / binWidth));
        if (kStart < 1U) kStart = 1U;
        if (kEnd >= halfSize) kEnd = static_cast<uint16_t>(halfSize - 1U);
        g_specStart[b] = kStart;
        g_specEnd[b]   = kEnd;
    }
}

void downsampleSpectrum32(const float* mag, float outBins[32]) {
    for (uint8_t b = 0; b < 32; ++b) {
        const uint16_t kStart = g_specStart[b];
        const uint16_t kEnd   = g_specEnd[b];
        float peak = 0.0f;
        for (uint16_t k = kStart; k <= kEnd; ++k) {
            if (mag[k] > peak) peak = mag[k];
        }
        outBins[b] = peak;
    }
}

uint32_t deriveMacNodeId24() {
    uint8_t mac[6] = {};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    return (static_cast<uint32_t>(mac[3]) << 16) |
           (static_cast<uint32_t>(mac[4]) << 8) |
           static_cast<uint32_t>(mac[5]);
}

#if TECHBIT_NODE_HAS_NTC
float ntcRawToCelsius(uint16_t rawAdc, bool& sensorOk) {
    if (rawAdc < 35 || rawAdc > 4060) {
        sensorOk = false;
        return 25.0f;
    }
    sensorOk = true;
    constexpr float kSeriesR = 10000.0f;
    constexpr float kNomR    = 10000.0f;
    constexpr float kBeta    = 3950.0f;
    constexpr float kT0      = 298.15f;
    float ratio = static_cast<float>(rawAdc) / (static_cast<float>(kAdcMaxCounts) - static_cast<float>(rawAdc));
    float rNtc  = kSeriesR * ratio;
    float invT  = (1.0f / kT0) + (1.0f / kBeta) * std::log(rNtc / kNomR);
    return (1.0f / invT) - 273.15f;
}
#endif

void sendBurstChunksOverCan() {
    if (g_burstCount == 0) return;
    const uint16_t total = g_burstCount;
    const uint16_t start = (g_burstCount == kC3BurstRingFrames) ? g_burstHead : 0;

    for (uint16_t i = 0; i < total; ++i) {
        const uint8_t idx = static_cast<uint8_t>((start + i) % kC3BurstRingFrames);
        can2::RawBurstChunk chunk{};
        chunk.nodeId            = g_nodeId24;
        chunk.chunkIndex        = i;
        chunk.totalChunks       = total;
        chunk.sampleVibLeftX100 = g_burstRing[idx].vibLeftX100;
        chunk.sampleTempLeftX10 = g_burstRing[idx].tempLeftX10;

        uint8_t buf[8];
        can2::packBurstChunkFrame(chunk, buf);
        g_can.sendExtendedFrame(can2::makeExtId(can2::MSG_RAW_BURST_CHUNK, g_nodeId24), buf, 8);
        delay(2);
    }
}

void pollCanCommands() {
    CanFrame rx{};
    while (g_can.receiveFrame(rx)) {
        if (!rx.extended) continue;
        if (can2::extractMsgType(rx.id) == can2::MSG_MASTER_CMD && rx.dlc >= 4) {
            const uint8_t  cmdCode  = rx.data[0];
            const uint32_t targetId = static_cast<uint32_t>(rx.data[1]) |
                                      (static_cast<uint32_t>(rx.data[2]) << 8) |
                                      (static_cast<uint32_t>(rx.data[3]) << 16);
            if (targetId != g_nodeId24 && targetId != 0xFFFFFFU) continue;

            if (cmdCode == can2::CMD_REQUEST_RAW_BURST) {
                sendBurstChunksOverCan();
            } else if (cmdCode == can2::CMD_IDENTIFY_LED) {
                g_identUntilMs = millis() + 4000U;
            }
        }
    }
}

void handleSerialCmd(const char* line) {
    if (std::strcmp(line, "json") == 0) {
        g_serialJson = true;
    } else if (std::strcmp(line, "human") == 0) {
        g_serialJson = false;
    } else if (std::strncmp(line, "slot ", 5) == 0) {
        int s = std::atoi(line + 5);
        if (s >= 0 && s <= 5) {
            g_savedSlot = static_cast<uint8_t>(s);
            g_prefs.begin("tb_node", false);
            g_prefs.putUChar("slot", g_savedSlot);
            g_prefs.end();
        }
    } else if (std::strncmp(line, "rate ", 5) == 0) {
        uint32_t r = static_cast<uint32_t>(std::strtoul(line + 5, nullptr, 10));
        if (r >= 60U && r <= 2000U) g_serialPeriodMs = r;
    } else if (std::strcmp(line, "log features") == 0 || std::strcmp(line, "log fft") == 0 ||
               std::strcmp(line, "log raw") == 0) {
        if (std::strcmp(line, "log features") == 0) g_logMode = LOG_FEATURES;
        else if (std::strcmp(line, "log raw") == 0) g_logMode = LOG_RAW;
        else                                        g_logMode = LOG_FFT;
        g_prefs.begin("tb_node", false);
        g_prefs.putUChar("log_mode", static_cast<uint8_t>(g_logMode));
        g_prefs.end();
        Serial.printf("{\"type\":\"techbit_log_mode\",\"nodeId\":\"%s\",\"logMode\":\"%s\"}\n",
                      g_nodeName, logModeName(g_logMode));
    } else if (std::strcmp(line, "status") == 0) {
#if ENABLE_SHT40
        const bool shtOk    = g_sht40.isValid();
        const int  sdaPin   = g_sht40.activeSdaPin();
        const int  sclPin   = g_sht40.activeSclPin();
        const unsigned addr = static_cast<unsigned>(g_sht40.activeAddress());
        const unsigned err  = static_cast<unsigned>(g_sht40.lastError());
#else
        const bool shtOk    = false;
        const int  sdaPin   = -1;
        const int  sclPin   = -1;
        const unsigned addr = 0U;
        const unsigned err  = 0U;
#endif
        Serial.printf("{\"type\":\"techbit_status\",\"nodeId\":\"%s\",\"slot\":%u,\"logMode\":\"%s\",\"sampleRateHz\":%lu,"
                      "\"tempEnabled\":%s,\"sht40Ok\":%s,\"sda\":%d,\"scl\":%d,\"addr\":\"0x%02X\",\"err\":%u,"
                      "\"rightVib\":%s,\"ntc\":%s,\"adcOverflows\":%lu}\n",
                      g_nodeName,
                      static_cast<unsigned>(g_savedSlot),
                      logModeName(g_logMode),
                      static_cast<unsigned long>(kAdcPerChannelVibHz),
                      TECHBIT_ENABLE_TEMP ? "true" : "false",
                      shtOk ? "true" : "false",
                      sdaPin, sclPin, addr, err,
                      TECHBIT_NODE_HAS_RIGHT_VIB ? "true" : "false",
                      TECHBIT_NODE_HAS_NTC ? "true" : "false",
                      static_cast<unsigned long>(g_adc.overflowCount()));
    }
}

void pollSerialCli() {
    while (Serial.available() > 0) {
        char c = static_cast<char>(Serial.read());
        if (c == '\r' || c == '\n') {
            if (g_cmdLen > 0) {
                g_cmdBuf[g_cmdLen] = '\0';
                handleSerialCmd(g_cmdBuf);
                g_cmdLen = 0;
            }
        } else if (g_cmdLen + 1 < sizeof(g_cmdBuf)) {
            g_cmdBuf[g_cmdLen++] = c;
        }
    }
}

bool appendFmt(char* buf, size_t cap, size_t& pos, const char* fmt, ...) {
    if (!buf || cap == 0U || pos >= cap) return false;
    va_list ap;
    va_start(ap, fmt);
    const int n = std::vsnprintf(buf + pos, cap - pos, fmt, ap);
    va_end(ap);
    if (n < 0) return false;
    const size_t avail = cap - pos;
    if (static_cast<size_t>(n) >= avail) {
        pos      = cap - 1U;
        buf[pos] = '\0';
        return false;
    }
    pos += static_cast<size_t>(n);
    return true;
}

void appendSpectrum32Json(char* buf, size_t cap, size_t& pos, const float bins[32]) {
    if (pos + 16U >= cap) return;
    if (!appendFmt(buf, cap, pos, ",\"spectrum\":[")) return;
    for (uint8_t b = 0; b < 32 && pos + 16U < cap; ++b) {
        if (!appendFmt(buf, cap, pos, "%s%.1f", (b > 0 ? "," : ""), bins[b])) break;
    }
    if (pos + 2U < cap) {
        buf[pos++] = ']';
        buf[pos]   = '\0';
    }
}

void appendRawAdcB64Json(char* buf, size_t cap, size_t& pos, const uint16_t* rawAdc, size_t count) {
    if (pos + 20U >= cap) return;
    if (!appendFmt(buf, cap, pos, ",\"rawB64\":\"")) return;
    if (pos + 4U >= cap) return;
    const size_t encoded = encodeBase64U16(rawAdc, count, buf + pos, cap - pos - 4U);
    pos += encoded;
    if (pos + 2U < cap) {
        buf[pos++] = '"';
        buf[pos]   = '\0';
    }
}

void publishWebSerialJson(const can2::AxleTelemetry& pkt,
                          float rmsMvL, float rmsMvR,
                          float rhPct, bool shtOk,
                          uint32_t nowMs) {
    static char jsonBuf[3800];
    const size_t cap = sizeof(jsonBuf);
    size_t pos       = 0U;
    jsonBuf[0]       = '\0';

    appendFmt(
        jsonBuf, cap, pos,
        "{\"type\":\"techbit_c3_node\",\"mcu\":\"ESP32-C3\",\"nodeId\":\"%s\",\"slot\":%u,"
        "\"logMode\":\"%s\",\"sampleRateHz\":%lu,\"tsMs\":%lu,"
        "\"left\":{\"rmsMv\":%.2f,\"rmsMmS\":%.2f,\"peakMmS\":%.2f,\"crest\":%.2f,"
        "\"kurtosis\":%.2f,\"hfEnergy\":%.3f,\"bandLow\":%.3f,\"tonality\":%.2f,\"dcOffsetMv\":%.1f,"
        "\"fDomHz\":%u,\"clip\":%s,\"tempC\":%.2f,\"rh\":%.1f,\"shtOk\":%s",
        g_nodeName,
        static_cast<unsigned>(g_savedSlot),
        logModeName(g_logMode),
        static_cast<unsigned long>(kAdcPerChannelVibHz),
        static_cast<unsigned long>(nowMs),
        rmsMvL, pkt.vibRmsLeft, pkt.vibPeakLeft, pkt.crestLeft,
        pkt.kurtosisLeft, pkt.hfEnergyLeft, pkt.bandLowLeft, pkt.tonalityLeft, g_dcOffsetL,
        static_cast<unsigned>(pkt.domFreqLeftHz),
        (pkt.statusFlags & can2::FLAG_LEFT_CLIP) ? "true" : "false",
        pkt.tempLeftC, rhPct, shtOk ? "true" : "false");

    if (g_logMode >= LOG_FFT) {
        appendSpectrum32Json(jsonBuf, cap, pos, g_spec32L);
    }
    if (g_logMode == LOG_RAW) {
        appendRawAdcB64Json(jsonBuf, cap, pos, g_rawLeft, kDspFftSize);
    }

#if TECHBIT_NODE_HAS_RIGHT_VIB
    const float dcOffsetR = g_dcOffsetR;
#else
    const float dcOffsetR = g_dcOffsetL;
#endif
    appendFmt(
        jsonBuf, cap, pos,
        "},\"right\":{\"rmsMv\":%.2f,\"rmsMmS\":%.2f,\"peakMmS\":%.2f,\"crest\":%.2f,"
        "\"kurtosis\":%.2f,\"hfEnergy\":%.3f,\"bandLow\":%.3f,\"tonality\":%.2f,\"dcOffsetMv\":%.1f,"
        "\"fDomHz\":%u,\"clip\":%s,\"tempC\":%.2f,\"rh\":%.1f,\"shtOk\":%s",
        rmsMvR, pkt.vibRmsRight, pkt.vibPeakRight, pkt.crestRight,
        pkt.kurtosisRight, pkt.hfEnergyRight, pkt.bandLowRight, pkt.tonalityRight, dcOffsetR,
        static_cast<unsigned>(pkt.domFreqRightHz),
        (pkt.statusFlags & can2::FLAG_RIGHT_CLIP) ? "true" : "false",
        pkt.tempRightC, rhPct, shtOk ? "true" : "false");

    if (g_logMode >= LOG_FFT) {
#if TECHBIT_NODE_HAS_RIGHT_VIB
        appendSpectrum32Json(jsonBuf, cap, pos, g_spec32R);
#else
        appendSpectrum32Json(jsonBuf, cap, pos, g_spec32L);
#endif
    }
    if (g_logMode == LOG_RAW) {
#if TECHBIT_NODE_HAS_RIGHT_VIB
        appendRawAdcB64Json(jsonBuf, cap, pos, g_rawRight, kDspFftSize);
#else
        appendRawAdcB64Json(jsonBuf, cap, pos, g_rawLeft, kDspFftSize);
#endif
    }

#if ENABLE_SHT40
    const int  sdaPin   = g_sht40.activeSdaPin();
    const int  sclPin   = g_sht40.activeSclPin();
    const unsigned addr = static_cast<unsigned>(g_sht40.activeAddress());
    const unsigned err  = static_cast<unsigned>(g_sht40.lastError());
#else
    const int  sdaPin   = -1;
    const int  sclPin   = -1;
    const unsigned addr = 0U;
    const unsigned err  = 0U;
#endif
    appendFmt(
        jsonBuf, cap, pos,
        "},\"i2c\":{\"sda\":%d,\"scl\":%d,\"addr\":\"0x%02X\",\"err\":%u},"
        "\"can\":{\"ready\":%s,\"tx\":%lu,\"err\":%lu}}",
        sdaPin, sclPin, addr, err,
        g_can.isReady() ? "true" : "false",
        static_cast<unsigned long>(g_can.txCount()),
        static_cast<unsigned long>(g_can.txErrors()));

    Serial.println(jsonBuf);
}

} // namespace

void setup() {
#if !ENABLE_SHT40
    pinMode(PIN_STATUS_LED, OUTPUT);
    setLed(false);
#endif

    Serial.begin(115200);
    delay(300);

    g_prefs.begin("tb_node", false);
    g_savedSlot = g_prefs.getUChar("slot", 0);
    const uint8_t savedLog = g_prefs.getUChar("log_mode", static_cast<uint8_t>(LOG_FFT));
    g_logMode = (savedLog <= static_cast<uint8_t>(LOG_RAW)) ? static_cast<C3LogMode>(savedLog) : LOG_FFT;
    g_prefs.end();

    g_nodeId24 = deriveMacNodeId24();
    can2::formatNodeIdString(g_nodeId24, g_nodeName);
    Serial.printf("\n[TechBIT C3 Node] Unified Axle Node booting: %s (slot=%u)\n",
                  g_nodeName, static_cast<unsigned>(g_savedSlot));

#if ENABLE_SHT40
    g_sht40.begin(PIN_I2C_SDA, PIN_I2C_SCL, SHT40_I2C_ADDR, 400);
#endif

    if (!g_adc.begin(kAdcPerChannelVibHz)) {
        Serial.println("[C3 Node] ERROR: Failed to initialize DMA ADC1!");
    }
    g_dsp.begin(static_cast<float>(kAdcPerChannelVibHz), g_adc.mvPerCount());
    initSpectrum32Lut(dsp::kDspHalfSize, static_cast<float>(kAdcPerChannelVibHz));

    if (!g_can.begin(PIN_CAN_TX, PIN_CAN_RX)) {
        Serial.println("[C3 Node] ERROR: Failed to initialize TWAI CAN @ 500 kbps!");
    }

    g_lastReportMs = millis();
    g_lastAdcFrameMs = millis();
    g_lastJsonMs   = millis();
    g_lastHbMs     = millis();
}

void loop() {
    const uint32_t nowMs = millis();

#if ENABLE_SHT40
    g_sht40.update(nowMs);
#endif

    // Last line of defence: if the sampler has delivered nothing for a second, rebuild the ADC
    // driver so telemetry never stays stuck silent after a transient DMA fault.
    if (nowMs - g_lastAdcFrameMs >= 1000U) {
        g_lastAdcFrameMs = nowMs;
        g_adc.end();
        if (!g_adc.begin(kAdcPerChannelVibHz)) {
            Serial.println("[C3 Node] ERROR: ADC restart failed, retrying in 1 s");
        }
    }

#if TECHBIT_NODE_HAS_RIGHT_VIB
    uint16_t* const rightBufPtr = g_rawRight;
#else
    uint16_t* const rightBufPtr = nullptr;
#endif
    if (g_adc.readAxleFrame(g_rawLeft, rightBufPtr, kDspFftSize, 80)) {
        g_lastAdcFrameMs = nowMs;
        const dsp::VibrationFeatures featL = g_dsp.processRawFrame(g_rawLeft);
        if (g_serialJson && g_logMode >= LOG_FFT) {
            downsampleSpectrum32(g_dsp.spectrumMagnitudesMv(), g_spec32L);
        }

        constexpr float kMvToMmPerSec = 0.045f;
        const float vL = featL.rmsMv * kMvToMmPerSec;
        const float pL = featL.peakMv * kMvToMmPerSec;

        g_rmsSqL    += vL * vL;
        g_rmsMvSqL  += featL.rmsMv * featL.rmsMv;
        g_dcOffsetL  = featL.dcOffsetMv;
        if (pL > g_peakL) g_peakL = pL;
        if (featL.crestFactor > g_crestL) g_crestL = featL.crestFactor;
        g_kurtSumL  += featL.kurtosis;
        g_hfSumL    += (featL.bandMidRatio + featL.bandHighRatio);
        g_lowSumL   += featL.bandLowRatio;
        g_tonalSumL += featL.tonalityRatio;
        g_domHzL     = static_cast<uint16_t>(featL.dominantFreqHz + 0.5f);
        g_clipL      = g_clipL || featL.surgeClipping;

#if TECHBIT_NODE_HAS_RIGHT_VIB
        const dsp::VibrationFeatures featR = g_dsp.processRawFrame(g_rawRight);
        if (g_serialJson && g_logMode >= LOG_FFT) {
            downsampleSpectrum32(g_dsp.spectrumMagnitudesMv(), g_spec32R);
        }
        const float vR = featR.rmsMv * kMvToMmPerSec;
        const float pR = featR.peakMv * kMvToMmPerSec;
        g_rmsSqR    += vR * vR;
        g_rmsMvSqR  += featR.rmsMv * featR.rmsMv;
        g_dcOffsetR  = featR.dcOffsetMv;
        if (pR > g_peakR) g_peakR = pR;
        if (featR.crestFactor > g_crestR) g_crestR = featR.crestFactor;
        g_kurtSumR  += featR.kurtosis;
        g_hfSumR    += (featR.bandMidRatio + featR.bandHighRatio);
        g_lowSumR   += featR.bandLowRatio;
        g_tonalSumR += featR.tonalityRatio;
        g_domHzR     = static_cast<uint16_t>(featR.dominantFreqHz + 0.5f);
        g_clipR      = g_clipR || featR.surgeClipping;
#endif
        ++g_winCount;
    }

    const bool canDue = (nowMs - g_lastReportMs >= kNodeTelemetryPeriodMs);
    const uint32_t effectiveSerialMs =
        (g_logMode == LOG_RAW && g_serialPeriodMs < 350U) ? 350U : g_serialPeriodMs;
    const bool jsonDue = (g_serialJson && (nowMs - g_lastJsonMs >= effectiveSerialMs));

    if ((canDue || jsonDue) && g_winCount > 0) {
        const float invN   = 1.0f / static_cast<float>(g_winCount);
        const float rmsMvL = std::sqrt(g_rmsMvSqL * invN);
        const float vibL   = std::sqrt(g_rmsSqL * invN);
#if TECHBIT_NODE_HAS_RIGHT_VIB
        const float rmsMvR = std::sqrt(g_rmsMvSqR * invN);
        const float vibR   = std::sqrt(g_rmsSqR * invN);
#else
        const float rmsMvR = rmsMvL;
        const float vibR   = vibL;
#endif

        float tL = 0.0f;
        float tR = 0.0f;
        float rhPct = 0.0f;
        bool shtOk  = false;
#if TECHBIT_ENABLE_TEMP
        bool tempOkL = false;
        bool tempOkR = false;
#if TECHBIT_NODE_HAS_NTC
        tL = ntcRawToCelsius(g_adc.tempLeftRaw(), tempOkL);
        tR = ntcRawToCelsius(g_adc.tempRightRaw(), tempOkR);
#else
        tL = 25.0f; // No NTC inputs on this board: temperature comes from the SHT40 only
        tR = 25.0f;
#endif
#if ENABLE_SHT40
        if (g_sht40.isValid()) {
            shtOk   = true;
            rhPct   = g_sht40.humidityPct();
            tL      = g_sht40.tempC();
            tempOkL = true;
            if (!tempOkR) {
                tR      = tL;
                tempOkR = true;
            }
        }
#endif
#endif // TECHBIT_ENABLE_TEMP

        can2::AxleTelemetry pkt{};
        pkt.nodeId         = g_nodeId24;
        pkt.tempLeftC      = tL;
        pkt.tempRightC     = tR;
        pkt.vibRmsLeft     = vibL;
        pkt.vibRmsRight    = vibR;
        pkt.vibPeakLeft    = g_peakL;
        pkt.crestLeft      = g_crestL;
        pkt.domFreqLeftHz  = g_domHzL;
        pkt.kurtosisLeft   = g_kurtSumL * invN;
        pkt.hfEnergyLeft   = g_hfSumL * invN;
        pkt.bandLowLeft    = g_lowSumL * invN;
        pkt.tonalityLeft   = g_tonalSumL * invN;
#if TECHBIT_NODE_HAS_RIGHT_VIB
        pkt.vibPeakRight   = g_peakR;
        pkt.crestRight     = g_crestR;
        pkt.domFreqRightHz = g_domHzR;
        pkt.kurtosisRight  = g_kurtSumR * invN;
        pkt.hfEnergyRight  = g_hfSumR * invN;
        pkt.bandLowRight   = g_lowSumR * invN;
        pkt.tonalityRight  = g_tonalSumR * invN;
#else
        // Single-piezo board: mirror left vibration scalars on report only; FLAG_RIGHT_MIRROR marks it as a copy
        pkt.vibPeakRight   = pkt.vibPeakLeft;
        pkt.crestRight     = pkt.crestLeft;
        pkt.domFreqRightHz = pkt.domFreqLeftHz;
        pkt.kurtosisRight  = pkt.kurtosisLeft;
        pkt.hfEnergyRight  = pkt.hfEnergyLeft;
        pkt.bandLowRight   = pkt.bandLowLeft;
        pkt.tonalityRight  = pkt.tonalityLeft;
#endif
        pkt.seq            = g_txSeq;

        uint8_t flags = 0;
#if TECHBIT_ENABLE_TEMP
        if (tempOkL) flags |= can2::FLAG_LEFT_OK; else flags |= can2::FLAG_LEFT_OPEN;
        if (tempOkR && !kRightSideAbsent) flags |= can2::FLAG_RIGHT_OK; else flags |= can2::FLAG_RIGHT_OPEN;
#else
        // Vibration-only MVP v1: left piezo is active; right channel is flagged FLAG_RIGHT_MIRROR if single-piezo
        flags |= can2::FLAG_LEFT_OK;
        flags |= kRightSideAbsent ? can2::FLAG_RIGHT_OPEN : can2::FLAG_RIGHT_OK;
#endif
        if (kRightSideAbsent || !TECHBIT_NODE_HAS_RIGHT_VIB) flags |= can2::FLAG_RIGHT_MIRROR;
        if (g_clipL) flags |= can2::FLAG_LEFT_CLIP;
#if TECHBIT_NODE_HAS_RIGHT_VIB
        if (g_clipR) flags |= can2::FLAG_RIGHT_CLIP;
#endif
        pkt.statusFlags = flags;

        if (jsonDue) {
            g_lastJsonMs = nowMs;
            publishWebSerialJson(pkt, rmsMvL, rmsMvR, rhPct, shtOk, nowMs);
        }

        if (canDue) {
            g_lastReportMs = nowMs;
            pkt.seq = ++g_txSeq;

            g_burstRing[g_burstHead].vibLeftX100 = can2::clampU16(pkt.vibRmsLeft * 100.0f);
            g_burstRing[g_burstHead].tempLeftX10 = static_cast<uint16_t>(can2::clampI16(pkt.tempLeftC * 10.0f));
            g_burstHead = static_cast<uint8_t>((g_burstHead + 1U) % kC3BurstRingFrames);
            if (g_burstCount < kC3BurstRingFrames) ++g_burstCount;

            uint8_t fVib[8], fTemp[8], fMl[8];
            can2::packAxleVibFrame(pkt, fVib);
            can2::packAxleTempFrame(pkt, fTemp);
            can2::packAxleMlFeaturesFrame(pkt, fMl);
            g_can.sendExtendedFrame(can2::makeExtId(can2::MSG_AXLE_VIB, g_nodeId24), fVib, 8);
            g_can.sendExtendedFrame(can2::makeExtId(can2::MSG_AXLE_ML_FEATURES, g_nodeId24), fMl, 8);
            g_can.sendExtendedFrame(can2::makeExtId(can2::MSG_AXLE_TEMP_META, g_nodeId24), fTemp, 8);

            g_rmsSqL = g_rmsMvSqL = 0.0f;
            g_peakL  = 0.0f;
            g_crestL = 1.0f;
            g_kurtSumL = g_hfSumL = g_lowSumL = g_tonalSumL = 0.0f;
            g_clipL  = false;
#if TECHBIT_NODE_HAS_RIGHT_VIB
            g_rmsSqR = g_rmsMvSqR = 0.0f;
            g_peakR  = 0.0f;
            g_crestR = 1.0f;
            g_kurtSumR = g_hfSumR = g_lowSumR = g_tonalSumR = 0.0f;
            g_clipR  = false;
#endif
            g_winCount = 0;
        }
    }

    if (nowMs - g_lastHbMs >= kNodeHeartbeatPeriodMs) {
        g_lastHbMs = nowMs;
        can2::NodeHeartbeat hb{};
        hb.nodeId      = g_nodeId24;
        hb.fwMajor     = 2;
        hb.fwMinor     = 0;
        hb.fwPatch     = 0;
        hb.uptimeSec   = nowMs / 1000U;
        hb.healthFlags = can2::FLAG_LEFT_OK |
                         (kRightSideAbsent ? (can2::FLAG_RIGHT_OPEN | can2::FLAG_RIGHT_MIRROR) : can2::FLAG_RIGHT_OK);

        uint8_t fHb[8];
        can2::packHeartbeatFrame(hb, fHb);
        g_can.sendExtendedFrame(can2::makeExtId(can2::MSG_HEARTBEAT, g_nodeId24), fHb, 8);
    }

    pollCanCommands();
    pollSerialCli();
    g_can.serviceRecovery();

    const uint32_t blinkPeriod = (nowMs < g_identUntilMs) ? 100U : 600U;
    if (nowMs - g_lastBlinkMs >= blinkPeriod) {
        g_lastBlinkMs = nowMs;
        setLed(!g_ledOn);
    }
}
