#include <Arduino.h>
#include <Preferences.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

#include "Ads1118Driver.h"
#include "BlackBoxBuffer.h"
#include "BleLrRadioV2.h"
#include "Pcm1808DualI2s.h"
#include "RuleConfig.h"
#include "RuleEngine.h"
#include "SdMmcLoggerV2.h"
#include "VibrationDSP.h"
#include "ble_lr_protocol_v2.h"
#include "board_pins_v2.h"
#include "techbit_config.h"

// ============================================================================
// TechBIT main_module_v2 Firmware (rev A — 4 Wheels on 1 ESP32-S3 Frame Module)
// Matched 1:1 to `origin/scheme:kicad/main_module_v2`:
//   - Vibration   : 2x MCP6022 + 2x PCM1808 (synchronized dual I2S @ 32 kHz -> 10.67 kHz DSP)
//   - Temperature : 4x Type-K thermocouples + 2x ADS1118 (SPI Mode 1, polled BETWEEN I2S windows)
//   - Rules / ML  : Shared audited TechBitRules::RuleEngine (Auto-Baseline, kurtosis, HF, ΔT, silent)
//   - Storage     : SDMMC 1-bit microSD with Q101 MOSFET switch (GPIO47) + full ML CSV
//   - Telemetry   : Connectionless Bluetooth 5.0 Long Range (Coded PHY) -> cab_unit_v2
//                   (every 5 s in GREEN, immediately + every 1 s during YELLOW/RED)
//   - Power Guard : VIN_SENSE (GPIO1), PFAIL_N (GPIO7), KL15_N (GPIO21), USB-only I2S safety
// ============================================================================

using namespace techbit;

namespace {

Pcm1808DualI2s         g_i2s;
Ads1118Driver          g_ads;
dsp::VibrationDSP      g_dsp;
rules::RuleEngine      g_rules;
rules::BlackBoxBuffer  g_blackBox;
SdMmcLoggerV2          g_sd;
blelr2::BleLrRadioV2   g_ble;
Preferences            g_prefs;

uint32_t               g_moduleId24     = 0;
char                   g_deviceId[16]   = "M2_000000";
blelr2::ModuleRole     g_role           = blelr2::ROLE_TRACTOR;
char                   g_assetId[8]     = "TR_001";
uint32_t               g_bootId         = 0;
uint32_t               g_eventSeq       = 0;
uint16_t               g_bleSeq         = 0;
uint8_t                g_txSeq          = 0;
uint32_t               g_lineSeq        = 0;
bool                   g_serialJson     = true;
bool                   g_clockSet       = false;
uint32_t               g_clockBaseEpoch = 0;
uint32_t               g_clockBaseMs    = 0;

// Power supervision state
float                  g_vinV           = 0.0f;
bool                   g_usbOnly        = true;
bool                   g_seen24vTruck   = false; // Only arm PFAIL shutdown after 24V rail observed (allows 12V bench!)
bool                   g_pfailLatched   = false;
bool                   g_kl15On         = false;

// Per-second accumulators across all 4 wheels: [0]=1L, [1]=1R, [2]=2L, [3]=2R
float                  g_rmsSq[4]       = {};
float                  g_peakMax[4]     = {};
float                  g_crestMax[4]    = {1.0f, 1.0f, 1.0f, 1.0f};
float                  g_kurtSum[4]     = {};
float                  g_hfSum[4]       = {};
float                  g_lowSum[4]      = {};
float                  g_tonalSum[4]    = {};
uint16_t               g_domHz[4]       = {};
bool                   g_clip[4]        = {};
uint16_t               g_winCount       = 0;
FourWheelTempsV2       g_temps{};

uint32_t               g_lastEvalMs     = 0;
uint32_t               g_lastBleTxMs    = 0;
uint32_t               g_lastSdRetryMs  = 0;
uint32_t               g_lastLedMs      = 0;
bool                   g_ledOn          = false;
char                   g_cmdBuf[256];
size_t                 g_cmdLen         = 0;

// Sensitivity conversion: mV RMS at PCM1808 input -> mm/s vibration proxy (adjustable after bench calibration)
static constexpr float kMvToMmS         = 0.015f;
static constexpr uint32_t kBleNormalPeriodMs = 5000U; // Spec 17.5: 5 s normal
static constexpr uint32_t kBleAlarmPeriodMs  = 1000U; // Spec 17.5: immediate + 1 s on alarm

uint32_t currentUtcEpoch(uint32_t nowMs) {
    if (g_clockSet) {
        return g_clockBaseEpoch + (nowMs - g_clockBaseMs) / 1000U;
    }
    return nowMs / 1000U;
}

void deriveModuleId() {
    uint8_t mac[6] = {};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    g_moduleId24 = (static_cast<uint32_t>(mac[3]) << 16) |
                   (static_cast<uint32_t>(mac[4]) << 8) |
                   static_cast<uint32_t>(mac[5]);
    std::snprintf(g_deviceId, sizeof(g_deviceId), "M2_%06X", static_cast<unsigned>(g_moduleId24));
}

float sampleVinVolts() {
    // Average 4 ADC1 samples on GPIO1 (VIN_SENSE = Vin * 0.064)
    uint32_t mvSum = 0;
    for (int i = 0; i < 4; ++i) {
        mvSum += static_cast<uint32_t>(analogReadMilliVolts(pins_v2::PIN_VIN_SENSE));
    }
    const float adcV = (static_cast<float>(mvSum) * 0.25f) * 0.001f;
    return adcV / pins_v2::kVinDividerRatio;
}

void assignModuleAxleSlots() {
    const uint32_t axle1Id = (g_moduleId24 & 0xFFFFFEU) | 0U;
    const uint32_t axle2Id = (g_moduleId24 & 0xFFFFFEU) | 1U;
    if (g_role == blelr2::ROLE_TRAILER) {
        g_rules.setAssetIds("", g_assetId);
        g_rules.assignNodeSlot(axle1Id, rules::SLOT_TRAILER_A1, rules::SIDE_BOTH);
        g_rules.assignNodeSlot(axle2Id, rules::SLOT_TRAILER_A2, rules::SIDE_BOTH);
    } else {
        g_rules.setAssetIds(g_assetId, "");
        g_rules.assignNodeSlot(axle1Id, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
        g_rules.assignNodeSlot(axle2Id, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);
    }
}

void loadStateFromNvs() {
    g_prefs.begin("tb_m2", false);
    g_role = (g_prefs.getUChar("role", 0) == 1) ? blelr2::ROLE_TRAILER : blelr2::ROLE_TRACTOR;
    String asset = g_prefs.getString("asset", g_role == blelr2::ROLE_TRAILER ? "TL_001" : "TR_001");
    std::snprintf(g_assetId, sizeof(g_assetId), "%.7s", asset.c_str());

    rules::RuleConfig& cfg = g_rules.config();
    cfg.vehicleClass        = (g_prefs.getUChar("veh_cls", static_cast<uint8_t>(cfg.vehicleClass)) == 1)
                                  ? rules::VEHICLE_TRUCK
                                  : rules::VEHICLE_CROSSOVER;
    cfg.tempWarnC           = g_prefs.getFloat("t_warn", cfg.tempWarnC);
    cfg.tempCritC           = g_prefs.getFloat("t_crit", cfg.tempCritC);
    cfg.axleTempDeltaWarnC  = g_prefs.getFloat("dt_warn", cfg.axleTempDeltaWarnC);
    cfg.axleTempDeltaCritC  = g_prefs.getFloat("dt_crit", cfg.axleTempDeltaCritC);
    cfg.vibWarnRmsMmS       = g_prefs.getFloat("v_warn", cfg.vibWarnRmsMmS);
    cfg.vibCritRmsMmS       = g_prefs.getFloat("v_crit", cfg.vibCritRmsMmS);
    cfg.vibDeltaRatioWarn   = g_prefs.getFloat("v_rat", cfg.vibDeltaRatioWarn);
    cfg.shadowVibRatio      = g_prefs.getFloat("s_rat", cfg.shadowVibRatio);
    cfg.kurtosisWarn        = g_prefs.getFloat("kurt", cfg.kurtosisWarn);
    cfg.hfEnergyWarn        = g_prefs.getFloat("hf_en", cfg.hfEnergyWarn);
    cfg.zScoreWarn          = g_prefs.getFloat("z_warn", cfg.zScoreWarn);
    cfg.zScoreCrit          = g_prefs.getFloat("z_crit", cfg.zScoreCrit);
    cfg.baselineMinSamples  = g_prefs.getUInt("bl_min", cfg.baselineMinSamples);
    cfg.autoBaselineEnabled = g_prefs.getBool("auto_bl", cfg.autoBaselineEnabled);
    cfg.yellowConfirmMs     = g_prefs.getUInt("y_ms", cfg.yellowConfirmMs);
    cfg.shadowModeEnabled   = g_prefs.getBool("shadow", cfg.shadowModeEnabled);
    cfg.configVersion       = g_prefs.getUInt("cfg_ver", 1);

    g_bootId = g_prefs.getUInt("boot_n", 0) + 1U;
    g_prefs.putUInt("boot_n", g_bootId);
    g_prefs.end();

    assignModuleAxleSlots();
}

void saveConfigToNvs() {
    const rules::RuleConfig& cfg = g_rules.config();
    g_prefs.begin("tb_m2", false);
    g_prefs.putUChar("role", static_cast<uint8_t>(g_role));
    g_prefs.putString("asset", g_assetId);
    g_prefs.putUChar("veh_cls", static_cast<uint8_t>(cfg.vehicleClass));
    g_prefs.putFloat("t_warn", cfg.tempWarnC);
    g_prefs.putFloat("t_crit", cfg.tempCritC);
    g_prefs.putFloat("dt_warn", cfg.axleTempDeltaWarnC);
    g_prefs.putFloat("dt_crit", cfg.axleTempDeltaCritC);
    g_prefs.putFloat("v_warn", cfg.vibWarnRmsMmS);
    g_prefs.putFloat("v_crit", cfg.vibCritRmsMmS);
    g_prefs.putFloat("v_rat", cfg.vibDeltaRatioWarn);
    g_prefs.putFloat("s_rat", cfg.shadowVibRatio);
    g_prefs.putFloat("kurt", cfg.kurtosisWarn);
    g_prefs.putFloat("hf_en", cfg.hfEnergyWarn);
    g_prefs.putFloat("z_warn", cfg.zScoreWarn);
    g_prefs.putFloat("z_crit", cfg.zScoreCrit);
    g_prefs.putUInt("bl_min", cfg.baselineMinSamples);
    g_prefs.putBool("auto_bl", cfg.autoBaselineEnabled);
    g_prefs.putUInt("y_ms", cfg.yellowConfirmMs);
    g_prefs.putBool("shadow", cfg.shadowModeEnabled);
    g_prefs.putUInt("cfg_ver", cfg.configVersion);
    g_prefs.end();
}

void resetAccumulators() {
    for (int c = 0; c < 4; ++c) {
        g_rmsSq[c]    = 0.0f;
        g_peakMax[c]  = 0.0f;
        g_crestMax[c] = 1.0f;
        g_kurtSum[c]  = 0.0f;
        g_hfSum[c]    = 0.0f;
        g_lowSum[c]   = 0.0f;
        g_tonalSum[c] = 0.0f;
        g_domHz[c]    = 0;
        g_clip[c]     = false;
    }
    g_winCount = 0;
}

can2::AxleTelemetry buildAxleTelemetry(uint8_t axleIdx, float invN) {
    // axleIdx 0 -> wheels 0 (1L) & 1 (1R); axleIdx 1 -> wheels 2 (2L) & 3 (2R)
    const int l = axleIdx * 2;
    const int r = axleIdx * 2 + 1;

    can2::AxleTelemetry t{};
    t.nodeId = (g_moduleId24 & 0xFFFFFEU) | (axleIdx & 1U);
    t.tempLeftC  = g_temps.tempC[l];
    t.tempRightC = g_temps.tempC[r];

    if (g_winCount > 0U && !g_usbOnly) {
        t.vibRmsLeft     = std::sqrt(g_rmsSq[l] * invN);
        t.vibRmsRight    = std::sqrt(g_rmsSq[r] * invN);
        t.vibPeakLeft    = g_peakMax[l];
        t.vibPeakRight   = g_peakMax[r];
        t.crestLeft      = g_crestMax[l];
        t.crestRight     = g_crestMax[r];
        t.domFreqLeftHz  = g_domHz[l];
        t.domFreqRightHz = g_domHz[r];
        t.kurtosisLeft   = g_kurtSum[l] * invN;
        t.kurtosisRight  = g_kurtSum[r] * invN;
        t.hfEnergyLeft   = g_hfSum[l] * invN;
        t.hfEnergyRight  = g_hfSum[r] * invN;
        t.bandLowLeft    = g_lowSum[l] * invN;
        t.bandLowRight   = g_lowSum[r] * invN;
        t.tonalityLeft   = g_tonalSum[l] * invN;
        t.tonalityRight  = g_tonalSum[r] * invN;
    } else {
        t.crestLeft = t.crestRight = 1.0f;
        t.kurtosisLeft = t.kurtosisRight = 3.0f;
    }
    t.seq = g_txSeq;

    uint8_t flags = 0;
    if (!g_temps.openCircuit[l]) flags |= can2::FLAG_LEFT_OK; else flags |= can2::FLAG_LEFT_OPEN;
    if (!g_temps.openCircuit[r]) flags |= can2::FLAG_RIGHT_OK; else flags |= can2::FLAG_RIGHT_OPEN;
    if (g_clip[l]) flags |= can2::FLAG_LEFT_CLIP;
    if (g_clip[r]) flags |= can2::FLAG_RIGHT_CLIP;
    t.statusFlags = flags;
    return t;
}

blelr2::TelemetryPacketV2 buildBlePacket(uint32_t nowMs) {
    blelr2::TelemetryPacketV2 pkt{};
    pkt.role           = static_cast<uint8_t>(g_role);
    pkt.moduleId24     = g_moduleId24;
    std::snprintf(pkt.assetId, sizeof(pkt.assetId), "%s", g_assetId);
    pkt.seq            = ++g_bleSeq;
    pkt.driverSeverity = static_cast<uint8_t>(g_rules.indicator().driverSeverity);
    std::snprintf(pkt.wheelCode, sizeof(pkt.wheelCode), "%.5s", g_rules.indicator().wheelCode);

    const float clampedVin = std::max(0.0f, std::min(25.5f, g_vinV));
    pkt.vinDeciV   = static_cast<uint8_t>(clampedVin * 10.0f + 0.5f);
    pkt.uptimeSec  = nowMs / 1000U;

    uint8_t mFlags = 0;
    if (g_sd.isMounted()) mFlags |= blelr2::MOD_FLAG_SD_MOUNTED;
    if (g_pfailLatched)   mFlags |= blelr2::MOD_FLAG_PFAIL;
    if (g_usbOnly)        mFlags |= blelr2::MOD_FLAG_USB_ONLY;
    if (g_kl15On)         mFlags |= blelr2::MOD_FLAG_KL15_ON;
    if (g_rules.config().vehicleClass == rules::VEHICLE_TRUCK) mFlags |= blelr2::MOD_FLAG_TRUCK_CLASS;
    pkt.moduleFlags = mFlags;

    // Locate tracked Axle 1 & Axle 2 nodes
    const uint32_t id1 = (g_moduleId24 & 0xFFFFFEU) | 0U;
    const uint32_t id2 = (g_moduleId24 & 0xFFFFFEU) | 1U;
    const rules::TrackedAxleNode* nodes = g_rules.nodes();
    const rules::TrackedAxleNode* ax1 = nullptr;
    const rules::TrackedAxleNode* ax2 = nullptr;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (!nodes[i].used) continue;
        if (nodes[i].telemetry.nodeId == id1) ax1 = &nodes[i];
        if (nodes[i].telemetry.nodeId == id2) ax2 = &nodes[i];
    }

    auto packWheel = [&](const rules::TrackedAxleNode* ax, bool right, blelr2::WheelCompactV2& w) {
        if (!ax) return;
        const auto& t = ax->telemetry;
        const auto& b = right ? ax->baseRight : ax->baseLeft;
        const float tc   = right ? t.tempRightC : t.tempLeftC;
        const float rms  = right ? t.vibRmsRight : t.vibRmsLeft;
        const float kurt = right ? t.kurtosisRight : t.kurtosisLeft;
        const float hf   = right ? t.hfEnergyRight : t.hfEnergyLeft;

        w.tempDeciC  = static_cast<int16_t>(std::max(-550.0f, std::min(6500.0f, tc * 10.0f)));
        w.vibRmsX100 = static_cast<uint16_t>(std::max(0.0f, std::min(65000.0f, rms * 100.0f)));
        w.kurtX10    = static_cast<uint8_t>(std::max(0.0f, std::min(255.0f, kurt * 10.0f)));
        w.hfPct      = static_cast<uint8_t>(std::max(0.0f, std::min(100.0f, hf * 100.0f)));
        w.domFreqHz  = right ? t.domFreqRightHz : t.domFreqLeftHz;

        uint8_t wf = 0;
        const uint8_t okBit   = right ? can2::FLAG_RIGHT_OK : can2::FLAG_LEFT_OK;
        const uint8_t openBit = right ? can2::FLAG_RIGHT_OPEN : can2::FLAG_LEFT_OPEN;
        const uint8_t clipBit = right ? can2::FLAG_RIGHT_CLIP : can2::FLAG_LEFT_CLIP;
        if (t.statusFlags & okBit)   wf |= blelr2::WHL_FLAG_TEMP_OK;
        if (t.statusFlags & openBit) wf |= blelr2::WHL_FLAG_TEMP_OPEN;
        if (t.statusFlags & clipBit) wf |= blelr2::WHL_FLAG_VIB_CLIP;
        if (b.moving)                wf |= blelr2::WHL_FLAG_MOVING;
        if (b.silent)                wf |= blelr2::WHL_FLAG_SILENT;
        if (b.ready)                 wf |= blelr2::WHL_FLAG_BASE_READY;
        if ((ax->yellowLatched || ax->redLatched) && (ax->rightIsHotSide == right)) {
            wf |= blelr2::WHL_FLAG_ALARM_HOT;
        }
        w.wheelFlags = wf;
    };

    packWheel(ax1, false, pkt.wheels[0]);
    packWheel(ax1, true,  pkt.wheels[1]);
    packWheel(ax2, false, pkt.wheels[2]);
    packWheel(ax2, true,  pkt.wheels[3]);

    // Reason code from the alarming axle (or Axle 1 if normal)
    const rules::TrackedAxleNode* reasonSrc = ax1;
    if (ax2 && (ax2->redLatched || (ax2->yellowLatched && (!ax1 || !ax1->redLatched)))) {
        reasonSrc = ax2;
    }
    pkt.reasonCode = static_cast<uint8_t>(
        blelr2::encodeReasonCode(reasonSrc ? reasonSrc->lastReason : "NORMAL"));

    blelr2::finalizePacket(pkt);
    return pkt;
}

void saveBlackBoxEvent(const rules::BurstTriggerEvent& trig, uint32_t nowMs) {
    const uint32_t utcSec = currentUtcEpoch(nowMs);
    char tsUtc[24];
    char uuid[40];
    rules::BlackBoxBuffer::formatIsoUtc(utcSec, tsUtc);
    ++g_eventSeq;
    rules::BlackBoxBuffer::makeEventUuid(utcSec, trig.triggerNodeId, (g_bootId << 16) ^ g_eventSeq, uuid);

    can2::AxleTelemetry sums[kMaxTrackedNodes];
    const uint8_t cnt = g_rules.collectSummaries(sums, kMaxTrackedNodes);
    const char* sevStr = (trig.severity == rules::SEV_RED)
                             ? "RED"
                             : (trig.severity == rules::SEV_SHADOW ? "SHADOW" : "YELLOW");

    static char jsonBuf[2400];
    g_blackBox.buildAnomalyBurstJson(
        jsonBuf, sizeof(jsonBuf), g_deviceId,
        g_role == blelr2::ROLE_TRACTOR ? g_assetId : "",
        g_role == blelr2::ROLE_TRAILER ? g_assetId : "",
        tsUtc, uuid, sevStr, trig.triggerNodeId, trig.reason, sums, cnt);

    g_sd.saveAnomalyBurst(g_eventSeq, trig.wheelCode, sevStr, jsonBuf);
    Serial.printf("\n[M2 BLACK BOX] %s Wheel=%s Reason=%s UTC=%s\n%s\n",
                  sevStr, trig.wheelCode, trig.reason, tsUtc, jsonBuf);
}

void publishSerialJson(uint32_t nowMs) {
    const auto& ind = g_rules.indicator();
    const char* sev = (ind.driverSeverity == rules::SEV_RED)
                          ? "RED"
                          : (ind.driverSeverity == rules::SEV_YELLOW ? "YELLOW" : "GREEN");
    const auto* nodes = g_rules.nodes();
    static char buf[900];
    size_t pos = static_cast<size_t>(std::snprintf(
        buf, sizeof(buf),
        "{\"type\":\"techbit_main_v2\",\"n\":%lu,\"boot\":%lu,\"tMs\":%lu,\"fw\":\"%s\","
        "\"deviceId\":\"%s\",\"role\":\"%s\",\"asset\":\"%s\",\"vin\":%.1f,\"usbOnly\":%s,"
        "\"pfail\":%s,\"kl15\":%s,\"cjcL\":%.1f,\"cjcR\":%.1f,\"sd\":%s,\"bleTx\":%lu,"
        "\"severity\":\"%s\",\"wheelCode\":\"%s\",\"axles\":[",
        static_cast<unsigned long>(++g_lineSeq),
        static_cast<unsigned long>(g_bootId),
        static_cast<unsigned long>(nowMs),
        kFirmwareVersion,
        g_deviceId,
        g_role == blelr2::ROLE_TRAILER ? "trailer" : "tractor",
        g_assetId,
        g_vinV,
        g_usbOnly ? "true" : "false",
        g_pfailLatched ? "true" : "false",
        g_kl15On ? "true" : "false",
        g_temps.cjcLeftC,
        g_temps.cjcRightC,
        g_sd.isMounted() ? "true" : "false",
        static_cast<unsigned long>(g_ble.txCount()),
        sev,
        ind.wheelCode));

    bool first = true;
    for (uint8_t i = 0; i < kMaxTrackedNodes && pos + 220 < sizeof(buf); ++i) {
        if (!nodes[i].used) continue;
        const auto& t = nodes[i].telemetry;
        pos += static_cast<size_t>(std::snprintf(
            buf + pos, sizeof(buf) - pos,
            "%s{\"slot\":%u,\"tL\":%.1f,\"tR\":%.1f,\"vL\":%.2f,\"vR\":%.2f,"
            "\"kL\":%.2f,\"kR\":%.2f,\"hfL\":%.2f,\"hfR\":%.2f,\"zL\":%.2f,\"zR\":%.2f,"
            "\"flags\":%u,\"reason\":\"%s\"}",
            first ? "" : ",",
            static_cast<unsigned>(nodes[i].slot),
            t.tempLeftC, t.tempRightC, t.vibRmsLeft, t.vibRmsRight,
            t.kurtosisLeft, t.kurtosisRight, t.hfEnergyLeft, t.hfEnergyRight,
            nodes[i].baseLeft.lastZScore, nodes[i].baseRight.lastZScore,
            static_cast<unsigned>(t.statusFlags),
            nodes[i].lastReason[0] ? nodes[i].lastReason : "NORMAL"));
        first = false;
    }
    std::snprintf(buf + pos, sizeof(buf) - pos, "]}");
    Serial.println(buf);
}

void printStatus() {
    const auto& cfg = g_rules.config();
    Serial.printf("\n=== TechBIT main_module_v2 (%s) fw=%s ===\n", g_deviceId, kFirmwareVersion);
    Serial.printf("Role=%s Asset=%s Class=%s Boot=%lu Vin=%.1fV USB=%s KL15=%s PFAIL=%s\n",
                  g_role == blelr2::ROLE_TRAILER ? "TRAILER" : "TRACTOR",
                  g_assetId,
                  cfg.vehicleClass == rules::VEHICLE_TRUCK ? "TRUCK" : "CROSSOVER",
                  static_cast<unsigned long>(g_bootId),
                  g_vinV,
                  g_usbOnly ? "YES" : "NO",
                  g_kl15On ? "ON" : "OFF",
                  g_pfailLatched ? "ACTIVE" : "OK");
    Serial.printf("ADS1118 L=%s(CJC=%.1fC) R=%s(CJC=%.1fC) | PCM1808=%s | SD=%s(%lu/%luMB) | BLE_LR=%s(tx=%lu)\n",
                  g_temps.chipLeftOk ? "OK" : "ABSENT", g_temps.cjcLeftC,
                  g_temps.chipRightOk ? "OK" : "ABSENT", g_temps.cjcRightC,
                  g_i2s.isRunning() ? "RUN" : "STOP(USB)",
                  g_sd.isMounted() ? "OK" : "ABSENT",
                  static_cast<unsigned long>(g_sd.usedMb()),
                  static_cast<unsigned long>(g_sd.totalMb()),
                  g_ble.isReady() ? "OK" : "OFF",
                  static_cast<unsigned long>(g_ble.txCount()));
    Serial.printf("Wheels: 1L=%.1fC(%s) 1R=%.1fC(%s) 2L=%.1fC(%s) 2R=%.1fC(%s)\n",
                  g_temps.tempC[0], g_temps.openCircuit[0] ? "OPEN" : "OK",
                  g_temps.tempC[1], g_temps.openCircuit[1] ? "OPEN" : "OK",
                  g_temps.tempC[2], g_temps.openCircuit[2] ? "OPEN" : "OK",
                  g_temps.tempC[3], g_temps.openCircuit[3] ? "OPEN" : "OK");
    Serial.println("CLI: status | role tractor|trailer | asset <ID> | vehicle crossover|truck | cfg <json> | relearn | diag | sd | time <epoch> | json | human\n");
}

void handleCli(const char* line) {
    if (std::strcmp(line, "status") == 0) {
        printStatus();
    } else if (std::strcmp(line, "json") == 0) {
        g_serialJson = true;
    } else if (std::strcmp(line, "human") == 0) {
        g_serialJson = false;
    } else if (std::strcmp(line, "role tractor") == 0) {
        g_role = blelr2::ROLE_TRACTOR;
        assignModuleAxleSlots();
        saveConfigToNvs();
        Serial.println("[M2] Role -> TRACTOR");
    } else if (std::strcmp(line, "role trailer") == 0) {
        g_role = blelr2::ROLE_TRAILER;
        assignModuleAxleSlots();
        saveConfigToNvs();
        Serial.println("[M2] Role -> TRAILER");
    } else if (std::strncmp(line, "asset ", 6) == 0) {
        std::snprintf(g_assetId, sizeof(g_assetId), "%.7s", line + 6);
        assignModuleAxleSlots();
        saveConfigToNvs();
        Serial.printf("[M2] Asset ID -> %s\n", g_assetId);
    } else if (std::strcmp(line, "vehicle crossover") == 0) {
        g_rules.config().vehicleClass = rules::VEHICLE_CROSSOVER;
        g_rules.resetBaselines();
        saveConfigToNvs();
        Serial.println("[M2] Vehicle class -> CROSSOVER");
    } else if (std::strcmp(line, "vehicle truck") == 0) {
        g_rules.config().vehicleClass = rules::VEHICLE_TRUCK;
        g_rules.resetBaselines();
        saveConfigToNvs();
        Serial.println("[M2] Vehicle class -> TRUCK");
    } else if (std::strcmp(line, "relearn") == 0) {
        g_rules.resetBaselines();
        Serial.println("[M2] Auto-Baseline reset.");
    } else if (std::strncmp(line, "cfg ", 4) == 0) {
        if (rules::applyJsonConfigUpdate(line + 4, g_rules.config())) {
            saveConfigToNvs();
            Serial.printf("[M2] Config updated to v%lu\n",
                          static_cast<unsigned long>(g_rules.config().configVersion));
        }
    } else if (std::strncmp(line, "time ", 5) == 0) {
        const uint32_t epoch = static_cast<uint32_t>(std::strtoul(line + 5, nullptr, 10));
        if (epoch >= 1700000000UL) {
            g_clockSet       = true;
            g_clockBaseEpoch = epoch;
            g_clockBaseMs    = millis();
            Serial.printf("[M2] UTC epoch set -> %lu\n", static_cast<unsigned long>(epoch));
        }
    } else if (std::strcmp(line, "diag") == 0) {
        if (g_usbOnly || !g_i2s.isRunning()) {
            Serial.println("[M2 DIAG] Cannot run DIAG_1K on USB-only power (5V_MOD off).");
        } else {
            float tones[4] = {};
            if (g_i2s.runDiag1kCheck(tones)) {
                Serial.printf("[M2 DIAG_1K] 1L=%.1fmV 1R=%.1fmV 2L=%.1fmV 2R=%.1fmV (expect ~33mV if cable intact)\n",
                              tones[0], tones[1], tones[2], tones[3]);
            } else {
                Serial.println("[M2 DIAG_1K] Capture failed.");
            }
        }
    } else if (std::strcmp(line, "sd") == 0) {
        if (!g_sd.isMounted()) g_sd.remount();
        else g_sd.refreshUsageStats();
        Serial.printf("[M2 SD] mounted=%s %lu/%luMB rows=%lu events=%lu\n",
                      g_sd.isMounted() ? "true" : "false",
                      static_cast<unsigned long>(g_sd.usedMb()),
                      static_cast<unsigned long>(g_sd.totalMb()),
                      static_cast<unsigned long>(g_sd.loggedRows()),
                      static_cast<unsigned long>(g_sd.savedEvents()));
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

void checkPowerSupervision(uint32_t nowMs) {
    g_vinV   = sampleVinVolts();
    g_kl15On = (digitalRead(pins_v2::PIN_KL15_N) == LOW);
    const bool pfailPinActive = (digitalRead(pins_v2::PIN_PFAIL_N) == LOW);

    if (g_vinV >= pins_v2::kVinTruck24vMinV) {
        g_seen24vTruck = true;
    }

    // Spec Section 19: when running on USB-only, 5V_MOD is unpowered -> keep PCM1808 clocks strictly LOW!
    const bool nowUsbOnly = (g_vinV < pins_v2::kVinUsbOnlyMaxV);
    if (nowUsbOnly && !g_usbOnly) {
        g_i2s.stopAndGroundClocks();
    } else if (!nowUsbOnly && g_usbOnly) {
        g_i2s.begin();
    }
    g_usbOnly = nowUsbOnly;

    // Spec Section 19: PFAIL triggers below 15.2 V. Ignore steady PFAIL on 12 V bench unless 24 V rail was active.
    if (g_seen24vTruck && pfailPinActive && !g_pfailLatched) {
        g_pfailLatched = true;
        // Immediately cut BLE radio + I2S clocks to preserve the ~20 mJ capacitor reserve for SD flush!
        g_ble.stopRadio();
        g_i2s.stopAndGroundClocks();
        g_sd.logSystemEvent(nowMs, "PFAIL_POWER_LOSS");
        g_sd.powerOffCard();
    } else if (g_pfailLatched && !pfailPinActive && g_vinV >= pins_v2::kVinTruck24vMinV) {
        // Voltage recovered (e.g. engine crank dip) -> resume cleanly!
        g_pfailLatched = false;
        g_sd.begin(g_bootId);
        g_sd.logSystemEvent(nowMs, "PFAIL_RECOVERED");
        g_ble.beginBroadcaster();
        g_i2s.begin();
    }
}

} // namespace

void setup() {
    pinMode(pins_v2::PIN_LED_STAT, OUTPUT);
    digitalWrite(pins_v2::PIN_LED_STAT, HIGH);
    pinMode(pins_v2::PIN_PFAIL_N, INPUT_PULLUP);
    pinMode(pins_v2::PIN_KL15_N, INPUT_PULLUP);
    pinMode(pins_v2::PIN_BTN_BOOT, INPUT_PULLUP);
    analogReadResolution(12);

    // Keep PCM1808 I2S clocks safely grounded until VIN_SENSE proves 5V_MOD is live
    g_i2s.stopAndGroundClocks();

    Serial.setTxBufferSize(4096);
    Serial.begin(115200);
    delay(350);

    deriveModuleId();
    g_dsp.begin(Pcm1808DualI2s::kEffSampleRateHz, 1.0f);
    g_rules.init();
    loadStateFromNvs();
    g_blackBox.reset();

    g_ads.begin();
    g_sd.begin(g_bootId);
    g_ble.beginBroadcaster();

    // Check supply rail and start dual PCM1808 only if external 9-36 V supply is present
    g_vinV    = sampleVinVolts();
    g_usbOnly = (g_vinV < pins_v2::kVinUsbOnlyMaxV);
    if (g_vinV >= pins_v2::kVinTruck24vMinV) g_seen24vTruck = true;
    if (!g_usbOnly) {
        g_i2s.begin();
    }

    char bootMsg[96];
    std::snprintf(bootMsg, sizeof(bootMsg), "BOOT_V2 id=%s fw=%s vin=%.1fV usb=%u ble=%s",
                  g_deviceId, kFirmwareVersion, g_vinV, g_usbOnly ? 1U : 0U,
                  g_ble.isReady() ? "OK" : "ERR");
    g_sd.logSystemEvent(millis(), bootMsg);

    printStatus();
}

void loop() {
    const uint32_t nowMs = millis();
    pollCli();
    checkPowerSupervision(nowMs);

    if (g_pfailLatched) {
        digitalWrite(pins_v2::PIN_LED_STAT, LOW);
        delay(20);
        return;
    }

    // 1. Capture synchronized 4-wheel vibration windows via dual PCM1808 (~24 ms per frame)
    if (!g_usbOnly && g_i2s.isRunning()) {
        static float frameMv[4][dsp::kDspFftSize];
        bool clipped[4] = {};
        if (g_i2s.captureFourWheelFrame(frameMv, clipped)) {
            for (int c = 0; c < 4; ++c) {
                const dsp::VibrationFeatures f = g_dsp.processCenteredMv(frameMv[c], clipped[c]);
                const float rmsMmS  = f.rmsMv * kMvToMmS;
                const float peakMmS = f.peakMv * kMvToMmS;

                g_rmsSq[c] += rmsMmS * rmsMmS;
                if (peakMmS > g_peakMax[c]) g_peakMax[c] = peakMmS;
                if (f.crestFactor > g_crestMax[c]) g_crestMax[c] = f.crestFactor;
                g_kurtSum[c]  += f.kurtosis;
                g_hfSum[c]    += (f.bandMidRatio + f.bandHighRatio);
                g_lowSum[c]   += f.bandLowRatio;
                g_tonalSum[c] += f.tonalityRatio;
                g_domHz[c]     = static_cast<uint16_t>(f.dominantFreqHz + 0.5f);
                g_clip[c]      = g_clip[c] || f.surgeClipping;
            }
            ++g_winCount;
        }
    }

    // 2. Once per second: poll ADS1118 BETWEEN vibration windows -> RuleEngine -> SD -> BLE LR
    if (nowMs - g_lastEvalMs >= 1000U) {
        g_lastEvalMs = nowMs;

        // Spec Section 19: Poll ADS1118 strictly between vibration capture windows (SCK crosses AFE)
        g_ads.readAllWheels(g_temps);

        const float invN = (g_winCount > 0U) ? (1.0f / static_cast<float>(g_winCount)) : 1.0f;
        const bool isTrailer = (g_role == blelr2::ROLE_TRAILER);
        const can2::AxleTelemetry ax1 = buildAxleTelemetry(0U, invN);
        const can2::AxleTelemetry ax2 = buildAxleTelemetry(1U, invN);
        ++g_txSeq;
        resetAccumulators();

        g_rules.onAxleTelemetry(ax1, isTrailer, nowMs);
        g_rules.onAxleTelemetry(ax2, isTrailer, nowMs);

        const uint32_t utcSec = currentUtcEpoch(nowMs);
        g_blackBox.pushSample(utcSec, ax1);
        g_blackBox.pushSample(utcSec, ax2);

        const rules::BurstTriggerEvent trig = g_rules.update(nowMs);
        if (trig.triggered) {
            saveBlackBoxEvent(trig, nowMs);
        }

        // Write full ML-ready CSV snapshot to microSD
        char tsUtc[24];
        rules::BlackBoxBuffer::formatIsoUtc(utcSec, tsUtc);
        g_sd.logTelemetrySnapshot(tsUtc, nowMs, g_vinV, g_temps.cjcLeftC, g_temps.cjcRightC,
                                  g_rules.indicator(), g_rules.nodes(), kMaxTrackedNodes);

        // Spec Section 17.5: Broadcast over BLE Long Range every 5 s normal, immediately + 1 s on alarm!
        const bool inAlarm = (g_rules.indicator().driverSeverity >= rules::SEV_YELLOW);
        const uint32_t blePeriod = inAlarm ? kBleAlarmPeriodMs : kBleNormalPeriodMs;
        if (g_ble.isReady() &&
            (trig.triggered || g_lastBleTxMs == 0U || (nowMs - g_lastBleTxMs >= blePeriod))) {
            g_lastBleTxMs = nowMs;
            const blelr2::TelemetryPacketV2 pkt = buildBlePacket(nowMs);
            g_ble.broadcastPacket(pkt, inAlarm ? 6U : 4U);
        }

        if (g_serialJson) {
            publishSerialJson(nowMs);
        }

        if (!g_sd.isMounted() && (nowMs - g_lastSdRetryMs >= 30000U)) {
            g_lastSdRetryMs = nowMs;
            if (g_sd.remount()) {
                g_sd.logSystemEvent(nowMs, "SD_REMOUNTED");
            }
        }
    }

    // 3. Status LED heartbeat (fast blink on alarm, slow steady pulse on GREEN)
    const uint32_t blinkPeriod = (g_rules.indicator().driverSeverity >= rules::SEV_YELLOW) ? 200U : 1000U;
    if (nowMs - g_lastLedMs >= blinkPeriod) {
        g_lastLedMs = nowMs;
        g_ledOn = !g_ledOn;
        digitalWrite(pins_v2::PIN_LED_STAT, g_ledOn ? HIGH : LOW);
    }

    delay(5);
}
