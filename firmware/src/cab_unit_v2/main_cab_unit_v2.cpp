#include <Arduino.h>
#include <Preferences.h>
#include <cstdio>
#include <cstring>

#include "AesCcm128.h"
#include "BlackBoxBuffer.h"
#include "BleLrRadioV2.h"
#include "asset_lock.h"
#include "RoundDisplayGc9a01.h"
#include "RuleConfig.h"
#include "RuleEngine.h"
#include "ble_lr_protocol_v2.h"
#include "board_pins.h"
#include "board_pins_v2.h"
#include "techbit_config.h"

#if TECHBIT_ENABLE_LTE
#include "LteOfflineQueue.h"
#endif

// ============================================================================
// TechBIT cab_unit_v2 Firmware (Cigarette-Lighter Display + BLE LR v3 + LTE)
// Matched to `hardware/v2/docs/cab-unit-v2-spec.md` & Protocol v3 AES-128-CCM:
//   - Receives authenticated & encrypted BLE 5.0 Long Range (Coded PHY)
//     ModulePacketV3 broadcasts from BOTH tractor and trailer main_module_v2 units
//   - Rejects forged, unauthenticated, or replayed frames via ReplayGuardV3
//   - Holds active YELLOW/RED alarms across module link loss (> 15 s silence)
//     until the driver confirms with the ack button ("почув") or `ack` CLI
//   - Renders module-computed severities & wheel codes on the 1.28" GC9A01 TFT
// ============================================================================

using namespace techbit;

namespace {

blelr2::BleLrRadioV2    g_ble;
blelr2::ReplayGuardV3   g_replayGuard;
RoundDisplayGc9a01      g_display;
rules::BlackBoxBuffer   g_blackBox;
#if TECHBIT_ENABLE_LTE
LteOfflineQueue         g_lte;
#endif
Preferences             g_prefs;

char                    g_deviceId[16]        = "CAB_000000";
blelr2::ReplayCounters  g_counters{};   // In NVS: a restart must not make old recordings acceptable again
AssetLock               g_tractorLock;
AssetLock               g_trailerLock;
uint8_t                 g_fleetKey[crypto::kKeyLen] = {};
bool                    g_fleetKeySet         = false;
uint32_t                g_bootId              = 0;
uint32_t                g_eventSeq            = 0;
uint32_t                g_lineSeq             = 0;
uint32_t                g_rxAccepted          = 0;
uint32_t                g_rxRejected          = 0;
uint32_t                g_redLatchSeq         = 0;
uint32_t                g_tractorRedOrder     = 0;
uint32_t                g_trailerRedOrder     = 0;

// 4 tracked axles = 8 wheels: [0]=tractor ax1, [1]=tractor ax2; [2]=trailer ax1, [3]=trailer ax2
rules::TrackedAxleNode  g_axles[4]            = {};
rules::RuleConfig       g_displayCfg{};
rules::CabinIndicatorState g_ind{};

bool                    g_tractorSeen         = false;
uint32_t                g_tractorLastRxMs     = 0;
int8_t                  g_tractorRssi         = 0;
uint8_t                 g_tractorSev          = rules::SEV_GREEN;
uint16_t                g_tractorAlarmId      = 0;
bool                    g_tractorHeldAcked    = false;
char                    g_tractorWheelCode[8] = "OK";
char                    g_tractorReason[32]   = "NORMAL";
float                   g_tractorVin          = 0.0f;

bool                    g_trailerSeen         = false;
uint32_t                g_trailerLastRxMs     = 0;
int8_t                  g_trailerRssi         = 0;
uint8_t                 g_trailerSev          = rules::SEV_GREEN;
uint16_t                g_trailerAlarmId      = 0;
bool                    g_trailerHeldAcked    = false;
char                    g_trailerWheelCode[8] = "OK";
char                    g_trailerReason[32]   = "NORMAL";
float                   g_trailerVin          = 0.0f;

bool                    g_buzzerMuted         = false;
uint32_t                g_lastBtnMs           = 0;
uint32_t                g_selfTestEndMs       = 0;
uint32_t                g_lastDispMs          = 0;
uint32_t                g_lastLogMs           = 0;
#if TECHBIT_ENABLE_LTE
uint32_t                g_lastLteHbMs         = 0;
#endif
bool                    g_serialJson          = true;
char                    g_cmdBuf[128];
size_t                  g_cmdLen              = 0;

// Module broadcasts every 5 s normal / 1 s alarm -> > 15 s silence = lost radio link
static constexpr uint32_t kBleModuleTimeoutMs = 15000U;
static constexpr uint32_t kLinkLostBeepMs     = 120000U; // This long without a module: beep, as cab_screen_v2 does
static constexpr uint32_t kLinkLostToneMs     = 1200U;

bool                    g_tractorMuted        = false; // The module records alarms but does not raise them
bool                    g_trailerMuted        = false;
bool                    g_tractorLostTold     = false;
bool                    g_trailerLostTold     = false;
bool                    g_lostBeepOn          = false;
uint32_t                g_lostBeepMs          = 0;

void deriveDeviceId() {
    uint8_t mac[6] = {};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    std::snprintf(g_deviceId, sizeof(g_deviceId), "CAB_%02X%02X%02X", mac[3], mac[4], mac[5]);
}

void loadNvs() {
    g_prefs.begin("tb_cab2", false);
    String tr = g_prefs.getString("tractor_id", "");
    String tl = g_prefs.getString("trailer_id", "");
    g_tractorLock.configure(rules::isValidAssetId(tr.c_str(), 7U) ? tr.c_str() : "");
    g_trailerLock.configure(rules::isValidAssetId(tl.c_str(), 7U) ? tl.c_str() : "");
    if (g_prefs.getBytesLength("fkey") == crypto::kKeyLen &&
        g_prefs.getBytes("fkey", g_fleetKey, crypto::kKeyLen) == crypto::kKeyLen) {
        g_fleetKeySet = true;
    } else {
        std::memset(g_fleetKey, 0, sizeof(g_fleetKey));
        g_fleetKeySet = false;
    }
    if (g_prefs.getBytesLength("rx_cnt") != sizeof(g_counters) ||
        g_prefs.getBytes("rx_cnt", &g_counters, sizeof(g_counters)) != sizeof(g_counters)) {
        g_counters = blelr2::ReplayCounters{};
    }
    g_bootId = g_prefs.getUInt("boot_n", 0) + 1U;
    g_prefs.putUInt("boot_n", g_bootId);
    g_prefs.end();
}

void savePairingToNvs() {
    g_prefs.begin("tb_cab2", false);
    g_prefs.putString("tractor_id", g_tractorLock.configured());
    g_prefs.putString("trailer_id", g_trailerLock.configured());
    g_prefs.end();
}

void saveCounters() {
    g_prefs.begin("tb_cab2", false);
    g_prefs.putBytes("rx_cnt", &g_counters, sizeof(g_counters));
    g_prefs.end();
}

void saveFleetKeyToNvs() {
    g_prefs.begin("tb_cab2", false);
    if (g_fleetKeySet) g_prefs.putBytes("fkey", g_fleetKey, crypto::kKeyLen);
    else g_prefs.remove("fkey");
    g_prefs.end();
}

void setBuzzer(bool on) {
#if TECHBIT_ENABLE_BUZZER
    digitalWrite(PIN_BUZZER, on ? HIGH : LOW);
#else
    (void)on;
#endif
}

void forwardAlarmToCloud(uint32_t moduleId24, const blelr2::ModulePayloadV3& pkt, uint32_t nowMs) {
#if TECHBIT_ENABLE_LTE
    const uint32_t utcSec = g_lte.currentUtcEpoch(nowMs);
    char tsUtc[24];
    char uuid[40];
    rules::BlackBoxBuffer::formatIsoUtc(utcSec, tsUtc);
    ++g_eventSeq;
    rules::BlackBoxBuffer::makeEventUuid(utcSec, moduleId24, (g_bootId << 16) ^ g_eventSeq, uuid);

    can2::AxleTelemetry sums[4];
    uint8_t cnt = 0;
    for (int i = 0; i < 4; ++i) {
        if (g_axles[i].used && g_axles[i].online) sums[cnt++] = g_axles[i].telemetry;
    }

    const char* sevStr = (pkt.driverSeverity == rules::SEV_RED) ? "RED" : "YELLOW";
    static char jsonBuf[2400];
    g_blackBox.buildAnomalyBurstJson(
        jsonBuf, sizeof(jsonBuf), g_deviceId, g_tractorLock.current(), g_trailerLock.current(),
        tsUtc, uuid, sevStr, moduleId24,
        blelr2::decodeReasonCode(pkt.reasonCode), sums, cnt);
    g_lte.enqueuePayload(jsonBuf);
#else
    (void)moduleId24;
    (void)pkt;
    (void)nowMs;
#endif
}

void handleBleRawFrame(const blelr2::ReceivedRawFrameV2& raw) {
    if (!g_fleetKeySet) {
        ++g_rxRejected;
        return;
    }
    blelr2::PacketHeaderV3 hdr{};
    blelr2::ModulePayloadV3 p{};
    if (!blelr2::openModulePacketV3(raw.data, raw.len, g_fleetKey, hdr, p)) {
        ++g_rxRejected;
        return;
    }
    g_counters.restoreTo(g_replayGuard, hdr.type, hdr.senderId24);
    if (!g_replayGuard.accept(hdr.type, hdr.senderId24, hdr.bootCount, hdr.seq,
                              blelr2::moduleUptimeSec(p), raw.rxMs)) {
        return; // Duplicate burst repeat or replay
    }
    ++g_rxAccepted;

    const uint32_t nowMs = raw.rxMs;
    if (p.role == blelr2::ROLE_TRACTOR) {
        // Another truck of the same fleet at the next parking place is not ours
        if (!g_tractorLock.accept(p.assetId, nowMs, g_tractorSev >= rules::SEV_YELLOW)) {
            return;
        }
        g_replayGuard.setOwn(0U, hdr.type, hdr.senderId24);
        if (g_counters.update(hdr.senderId24, hdr.bootCount, hdr.seq)) saveCounters();
        const uint8_t  prevSev     = g_tractorSev;
        const uint16_t prevAlarmId = g_tractorAlarmId;
        char prevWheel[8];
        std::snprintf(prevWheel, sizeof(prevWheel), "%.7s", g_tractorWheelCode);

        g_tractorSeen      = true;
        g_tractorLastRxMs  = nowMs;
        g_tractorRssi      = raw.rssi;
        g_tractorSev       = p.driverSeverity;
        g_tractorAlarmId   = p.alarmId;
        g_tractorHeldAcked = false;
        g_tractorVin       = static_cast<float>(p.vinDeciV) * 0.1f;
        g_tractorMuted     = (p.extFlags & blelr2::MOD_EXT_ALARMS_MUTED) != 0U;
        std::snprintf(g_tractorWheelCode, sizeof(g_tractorWheelCode), "%.5s", p.wheelCode);
        std::snprintf(g_tractorReason, sizeof(g_tractorReason), "%s", blelr2::decodeReasonCode(p.reasonCode));

        if (p.moduleFlags & blelr2::MOD_FLAG_TRUCK_CLASS) {
            g_displayCfg.vehicleClass = rules::VEHICLE_TRUCK;
        } else {
            g_displayCfg.vehicleClass = rules::VEHICLE_CROSSOVER;
        }

        blelr2::populateTrackedAxlesFromBleV3(hdr.senderId24, hdr.seq, p, nowMs, g_axles[0], g_axles[1]);
        if (p.driverSeverity == rules::SEV_RED) {
            if (prevSev != rules::SEV_RED || (p.alarmId != 0U && p.alarmId != prevAlarmId) ||
                std::strcmp(g_tractorWheelCode, prevWheel) != 0 || g_tractorRedOrder == 0U) {
                g_tractorRedOrder = ++g_redLatchSeq;
            }
            if (g_axles[0].redLatched) g_axles[0].redLatchOrder = g_tractorRedOrder;
            if (g_axles[1].redLatched) g_axles[1].redLatchOrder = g_tractorRedOrder;
        } else {
            g_tractorRedOrder = 0U;
        }
        g_blackBox.pushSample(nowMs / 1000U, g_axles[0].telemetry);
        if (g_axles[1].used) g_blackBox.pushSample(nowMs / 1000U, g_axles[1].telemetry);

        const bool escalated = (p.driverSeverity > prevSev) ||
                               (p.alarmId != 0U && p.alarmId != prevAlarmId) ||
                               (std::strcmp(g_tractorWheelCode, prevWheel) != 0);
        if (p.driverSeverity >= rules::SEV_YELLOW && escalated) {
            g_buzzerMuted = false; // Re-enable alert tone on every new or escalated alarm
            forwardAlarmToCloud(hdr.senderId24, p, nowMs);
        }
    } else if (p.role == blelr2::ROLE_TRAILER) {
        // Spec Section 17.5: only accept our own paired trailer ID (or auto-lock if none set yet)
        if (!g_trailerLock.accept(p.assetId, nowMs, g_trailerSev >= rules::SEV_YELLOW)) {
            return;
        }
        g_replayGuard.setOwn(1U, hdr.type, hdr.senderId24);
        if (g_counters.update(hdr.senderId24, hdr.bootCount, hdr.seq)) saveCounters();
        const uint8_t  prevSev     = g_trailerSev;
        const uint16_t prevAlarmId = g_trailerAlarmId;
        char prevWheel[8];
        std::snprintf(prevWheel, sizeof(prevWheel), "%.7s", g_trailerWheelCode);

        g_trailerSeen      = true;
        g_trailerLastRxMs  = nowMs;
        g_trailerRssi      = raw.rssi;
        g_trailerSev       = p.driverSeverity;
        g_trailerAlarmId   = p.alarmId;
        g_trailerHeldAcked = false;
        g_trailerVin       = static_cast<float>(p.vinDeciV) * 0.1f;
        g_trailerMuted     = (p.extFlags & blelr2::MOD_EXT_ALARMS_MUTED) != 0U;
        std::snprintf(g_trailerWheelCode, sizeof(g_trailerWheelCode), "%.5s", p.wheelCode);
        std::snprintf(g_trailerReason, sizeof(g_trailerReason), "%s", blelr2::decodeReasonCode(p.reasonCode));

        blelr2::populateTrackedAxlesFromBleV3(hdr.senderId24, hdr.seq, p, nowMs, g_axles[2], g_axles[3]);
        if (p.driverSeverity == rules::SEV_RED) {
            if (prevSev != rules::SEV_RED || (p.alarmId != 0U && p.alarmId != prevAlarmId) ||
                std::strcmp(g_trailerWheelCode, prevWheel) != 0 || g_trailerRedOrder == 0U) {
                g_trailerRedOrder = ++g_redLatchSeq;
            }
            if (g_axles[2].redLatched) g_axles[2].redLatchOrder = g_trailerRedOrder;
            if (g_axles[3].redLatched) g_axles[3].redLatchOrder = g_trailerRedOrder;
        } else {
            g_trailerRedOrder = 0U;
        }
        g_blackBox.pushSample(nowMs / 1000U, g_axles[2].telemetry);
        if (g_axles[3].used) g_blackBox.pushSample(nowMs / 1000U, g_axles[3].telemetry);

        const bool escalated = (p.driverSeverity > prevSev) ||
                               (p.alarmId != 0U && p.alarmId != prevAlarmId) ||
                               (std::strcmp(g_trailerWheelCode, prevWheel) != 0);
        if (p.driverSeverity >= rules::SEV_YELLOW && escalated) {
            g_buzzerMuted = false;
            forwardAlarmToCloud(hdr.senderId24, p, nowMs);
        }
    }
}

void acknowledgeCabAlarm() {
    g_buzzerMuted = true;
    const uint32_t nowMs = millis();
    const bool trOnline = g_tractorSeen && ((nowMs - g_tractorLastRxMs) <= kBleModuleTimeoutMs);
    const bool tlOnline = g_trailerSeen && ((nowMs - g_trailerLastRxMs) <= kBleModuleTimeoutMs);
    if (!trOnline && g_tractorSev >= rules::SEV_YELLOW) {
        g_tractorHeldAcked = true;
        g_tractorSev       = rules::SEV_GREEN;
        g_tractorRedOrder  = 0U;
        for (int i = 0; i < 2; ++i) {
            g_axles[i].redLatched    = false;
            g_axles[i].yellowLatched = false;
            g_axles[i].redLatchOrder = 0U;
        }
    }
    if (!tlOnline && g_trailerSev >= rules::SEV_YELLOW) {
        g_trailerHeldAcked = true;
        g_trailerSev       = rules::SEV_GREEN;
        g_trailerRedOrder  = 0U;
        for (int i = 2; i < 4; ++i) {
            g_axles[i].redLatched    = false;
            g_axles[i].yellowLatched = false;
            g_axles[i].redLatchOrder = 0U;
        }
    }
}

// Beeps once when a module that must be there has been silent for two minutes, also since power-on
void watchLink(bool expected, bool seen, uint32_t lastRxMs, bool& told, uint32_t nowMs) {
    const bool lost = expected && nowMs - (seen ? lastRxMs : 0U) >= kLinkLostBeepMs;
    if (lost && !told) {
        g_lostBeepOn = true;
        g_lostBeepMs = nowMs;
    }
    told = lost;
}

void refreshIndicator(uint32_t nowMs) {
    const bool trOnline = g_tractorSeen && ((nowMs - g_tractorLastRxMs) <= kBleModuleTimeoutMs);
    const bool tlOnline = g_trailerSeen && ((nowMs - g_trailerLastRxMs) <= kBleModuleTimeoutMs);

    g_axles[0].online = trOnline;
    g_axles[1].online = trOnline;
    g_axles[2].online = tlOnline;
    g_axles[3].online = tlOnline;

    uint8_t active = 0;
    uint8_t offline = 0;
    for (int i = 0; i < 4; ++i) {
        if (!g_axles[i].used) continue;
        if (g_axles[i].online) ++active;
        else ++offline;
    }

    // A module that never spoke has no axles yet, but it is missing all the same
    const bool trailerExpected = g_trailerSeen || g_trailerLock.isSet();
    if (g_fleetKeySet && nowMs >= kBleModuleTimeoutMs) {
        if (!g_tractorSeen) ++offline;
        if (!g_trailerSeen && trailerExpected) ++offline;
    }
    watchLink(g_fleetKeySet, g_tractorSeen, g_tractorLastRxMs, g_tractorLostTold, nowMs);
    watchLink(g_fleetKeySet && trailerExpected, g_trailerSeen, g_trailerLastRxMs, g_trailerLostTold, nowMs);

    // Hold active YELLOW/RED alarm even if module goes silent (> 15 s) until driver confirms with ack!
    // Match RoundDisplayGc9a01 culprit selection: prefer online RED over offline RED, and break RED ties
    // by highest redLatchOrder so wheelCode and displayed metrics always refer to the same wheel.
    rules::AlertSeverity sev = rules::SEV_GREEN;
    const char* code = "OK";
    const bool trShow = trOnline || (g_tractorSev >= rules::SEV_YELLOW && !g_tractorHeldAcked);
    const bool tlShow = tlOnline || (g_trailerSev >= rules::SEV_YELLOW && !g_trailerHeldAcked);
    const rules::AlertSeverity trSev = trShow ? static_cast<rules::AlertSeverity>(g_tractorSev) : rules::SEV_GREEN;
    const rules::AlertSeverity tlSev = tlShow ? static_cast<rules::AlertSeverity>(g_trailerSev) : rules::SEV_GREEN;

    if (trSev == rules::SEV_RED && tlSev == rules::SEV_RED) {
        sev = rules::SEV_RED;
        const bool pickTrailer =
            (tlOnline && !trOnline) ||
            ((tlOnline == trOnline) && (g_trailerRedOrder >= g_tractorRedOrder));
        code = pickTrailer ? g_trailerWheelCode : g_tractorWheelCode;
    } else if (trSev > sev || tlSev > sev) {
        if (tlSev > trSev || (tlSev == trSev && tlOnline && !trOnline)) {
            sev  = tlSev;
            code = g_trailerWheelCode;
        } else {
            sev  = trSev;
            code = g_tractorWheelCode;
        }
    }

    g_ind.driverSeverity   = sev;
    g_ind.detectedSeverity = sev;
    g_ind.buzzerOn         = (sev == rules::SEV_RED) && !g_buzzerMuted;
    g_ind.activeNodeCount  = active;
    g_ind.offlineNodeCount = offline;
    g_ind.alarmsMuted      = (trOnline && g_tractorMuted) || (tlOnline && g_trailerMuted);
    std::snprintf(g_ind.wheelCode, sizeof(g_ind.wheelCode), "%s", code);
    std::snprintf(g_ind.detectedWheelCode, sizeof(g_ind.detectedWheelCode), "%s", code);

    if (g_lostBeepOn && nowMs - g_lostBeepMs >= kLinkLostToneMs) g_lostBeepOn = false;
    setBuzzer((g_ind.buzzerOn && ((nowMs % 600U) < 250U)) ||
              (!g_ind.buzzerOn && g_lostBeepOn && ((nowMs - g_lostBeepMs) % 400U) < 150U));
}

void printStatus() {
    char fp[5] = "NONE";
    if (g_fleetKeySet) crypto::keyFingerprint4(g_fleetKey, fp);
    Serial.printf("\n=== TechBIT cab_unit_v2 (%s) fw=%s proto=v3 ===\n", g_deviceId, kFirmwareVersion);
    Serial.printf("FleetKey=%s(%s) BLE_LR=%s(ok=%lu rej=%lu) TFT=%s(%s)\n",
                  g_fleetKeySet ? "SET" : "NONE", fp,
                  g_ble.isReady() ? "DUPLEX_V3" : "ERR",
                  static_cast<unsigned long>(g_rxAccepted),
                  static_cast<unsigned long>(g_rxRejected),
                  g_display.isReady() ? "OK" : "ERR",
                  g_display.usingPsram() ? "PSRAM" : "BAND");
    Serial.printf("Tractor=%s(%s %ddBm %.1fV) Trailer=%s(%s %ddBm %.1fV)\n",
                  g_tractorLock.current()[0] ? g_tractorLock.current() : "AUTO", g_axles[0].online ? "ONLINE" : "LOST",
                  static_cast<int>(g_tractorRssi), g_tractorVin,
                  g_trailerLock.current()[0] ? g_trailerLock.current() : "AUTO",
                  g_axles[2].online ? "ONLINE" : "LOST",
                  static_cast<int>(g_trailerRssi), g_trailerVin);
    if (g_ind.alarmsMuted) Serial.println("ALARMS ARE MUTED on a module (silent pilot)");
    Serial.printf("Severity=%u Wheel=%s Muted=%s\n",
                  static_cast<unsigned>(g_ind.driverSeverity),
                  g_ind.wheelCode,
                  g_buzzerMuted ? "YES" : "NO");
    Serial.println("CLI: status | set fleetkey <32hex> | clear fleetkey | selftest crypto | tractor <ID|auto> | trailer <ID|auto> | ack | disp | json | human\n");
}

void handleCli(const char* line) {
    if (std::strcmp(line, "status") == 0) {
        printStatus();
    } else if (std::strcmp(line, "json") == 0) {
        g_serialJson = true;
    } else if (std::strcmp(line, "human") == 0) {
        g_serialJson = false;
    } else if (std::strcmp(line, "ack") == 0) {
        acknowledgeCabAlarm();
        Serial.println("[CAB2] Alarm acknowledged (buzzer muted / held offline alarms cleared).");
    } else if (std::strcmp(line, "disp") == 0) {
        g_selfTestEndMs = millis() + 3000U;
        g_lastDispMs    = 0U;
        Serial.println("[CAB2] Display self-test active 3s.");
    } else if (std::strncmp(line, "set fleetkey ", 13) == 0) {
        uint8_t parsed[crypto::kKeyLen] = {};
        if (crypto::parseHexKey16(line + 13, parsed)) {
            std::memcpy(g_fleetKey, parsed, crypto::kKeyLen);
            g_fleetKeySet = true;
            g_replayGuard.reset();
            g_counters = blelr2::ReplayCounters{}; // A module with erased memory starts its counters from zero
            saveCounters();
            saveFleetKeyToNvs();
            char fp[5] = {};
            crypto::keyFingerprint4(g_fleetKey, fp);
            Serial.printf("[CAB2] Fleet key saved (fp=%s)\n", fp);
        } else {
            Serial.println("[CAB2] ERR fleetkey must be exactly 32 hex chars.");
        }
    } else if (std::strcmp(line, "clear fleetkey") == 0) {
        std::memset(g_fleetKey, 0, sizeof(g_fleetKey));
        g_fleetKeySet = false;
        g_replayGuard.reset();
        saveFleetKeyToNvs();
        Serial.println("[CAB2] Fleet key cleared.");
    } else if (std::strcmp(line, "selftest crypto") == 0) {
        const bool ok = crypto::runRfc3610SelfTest();
        Serial.printf("[CAB2 SELFTEST] AES-128-CCM RFC 3610: %s\n", ok ? "PASS" : "FAIL");
    } else if (std::strncmp(line, "tractor ", 8) == 0) {
        const char* id = line + 8;
        const bool automatic = std::strcmp(id, "auto") == 0;
        if (!automatic && !rules::isValidAssetId(id, 7U)) {
            Serial.println("[CAB2] ERR tractor ID must be 1..7 chars matching [A-Za-z0-9_.-]");
        } else {
            g_tractorLock.configure(automatic ? "" : id);
            savePairingToNvs();
            Serial.printf("[CAB2] Tractor -> %s. Rebooting...\n", automatic ? "AUTO" : id);
            delay(200);
            ESP.restart(); // Alarms and axles of the former tractor go with it
        }
    } else if (std::strncmp(line, "trailer ", 8) == 0) {
        const char* id = line + 8;
        if (std::strcmp(id, "auto") == 0) {
            g_trailerLock.configure("");
            savePairingToNvs();
            Serial.println("[CAB2] Trailer filter -> AUTO");
        } else if (!rules::isValidAssetId(id, 7U)) {
            Serial.println("[CAB2] ERR trailer ID must be 1..7 chars matching [A-Za-z0-9_.-]");
        } else {
            g_trailerLock.configure(id);
            savePairingToNvs();
            Serial.printf("[CAB2] Trailer filter -> %s\n", id);
        }
    }
}

void pollCli() {
    while (Serial.available() > 0) {
        const char c = static_cast<char>(Serial.read());
        if (c == '\r' || c == '\n') {
            if (g_cmdLen > 0) {
                g_cmdBuf[g_cmdLen] = '\0';
                handleCli(g_cmdBuf);
                g_cmdLen = 0;
            }
        } else if (g_cmdLen + 1 < sizeof(g_cmdBuf)) {
            g_cmdBuf[g_cmdLen++] = c;
        }
    }
}

} // namespace

void setup() {
    pinMode(PIN_TFT_CS, OUTPUT);
    digitalWrite(PIN_TFT_CS, HIGH);
    pinMode(pins_v2::PIN_CAB_BTN_ACK, INPUT_PULLUP);
#if TECHBIT_ENABLE_BUZZER
    pinMode(PIN_BUZZER, OUTPUT);
    digitalWrite(PIN_BUZZER, LOW);
#endif

    Serial.setTxBufferSize(4096);
    Serial.begin(115200);
    delay(350);

    deriveDeviceId();
    loadNvs();
    g_blackBox.reset();

    g_display.begin();
    g_ble.beginDuplex(blelr2::kPktTypeModule);
#if TECHBIT_ENABLE_LTE
    g_lte.begin(PIN_LTE_RX, PIN_LTE_TX, PIN_LTE_PWRKEY, kDefaultIngestUrl);
#endif

    printStatus();
}

void loop() {
    const uint32_t nowMs = millis();
    pollCli();

    // 1. Drain incoming authenticated BLE 5.0 Long Range v3 packets from tractor & trailer modules
    blelr2::ReceivedRawFrameV2 raw{};
    while (g_ble.pollRawFrame(raw)) {
        handleBleRawFrame(raw);
    }

    // 2. Short press on ack button silences buzzer & clears held offline alarms ("почув")
    if (digitalRead(pins_v2::PIN_CAB_BTN_ACK) == LOW && (nowMs - g_lastBtnMs > 400U)) {
        g_lastBtnMs = nowMs;
        acknowledgeCabAlarm();
    }

    refreshIndicator(millis()); // Not nowMs: the frames above may be a little newer, their age would wrap around

    // 3. Render 1.28" GC9A01 round cockpit screen @ 5 Hz (paginates Tractor T1+T2 & Trailer P1+P2)
    if (g_lastDispMs == 0U || (nowMs - g_lastDispMs >= 200U)) {
        g_lastDispMs = nowMs;
        g_display.renderDashboard(
            g_ind,
            g_displayCfg,
            g_axles,
            4,
            g_rxAccepted,
            false, // Cab unit has no SD card (SD lives on frame main_module_v2)
            g_eventSeq,
            g_ble.isReady(),
            g_blackBox.size(),
            nowMs < g_selfTestEndMs,
            nowMs);
    }

    // 4. Periodic 1 Hz status JSON over USB
    if (g_serialJson && (nowMs - g_lastLogMs >= 1000U)) {
        g_lastLogMs = nowMs;
        const char* sev = (g_ind.driverSeverity == rules::SEV_RED)
                              ? "RED"
                              : (g_ind.driverSeverity == rules::SEV_YELLOW ? "YELLOW" : "GREEN");
        Serial.printf("{\"type\":\"techbit_cab_v2\",\"n\":%lu,\"tMs\":%lu,\"fw\":\"%s\",\"proto\":3,"
                      "\"deviceId\":\"%s\",\"fleetKey\":%s,\"severity\":\"%s\",\"wheelCode\":\"%s\","
                      "\"bleRx\":%lu,\"bleRej\":%lu,\"tractorOnline\":%s,\"tractorRssi\":%d,"
                      "\"trailerOnline\":%s,\"trailerRssi\":%d}\n",
                      static_cast<unsigned long>(++g_lineSeq),
                      static_cast<unsigned long>(nowMs),
                      kFirmwareVersion,
                      g_deviceId,
                      g_fleetKeySet ? "true" : "false",
                      sev,
                      g_ind.wheelCode,
                      static_cast<unsigned long>(g_rxAccepted),
                      static_cast<unsigned long>(g_rxRejected),
                      g_axles[0].online ? "true" : "false",
                      static_cast<int>(g_tractorRssi),
                      g_axles[2].online ? "true" : "false",
                      static_cast<int>(g_trailerRssi));
    }

#if TECHBIT_ENABLE_LTE
    if (nowMs - g_lastLteHbMs >= kLteHeartbeatPeriodMs) {
        g_lastLteHbMs = nowMs;
        can2::AxleTelemetry sums[4];
        uint8_t cnt = 0;
        for (int i = 0; i < 4; ++i) {
            if (g_axles[i].used && g_axles[i].online) sums[cnt++] = g_axles[i].telemetry;
        }
        if (cnt > 0U) {
            char tsUtc[24];
            char hbBuf[1200];
            rules::BlackBoxBuffer::formatIsoUtc(g_lte.currentUtcEpoch(nowMs), tsUtc);
            g_blackBox.buildHeartbeatJson(hbBuf, sizeof(hbBuf), g_deviceId,
                                          g_tractorLock.current(), g_trailerLock.current(), tsUtc, sums, cnt, 1);
            g_lte.enqueuePayload(hbBuf);
        }
    }
    g_lte.service(nowMs);
#endif

    delay(5);
}
