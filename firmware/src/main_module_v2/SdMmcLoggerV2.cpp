#include "SdMmcLoggerV2.h"

#include <Arduino.h>
#include <FS.h>
#include <SD_MMC.h>
#include <cctype>
#include <cstdio>
#include <cstring>

#include "driver/gpio.h"
#include "board_pins_v2.h"

namespace techbit {

namespace {

static constexpr const char* kRootDir       = "/techbit";
static constexpr const char* kEventsDir     = "/techbit/events";
static constexpr const char* kSystemLogPath = "/techbit/system.log";
static constexpr int         kSdMmcFreqKhz  = 10000; // Conservative 10 MHz 1-bit SDMMC for 60-80 mm traces

const char* severityLabel(rules::AlertSeverity sev) {
    switch (sev) {
        case rules::SEV_RED:    return "RED";
        case rules::SEV_YELLOW: return "YELLOW";
        case rules::SEV_SHADOW: return "SHADOW";
        default:                return "GREEN";
    }
}

void sanitizeToken(const char* src, char* dst, size_t dstCap) {
    if (!dst || dstCap == 0U) return;
    if (!src || src[0] == '\0') {
        std::snprintf(dst, dstCap, "UNK");
        return;
    }
    size_t j = 0;
    for (size_t i = 0; src[i] != '\0' && j + 1U < dstCap; ++i) {
        const unsigned char ch = static_cast<unsigned char>(src[i]);
        dst[j++] = (std::isalnum(ch) || ch == '-' || ch == '_') ? static_cast<char>(ch) : '_';
    }
    dst[j] = '\0';
    if (j == 0U) std::snprintf(dst, dstCap, "UNK");
}

} // namespace

SdMmcLoggerV2::SdMmcLoggerV2()
    : mounted_(false),
      driverBegun_(false),
      telemetryPrepared_(false),
      bootId_(0),
      totalMb_(0),
      usedMb_(0),
      loggedRows_(0),
      savedEvents_(0) {}

SdMmcLoggerV2::~SdMmcLoggerV2() {
    powerOffCard();
}

void SdMmcLoggerV2::groundSignalPins() {
    pinMode(pins_v2::PIN_SD_CLK, OUTPUT);
    pinMode(pins_v2::PIN_SD_CMD, OUTPUT);
    pinMode(pins_v2::PIN_SD_D0, OUTPUT);
    digitalWrite(pins_v2::PIN_SD_CLK, LOW);
    digitalWrite(pins_v2::PIN_SD_CMD, LOW);
    digitalWrite(pins_v2::PIN_SD_D0, LOW);
}

void SdMmcLoggerV2::powerOffCard() {
    if (driverBegun_ || mounted_) {
        SD_MMC.end();
        driverBegun_ = false;
        mounted_     = false;
    }
    telemetryPrepared_ = false;
    // Drive CLK/CMD/D0 LOW BEFORE cutting SD_PWR_N so card cannot phantom-power through I/O pins
    groundSignalPins();
    pinMode(pins_v2::PIN_SD_PWR_N, OUTPUT);
    digitalWrite(pins_v2::PIN_SD_PWR_N, HIGH); // 1 = OFF
    totalMb_ = 0;
    usedMb_  = 0;
}

void SdMmcLoggerV2::handleIoError() {
    // Always tear down the SDMMC driver + power rail cleanly after an I/O fault so the next
    // periodic remount() gets a clean 1 s discharge and fresh SD_MMC.begin() instead of hanging.
    powerOffCard();
}

bool SdMmcLoggerV2::begin(uint32_t bootId) {
    bootId_ = bootId;
    return mountInternal(true);
}

bool SdMmcLoggerV2::remount() {
    powerOffCard();
    return mountInternal(true);
}

bool SdMmcLoggerV2::mountInternal(bool coldDischarge1s) {
    if (driverBegun_ || mounted_) {
        powerOffCard();
    }
    telemetryPrepared_ = false;

    // 1. Ensure card is completely off & C68 discharged via R150 (spec Section 19: 1 s after reboot)
    groundSignalPins();
    pinMode(pins_v2::PIN_SD_PWR_N, OUTPUT);
    digitalWrite(pins_v2::PIN_SD_PWR_N, HIGH); // OFF
    if (coldDischarge1s) {
        delay(1000);
    }

    // 2. Enable MOSFET Q101 (0 = ON) and wait 10 ms (Q101 opens in 2..6 ms)
    digitalWrite(pins_v2::PIN_SD_PWR_N, LOW);
    delay(10);

    // 3. Configure SDMMC 1-bit pins with minimum drive strength per spec
    if (!SD_MMC.setPins(pins_v2::PIN_SD_CLK, pins_v2::PIN_SD_CMD, pins_v2::PIN_SD_D0)) {
        powerOffCard();
        return false;
    }
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_SD_CLK), GPIO_DRIVE_CAP_0);
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_SD_CMD), GPIO_DRIVE_CAP_0);
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_SD_D0), GPIO_DRIVE_CAP_0);

    if (!SD_MMC.begin("/sdcard", true, false, kSdMmcFreqKhz)) {
        powerOffCard();
        return false;
    }
    driverBegun_ = true;

    if (SD_MMC.cardType() == CARD_NONE) {
        powerOffCard();
        return false;
    }

    mounted_ = ensureDirectories();
    if (!mounted_) {
        powerOffCard();
        return false;
    }

    refreshUsageStats();
    return true;
}

bool SdMmcLoggerV2::ensureDirectories() {
    if (!SD_MMC.exists(kRootDir) && !SD_MMC.mkdir(kRootDir)) return false;
    if (!SD_MMC.exists(kEventsDir) && !SD_MMC.mkdir(kEventsDir)) return false;
    return true;
}

void SdMmcLoggerV2::refreshUsageStats() {
    if (!mounted_) {
        totalMb_ = 0;
        usedMb_  = 0;
        return;
    }
    totalMb_ = static_cast<uint32_t>(SD_MMC.totalBytes() / (1024ULL * 1024ULL));
    usedMb_  = static_cast<uint32_t>(SD_MMC.usedBytes() / (1024ULL * 1024ULL));
}

void SdMmcLoggerV2::logSystemEvent(uint32_t uptimeMs, const char* message) {
    if (!mounted_ || !message) return;
    File f = SD_MMC.open(kSystemLogPath, FILE_APPEND);
    if (!f) {
        handleIoError();
        return;
    }
    const int written = f.printf("%lu,%lu,%s\n",
                                 static_cast<unsigned long>(bootId_),
                                 static_cast<unsigned long>(uptimeMs),
                                 message);
    f.flush();
    f.close();
    if (written <= 0) {
        handleIoError();
    }
}

void SdMmcLoggerV2::logTelemetrySnapshot(const char* utcIso,
                                         uint32_t uptimeMs,
                                         float vinV,
                                         float cjcLeftC,
                                         float cjcRightC,
                                         const rules::CabinIndicatorState& ind,
                                         const rules::TrackedAxleNode* nodes,
                                         uint8_t maxNodes) {
    if (!mounted_ || !nodes || maxNodes == 0U) return;

    char dir[32];
    char path[64];
    std::snprintf(dir, sizeof(dir), "%s/log_%03lu",
                  kRootDir, static_cast<unsigned long>(bootId_ / 100UL));
    std::snprintf(path, sizeof(path), "%s/telemetry_v2_b%05lu.csv",
                  dir, static_cast<unsigned long>(bootId_));

    bool writeHeader = false;
    if (!telemetryPrepared_) {
        if (!SD_MMC.exists(dir) && !SD_MMC.mkdir(dir)) {
            handleIoError();
            return;
        }
        writeHeader = !SD_MMC.exists(path);
    }

    File f = SD_MMC.open(path, FILE_APPEND);
    if (!f) {
        handleIoError();
        return;
    }
    telemetryPrepared_ = true;

    if (writeHeader) {
        const size_t hdrWritten = f.println(
            "utc_iso,uptime_ms,vin_v,cjc_l_c,cjc_r_c,severity,wheel_code,node_id,slot,from_trailer,"
            "temp_l_c,temp_r_c,vib_l_mms,vib_r_mms,freq_l_hz,freq_r_hz,flags,"
            "crest_l,crest_r,kurt_l,kurt_r,hf_l,hf_r,z_l,z_r,moving_l,moving_r,silent_l,silent_r,reason");
        if (hdrWritten == 0U) {
            f.close();
            handleIoError();
            return;
        }
    }

    // Log underlying detected severity/wheelCode so Days 1-30 Silent Pilot SD CSVs preserve
    // all algorithm detections even while the cab display & buzzer remain calm GREEN.
    const char* tsStr  = (utcIso && utcIso[0] != '\0') ? utcIso : "1970-01-01T00:00:00Z";
    const char* sevStr = severityLabel(ind.detectedSeverity);
    const char* wcStr  = (ind.detectedWheelCode[0] != '\0') ? ind.detectedWheelCode : "OK";

    char row[352];
    for (uint8_t i = 0; i < maxNodes; ++i) {
        if (!nodes[i].used || !nodes[i].online) continue;

        char nid[12];
        can2::formatNodeIdString(nodes[i].telemetry.nodeId, nid);
        const char* reasonStr = (nodes[i].lastReason[0] != '\0') ? nodes[i].lastReason : "NORMAL";

        const int len = std::snprintf(
            row, sizeof(row),
            "%s,%lu,%.1f,%.1f,%.1f,%s,%s,%s,%u,%u,%.1f,%.1f,%.2f,%.2f,%u,%u,0x%02X,"
            "%.2f,%.2f,%.2f,%.2f,%.3f,%.3f,%.2f,%.2f,%u,%u,%u,%u,%s",
            tsStr,
            static_cast<unsigned long>(uptimeMs),
            vinV,
            cjcLeftC,
            cjcRightC,
            sevStr,
            wcStr,
            nid,
            static_cast<unsigned>(nodes[i].slot),
            nodes[i].fromTrailer ? 1U : 0U,
            nodes[i].telemetry.tempLeftC,
            nodes[i].telemetry.tempRightC,
            nodes[i].telemetry.vibRmsLeft,
            nodes[i].telemetry.vibRmsRight,
            static_cast<unsigned>(nodes[i].telemetry.domFreqLeftHz),
            static_cast<unsigned>(nodes[i].telemetry.domFreqRightHz),
            static_cast<unsigned>(nodes[i].telemetry.statusFlags),
            nodes[i].telemetry.crestLeft,
            nodes[i].telemetry.crestRight,
            nodes[i].telemetry.kurtosisLeft,
            nodes[i].telemetry.kurtosisRight,
            nodes[i].telemetry.hfEnergyLeft,
            nodes[i].telemetry.hfEnergyRight,
            nodes[i].baseLeft.lastZScore,
            nodes[i].baseRight.lastZScore,
            nodes[i].baseLeft.moving ? 1U : 0U,
            nodes[i].baseRight.moving ? 1U : 0U,
            nodes[i].baseLeft.silent ? 1U : 0U,
            nodes[i].baseRight.silent ? 1U : 0U,
            reasonStr);

        if (len > 0) {
            if (f.println(row) == 0U) {
                f.close();
                handleIoError();
                return;
            }
            ++loggedRows_;
        }
    }

    f.flush();
    f.close();
}

bool SdMmcLoggerV2::saveAnomalyBurst(uint32_t seq,
                                     const char* wheelCode,
                                     const char* severity,
                                     const char* jsonPayload) {
    (void)severity;
    if (!mounted_ || !jsonPayload || jsonPayload[0] == '\0') return false;
    if (!ensureDirectories()) {
        handleIoError();
        return false;
    }

    char safeWheel[16];
    sanitizeToken(wheelCode, safeWheel, sizeof(safeWheel));

    char path[64];
    std::snprintf(path, sizeof(path), "%s/evt_v2_b%05lu_%lu_%s.json",
                  kEventsDir,
                  static_cast<unsigned long>(bootId_),
                  static_cast<unsigned long>(seq),
                  safeWheel);

    File f = SD_MMC.open(path, FILE_WRITE);
    if (!f) {
        handleIoError();
        return false;
    }

    const size_t n = std::strlen(jsonPayload);
    const size_t w = f.write(reinterpret_cast<const uint8_t*>(jsonPayload), n);
    const size_t nl = f.println();
    f.flush();
    f.close();

    if (w != n || nl == 0U) {
        handleIoError();
        return false;
    }
    ++savedEvents_;
    return true;
}

} // namespace techbit
