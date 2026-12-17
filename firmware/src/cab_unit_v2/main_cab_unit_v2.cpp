#include <Arduino.h>
#include <Preferences.h>
#include <cstdio>
#include <cstring>

#include "BlackBoxBuffer.h"
#include "BleLrRadioV2.h"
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
// TechBIT cab_unit_v2 Firmware (Cigarette-Lighter Display + BLE LR + LTE)
// Matched 1:1 to `origin/scheme:docs/cab-unit-v2-spec.md` (Section 8):
//   - Receives connectionless BLE 5.0 Long Range (Coded PHY) broadcasts from
//     BOTH tractor and trailer main_module_v2 units (up to 4 axles = 8 wheels!)
//   - Never recalculates alarms locally: renders module-computed severities &
//     wheel codes on the 1.28" 240x240 GC9A01 round screen
//   - Detects link loss (> 15 s silence -> module offline / waiting state)
//   - Ack button ("почув") silences optional buzzer; optional LTE A7670E uplink
// ============================================================================

using namespace techbit;

namespace {

blelr2::BleLrRadioV2    g_ble;
RoundDisplayGc9a01      g_display;
rules::BlackBoxBuffer   g_blackBox;
#if TECHBIT_ENABLE_LTE
LteOfflineQueue         g_lte;
#endif
Preferences             g_prefs;

char                    g_deviceId[16]        = "CAB_000000";
char                    g_tractorId[16]       = "TR_001";
char                    g_pairedTrailerId[16] = ""; // Empty = accept first trailer heard
uint32_t                g_bootId              = 0;
uint32_t                g_eventSeq            = 0;
uint32_t                g_lineSeq             = 0;

// 4 tracked axles = 8 wheels: [0]=T1, [1]=T2 (tractor); [2]=P1, [3]=P2 (trailer)
rules::TrackedAxleNode  g_axles[4]            = {};
rules::RuleConfig       g_displayCfg{};
rules::CabinIndicatorState g_ind{};

bool                    g_tractorSeen         = false;
uint32_t                g_tractorLastRxMs     = 0;
uint16_t                g_tractorLastSeq      = 0;
int8_t                  g_tractorRssi         = 0;
uint8_t                 g_tractorSev          = rules::SEV_GREEN;
char                    g_tractorWheelCode[8] = "OK";
char                    g_tractorReason[32]   = "NORMAL";
float                   g_tractorVin          = 0.0f;

bool                    g_trailerSeen         = false;
uint32_t                g_trailerLastRxMs     = 0;
uint16_t                g_trailerLastSeq      = 0;
int8_t                  g_trailerRssi         = 0;
uint8_t                 g_trailerSev          = rules::SEV_GREEN;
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

void deriveDeviceId() {
    uint8_t mac[6] = {};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    std::snprintf(g_deviceId, sizeof(g_deviceId), "CAB_%02X%02X%02X", mac[3], mac[4], mac[5]);
}

void loadNvs() {
    g_prefs.begin("tb_cab2", false);
    String tr = g_prefs.getString("tractor_id", "TR_001");
    String tl = g_prefs.getString("trailer_id", "");
    std::snprintf(g_tractorId, sizeof(g_tractorId), "%s", tr.c_str());
    std::snprintf(g_pairedTrailerId, sizeof(g_pairedTrailerId), "%s", tl.c_str());
    g_bootId = g_prefs.getUInt("boot_n", 0) + 1U;
    g_prefs.putUInt("boot_n", g_bootId);
    g_prefs.end();
}

void saveTrailerFilterToNvs() {
    g_prefs.begin("tb_cab2", false);
    g_prefs.putString("trailer_id", g_pairedTrailerId);
    g_prefs.end();
}

void setBuzzer(bool on) {
#if TECHBIT_ENABLE_BUZZER
    digitalWrite(PIN_BUZZER, on ? HIGH : LOW);
#else
    (void)on;
#endif
}

void forwardAlarmToCloud(const blelr2::TelemetryPacketV2& pkt, uint32_t nowMs) {
#if TECHBIT_ENABLE_LTE
    const uint32_t utcSec = g_lte.currentUtcEpoch(nowMs);
    char tsUtc[24];
    char uuid[40];
    rules::BlackBoxBuffer::formatIsoUtc(utcSec, tsUtc);
    ++g_eventSeq;
    rules::BlackBoxBuffer::makeEventUuid(utcSec, pkt.moduleId24, (g_bootId << 16) ^ g_eventSeq, uuid);

    can2::AxleTelemetry sums[4];
    uint8_t cnt = 0;
    for (int i = 0; i < 4; ++i) {
        if (g_axles[i].used && g_axles[i].online) sums[cnt++] = g_axles[i].telemetry;
    }

    const char* sevStr = (pkt.driverSeverity == rules::SEV_RED) ? "RED" : "YELLOW";
    static char jsonBuf[2400];
    g_blackBox.buildAnomalyBurstJson(
        jsonBuf, sizeof(jsonBuf), g_deviceId, g_tractorId, g_pairedTrailerId,
        tsUtc, uuid, sevStr, pkt.moduleId24,
        blelr2::decodeReasonCode(pkt.reasonCode), sums, cnt);
    g_lte.enqueuePayload(jsonBuf);
#else
    (void)pkt;
    (void)nowMs;
#endif
}

void handleBlePacket(const blelr2::ReceivedPacketV2& rx) {
    const blelr2::TelemetryPacketV2& p = rx.pkt;
    const uint32_t nowMs = rx.rxMs;

    if (p.role == blelr2::ROLE_TRACTOR) {
        if (g_tractorSeen && p.seq == g_tractorLastSeq) return; // Deduplicate redundant burst repeats
        const uint8_t prevSev = g_tractorSev;
        g_tractorSeen     = true;
        g_tractorLastRxMs = nowMs;
        g_tractorLastSeq  = p.seq;
        g_tractorRssi     = rx.rssi;
        g_tractorSev      = p.driverSeverity;
        g_tractorVin      = static_cast<float>(p.vinDeciV) * 0.1f;
        if (p.assetId[0] != '\0') std::snprintf(g_tractorId, sizeof(g_tractorId), "%.7s", p.assetId);
        std::snprintf(g_tractorWheelCode, sizeof(g_tractorWheelCode), "%.5s", p.wheelCode);
        std::snprintf(g_tractorReason, sizeof(g_tractorReason), "%s", blelr2::decodeReasonCode(p.reasonCode));

        if (p.moduleFlags & blelr2::MOD_FLAG_TRUCK_CLASS) {
            g_displayCfg.vehicleClass = rules::VEHICLE_TRUCK;
        } else {
            g_displayCfg.vehicleClass = rules::VEHICLE_CROSSOVER;
        }

        blelr2::populateTrackedAxlesFromBle(p, nowMs, g_axles[0], g_axles[1]);
        g_blackBox.pushSample(nowMs / 1000U, g_axles[0].telemetry);
        g_blackBox.pushSample(nowMs / 1000U, g_axles[1].telemetry);

        if (p.driverSeverity >= rules::SEV_YELLOW && p.driverSeverity > prevSev) {
            g_buzzerMuted = false; // Re-enable alert tone on escalated alarm
            forwardAlarmToCloud(p, nowMs);
        }
    } else if (p.role == blelr2::ROLE_TRAILER) {
        // Spec Section 17.5: only accept our own paired trailer ID (or auto-lock if none set yet)
        if (g_pairedTrailerId[0] != '\0' && std::strncmp(p.assetId, g_pairedTrailerId, 7) != 0) {
            return;
        }
        if (g_trailerSeen && p.seq == g_trailerLastSeq) return;
        const uint8_t prevSev = g_trailerSev;
        g_trailerSeen     = true;
        g_trailerLastRxMs = nowMs;
        g_trailerLastSeq  = p.seq;
        g_trailerRssi     = rx.rssi;
        g_trailerSev      = p.driverSeverity;
        g_trailerVin      = static_cast<float>(p.vinDeciV) * 0.1f;
        if (g_pairedTrailerId[0] == '\0' && p.assetId[0] != '\0') {
            std::snprintf(g_pairedTrailerId, sizeof(g_pairedTrailerId), "%.7s", p.assetId);
        }
        std::snprintf(g_trailerWheelCode, sizeof(g_trailerWheelCode), "%.5s", p.wheelCode);
        std::snprintf(g_trailerReason, sizeof(g_trailerReason), "%s", blelr2::decodeReasonCode(p.reasonCode));

        blelr2::populateTrackedAxlesFromBle(p, nowMs, g_axles[2], g_axles[3]);
        g_blackBox.pushSample(nowMs / 1000U, g_axles[2].telemetry);
        g_blackBox.pushSample(nowMs / 1000U, g_axles[3].telemetry);

        if (p.driverSeverity >= rules::SEV_YELLOW && p.driverSeverity > prevSev) {
            g_buzzerMuted = false;
            forwardAlarmToCloud(p, nowMs);
        }
    }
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

    rules::AlertSeverity sev = rules::SEV_GREEN;
    const char* code = "OK";
    if (trOnline && static_cast<rules::AlertSeverity>(g_tractorSev) > sev) {
        sev  = static_cast<rules::AlertSeverity>(g_tractorSev);
        code = g_tractorWheelCode;
    }
    if (tlOnline && static_cast<rules::AlertSeverity>(g_trailerSev) > sev) {
        sev  = static_cast<rules::AlertSeverity>(g_trailerSev);
        code = g_trailerWheelCode;
    }

    g_ind.driverSeverity   = sev;
    g_ind.buzzerOn         = (sev == rules::SEV_RED) && !g_buzzerMuted;
    g_ind.activeNodeCount  = active;
    g_ind.offlineNodeCount = offline;
    std::snprintf(g_ind.wheelCode, sizeof(g_ind.wheelCode), "%s", code);

    setBuzzer(g_ind.buzzerOn && ((nowMs % 600U) < 250U));
}

void printStatus() {
    Serial.printf("\n=== TechBIT cab_unit_v2 (%s) fw=%s ===\n", g_deviceId, kFirmwareVersion);
    Serial.printf("BLE_LR=%s(rx=%lu) TFT=%s(%s) Tractor=%s(%s %ddBm %.1fV) Trailer=%s(%s %ddBm %.1fV)\n",
                  g_ble.isReady() ? "SCAN" : "ERR",
                  static_cast<unsigned long>(g_ble.rxCount()),
                  g_display.isReady() ? "OK" : "ERR",
                  g_display.usingPsram() ? "PSRAM" : "BAND",
                  g_tractorId, g_axles[0].online ? "ONLINE" : "LOST",
                  static_cast<int>(g_tractorRssi), g_tractorVin,
                  g_pairedTrailerId[0] ? g_pairedTrailerId : "AUTO",
                  g_axles[2].online ? "ONLINE" : "LOST",
                  static_cast<int>(g_trailerRssi), g_trailerVin);
    Serial.printf("Severity=%u Wheel=%s Muted=%s\n",
                  static_cast<unsigned>(g_ind.driverSeverity),
                  g_ind.wheelCode,
                  g_buzzerMuted ? "YES" : "NO");
    Serial.println("CLI: status | trailer <ID|auto> | ack | disp | json | human\n");
}

void handleCli(const char* line) {
    if (std::strcmp(line, "status") == 0) {
        printStatus();
    } else if (std::strcmp(line, "json") == 0) {
        g_serialJson = true;
    } else if (std::strcmp(line, "human") == 0) {
        g_serialJson = false;
    } else if (std::strcmp(line, "ack") == 0) {
        g_buzzerMuted = true;
        Serial.println("[CAB2] Alarm acknowledged (buzzer muted).");
    } else if (std::strcmp(line, "disp") == 0) {
        g_selfTestEndMs = millis() + 3000U;
        g_lastDispMs    = 0U;
        Serial.println("[CAB2] Display self-test active 3s.");
    } else if (std::strncmp(line, "trailer ", 8) == 0) {
        if (std::strcmp(line + 8, "auto") == 0) {
            g_pairedTrailerId[0] = '\0';
        } else {
            std::snprintf(g_pairedTrailerId, sizeof(g_pairedTrailerId), "%.7s", line + 8);
        }
        saveTrailerFilterToNvs();
        Serial.printf("[CAB2] Trailer filter -> %s\n", g_pairedTrailerId[0] ? g_pairedTrailerId : "AUTO");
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
    g_ble.beginScanner();
#if TECHBIT_ENABLE_LTE
    g_lte.begin(PIN_LTE_RX, PIN_LTE_TX, PIN_LTE_PWRKEY, "https://api.techbit.ua/api/ingest");
#endif

    printStatus();
}

void loop() {
    const uint32_t nowMs = millis();
    pollCli();

    // 1. Drain incoming BLE 5.0 Long Range packets from tractor & trailer modules
    blelr2::ReceivedPacketV2 rx{};
    while (g_ble.pollReceived(rx)) {
        handleBlePacket(rx);
    }

    // 2. Short press on ack button silences buzzer ("почув")
    if (digitalRead(pins_v2::PIN_CAB_BTN_ACK) == LOW && (nowMs - g_lastBtnMs > 400U)) {
        g_lastBtnMs   = nowMs;
        g_buzzerMuted = true;
    }

    refreshIndicator(nowMs);

    // 3. Render 1.28" GC9A01 round cockpit screen @ 5 Hz (paginates Tractor T1+T2 & Trailer P1+P2)
    if (g_lastDispMs == 0U || (nowMs - g_lastDispMs >= 200U)) {
        g_lastDispMs = nowMs;
        g_display.renderDashboard(
            g_ind,
            g_displayCfg,
            g_axles,
            4,
            g_ble.rxCount(),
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
        Serial.printf("{\"type\":\"techbit_cab_v2\",\"n\":%lu,\"tMs\":%lu,\"fw\":\"%s\","
                      "\"deviceId\":\"%s\",\"severity\":\"%s\",\"wheelCode\":\"%s\","
                      "\"bleRx\":%lu,\"tractorOnline\":%s,\"tractorRssi\":%d,"
                      "\"trailerOnline\":%s,\"trailerRssi\":%d}\n",
                      static_cast<unsigned long>(++g_lineSeq),
                      static_cast<unsigned long>(nowMs),
                      kFirmwareVersion,
                      g_deviceId,
                      sev,
                      g_ind.wheelCode,
                      static_cast<unsigned long>(g_ble.rxCount()),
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
                                          g_tractorId, g_pairedTrailerId, tsUtc, sums, cnt, 1);
            g_lte.enqueuePayload(hbBuf);
        }
    }
    g_lte.service(nowMs);
#endif

    delay(5);
}
