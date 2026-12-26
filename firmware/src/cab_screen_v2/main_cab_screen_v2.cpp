#include <Arduino.h>
#include <Preferences.h>
#include <cstdio>
#include <cstring>

#include "esp_ota_ops.h"
#include "esp_task_wdt.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#include "AesCcm128.h"
#include "BleLrRadioV2.h"
#include "CabInputBuzzer.h"
#include "CabPacket.h"
#include "CabState.h"
#include "CabUi.h"
#include "DemoScript.h"
#include "DisplaySt7796.h"
#include "FlashQueue.h"
#include "ModemTask.h"
#include "OtaSignature.h"
#include "QueueCodec.h"
#include "ble_lr_protocol_v2.h"
#include "board_pins_cab_screen_v2.h"
#include "cli_lock.h"
#include "lvgl.h"

// ============================================================================
// TechBIT cab_screen_v2 Firmware (rev A — 3.5" IPS Panel + Knob + LTE/GNSS)
// Matched 1:1 to `hardware/v2/kicad/cab_screen_v2` & `cab-screen-firmware-spec.md`:
//   - FreeRTOS tasks (spec Section 4), all supervised by Task Watchdog:
//       1. `radio` (prio 4): BLE 5 LR Coded PHY duplex (RX ModulePacketV3, TX CabPacketV3)
//       2. `ui`    (prio 3): LVGL 9 @ 5 ms, EC11 knob, buttons, active buzzer, PWM backlight, CLI
//       3. `modem` (prio 2): Exclusive UART1 owner (A7670E LTE-only + GNSS + LittleFS dual ring)
// ============================================================================

// Override Arduino-ESP32 weak hook so `initArduino()` does NOT cancel OTA rollback
// before `setup()` runs AES-128-CCM & BLE radio self-tests!
extern "C" bool verifyRollbackLater() {
    return true;
}

using namespace techbit;

namespace {

static constexpr const char* kCabFwVersion    = "3.2.0";
static constexpr uint32_t    kCabTxPeriodMs   = 5000U;  // Spec 5.3: CAB packet every 5 s
static constexpr uint32_t    kWdtTimeoutSec   = 15U;
static constexpr size_t      kBatchSizeState  = cab::kIngestBatchMaxRecords; // Spec 9.1: batch up to 5 state records
static constexpr uint8_t     kOtaMaxRetries   = 3U;
static constexpr uint32_t    kCertLoadMs      = 120000U; // Time to paste a certificate

// Shared state protected by single mutex (spec Section 4)
SemaphoreHandle_t      g_stateMutex = nullptr;
TaskHandle_t           g_radioTaskHandle = nullptr;
TaskHandle_t           g_uiTaskHandle    = nullptr;
TaskHandle_t           g_modemTaskHandle = nullptr;
cab::CabState          g_state;
cab::CabPacketBuilder  g_cabPktBuilder;
cab::DemoScript        g_demo;
blelr2::BleLrRadioV2   g_ble;
blelr2::ReplayGuardV3  g_replayGuard;               // Protected by g_stateMutex

// Radio counters of our tractor and trailer, kept in NVS: without them a restart would make every old
// recording of these modules acceptable again. All three protected by g_stateMutex.
blelr2::ReplayCounters g_counters{};
bool                   g_countersDirty             = false;
uint32_t               g_oldBootPackets            = 0U; // Our module, but its counter went back: erased memory?
CliLock                g_cliLock;
ui::CabUi              g_ui;
cabhw::DisplaySt7796   g_display;
cabhw::CabInputBuzzer  g_io;
cabhw::FlashQueue      g_queue;
cabhw::SimcomA7670Uplink g_modem;
Preferences            g_prefs;

uint32_t               g_cabId24                   = 0U;
uint32_t               g_bootCount                 = 1U;
uint8_t                g_fleetKey[crypto::kKeyLen] = {};
bool                   g_fleetKeySet               = false;
cabhw::UplinkConfig    g_uplinkCfg{};
bool                   g_uplinkCfgDirty            = false;

bool                   g_serialJson                = true;
bool                   g_certLoadMode              = false;
uint32_t               g_certStartMs               = 0U;
char                   g_certBuf[3072];
size_t                 g_certLen                   = 0U;
bool                   g_pendingCertUpload         = false;
char                   g_cmdBuf[256];
size_t                 g_cmdLen                    = 0U;
uint32_t               g_lineSeq                   = 0U;

// Pending HTTPS OTA state (protected by g_stateMutex)
cab::OtaOffer          g_pendingOta{};
uint8_t                g_otaFailCount              = 0U;
uint32_t               g_otaLastFailMs             = 0U;
uint32_t               g_otaBackoffMs              = 0U;
cabhw::OtaDownloadResult g_otaLastResult           = cabhw::OTA_OK;

uint32_t stackFreeBytes(TaskHandle_t h) {
#if defined(ESP_PLATFORM)
    return h ? static_cast<uint32_t>(uxTaskGetStackHighWaterMark(h) * sizeof(StackType_t)) : 0U;
#else
    (void)h;
    return 0U;
#endif
}

uint32_t freeHeapBytes() {
#if defined(ESP_PLATFORM)
    return static_cast<uint32_t>(ESP.getFreeHeap());
#else
    return 0U;
#endif
}

// Per-task static snapshots eliminate ~1.1 KB CabSnapshot stack temporaries & save ~3.5 KB DRAM
// (g_uiSnap: setup() before tasks start, uiTask, and handleCliLine called only by uiTask;
//  g_modemSnap: modemTask and otaAbortCheck called only by modemTask).
cab::CabSnapshot       g_uiSnap{};
cab::CabSnapshot       g_modemSnap{};

bool otaAbortCheck() {
    if (!g_stateMutex || xSemaphoreTake(g_stateMutex, pdMS_TO_TICKS(50)) != pdTRUE) {
        return false;
    }
    g_state.fillSnapshot(g_modemSnap);
    xSemaphoreGive(g_stateMutex);
    const cab::CabSnapshot& snap = g_modemSnap;
    // Abort download immediately if an alarm fires, VBUS drops, demo mode starts, or any wheel starts rolling.
    // Note: modemTask holds UART1 exclusively during downloadAndFlashOta(), so pollGnss() cannot run mid-transfer;
    // canStartOtaNow() already verified parked proof before starting, and live radioTask wheel-motion flags +
    // VBUS/alarm checks guard the transfer (if a fresh GNSS sample happens to show motion, abort as well).
    if (snap.demoMode || snap.highestSeverity >= rules::SEV_YELLOW ||
        snap.lowVbusWarn || snap.modemOffLowVbus || snap.vbusVolts < 4.70f) {
        return true;
    }
    for (int i = 0; i < cab::kMaxTotalWheels; ++i) {
        if (snap.wheels[i].exists && snap.wheels[i].hasSensor && snap.wheels[i].moving) {
            return true;
        }
    }
    const bool gnssFresh = (snap.gnss.quality >= 1U) &&
                           (snap.snapshotMs == 0U || cab::gnssIsRecent(snap.snapshotMs, snap.gnss.lastUpdateMs));
    if (gnssFresh &&
        snap.gnss.speedKmhX10 != blelr2::kSpeedUnknown &&
        snap.gnss.speedKmhX10 >= cab::kStoppedSpeedX10) {
        return true;
    }
    return false;
}

void confirmOtaImageAfterSelfTest(bool selfTestPassed) {
    const esp_partition_t* running = esp_ota_get_running_partition();
    esp_ota_img_states_t state = ESP_OTA_IMG_UNDEFINED;
    if (!running || esp_ota_get_state_partition(running, &state) != ESP_OK) {
        return;
    }
    if (state != ESP_OTA_IMG_PENDING_VERIFY) {
        return;
    }
    if (selfTestPassed) {
        esp_ota_mark_app_valid_cancel_rollback();
        Serial.println("[CAB OTA] Boot self-test PASS; confirmed active firmware slot.");
    } else {
        Serial.println("[CAB OTA] Boot self-test FAIL; rolling back to previous slot!");
        delay(200);
        esp_ota_mark_app_invalid_rollback_and_reboot();
    }
}

uint32_t lvTickCb() {
    return millis();
}

void deriveCabId() {
    uint8_t mac[6] = {};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    g_cabId24 = (static_cast<uint32_t>(mac[3]) << 16) |
                (static_cast<uint32_t>(mac[4]) << 8) |
                static_cast<uint32_t>(mac[5]);
}

void loadNvs() {
    g_prefs.begin("tb_cab3", false);

    // Spec 5.3: increment & commit bootCount BEFORE first CAB packet so nonce NEVER repeats!
    g_bootCount = g_prefs.getUInt("boot_n", 0U) + 1U;
    g_prefs.putUInt("boot_n", g_bootCount);

    g_state.init(g_cabId24, g_bootCount, kCabFwVersion);
    g_cabPktBuilder.init(g_cabId24, g_bootCount);

    if (g_prefs.getBytesLength("fkey") == crypto::kKeyLen &&
        g_prefs.getBytes("fkey", g_fleetKey, crypto::kKeyLen) == crypto::kKeyLen) {
        g_fleetKeySet = true;
        char fp[5] = {};
        crypto::keyFingerprint4(g_fleetKey, fp);
        g_state.setFleetKeyStatus(true, fp);
    } else {
        std::memset(g_fleetKey, 0, sizeof(g_fleetKey));
        g_fleetKeySet = false;
        g_state.setFleetKeyStatus(false, nullptr);
    }

    String url = g_prefs.getString("url", kDefaultIngestUrl);
    String dkey = g_prefs.getString("dkey", "");
    String apn = g_prefs.getString("apn", "");
    std::snprintf(g_uplinkCfg.ingestUrl, sizeof(g_uplinkCfg.ingestUrl), "%s", url.c_str());
    std::snprintf(g_uplinkCfg.deviceKey, sizeof(g_uplinkCfg.deviceKey), "%s", dkey.c_str());
    std::snprintf(g_uplinkCfg.apn, sizeof(g_uplinkCfg.apn), "%s", apn.c_str());

    const uint32_t trId = g_prefs.getUInt("tr_id", 0U);
    String trAsset = g_prefs.getString("tr_ast", "");
    if (trId != 0U) {
        const bool real = !cab::isPlaceholderAssetId(false, trId, trAsset.c_str());
        g_state.setPairedTractor(trId, real ? trAsset.c_str() : nullptr);
    }

    const uint32_t tlId = g_prefs.getUInt("tl_id", 0U);
    String tlAsset = g_prefs.getString("tl_ast", "");
    if (tlId != 0U) {
        const bool real = !cab::isPlaceholderAssetId(true, tlId, tlAsset.c_str());
        g_state.setPairedTrailer(tlId, real ? tlAsset.c_str() : nullptr);
    }
    const uint8_t tlTot = g_prefs.getUChar("tl_tot", 3U);
    const uint8_t tlA1  = g_prefs.getUChar("tl_a1", 2U);
    const uint8_t tlA2  = g_prefs.getUChar("tl_a2", 3U);
    g_state.setTrailerAxleLayout(tlTot, tlA1, tlA2);

    cab::CabSettings s{};
    s.themeMode          = static_cast<cab::ThemeMode>(g_prefs.getUChar("theme", 0U) % 3U);
    s.dayBrightnessPct   = g_prefs.getUChar("b_day", 100U);
    s.nightBrightnessPct = g_prefs.getUChar("b_ngt", 25U);
    s.animationsEnabled  = g_prefs.getBool("anim", true);
    s.lastResolvedDay    = g_prefs.getBool("l_day", true);
    g_state.setSettings(s);

    if (g_prefs.getBytesLength("rx_cnt") != sizeof(g_counters) ||
        g_prefs.getBytes("rx_cnt", &g_counters, sizeof(g_counters)) != sizeof(g_counters)) {
        g_counters = blelr2::ReplayCounters{};
    }
    // After the pairing: an unanswered red alarm belongs to a module
    cab::SavedRedAlarms red{};
    if (g_prefs.getBytesLength("red") == sizeof(red) && g_prefs.getBytes("red", &red, sizeof(red)) == sizeof(red)) {
        g_state.restoreRedAlarms(red);
    }
    g_cliLock.setPin(g_prefs.getString("pin", "").c_str(), 0U);
    g_cliLock.lock();

    g_prefs.end();
}

void saveCounters(const blelr2::ReplayCounters& c) {
    g_prefs.begin("tb_cab3", false);
    g_prefs.putBytes("rx_cnt", &c, sizeof(c));
    g_prefs.end();
}

void saveRedAlarms(const cab::SavedRedAlarms& red) {
    g_prefs.begin("tb_cab3", false);
    if (red.waitsMask == 0U) {
        g_prefs.remove("red");
    } else if (g_prefs.putBytes("red", &red, sizeof(red)) != sizeof(red)) {
        Serial.println("[CAB] ERR the red alarm is not saved, a restart would lose it.");
    }
    g_prefs.end();
}

void saveSettingsToNvs(const cab::CabSettings& s) {
    g_prefs.begin("tb_cab3", false);
    g_prefs.putUChar("theme", static_cast<uint8_t>(s.themeMode));
    g_prefs.putUChar("b_day", s.dayBrightnessPct);
    g_prefs.putUChar("b_ngt", s.nightBrightnessPct);
    g_prefs.putBool("anim", s.animationsEnabled);
    g_prefs.putBool("l_day", s.lastResolvedDay);
    g_prefs.end();
}

void savePairingToNvs(const cab::CabSnapshot& snap) {
    g_prefs.begin("tb_cab3", false);
    g_prefs.putUInt("tr_id", snap.tractor.moduleId24);
    g_prefs.putString("tr_ast", snap.tractor.assetKnown ? snap.tractor.assetId : "");
    g_prefs.putUInt("tl_id", snap.trailer.moduleId24);
    g_prefs.putString("tl_ast", snap.trailer.assetKnown ? snap.trailer.assetId : "");
    g_prefs.putUChar("tl_tot", snap.trailer.axleTotalCount);
    g_prefs.putUChar("tl_a1", snap.trailer.axle1Num);
    g_prefs.putUChar("tl_a2", snap.trailer.axle2Num);
    g_prefs.end();
}

void saveFleetKeyToNvs() {
    g_prefs.begin("tb_cab3", false);
    if (g_fleetKeySet) g_prefs.putBytes("fkey", g_fleetKey, crypto::kKeyLen);
    else g_prefs.remove("fkey");
    g_prefs.end();
}

void saveUplinkToNvs() {
    g_prefs.begin("tb_cab3", false);
    g_prefs.putString("url", g_uplinkCfg.ingestUrl);
    g_prefs.putString("dkey", g_uplinkCfg.deviceKey);
    g_prefs.putString("apn", g_uplinkCfg.apn);
    g_prefs.end();
}

void printCliStatus(const cab::CabSnapshot& snap,
                    const cab::OtaOffer& pendingOta,
                    uint8_t otaFails,
                    cabhw::OtaDownloadResult otaLastResult) {
    Serial.printf("\n=== TechBIT cab_screen_v2 (%s) fw=%s boot=%lu ===\n",
                  snap.devId, snap.fwVersion, static_cast<unsigned long>(g_bootCount));
    Serial.printf("FleetKey=%s(%s) DevKey=%s URL=%s APN=%s\n",
                  snap.fleetKeySet ? "SET" : "NONE", snap.fleetKeyFp,
                  g_uplinkCfg.deviceKey[0] ? "SET" : "NONE",
                  g_uplinkCfg.ingestUrl[0] ? g_uplinkCfg.ingestUrl : "NONE (set url)",
                  g_uplinkCfg.apn[0] ? g_uplinkCfg.apn : "<auto>");
    Serial.printf("Tractor=%s(0x%06X rssi=%d) Trailer=%s(0x%06X rssi=%d axles=%u:%u,%u)\n",
                  snap.tractor.assetId, static_cast<unsigned>(snap.tractor.moduleId24), static_cast<int>(snap.tractor.rssi),
                  snap.trailer.assetId, static_cast<unsigned>(snap.trailer.moduleId24), static_cast<int>(snap.trailer.rssi),
                  static_cast<unsigned>(snap.trailer.axleTotalCount),
                  static_cast<unsigned>(snap.trailer.axle1Num),
                  static_cast<unsigned>(snap.trailer.axle2Num));
    Serial.printf("VBUS=%.2fV(low=%u) BLE_LR=%s(tx=%lu rx=%lu) LTE=%s GNSS=%uD(%u sv) Q=%lu/%lu Demo=%u\n",
                  snap.vbusVolts, snap.lowVbusWarn ? 1U : 0U,
                  g_ble.isReady() ? "DUPLEX" : "OFF",
                  static_cast<unsigned long>(g_ble.txCount()),
                  static_cast<unsigned long>(g_ble.rxCount()),
                  snap.modem.registered ? "OK" : "OFF",
                  static_cast<unsigned>(snap.gnss.quality),
                  static_cast<unsigned>(snap.gnss.satellites),
                  static_cast<unsigned long>(g_queue.alarmPending()),
                  static_cast<unsigned long>(g_queue.statePending()),
                  snap.demoMode ? 1U : 0U);
    if (g_oldBootPackets != 0U) {
        Serial.printf("WARN: %lu packets of our module refused, its counter went back. If its memory was erased, repeat set fleetkey here\n",
                      static_cast<unsigned long>(g_oldBootPackets));
    }
    Serial.printf("OTA: pending=%s(size=%lu) fails=%u last=%s\n",
                  pendingOta.valid ? pendingOta.ver : "NONE",
                  static_cast<unsigned long>(pendingOta.sizeBytes),
                  static_cast<unsigned>(otaFails),
                  cabhw::otaResultName(otaLastResult));
    Serial.printf("StackMinFree: radio=%luB ui=%luB modem=%luB heap=%luB\n",
                  static_cast<unsigned long>(stackFreeBytes(g_radioTaskHandle)),
                  static_cast<unsigned long>(stackFreeBytes(g_uiTaskHandle)),
                  static_cast<unsigned long>(stackFreeBytes(g_modemTaskHandle)),
                  static_cast<unsigned long>(freeHeapBytes()));
    Serial.println("CLI: status | ota status | set fleetkey <32hex> | set devkey <str> | set url <url> | set apn <str> | set tractor <hex> | set trailer <hex|none> | cert load | unlock <pin> | set pin <pin|none> | selftest | selftest crypto | demo on|off | json | human | factory\n");
}

void handleCliLine(const char* line) {
    if (g_certLoadMode) {
        const size_t n = std::strlen(line);
        if (g_certLen + n + 2U < sizeof(g_certBuf)) {
            std::memcpy(g_certBuf + g_certLen, line, n);
            g_certLen += n;
            g_certBuf[g_certLen++] = '\n';
            g_certBuf[g_certLen]   = '\0';
        }
        if (std::strstr(line, "-----END CERTIFICATE-----") != nullptr) {
            g_certLoadMode      = false;
            g_pendingCertUpload = true;
            Serial.printf("[CAB] Root CA received (%lu bytes); uploading to modem...\n",
                          static_cast<unsigned long>(g_certLen));
        }
        return;
    }

    if (std::strncmp(line, "unlock ", 7) == 0) {
        const CliLock::Result r = g_cliLock.unlock(line + 7, millis());
        Serial.println(r == CliLock::OK ? "[CAB] Console unlocked for 10 min."
                                        : (r == CliLock::WAIT ? "[CAB] ERR too many wrong PINs, wait." : "[CAB] ERR wrong PIN."));
        return;
    }
    // Everything that changes the device: keys, server, certificate, pairing, PIN, demo screens, factory reset
    const bool changes = std::strncmp(line, "set ", 4) == 0 || std::strcmp(line, "cert load") == 0 ||
                         std::strcmp(line, "demo on") == 0 || std::strcmp(line, "factory") == 0;
    if (changes && !g_cliLock.allowed(millis())) {
        Serial.println("[CAB] ERR console is locked: unlock <pin>");
        return;
    }

    if (std::strncmp(line, "set pin ", 8) == 0) {
        if (g_cliLock.setPin(std::strcmp(line + 8, "none") == 0 ? "" : line + 8, millis())) {
            g_prefs.begin("tb_cab3", false);
            g_prefs.putString("pin", g_cliLock.pin());
            g_prefs.end();
            Serial.println(g_cliLock.hasPin() ? "[CAB] PIN set." : "[CAB] PIN removed.");
        } else {
            Serial.println("[CAB] ERR PIN must be 6..16 letters or digits.");
        }
    } else if (std::strcmp(line, "status") == 0) {
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        g_state.fillSnapshot(g_uiSnap);
        const cab::OtaOffer otaCopy = g_pendingOta;
        const uint8_t otaFails = g_otaFailCount;
        const cabhw::OtaDownloadResult otaLast = g_otaLastResult;
        xSemaphoreGive(g_stateMutex);
        printCliStatus(g_uiSnap, otaCopy, otaFails, otaLast);
    } else if (std::strcmp(line, "ota status") == 0) {
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        const cab::OtaOffer offer = g_pendingOta;
        g_state.fillSnapshot(g_uiSnap);
        const uint8_t fails = g_otaFailCount;
        const cabhw::OtaDownloadResult lastR = g_otaLastResult;
        xSemaphoreGive(g_stateMutex);
        Serial.printf("[CAB OTA] current=%s offer=%s size=%lu canStart=%u fails=%u/%u last=%s\n",
                      kCabFwVersion,
                      offer.valid ? offer.ver : "NONE",
                      static_cast<unsigned long>(offer.sizeBytes),
                      cab::canStartOtaNow(g_uiSnap, kCabFwVersion, offer) ? 1U : 0U,
                      static_cast<unsigned>(fails),
                      static_cast<unsigned>(kOtaMaxRetries),
                      cabhw::otaResultName(lastR));
    } else if (std::strcmp(line, "json") == 0) {
        g_serialJson = true;
    } else if (std::strcmp(line, "human") == 0) {
        g_serialJson = false;
    } else if (std::strncmp(line, "set fleetkey ", 13) == 0) {
        uint8_t parsed[crypto::kKeyLen] = {};
        if (crypto::parseHexKey16(line + 13, parsed)) {
            xSemaphoreTake(g_stateMutex, portMAX_DELAY);
            std::memcpy(g_fleetKey, parsed, crypto::kKeyLen);
            g_fleetKeySet = true;
            g_replayGuard.reset();
            g_counters       = blelr2::ReplayCounters{}; // A module with erased memory starts its counters from zero
            g_countersDirty  = true;
            g_oldBootPackets = 0U;
            char fp[5] = {};
            crypto::keyFingerprint4(g_fleetKey, fp);
            g_state.setFleetKeyStatus(true, fp);
            xSemaphoreGive(g_stateMutex);
            saveFleetKeyToNvs();
            Serial.printf("[CAB] Fleet key saved (fp=%s)\n", fp);
        } else {
            Serial.println("[CAB] ERR fleetkey requires 32 hex chars.");
        }
    } else if (std::strncmp(line, "set devkey ", 11) == 0) {
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        std::snprintf(g_uplinkCfg.deviceKey, sizeof(g_uplinkCfg.deviceKey), "%.63s", line + 11);
        g_uplinkCfgDirty = true;
        xSemaphoreGive(g_stateMutex);
        saveUplinkToNvs();
        Serial.println("[CAB] Device key updated.");
    } else if (std::strncmp(line, "set url ", 8) == 0) {
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        std::snprintf(g_uplinkCfg.ingestUrl, sizeof(g_uplinkCfg.ingestUrl), "%.127s", line + 8);
        g_uplinkCfgDirty = true;
        xSemaphoreGive(g_stateMutex);
        saveUplinkToNvs();
        Serial.printf("[CAB] Ingest URL -> %s\n", line + 8);
    } else if (std::strncmp(line, "set apn ", 8) == 0) {
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        std::snprintf(g_uplinkCfg.apn, sizeof(g_uplinkCfg.apn), "%.47s", line + 8);
        g_uplinkCfgDirty = true;
        xSemaphoreGive(g_stateMutex);
        saveUplinkToNvs();
        Serial.printf("[CAB] APN -> %s\n", line + 8);
    } else if (std::strncmp(line, "set tractor ", 12) == 0) {
        const uint32_t id = static_cast<uint32_t>(std::strtoul(line + 12, nullptr, 16)) & 0xFFFFFFU;
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        const bool inDemo = g_state.isDemoMode();
        if (!inDemo) {
            g_state.setPairedTractor(id, nullptr);
            g_state.fillSnapshot(g_uiSnap);
        }
        xSemaphoreGive(g_stateMutex);
        if (inDemo) {
            Serial.println("[CAB] ERR exit demo mode first (demo off) before changing NVS pairing.");
        } else {
            savePairingToNvs(g_uiSnap);
            Serial.printf("[CAB] Tractor -> 0x%06X\n", static_cast<unsigned>(id));
        }
    } else if (std::strncmp(line, "set trailer ", 12) == 0) {
        const uint32_t id = (std::strcmp(line + 12, "none") == 0)
                                ? 0U
                                : (static_cast<uint32_t>(std::strtoul(line + 12, nullptr, 16)) & 0xFFFFFFU);
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        const bool inDemo = g_state.isDemoMode();
        if (!inDemo) {
            g_state.setPairedTrailer(id, nullptr);
            g_state.fillSnapshot(g_uiSnap);
        }
        xSemaphoreGive(g_stateMutex);
        if (inDemo) {
            Serial.println("[CAB] ERR exit demo mode first (demo off) before changing NVS pairing.");
        } else {
            savePairingToNvs(g_uiSnap);
            Serial.printf("[CAB] Trailer -> 0x%06X\n", static_cast<unsigned>(id));
        }
    } else if (std::strcmp(line, "cert load") == 0) {
        g_certLoadMode = true;
        g_certStartMs  = millis();
        g_certLen      = 0U;
        g_certBuf[0]   = '\0';
        Serial.println("[CAB] Paste PEM certificate ending with -----END CERTIFICATE-----");
    } else if (std::strcmp(line, "selftest crypto") == 0) {
        const bool ok = crypto::runRfc3610SelfTest();
        Serial.printf("[CAB SELFTEST] AES-128-CCM RFC 3610: %s\n", ok ? "PASS" : "FAIL");
    } else if (std::strcmp(line, "selftest") == 0) {
        const uint32_t nowMs = millis();
        const bool cryptoOk = crypto::runRfc3610SelfTest();
        g_io.playSelfTestBeep(nowMs);
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        g_state.onButtonLong5s(nowMs);
        xSemaphoreGive(g_stateMutex);
        Serial.printf("[CAB SELFTEST] crypto=%s vbus=%.2fV ble=%s queue=%s stackMin(r/u/m)=%lu/%lu/%luB\n",
                      cryptoOk ? "PASS" : "FAIL",
                      g_io.sampleVbusVolts(),
                      g_ble.isReady() ? "OK" : "ERR",
                      g_queue.isReady() ? "OK" : "ERR",
                      static_cast<unsigned long>(stackFreeBytes(g_radioTaskHandle)),
                      static_cast<unsigned long>(stackFreeBytes(g_uiTaskHandle)),
                      static_cast<unsigned long>(stackFreeBytes(g_modemTaskHandle)));
    } else if (std::strcmp(line, "demo on") == 0) {
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        g_demo.resetLoop(g_state, millis());
        xSemaphoreGive(g_stateMutex);
        Serial.println("[CAB] Demo mode ON.");
    } else if (std::strcmp(line, "demo off") == 0) {
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        g_state.setDemoMode(false);
        // Re-sync live fleet key status in case `set fleetkey` was run while in demo mode
        if (g_fleetKeySet) {
            char fp[5] = {};
            crypto::keyFingerprint4(g_fleetKey, fp);
            g_state.setFleetKeyStatus(true, fp);
        } else {
            g_state.setFleetKeyStatus(false, nullptr);
        }
        g_uplinkCfgDirty = true;
        xSemaphoreGive(g_stateMutex);
        Serial.println("[CAB] Demo mode OFF (saved pairing restored).");
    } else if (std::strcmp(line, "factory") == 0) {
        g_prefs.begin("tb_cab3", false);
        g_prefs.clear();
        g_prefs.putUInt("boot_n", g_bootCount); // Preserve monotonic bootCount for nonce safety!
        g_prefs.end();
        g_queue.clearAll();
        Serial.println("[CAB] Factory reset complete (bootCount preserved). Rebooting...");
        delay(200);
        ESP.restart();
    }
}

void pollCli() {
    const uint32_t nowMs = millis();
    // Closes the console in time even when nobody types, and does not leave the certificate mode open behind it
    if (g_certLoadMode && (!g_cliLock.allowed(nowMs) || nowMs - g_certStartMs >= kCertLoadMs)) {
        g_certLoadMode = false;
        Serial.println("[CAB] ERR certificate was not finished in time.");
    }
    (void)g_cliLock.allowed(nowMs);
    while (Serial.available() > 0) {
        const char c = static_cast<char>(Serial.read());
        if (c == '\r' || c == '\n') {
            if (g_cmdLen > 0U) {
                g_cmdBuf[g_cmdLen] = '\0';
                handleCliLine(g_cmdBuf);
                g_cmdLen = 0U;
            }
        } else if (g_cmdLen + 1U < sizeof(g_cmdBuf)) {
            g_cmdBuf[g_cmdLen++] = c;
        }
    }
}

// ============================================================================
// Task 1: `radio` (Priority 4 — higher than UI, spec Section 4)
// Drains BLE 5 Coded PHY RX queue, decrypts ModulePacketV3, sends CabPacketV3
// ============================================================================
void radioTask(void* /*arg*/) {
    esp_task_wdt_add(nullptr);
    uint32_t lastCabTxMs = 0U;

    for (;;) {
        const uint32_t nowMs = millis();

        // Snapshot demo/key status cleanly
        bool demoMode = false;
        bool hasKey   = false;
        uint8_t keyCopy[crypto::kKeyLen] = {};

        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        demoMode = g_state.isDemoMode();
        hasKey   = g_fleetKeySet;
        if (hasKey) std::memcpy(keyCopy, g_fleetKey, crypto::kKeyLen);
        if (!demoMode) {
            g_replayGuard.setOwn(0U, blelr2::kPktTypeModule, g_state.pairedTractorId());
            g_replayGuard.setOwn(1U, blelr2::kPktTypeModule, g_state.pairedTrailerId());
        }
        xSemaphoreGive(g_stateMutex);

        // 1. Drain incoming ModulePacketV3 frames (disabled in Demo mode per spec Section 11)
        static blelr2::ReceivedRawFrameV2 raw{};
        static blelr2::PacketHeaderV3 hdr{};
        static blelr2::ModulePayloadV3 body{};
        while (g_ble.pollRawFrame(raw)) {
            if (demoMode || !hasKey) continue;
            hdr  = blelr2::PacketHeaderV3{};
            body = blelr2::ModulePayloadV3{};
            if (!blelr2::openModulePacketV3(raw.data, raw.len, keyCopy, hdr, body)) {
                continue;
            }
            xSemaphoreTake(g_stateMutex, portMAX_DELAY);
            if (!g_state.isDemoMode()) {
                const bool ours = hdr.senderId24 == g_state.pairedTractorId() || hdr.senderId24 == g_state.pairedTrailerId();
                g_counters.restoreTo(g_replayGuard, hdr.type, hdr.senderId24);
                if (blelr2::moduleTimeFits(body, g_state.utcNow(raw.rxMs)) &&
                    g_replayGuard.accept(hdr.type, hdr.senderId24, hdr.bootCount, hdr.seq,
                                         blelr2::moduleUptimeSec(body), raw.rxMs)) {
                    if (ours && g_counters.update(hdr.senderId24, hdr.bootCount, hdr.seq)) g_countersDirty = true;
                    g_state.onModulePacket(hdr, body, raw.rssi, raw.rxMs);
                } else if (ours && g_counters.isOlderBoot(hdr.senderId24, hdr.bootCount)) {
                    ++g_oldBootPackets;
                }
            }
            xSemaphoreGive(g_stateMutex);
        }

        // 2. Broadcast signed & encrypted CabPacketV3 every 5 s or immediately on alarm escalation
        if (!demoMode && hasKey && g_ble.isReady()) {
            bool sendNow = false;
            bool urgent  = false;
            blelr2::CabPayloadV3 payload{};
            xSemaphoreTake(g_stateMutex, portMAX_DELAY);
            if (!g_state.isDemoMode()) {
                urgent = g_state.consumeImmediateCabTxRequest();
                const bool due = (lastCabTxMs == 0U) || (nowMs - lastCabTxMs >= kCabTxPeriodMs);
                if (urgent || due) {
                    payload = g_state.buildCabPayload(nowMs);
                    sendNow = true;
                }
            }
            xSemaphoreGive(g_stateMutex);

            if (sendNow) {
                uint8_t wire[blelr2::kCabWireSizeV3];
                if (g_cabPktBuilder.buildAndSeal(payload, keyCopy, wire)) {
                    g_ble.broadcastRaw(wire, sizeof(wire), urgent ? 5U : 3U);
                    lastCabTxMs = nowMs;
                }
            }
        }

        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

// ============================================================================
// Task 2: `ui` (Priority 3 — 5 ms step, ONLY owner of LVGL, spec Section 4)
// ============================================================================
void uiTask(void* /*arg*/) {
    esp_task_wdt_add(nullptr);
    uint32_t lastRenderMs = 0U;
    uint32_t lastVbusMs   = 0U;
    uint32_t lastJsonMs   = 0U;

    for (;;) {
        const uint32_t nowMs = millis();
        pollCli();

        const cabhw::InputEvents ev = g_io.pollInputs(nowMs);
        const bool hadInput = (ev.knobSteps != 0) || ev.knobShortPress || ev.knobLong3s ||
                              ev.btnShortPress || ev.btnLong5s;

        // Sample VBUS every 250 ms
        float vbus = 5.0f;
        bool sampleVbus = (nowMs - lastVbusMs >= 250U);
        if (sampleVbus) {
            lastVbusMs = nowMs;
            vbus = g_io.sampleVbusVolts();
        }

        // Static task buffers keep uiTask stack usage well clear of LVGL 9 + SPI + printf peaks
        static cab::HeardModuleInfo trList[cab::kMaxHeardModules];
        static cab::HeardModuleInfo tlList[cab::kMaxHeardModules];
        size_t trN = 0U, tlN = 0U;
        bool settingsDirty = false;
        bool pairingDirty  = false;
        bool selftestReq   = false;
        bool countersDirty = false;
        bool redDirty      = false;
        static cab::SavedRedAlarms redCopy{};
        blelr2::ReplayCounters countersCopy{};
        cab::CabSettings settingsCopy{};

        const bool doRender = hadInput || (nowMs - lastRenderMs >= 100U);

        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        if (sampleVbus) {
            g_state.onVbusSample(vbus, g_modem.status().poweredOn, nowMs);
        }
        if (ev.knobSteps != 0) g_state.onKnobRotate(ev.knobSteps, nowMs);
        if (ev.knobShortPress) g_state.onKnobPress(nowMs);
        if (ev.knobLong3s)     g_state.onKnobLongPress3s(nowMs);
        if (ev.btnShortPress)  g_state.onButtonShort(nowMs);
        if (ev.btnLong5s)      g_state.onButtonLong5s(nowMs);

        if (doRender) {
            if (g_state.isDemoMode()) {
                g_demo.stepLoop(g_state, nowMs);
            } else {
                g_state.update(nowMs);
            }
            g_state.fillSnapshot(g_uiSnap);
            trN  = g_state.pairing().listHeardByRole(blelr2::ROLE_TRACTOR, trList, cab::kMaxHeardModules, nowMs);
            tlN  = g_state.pairing().listHeardByRole(blelr2::ROLE_TRAILER, tlList, cab::kMaxHeardModules, nowMs);
            settingsDirty = g_state.consumeSettingsDirty();
            pairingDirty  = g_state.consumePairingDirty();
            selftestReq   = g_state.consumeSelftestRequest();
            settingsCopy  = g_state.settings();
            redDirty      = g_state.consumeRedAlarmsDirty(redCopy, nowMs);
            countersDirty = g_countersDirty;
            if (countersDirty) countersCopy = g_counters;
            g_countersDirty = false;
        }
        xSemaphoreGive(g_stateMutex);

        if (redDirty) saveRedAlarms(redCopy); // First: the power can go at any moment
        if (settingsDirty) saveSettingsToNvs(settingsCopy);
        if (pairingDirty && !g_uiSnap.demoMode) savePairingToNvs(g_uiSnap);
        if (countersDirty) saveCounters(countersCopy);
        if (selftestReq)   g_io.playSelfTestBeep(nowMs);

        if (doRender) {
            lastRenderMs = nowMs;
            g_ui.render(g_uiSnap, trList, trN, tlList, tlN, nowMs);
            g_display.setTargetBrightnessPct(g_uiSnap.targetBacklightPct, nowMs);
            g_io.applyBuzzerCommand(g_uiSnap.buzzerPattern, g_uiSnap.buzzerTriggerSeq, nowMs);
        }

        lv_timer_handler();
        g_display.updateBacklight(nowMs);
        g_io.updateBuzzer(nowMs);

        // Spec Section 10: 1 Hz JSON status over USB (workbench-compatible)
        if (g_serialJson && (nowMs - lastJsonMs >= 1000U)) {
            lastJsonMs = nowMs;
            const char* sev = (g_uiSnap.highestSeverity == rules::SEV_RED)
                                  ? "RED"
                                  : (g_uiSnap.highestSeverity == rules::SEV_YELLOW ? "YELLOW" : "GREEN");
            Serial.printf(
                "{\"type\":\"techbit_cab_screen_v2\",\"n\":%lu,\"tMs\":%lu,\"fw\":\"%s\","
                "\"deviceId\":\"%s\",\"severity\":\"%s\",\"wheelCode\":\"%s\",\"vbus\":%.2f,"
                "\"bleRx\":%lu,\"bleTx\":%lu,\"tractorOnline\":%s,\"trailerOnline\":%s,"
                "\"lte\":%s,\"gnss\":%u,\"kmh\":%.1f,\"qAlarm\":%lu,\"qState\":%lu}\n",
                static_cast<unsigned long>(++g_lineSeq),
                static_cast<unsigned long>(nowMs),
                kCabFwVersion,
                g_uiSnap.devId,
                sev,
                g_uiSnap.alarmWheelCode,
                g_uiSnap.vbusVolts,
                static_cast<unsigned long>(g_ble.rxCount()),
                static_cast<unsigned long>(g_ble.txCount()),
                (g_uiSnap.tractor.link == cab::MOD_LINK_OK) ? "true" : "false",
                (g_uiSnap.trailer.link == cab::MOD_LINK_OK) ? "true" : "false",
                g_uiSnap.modem.registered ? "true" : "false",
                static_cast<unsigned>(g_uiSnap.gnss.quality),
                (g_uiSnap.effectiveSpeedKmhX10 == blelr2::kSpeedUnknown)
                    ? 0.0 : static_cast<double>(g_uiSnap.effectiveSpeedKmhX10) * 0.1,
                static_cast<unsigned long>(g_queue.alarmPending()),
                static_cast<unsigned long>(g_queue.statePending()));
        }

        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(5));
    }
}

// ============================================================================
// Task 3: `modem` (Priority 2 — lower than UI, exclusive UART1 owner, spec 4 & 9)
// ============================================================================
void modemTask(void* /*arg*/) {
    esp_task_wdt_add(nullptr);
    static char jsonBuf[cab::kIngestBatchJsonCap];
    static char respBuf[1024]; // Sized to hold full `"ack":[...],"cfg":...,"fw":{ver,url,sha256,size,sig}`
    uint32_t lastUploadTryMs = 0U;
    bool     stateUrgent     = false; // The newest state goes without waiting for the minute

    for (;;) {
        const uint32_t nowMs = millis();

        // 1. Drain newly produced binary records from CabState (hold mutex briefly; push to LittleFS outside lock)
        // Static task buffers keep modemTask stack usage minimal during HTTPS upload & SHA-256 OTA
        bool allowModem = true;
        char devId[16]  = {};
        bool applyCfg   = false;
        static cabhw::UplinkConfig cfgCopy{};
        static cab::IngestRecordBin drained[cab::CabState::kPendingRecordCap];
        size_t drainedCount = 0U;

        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        {
            g_state.fillSnapshot(g_modemSnap);
            allowModem = !g_modemSnap.modemOffLowVbus && !g_modemSnap.demoMode;
            std::snprintf(devId, sizeof(devId), "%s", g_modemSnap.devId);
            if (g_uplinkCfgDirty) {
                cfgCopy          = g_uplinkCfg;
                g_uplinkCfgDirty = false;
                applyCfg         = true;
            }
            while (drainedCount < cab::CabState::kPendingRecordCap &&
                   g_state.popPendingRecord(drained[drainedCount])) {
                ++drainedCount;
            }
            if (g_state.consumeImmediateUploadRequest()) stateUrgent = true;
        }
        xSemaphoreGive(g_stateMutex);

        for (size_t i = 0U; i < drainedCount; ++i) {
            g_queue.push(drained[i]);
        }

#if TECHBIT_ENABLE_LTE
        if (applyCfg) {
            g_modem.configure(cfgCopy);
        }
        if (g_pendingCertUpload && g_certLen > 0U) {
            if (g_modem.loadRootCaCert(g_certBuf, g_certLen)) {
                Serial.println("[CAB] Root CA installed into A7670E.");
                g_pendingCertUpload = false;
            }
        }

        g_modem.step(nowMs, allowModem);

        // Push GNSS & Modem status back to CabState
        cab::ModemStatusInfo mstat = g_modem.status();
        mstat.queueAlarmCount = g_queue.alarmPending();
        mstat.queueStateCount = g_queue.statePending();
        const cab::GnssTelemetry gnss = g_modem.latestGnss();

        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        if (!g_state.isDemoMode()) {
            g_state.onGnssUpdate(gnss, nowMs);
            g_state.onModemStatus(mstat);
        }
        xSemaphoreGive(g_stateMutex);

        // 2. Upload queued batches (alarms immediately; state records batched up to 5)
        const bool hasAlarms = (g_queue.alarmPending() > 0U);
        if (allowModem && mstat.registered &&
            cab::isUploadDue(g_queue.alarmPending(), g_queue.statePending(), stateUrgent, nowMs - lastUploadTryMs)) {
            lastUploadTryMs = nowMs;
            static cab::IngestRecordBin batch[kBatchSizeState];
            bool fromAlarm = false;
            const size_t n = g_queue.peekBatch(batch, hasAlarms ? 1U : kBatchSizeState, fromAlarm);
            if (n > 0U) {
                const size_t jsonLen = cab::formatIngestBatchJson(
                    devId, kCabFwVersion, batch, n, jsonBuf, sizeof(jsonBuf));
                if (jsonLen > 0U && g_modem.postIngestJson(jsonBuf, jsonLen, respBuf, sizeof(respBuf))) {
                    // Spec 9.1: Consider delivered ONLY when HTTP 200 AND record ID appears in ack!
                    size_t acked = 0U;
                    for (size_t i = 0; i < n; ++i) {
                        char recId[24];
                        cab::formatRecordId(batch[i].bootCount, batch[i].recSeq, recId);
                        if (cab::parseIngestAckContainsId(respBuf, recId)) {
                            ++acked;
                        } else {
                            break;
                        }
                    }
                    if (acked > 0U) {
                        g_queue.commitPop(fromAlarm, acked);
                        if (!fromAlarm) stateUrgent = false; // States go newest first
                    }
                    // Parse optional `"fw":{ver,url,sha256,size}` OTA offer from server response
                    static cab::OtaOffer offer{};
                    offer = cab::OtaOffer{};
                    if (cab::parseIngestOtaOffer(respBuf, offer) &&
                        cab::isNewerSemver(kCabFwVersion, offer.ver)) {
                        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
                        const bool changed = !g_pendingOta.valid ||
                                             std::strcmp(g_pendingOta.ver, offer.ver) != 0 ||
                                             std::strcmp(g_pendingOta.sha256Hex, offer.sha256Hex) != 0 ||
                                             std::strcmp(g_pendingOta.sigHex, offer.sigHex) != 0 ||
                                             g_pendingOta.sizeBytes != offer.sizeBytes;
                        g_pendingOta = offer; // The address may change, that alone is not a new release
                        if (changed) {
                            g_otaFailCount = 0U; // The pause after a failure stays: a server must not make us download without end
                            Serial.printf("[CAB OTA] Queued offer v%s (%lu B); waiting for parked+calm gate.\n",
                                          offer.ver, static_cast<unsigned long>(offer.sizeBytes));
                        }
                        xSemaphoreGive(g_stateMutex);
                    }
                }
            }
        }

        // 3. Safe parked-only HTTPS OTA execution (dual-slot with SHA-256 + rollback protection)
        static cab::OtaOffer otaToRun{};
        otaToRun = cab::OtaOffer{};
        bool runOta = false;
        xSemaphoreTake(g_stateMutex, portMAX_DELAY);
        const bool backoffReady = (g_otaBackoffMs == 0U) ||
                                  ((nowMs - g_otaLastFailMs) >= g_otaBackoffMs);
        if (allowModem && mstat.registered && g_pendingOta.valid &&
            g_otaFailCount < kOtaMaxRetries && backoffReady) {
            g_state.fillSnapshot(g_modemSnap);
            if (cab::canStartOtaNow(g_modemSnap, kCabFwVersion, g_pendingOta)) {
                otaToRun = g_pendingOta;
                runOta   = true;
            }
        }
        xSemaphoreGive(g_stateMutex);

        if (runOta) {
            Serial.printf("[CAB OTA] Starting download v%s (%lu B)...\n",
                          otaToRun.ver, static_cast<unsigned long>(otaToRun.sizeBytes));
            const cabhw::OtaDownloadResult r = cabhw::verifyOtaSignature(otaToRun)
                                                   ? g_modem.downloadAndFlashOta(devId, otaToRun, otaAbortCheck)
                                                   : cabhw::OTA_ERR_SIGNATURE;
            xSemaphoreTake(g_stateMutex, portMAX_DELAY);
            g_otaLastResult = r;
            if (r != cabhw::OTA_OK) {
                // A bad signature does not get better: wait for another offer
                g_otaFailCount  = (r == cabhw::OTA_ERR_SIGNATURE) ? kOtaMaxRetries : g_otaFailCount + 1U;
                g_otaLastFailMs = millis();
                g_otaBackoffMs  = (g_otaFailCount == 1U) ? 300000U : 900000U;
            }
            xSemaphoreGive(g_stateMutex);

            if (r == cabhw::OTA_OK) {
                Serial.printf("[CAB OTA] Verified SHA-256 & flashed v%s. Rebooting...\n", otaToRun.ver);
                delay(250);
                ESP.restart();
            } else {
                Serial.printf("[CAB OTA] Failed (%s); retry %u/%u.\n",
                              cabhw::otaResultName(r),
                              static_cast<unsigned>(g_otaFailCount),
                              static_cast<unsigned>(kOtaMaxRetries));
            }
        }
#else
        (void)allowModem;
        (void)demoMode;
        (void)devId;
        (void)lastUploadTryMs;
        (void)stateUrgent;
        (void)jsonBuf;
        (void)respBuf;
#endif

        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

} // namespace

void setup() {
    Serial.setTxBufferSize(4096);
    Serial.begin(115200);
    delay(250);

    deriveCabId();
    g_stateMutex = xSemaphoreCreateMutex();
    g_io.begin();
    const bool bootDemo = g_io.isButtonHeldAtBoot();

    loadNvs();
    g_queue.begin();
    g_modem.configure(g_uplinkCfg);
    g_modem.begin();

    lv_init();
    lv_tick_set_cb(lvTickCb);
    g_display.begin();
    g_ui.init(lv_screen_active());

    if (bootDemo) {
        g_demo.resetLoop(g_state, millis());
    }
    g_state.fillSnapshot(g_uiSnap);
    g_ui.render(g_uiSnap, nullptr, 0U, nullptr, 0U, millis());
    lv_timer_handler();
    g_display.setBrightnessImmediate(g_uiSnap.targetBacklightPct);

    // Start BLE 5.0 Long Range duplex listening for ModulePacketV3 (0x01)
    g_ble.beginDuplex(blelr2::kPktTypeModule);

    // Confirm newly flashed OTA slot ONLY after AES-128-CCM & BLE radio init succeed
    const bool bootSelfTestOk = crypto::runRfc3610SelfTest() && g_ble.isReady();
    confirmOtaImageAfterSelfTest(bootSelfTestOk);

    // Print initial status before starting tasks (reuses g_uiSnap so zero extra .bss needed)
    printCliStatus(g_uiSnap, g_pendingOta, g_otaFailCount, g_otaLastResult);

    // Supervise all 3 tasks with ESP32 Task Watchdog (spec Section 4)
    esp_task_wdt_init(kWdtTimeoutSec, true);

    // Generous stacks (bytes on ESP-IDF FreeRTOS) verified via uxTaskGetStackHighWaterMark()
    // during red-screen LVGL 9 rendering, LTE HTTPS upload, and SHA-256 OTA.
    xTaskCreatePinnedToCore(radioTask, "tb_radio",  8192, nullptr, 4, &g_radioTaskHandle, 0);
    xTaskCreatePinnedToCore(uiTask,    "tb_ui",    16384, nullptr, 3, &g_uiTaskHandle,    1);
    xTaskCreatePinnedToCore(modemTask, "tb_modem", 12288, nullptr, 2, &g_modemTaskHandle, 0);
}

void loop() {
    // All work runs in dedicated FreeRTOS tasks (`tb_radio`, `tb_ui`, `tb_modem`)
    vTaskDelay(pdMS_TO_TICKS(1000));
}
