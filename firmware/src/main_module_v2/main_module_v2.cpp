#include <Arduino.h>
#include <Preferences.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

#include "Ads1118Driver.h"
#include "AesCcm128.h"
#include "BlackBoxBuffer.h"
#include "BleLrRadioV2.h"
#include "Pcm1808DualI2s.h"
#include "RuleConfig.h"
#include "RuleEngine.h"
#include "SdMmcLoggerV2.h"
#include "VibrationDSP.h"
#include "ble_lr_protocol_v2.h"
#include "board_pins_v2.h"
#include "cli_lock.h"
#include "techbit_config.h"

// ============================================================================
// TechBIT main_module_v2 Firmware (rev A — 4 Wheels on 1 ESP32-S3 Frame Module)
// Matched 1:1 to `hardware/v2/kicad/main_module_v2`:
//   - Vibration   : 2x MCP6022 + 2x PCM1808 (synchronized dual I2S @ 32 kHz -> 10.67 kHz DSP)
//   - Temperature : 4x Type-K thermocouples + 2x ADS1118 (SPI Mode 1, polled BETWEEN I2S windows)
//   - Rules / ML  : Shared audited TechBitRules::RuleEngine (Auto-Baseline, kurtosis, HF, dT, silent)
//   - Storage     : SDMMC 1-bit microSD with Q101 MOSFET switch (GPIO47) + full ML CSV
//   - Telemetry   : Bidirectional BLE 5.0 Long Range (Coded PHY, Protocol v3, AES-128-CCM):
//                   - TX `ModulePacketV3` (90 B, alarmId, axle layout, 4 wheels) every 5 s / 1 s alarm
//                   - RX `CabPacketV3` (46 B, UTC clock from any fleet cab; speed + ACK from own cab)
//   - Power Guard : VIN_SENSE (GPIO1), PFAIL_N (GPIO7), KL15_N (GPIO21), USB-only I2S safety
// ============================================================================

using namespace techbit;

static_assert(!kDefaultVehicleIsCrossover, "main_module_v2 must default to truck thresholds");

namespace {

Pcm1808DualI2s         g_i2s;
Ads1118Driver          g_ads;
dsp::VibrationDSP      g_dsp;
rules::RuleEngine      g_rules;
rules::BlackBoxBuffer  g_blackBox;
SdMmcLoggerV2          g_sd;
blelr2::BleLrRadioV2   g_ble;
blelr2::ReplayGuardV3  g_replayGuard;
Preferences            g_prefs;

uint32_t               g_moduleId24     = 0;
char                   g_deviceId[16]   = "M2_000000";
blelr2::ModuleRole     g_role           = blelr2::ROLE_TRACTOR;
char                   g_assetId[8]     = "TR_001";
uint8_t                g_axleTotalCount = 2; // Tractor default: 2 axles (1, 2); Trailer default: 3 axles (1, 3)
uint8_t                g_axle1Num       = 1;
uint8_t                g_axle2Num       = 2;

uint32_t               g_bootId         = 0;
uint32_t               g_eventSeq       = 0;
uint32_t               g_bleSeq         = 0;
uint8_t                g_txSeq          = 0;
uint32_t               g_lineSeq        = 0;
bool                   g_serialJson     = true;

// Fleet AES-128-CCM key (write-only via CLI / provisioning, never printed in cleartext)
uint8_t                g_fleetKey[crypto::kKeyLen] = {};
bool                   g_fleetKeySet               = false;

// Monotonic per-alarm ID tracking (0 = GREEN)
uint16_t               g_nextAlarmId    = 0;
uint16_t               g_activeAlarmId  = 0;
uint8_t                g_prevAlarmSev   = rules::SEV_GREEN;
char                   g_prevAlarmWheel[8] = "OK";

// Clock & CAB link state (synced from authenticated CabPacketV3)
blelr2::CabClockGuard  g_clock;
bool                   g_clockFromCab    = false;
bool                   g_ownCabTimeOk    = false; // Our own cab sent satellite time and we agreed with it...
uint32_t               g_ownCabTimeMs    = 0;     // ...at this moment
uint32_t               g_clockSavedUtc   = 0;     // Written to NVS once an hour
uint32_t               g_pairedCabId24   = 0;
uint32_t               g_lastPairedCabMs = 0;
int8_t                 g_pairedCabRssi   = 0;
float                  g_cabSpeedKmh     = 0.0f;
bool                   g_cabSpeedValid   = false;
bool                   g_cabMoving       = false;
uint16_t               g_cabAckAlarmId   = 0;
uint32_t               g_cabRxAccepted   = 0;
uint32_t               g_cabRxRejected   = 0;

// Pilot mode records alarms without raising them, so it runs out by itself
uint32_t               g_pilotLeftMin    = 0;
uint32_t               g_pilotChunkMs    = 0;
CliLock                g_cliLock;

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

// Learned wheel norms live in NVS: trailer power comes and goes with the ignition, and a norm learned
// anew on every trip would accept a wheel that is already failing.
struct NormBlob {
    uint32_t            version;
    uint8_t             role;
    uint8_t             axle1Num;
    uint8_t             axle2Num;
    uint8_t             vehicleClass;
    rules::SavedAxleNorm axle[2];
};
static constexpr uint32_t kNormBlobVersion  = 1U;  // Raise when kMvToMmS or the analog gain changes: old norms are then wrong
static constexpr uint32_t kNormSaveSamples  = 240U; // One sample per wheel per second: a write each minute of driving. Learning ends after an hour, so do the writes
uint32_t               g_normSavedSamples = 0;

uint32_t               g_lastEvalMs     = 0;
uint32_t               g_lastBleTxMs    = 0;
uint32_t               g_lastSdRetryMs  = 0;
uint32_t               g_lastLedMs      = 0;
bool                   g_ledOn          = false;
char                   g_cmdBuf[256];
size_t                 g_cmdLen         = 0;

// Sensitivity conversion: mV RMS at PCM1808 input -> mm/s vibration proxy (adjustable after bench calibration)
static constexpr float    kMvToMmS           = 0.015f;
static constexpr uint32_t kBleNormalPeriodMs = 5000U;  // Spec 17.5: 5 s normal
static constexpr uint32_t kBleAlarmPeriodMs  = 1000U;  // Spec 17.5: immediate + 1 s on alarm
static constexpr uint32_t kCabSpeedTimeoutMs = 15000U; // Expire CAB speed if cab silent > 15 s
static constexpr uint32_t kClockSaveSec      = 3600U;  // Remember the time in NVS once an hour
static constexpr uint32_t kPilotDefaultH     = 168U;   // Silent pilot ends after a week of work
static constexpr uint32_t kPilotMaxH         = 720U;
static constexpr uint32_t kPilotChunkMin     = 30U;

uint32_t currentUtcEpoch(uint32_t nowMs) {
    if (g_clock.known()) {
        return g_clock.now(nowMs);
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

rules::WheelSlot axleNumToSlot(blelr2::ModuleRole role, uint8_t axleNum) {
    if (role == blelr2::ROLE_TRAILER) {
        if (axleNum == 1U) return rules::SLOT_TRAILER_A1;
        if (axleNum == 2U) return rules::SLOT_TRAILER_A2;
        if (axleNum == 3U) return rules::SLOT_TRAILER_A3;
        return rules::SLOT_TRAILER_A1;
    }
    return (axleNum == 2U) ? rules::SLOT_TRACTOR_A2 : rules::SLOT_TRACTOR_A1;
}

void assignModuleAxleSlots() {
    const uint32_t axle1Id = (g_moduleId24 & 0xFFFFFEU) | 0U;
    const uint32_t axle2Id = (g_moduleId24 & 0xFFFFFEU) | 1U;
    if (g_role == blelr2::ROLE_TRAILER) {
        g_rules.setAssetIds("", g_assetId);
    } else {
        g_rules.setAssetIds(g_assetId, "");
    }
    g_rules.assignNodeSlot(axle1Id, axleNumToSlot(g_role, g_axle1Num), rules::SIDE_BOTH);
    if (g_axle2Num > 0U) {
        g_rules.assignNodeSlot(axle2Id, axleNumToSlot(g_role, g_axle2Num), rules::SIDE_BOTH);
    }
}

void applyDefaultAxlesForRole(blelr2::ModuleRole role) {
    if (role == blelr2::ROLE_TRAILER) {
        g_axleTotalCount = 3U;
        g_axle1Num       = 2U; // Axle 1, the one next to the tractor, is the lift axle: no sensors there
        g_axle2Num       = 3U;
    } else {
        g_axleTotalCount = 2U;
        g_axle1Num       = 1U;
        g_axle2Num       = 2U;
    }
}

uint32_t axleNodeId(uint8_t axleIdx) {
    return (g_moduleId24 & 0xFFFFFEU) | (axleIdx & 1U);
}

// Fills the blob with what has been learned so far; returns the number of samples in it.
uint32_t collectNorm(NormBlob& blob) {
    blob = NormBlob{};
    blob.version      = kNormBlobVersion;
    blob.role         = static_cast<uint8_t>(g_role);
    blob.axle1Num     = g_axle1Num;
    blob.axle2Num     = g_axle2Num;
    blob.vehicleClass = static_cast<uint8_t>(g_rules.config().vehicleClass);
    uint32_t samples = 0U;
    for (uint8_t a = 0; a < (g_axle2Num > 0U ? 2U : 1U); ++a) {
        if (!g_rules.exportNorm(axleNodeId(a), blob.axle[a])) continue;
        samples += blob.axle[a].wheel[0].samples + blob.axle[a].wheel[1].samples;
    }
    return samples;
}

void saveNormIfLearned() {
    static NormBlob blob;
    const uint32_t samples = collectNorm(blob);
    if (samples < g_normSavedSamples + kNormSaveSamples) return;
    g_prefs.begin("tb_m2", false);
    if (g_prefs.putBytes("norm", &blob, sizeof(blob)) == sizeof(blob)) g_normSavedSamples = samples;
    g_prefs.end();
}

// g_prefs must be open. A norm from another role, axle layout or firmware scale is not ours.
void loadNormFromOpenPrefs() {
    static NormBlob blob;
    g_normSavedSamples = 0U;
    if (g_prefs.getBytesLength("norm") != sizeof(blob) ||
        g_prefs.getBytes("norm", &blob, sizeof(blob)) != sizeof(blob) ||
        blob.version != kNormBlobVersion || blob.role != static_cast<uint8_t>(g_role) ||
        blob.axle1Num != g_axle1Num || blob.axle2Num != g_axle2Num ||
        blob.vehicleClass != static_cast<uint8_t>(g_rules.config().vehicleClass)) {
        return;
    }
    for (uint8_t a = 0; a < (g_axle2Num > 0U ? 2U : 1U); ++a) {
        if (!g_rules.importNorm(axleNodeId(a), blob.axle[a])) continue;
        g_normSavedSamples += blob.axle[a].wheel[0].samples + blob.axle[a].wheel[1].samples;
    }
}

// Sensors moved to other wheels, or a wheel was repaired: what was learned no longer applies.
void forgetNorm() {
    g_rules.resetBaselines();
    g_normSavedSamples = 0U;
    g_prefs.begin("tb_m2", false);
    g_prefs.remove("norm");
    g_prefs.end();
}

void loadStateFromNvs() {
    g_prefs.begin("tb_m2", false);
    g_role = (g_prefs.getUChar("role", 0) == 1) ? blelr2::ROLE_TRAILER : blelr2::ROLE_TRACTOR;
    String asset = g_prefs.getString("asset", g_role == blelr2::ROLE_TRAILER ? "TL_001" : "TR_001");
    if (rules::isValidAssetId(asset.c_str(), 7U)) {
        std::snprintf(g_assetId, sizeof(g_assetId), "%s", asset.c_str());
    } else {
        std::snprintf(g_assetId, sizeof(g_assetId), "%s",
                      g_role == blelr2::ROLE_TRAILER ? "TL_001" : "TR_001");
    }

    const uint8_t defTot = (g_role == blelr2::ROLE_TRAILER) ? 3U : 2U;
    const uint8_t defA1  = (g_role == blelr2::ROLE_TRAILER) ? 2U : 1U;
    const uint8_t defA2  = (g_role == blelr2::ROLE_TRAILER) ? 3U : 2U;
    g_axleTotalCount = g_prefs.getUChar("ax_tot", defTot);
    g_axle1Num       = g_prefs.getUChar("ax_1", defA1);
    g_axle2Num       = g_prefs.getUChar("ax_2", defA2);
    if (g_axleTotalCount < 1U || g_axleTotalCount > 4U ||
        g_axle1Num < 1U || g_axle1Num > g_axleTotalCount ||
        g_axle2Num > g_axleTotalCount) {
        applyDefaultAxlesForRole(g_role);
    }

    if (g_prefs.getBytesLength("fkey") == crypto::kKeyLen &&
        g_prefs.getBytes("fkey", g_fleetKey, crypto::kKeyLen) == crypto::kKeyLen) {
        g_fleetKeySet = true;
    } else {
        std::memset(g_fleetKey, 0, sizeof(g_fleetKey));
        g_fleetKeySet = false;
    }

    g_nextAlarmId = g_prefs.getUShort("alm_id", 0U);

    rules::RuleConfig& cfg = g_rules.config();
    cfg.vehicleClass        = (g_prefs.getUChar("veh_cls", static_cast<uint8_t>(cfg.vehicleClass)) == 1)
                                  ? rules::VEHICLE_TRUCK
                                  : rules::VEHICLE_CROSSOVER;
    cfg.tempWarnC           = g_prefs.getFloat("t_warn", cfg.tempWarnC);
    cfg.tempCritC           = g_prefs.getFloat("t_crit", cfg.tempCritC);
    cfg.axleTempDeltaWarnC  = g_prefs.getFloat("dt_warn", cfg.axleTempDeltaWarnC);
    cfg.axleTempDeltaCritC  = g_prefs.getFloat("dt_crit", cfg.axleTempDeltaCritC);
    cfg.crossAxleDeltaWarnC = g_prefs.getFloat("ax_warn", cfg.crossAxleDeltaWarnC);
    cfg.crossAxleDeltaCritC = g_prefs.getFloat("ax_crit", cfg.crossAxleDeltaCritC);
    cfg.evenHeatWarnC       = g_prefs.getFloat("ev_warn", cfg.evenHeatWarnC);
    cfg.evenHeatCritC       = g_prefs.getFloat("ev_crit", cfg.evenHeatCritC);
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
    cfg.silentPilotMode     = g_prefs.getBool("pil_sil", cfg.silentPilotMode);
    cfg.configVersion       = g_prefs.getUInt("cfg_ver", 1);
    g_pilotLeftMin          = g_prefs.getUInt("pil_left", kPilotDefaultH * 60U);

    g_clockSavedUtc = g_prefs.getUInt("utc_lo", 0U);
    g_clock.setFloor(g_clockSavedUtc);
    g_cliLock.setPin(g_prefs.getString("pin", "").c_str(), 0U);
    g_cliLock.lock();

    // Spec 5.3: increment & commit bootCount BEFORE transmitting any AES-CCM packet!
    g_bootId = g_prefs.getUInt("boot_n", 0) + 1U;
    g_prefs.putUInt("boot_n", g_bootId);

    assignModuleAxleSlots();
    loadNormFromOpenPrefs();
    g_prefs.end();
}

void saveConfigToNvs();

void savePilotLeft() {
    g_prefs.begin("tb_m2", false);
    g_prefs.putUInt("pil_left", g_pilotLeftMin);
    g_prefs.end();
}

void endPilot(uint32_t nowMs, const char* event) {
    g_rules.config().silentPilotMode = false;
    g_pilotLeftMin = 0U;
    savePilotLeft();
    saveConfigToNvs();
    g_sd.logSystemEvent(nowMs, event);
}

// Half an hour is written off in advance, so switching the power off and on does not stretch the pilot
void chargePilot(uint32_t nowMs) {
    g_pilotChunkMs = nowMs;
    if (g_pilotLeftMin < kPilotChunkMin) {
        endPilot(nowMs, "PILOT_SILENT_EXPIRED");
        Serial.println("[M2] Silent Pilot time is over: alarms are ON again.");
        return;
    }
    g_pilotLeftMin -= kPilotChunkMin;
    savePilotLeft();
}

void startPilot(uint32_t hours, uint32_t nowMs) {
    g_rules.config().silentPilotMode = true;
    g_pilotLeftMin = hours * 60U;
    saveConfigToNvs();
    g_sd.logSystemEvent(nowMs, "PILOT_SILENT_ON");
    chargePilot(nowMs);
}

void saveConfigToNvs() {
    const rules::RuleConfig& cfg = g_rules.config();
    g_prefs.begin("tb_m2", false);
    g_prefs.putUChar("role", static_cast<uint8_t>(g_role));
    g_prefs.putString("asset", g_assetId);
    g_prefs.putUChar("ax_tot", g_axleTotalCount);
    g_prefs.putUChar("ax_1", g_axle1Num);
    g_prefs.putUChar("ax_2", g_axle2Num);
    g_prefs.putUChar("veh_cls", static_cast<uint8_t>(cfg.vehicleClass));
    g_prefs.putFloat("t_warn", cfg.tempWarnC);
    g_prefs.putFloat("t_crit", cfg.tempCritC);
    g_prefs.putFloat("dt_warn", cfg.axleTempDeltaWarnC);
    g_prefs.putFloat("dt_crit", cfg.axleTempDeltaCritC);
    g_prefs.putFloat("ax_warn", cfg.crossAxleDeltaWarnC);
    g_prefs.putFloat("ax_crit", cfg.crossAxleDeltaCritC);
    g_prefs.putFloat("ev_warn", cfg.evenHeatWarnC);
    g_prefs.putFloat("ev_crit", cfg.evenHeatCritC);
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
    g_prefs.putBool("pil_sil", cfg.silentPilotMode);
    g_prefs.putUInt("cfg_ver", cfg.configVersion);
    g_prefs.end();
}

void saveFleetKeyToNvs() {
    g_prefs.begin("tb_m2", false);
    if (g_fleetKeySet) {
        g_prefs.putBytes("fkey", g_fleetKey, crypto::kKeyLen);
    } else {
        g_prefs.remove("fkey");
    }
    g_prefs.end();
}

void persistNextAlarmId() {
    g_prefs.begin("tb_m2", false);
    g_prefs.putUShort("alm_id", g_nextAlarmId);
    g_prefs.end();
}

void updateActiveAlarmId() {
    const auto& ind = g_rules.indicator();
    const uint8_t curSev = static_cast<uint8_t>(ind.driverSeverity);
    if (curSev < rules::SEV_YELLOW) {
        g_activeAlarmId = 0U;
        g_prevAlarmSev  = rules::SEV_GREEN;
        std::snprintf(g_prevAlarmWheel, sizeof(g_prevAlarmWheel), "OK");
        return;
    }

    const bool escalated = (g_prevAlarmSev < rules::SEV_YELLOW) ||
                           (curSev > g_prevAlarmSev) ||
                           (std::strcmp(ind.wheelCode, g_prevAlarmWheel) != 0);
    if (escalated) {
        ++g_nextAlarmId;
        if (g_nextAlarmId == 0U) g_nextAlarmId = 1U; // Reserve 0 for "no alarm"
        g_activeAlarmId = g_nextAlarmId;
        persistNextAlarmId();
    }
    g_prevAlarmSev = curSev;
    std::snprintf(g_prevAlarmWheel, sizeof(g_prevAlarmWheel), "%.7s", ind.wheelCode);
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
    t.nodeId     = axleNodeId(axleIdx);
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
    if (!g_temps.openCircuit[l]) flags |= can2::FLAG_LEFT_OK;  else flags |= can2::FLAG_LEFT_OPEN;
    if (!g_temps.openCircuit[r]) flags |= can2::FLAG_RIGHT_OK; else flags |= can2::FLAG_RIGHT_OPEN;
    if (g_clip[l]) flags |= can2::FLAG_LEFT_CLIP;
    if (g_clip[r]) flags |= can2::FLAG_RIGHT_CLIP;
    t.statusFlags = flags;
    return t;
}

bool buildAndSealModulePacketV3(uint32_t nowMs, uint8_t outWire[blelr2::kModuleWireSizeV3]) {
    if (!g_fleetKeySet) return false;

    blelr2::PacketHeaderV3 hdr{};
    hdr.senderId24 = g_moduleId24;
    hdr.bootCount  = g_bootId;
    hdr.seq        = ++g_bleSeq;

    blelr2::ModulePayloadV3 body{};
    body.role           = static_cast<uint8_t>(g_role);
    std::snprintf(body.assetId, sizeof(body.assetId), "%s", g_assetId);
    body.driverSeverity = static_cast<uint8_t>(g_rules.indicator().driverSeverity);
    body.alarmId        = g_activeAlarmId;
    std::snprintf(body.wheelCode, sizeof(body.wheelCode), "%.5s", g_rules.indicator().wheelCode);
    body.axleTotalCount = g_axleTotalCount;
    body.axle1Num       = g_axle1Num;
    body.axle2Num       = g_axle2Num;

    const float clampedVin = std::max(0.0f, std::min(600.0f, g_vinV));
    body.vinDeciV  = static_cast<uint16_t>(clampedVin * 10.0f + 0.5f);

    uint8_t mFlags = 0;
    if (g_sd.isMounted()) mFlags |= blelr2::MOD_FLAG_SD_MOUNTED;
    if (g_pfailLatched)   mFlags |= blelr2::MOD_FLAG_PFAIL;
    if (g_usbOnly)        mFlags |= blelr2::MOD_FLAG_USB_ONLY;
    if (g_kl15On)         mFlags |= blelr2::MOD_FLAG_KL15_ON;
    if (g_rules.config().vehicleClass == rules::VEHICLE_TRUCK) mFlags |= blelr2::MOD_FLAG_TRUCK_CLASS;
    if (g_clockFromCab)   mFlags |= blelr2::MOD_FLAG_CAB_CLOCK_SYNC;
    if (g_cabSpeedValid)  mFlags |= blelr2::MOD_FLAG_CAB_SPEED_OK;
    body.moduleFlags = mFlags;
    if (g_rules.config().silentPilotMode) body.extFlags |= blelr2::MOD_EXT_ALARMS_MUTED;
    // The time goes along only while our own cab confirms it. A wrong one would make the cab refuse us.
    const bool timeConfirmed = g_ownCabTimeOk && nowMs - g_ownCabTimeMs <= kCabSpeedTimeoutMs;
    blelr2::packModuleClock(body, nowMs / 1000U, timeConfirmed ? g_clock.now(nowMs) : 0U);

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
        if (!g_rules.config().silentPilotMode &&
            (ax->yellowLatched || ax->redLatched) &&
            (ax->rightIsHotSide == right || ax->thermalAxleLatched || ax->thermalAllLatched)) { // a hot axle or all-hot unit marks both wheels
            wf |= blelr2::WHL_FLAG_ALARM_HOT;
            if (ax->redLatched) {
                wf |= blelr2::WHL_FLAG_ALARM_RED;
            }
        }
        w.wheelFlags = wf;
    };

    packWheel(ax1, false, body.wheels[0]);
    packWheel(ax1, true,  body.wheels[1]);
    if (g_axle2Num > 0U) {
        packWheel(ax2, false, body.wheels[2]);
        packWheel(ax2, true,  body.wheels[3]);
    }

    const rules::TrackedAxleNode* reasonSrc = ax1;
    if (ax2 && ax2->redLatched && (!ax1 || !ax1->redLatched || ax2->redLatchOrder >= ax1->redLatchOrder)) {
        reasonSrc = ax2;
    } else if (ax2 && ax2->yellowLatched && (!ax1 || (!ax1->redLatched && !ax1->yellowLatched))) {
        reasonSrc = ax2;
    }
    body.reasonCode = static_cast<uint8_t>(
        blelr2::encodeReasonCode(reasonSrc ? reasonSrc->lastReason : "NORMAL"));

    return blelr2::sealModulePacketV3(hdr, body, g_fleetKey, outWire);
}

void processIncomingCabPackets(uint32_t nowMs) {
    blelr2::ReceivedRawFrameV2 raw{};
    while (g_ble.pollRawFrame(raw)) {
        if (!g_fleetKeySet) {
            ++g_cabRxRejected;
            continue;
        }
        blelr2::PacketHeaderV3 hdr{};
        blelr2::CabPayloadV3 body{};
        if (!blelr2::openCabPacketV3(raw.data, raw.len, g_fleetKey, hdr, body)) {
            ++g_cabRxRejected;
            continue;
        }
        if (!g_replayGuard.accept(hdr.type, hdr.senderId24, hdr.bootCount, hdr.seq)) {
            ++g_cabRxRejected;
            continue;
        }

        // Spec 5.3: Take UTC time from ANY authenticated fleet cab with gnssQuality >= 1, but speed & ACK
        // ONLY from a cab that names us in tractorId24 or trailerId24. A packet whose time is behind ours
        // is an old recording, for example of the cab this trailer belonged to last week.
        const bool isOurTractor = (body.tractorId24 != 0U && body.tractorId24 == g_moduleId24);
        const bool isOurTrailer = (body.trailerId24 != 0U && body.trailerId24 == g_moduleId24);
        const bool satTime      = body.gnssQuality >= 1U;
        if (!g_clock.check(body.utcSec, isOurTractor || isOurTrailer, raw.rxMs, satTime)) {
            ++g_cabRxRejected;
            continue;
        }
        ++g_cabRxAccepted;
        if (satTime && body.utcSec >= blelr2::CabClockGuard::kMinEpoch) g_clockFromCab = true;

        if (isOurTractor || isOurTrailer) {
            g_replayGuard.setOwn(0U, hdr.type, hdr.senderId24);
            if (satTime && body.utcSec >= blelr2::CabClockGuard::kMinEpoch) {
                g_ownCabTimeOk = true;
                g_ownCabTimeMs = raw.rxMs;
            }
            g_pairedCabId24   = hdr.senderId24;
            g_lastPairedCabMs = raw.rxMs;
            g_pairedCabRssi   = raw.rssi;
            g_cabMoving       = (body.flags & blelr2::CAB_FLAG_MOVING) != 0U;
            if (body.speedKmhX10 != blelr2::kSpeedUnknown) {
                g_cabSpeedKmh   = static_cast<float>(body.speedKmhX10) * 0.1f;
                g_cabSpeedValid = true;
            } else {
                g_cabSpeedValid = false;
            }
            g_cabAckAlarmId = isOurTractor ? body.ackTractorAlarmId : body.ackTrailerAlarmId;
        }
    }

    nowMs = millis(); // The packets above may be newer than the start of this pass
    const uint32_t utcNow = g_clock.now(nowMs);
    if (g_clockFromCab && (utcNow < g_clockSavedUtc || utcNow - g_clockSavedUtc >= kClockSaveSec)) {
        g_clockSavedUtc = utcNow;
        g_prefs.begin("tb_m2", false);
        g_prefs.putUInt("utc_lo", utcNow);
        g_prefs.end();
    }

    if (g_cabSpeedValid && (nowMs - g_lastPairedCabMs > kCabSpeedTimeoutMs)) {
        g_cabSpeedValid = false;
        g_cabMoving     = false;
    }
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
    Serial.printf("\n[M2 BLACK BOX] %s Wheel=%s AlarmId=%u Reason=%s UTC=%s\n%s\n",
                  sevStr, trig.wheelCode, static_cast<unsigned>(g_activeAlarmId),
                  trig.reason, tsUtc, jsonBuf);
}

void publishSerialJson(uint32_t nowMs) {
    const auto& ind = g_rules.indicator();
    const char* sev = (ind.driverSeverity == rules::SEV_RED)
                          ? "RED"
                          : (ind.driverSeverity == rules::SEV_YELLOW ? "YELLOW" : "GREEN");
    const auto* nodes = g_rules.nodes();
    char fp[5] = "NONE";
    if (g_fleetKeySet) crypto::keyFingerprint4(g_fleetKey, fp);

    static char buf[1024];
    size_t pos = static_cast<size_t>(std::snprintf(
        buf, sizeof(buf),
        "{\"type\":\"techbit_main_v2\",\"n\":%lu,\"boot\":%lu,\"tMs\":%lu,\"fw\":\"%s\","
        "\"deviceId\":\"%s\",\"role\":\"%s\",\"asset\":\"%s\",\"axleTotal\":%u,\"ax1\":%u,\"ax2\":%u,"
        "\"fleetKey\":\"%s\",\"vin\":%.1f,\"usbOnly\":%s,\"pfail\":%s,\"kl15\":%s,"
        "\"cjcL\":%.1f,\"cjcR\":%.1f,\"sd\":%s,\"bleTx\":%lu,\"cabRx\":%lu,\"cabRssi\":%d,"
        "\"cabKmh\":%.1f,\"alarmId\":%u,\"cabAck\":%u,\"shadow\":%s,\"silentPilot\":%s,"
        "\"severity\":\"%s\",\"wheelCode\":\"%s\",\"axles\":[",
        static_cast<unsigned long>(++g_lineSeq),
        static_cast<unsigned long>(g_bootId),
        static_cast<unsigned long>(nowMs),
        kFirmwareVersion,
        g_deviceId,
        g_role == blelr2::ROLE_TRAILER ? "trailer" : "tractor",
        g_assetId,
        static_cast<unsigned>(g_axleTotalCount),
        static_cast<unsigned>(g_axle1Num),
        static_cast<unsigned>(g_axle2Num),
        fp,
        g_vinV,
        g_usbOnly ? "true" : "false",
        g_pfailLatched ? "true" : "false",
        g_kl15On ? "true" : "false",
        g_temps.cjcLeftC,
        g_temps.cjcRightC,
        g_sd.isMounted() ? "true" : "false",
        static_cast<unsigned long>(g_ble.txCount()),
        static_cast<unsigned long>(g_cabRxAccepted),
        static_cast<int>(g_pairedCabRssi),
        g_cabSpeedValid ? g_cabSpeedKmh : -1.0f,
        static_cast<unsigned>(g_activeAlarmId),
        static_cast<unsigned>(g_cabAckAlarmId),
        g_rules.config().shadowModeEnabled ? "true" : "false",
        g_rules.config().silentPilotMode ? "true" : "false",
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
    char fp[5] = "NONE";
    if (g_fleetKeySet) crypto::keyFingerprint4(g_fleetKey, fp);

    Serial.printf("\n=== TechBIT main_module_v2 (%s) fw=%s proto=v3(AES-CCM) ===\n",
                  g_deviceId, kFirmwareVersion);
    Serial.printf("Role=%s Asset=%s Axles=%u(ch1=%u,ch2=%u) Class=%s FleetKey=%s(%s) Shadow=%s SilentPilot=%s Boot=%lu\n",
                  g_role == blelr2::ROLE_TRAILER ? "TRAILER" : "TRACTOR",
                  g_assetId,
                  static_cast<unsigned>(g_axleTotalCount),
                  static_cast<unsigned>(g_axle1Num),
                  static_cast<unsigned>(g_axle2Num),
                  cfg.vehicleClass == rules::VEHICLE_TRUCK ? "TRUCK" : "CROSSOVER",
                  g_fleetKeySet ? "SET" : "NONE",
                  fp,
                  cfg.shadowModeEnabled ? "ON" : "OFF",
                  cfg.silentPilotMode ? "ON" : "OFF",
                  static_cast<unsigned long>(g_bootId));
    if (cfg.silentPilotMode) {
        Serial.printf("ALARMS ARE MUTED (silent pilot), %lu h left\n", static_cast<unsigned long>(g_pilotLeftMin / 60U));
    }
    Serial.printf("Console: %s\n", !g_cliLock.hasPin() ? "open, no PIN (set pin <6..16>)"
                                                       : (g_cliLock.allowed(millis()) ? "unlocked" : "locked (unlock <pin>)"));
    Serial.printf("Power: Vin=%.1fV USB=%s KL15=%s PFAIL=%s | AlarmId=%u CabAck=%u\n",
                  g_vinV,
                  g_usbOnly ? "YES" : "NO",
                  g_kl15On ? "ON" : "OFF",
                  g_pfailLatched ? "ACTIVE" : "OK",
                  static_cast<unsigned>(g_activeAlarmId),
                  static_cast<unsigned>(g_cabAckAlarmId));
    Serial.printf("ADS1118 L=%s(CJC=%.1fC) R=%s(CJC=%.1fC) | PCM1808=%s | SD=%s(%lu/%luMB)\n",
                  g_temps.chipLeftOk ? "OK" : "ABSENT", g_temps.cjcLeftC,
                  g_temps.chipRightOk ? "OK" : "ABSENT", g_temps.cjcRightC,
                  g_i2s.isRunning() ? "RUN" : "STOP(USB)",
                  g_sd.isMounted() ? "OK" : "ABSENT",
                  static_cast<unsigned long>(g_sd.usedMb()),
                  static_cast<unsigned long>(g_sd.totalMb()));
    Serial.printf("BLE_LR Duplex=%s tx=%lu cabRx=%lu(rej=%lu) pairedCab=0x%06X rssi=%ddBm kmh=%.1f\n",
                  g_ble.isReady() ? "OK" : "OFF",
                  static_cast<unsigned long>(g_ble.txCount()),
                  static_cast<unsigned long>(g_cabRxAccepted),
                  static_cast<unsigned long>(g_cabRxRejected),
                  static_cast<unsigned>(g_pairedCabId24),
                  static_cast<int>(g_pairedCabRssi),
                  g_cabSpeedValid ? g_cabSpeedKmh : -1.0f);
    Serial.printf("Wheels: 1L=%.1fC(%s) 1R=%.1fC(%s) 2L=%.1fC(%s) 2R=%.1fC(%s)\n",
                  g_temps.tempC[0], g_temps.openCircuit[0] ? "OPEN" : "OK",
                  g_temps.tempC[1], g_temps.openCircuit[1] ? "OPEN" : "OK",
                  g_temps.tempC[2], g_temps.openCircuit[2] ? "OPEN" : "OK",
                  g_temps.tempC[3], g_temps.openCircuit[3] ? "OPEN" : "OK");
    Serial.println("CLI: status | role tractor|trailer | asset <ID> | set axles <tot> <a1> <a2> | set fleetkey <32hex> | shadow on|off | pilot silent on [hours]|off | unlock <pin> | set pin <pin|none> | selftest crypto | vehicle crossover|truck | cfg <json> | relearn | diag | sd | time <epoch> | json | human\n");
}

// Commands that only show something work without the PIN
bool isReadOnlyCommand(const char* line) {
    static constexpr const char* kReadOnly[] = {"status", "json", "human", "selftest crypto", "diag", "sd", "pilot silent off"};
    for (const char* c : kReadOnly) {
        if (std::strcmp(line, c) == 0) return true;
    }
    return false;
}

void handleCli(const char* line) {
    if (std::strncmp(line, "unlock ", 7) == 0) {
        const CliLock::Result r = g_cliLock.unlock(line + 7, millis());
        Serial.println(r == CliLock::OK ? "[M2] Console unlocked for 10 min."
                                        : (r == CliLock::WAIT ? "[M2] ERR too many wrong PINs, wait." : "[M2] ERR wrong PIN."));
        return;
    }
    if (!isReadOnlyCommand(line) && !g_cliLock.allowed(millis())) {
        Serial.println("[M2] ERR console is locked: unlock <pin>");
        return;
    }
    if (std::strncmp(line, "set pin ", 8) == 0) {
        if (g_cliLock.setPin(std::strcmp(line + 8, "none") == 0 ? "" : line + 8, millis())) {
            g_prefs.begin("tb_m2", false);
            g_prefs.putString("pin", g_cliLock.pin());
            g_prefs.end();
            Serial.println(g_cliLock.hasPin() ? "[M2] PIN set." : "[M2] PIN removed.");
        } else {
            Serial.println("[M2] ERR PIN must be 6..16 letters or digits.");
        }
    } else if (std::strcmp(line, "status") == 0) {
        printStatus();
    } else if (std::strcmp(line, "json") == 0) {
        g_serialJson = true;
    } else if (std::strcmp(line, "human") == 0) {
        g_serialJson = false;
    } else if (std::strcmp(line, "role tractor") == 0) {
        g_role = blelr2::ROLE_TRACTOR;
        applyDefaultAxlesForRole(g_role);
        assignModuleAxleSlots();
        saveConfigToNvs();
        forgetNorm();
        Serial.printf("[M2] Role -> TRACTOR (axles %u: %u,%u)\n",
                      static_cast<unsigned>(g_axleTotalCount),
                      static_cast<unsigned>(g_axle1Num),
                      static_cast<unsigned>(g_axle2Num));
    } else if (std::strcmp(line, "role trailer") == 0) {
        g_role = blelr2::ROLE_TRAILER;
        applyDefaultAxlesForRole(g_role);
        assignModuleAxleSlots();
        saveConfigToNvs();
        forgetNorm();
        Serial.printf("[M2] Role -> TRAILER (axles %u: %u,%u)\n",
                      static_cast<unsigned>(g_axleTotalCount),
                      static_cast<unsigned>(g_axle1Num),
                      static_cast<unsigned>(g_axle2Num));
    } else if (std::strncmp(line, "asset ", 6) == 0) {
        const char* id = line + 6;
        if (!rules::isValidAssetId(id, 7U)) {
            Serial.println("[M2] ERR asset must be 1..7 chars matching [A-Za-z0-9_.-]");
        } else {
            std::snprintf(g_assetId, sizeof(g_assetId), "%s", id);
            assignModuleAxleSlots();
            saveConfigToNvs();
            Serial.printf("[M2] Asset ID -> %s\n", g_assetId);
        }
    } else if (std::strncmp(line, "set axles ", 10) == 0) {
        unsigned tot = 0, a1 = 0, a2 = 0;
        if (std::sscanf(line + 10, "%u %u %u", &tot, &a1, &a2) == 3 &&
            tot >= 1U && tot <= 4U && a1 >= 1U && a1 <= tot && a2 <= tot && a1 != a2) {
            g_axleTotalCount = static_cast<uint8_t>(tot);
            g_axle1Num       = static_cast<uint8_t>(a1);
            g_axle2Num       = static_cast<uint8_t>(a2);
            assignModuleAxleSlots();
            saveConfigToNvs();
            forgetNorm();
            Serial.printf("[M2] Axles -> total=%u ch1=%u ch2=%u\n", tot, a1, a2);
        } else {
            Serial.println("[M2] ERR usage: set axles <total 1..4> <ax1 1..tot> <ax2 0..tot>");
        }
    } else if (std::strncmp(line, "set fleetkey ", 13) == 0) {
        uint8_t parsed[crypto::kKeyLen] = {};
        if (crypto::parseHexKey16(line + 13, parsed)) {
            std::memcpy(g_fleetKey, parsed, crypto::kKeyLen);
            g_fleetKeySet = true;
            g_replayGuard.reset();
            saveFleetKeyToNvs();
            char fp[5] = {};
            crypto::keyFingerprint4(g_fleetKey, fp);
            Serial.printf("[M2] Fleet key saved (fp=%s)\n", fp);
        } else {
            Serial.println("[M2] ERR fleetkey must be exactly 32 hex chars.");
        }
    } else if (std::strcmp(line, "clear fleetkey") == 0) {
        std::memset(g_fleetKey, 0, sizeof(g_fleetKey));
        g_fleetKeySet = false;
        g_replayGuard.reset();
        saveFleetKeyToNvs();
        Serial.println("[M2] Fleet key cleared.");
    } else if (std::strcmp(line, "selftest crypto") == 0) {
        const bool ok = crypto::runRfc3610SelfTest();
        Serial.printf("[M2 SELFTEST] AES-128-CCM RFC 3610: %s\n", ok ? "PASS" : "FAIL");
    } else if (std::strcmp(line, "vehicle crossover") == 0) {
        g_rules.config().vehicleClass = rules::VEHICLE_CROSSOVER;
        forgetNorm();
        saveConfigToNvs();
        Serial.println("[M2] Vehicle class -> CROSSOVER");
    } else if (std::strcmp(line, "vehicle truck") == 0) {
        g_rules.config().vehicleClass = rules::VEHICLE_TRUCK;
        forgetNorm();
        saveConfigToNvs();
        Serial.println("[M2] Vehicle class -> TRUCK");
    } else if (std::strcmp(line, "shadow on") == 0 || std::strcmp(line, "shadow off") == 0) {
        g_rules.config().shadowModeEnabled = (std::strcmp(line, "shadow on") == 0);
        saveConfigToNvs();
        Serial.printf("[M2] Shadow early-drift logging -> %s\n",
                      g_rules.config().shadowModeEnabled ? "ON" : "OFF");
    } else if (std::strcmp(line, "pilot silent on") == 0 || std::strncmp(line, "pilot silent on ", 16) == 0) {
        const unsigned long hours = line[15] == ' ' ? std::strtoul(line + 16, nullptr, 10) : kPilotDefaultH;
        if (hours >= 1UL && hours <= kPilotMaxH) {
            startPilot(static_cast<uint32_t>(hours), millis());
            Serial.printf("[M2] Silent Pilot mode (record-only) -> ON for %lu h of work, the cab shows it\n", hours);
        } else {
            Serial.printf("[M2] ERR usage: pilot silent on [1..%lu hours]\n", static_cast<unsigned long>(kPilotMaxH));
        }
    } else if (std::strcmp(line, "pilot silent off") == 0) {
        endPilot(millis(), "PILOT_SILENT_OFF");
        Serial.println("[M2] Silent Pilot mode (record-only) -> OFF");
    } else if (std::strcmp(line, "ack") == 0) {
        const bool cleared = g_rules.acknowledgeHeldAlarms();
        updateActiveAlarmId();
        Serial.printf("[M2] Held alarms acknowledged (cleared=%s).\n", cleared ? "YES" : "NO");
    } else if (std::strcmp(line, "relearn") == 0) {
        forgetNorm();
        Serial.println("[M2] Auto-Baseline reset, saved norm erased.");
    } else if (std::strncmp(line, "cfg ", 4) == 0) {
        const bool wasSilent = g_rules.config().silentPilotMode;
        if (rules::applyJsonConfigUpdate(line + 4, g_rules.config())) {
            saveConfigToNvs();
            if (!wasSilent && g_rules.config().silentPilotMode) startPilot(kPilotDefaultH, millis());
            if (wasSilent && !g_rules.config().silentPilotMode) endPilot(millis(), "PILOT_SILENT_OFF");
            Serial.printf("[M2] Config updated to v%lu\n",
                          static_cast<unsigned long>(g_rules.config().configVersion));
        }
    } else if (std::strncmp(line, "time ", 5) == 0) {
        const uint32_t epoch = static_cast<uint32_t>(std::strtoul(line + 5, nullptr, 10));
        if (epoch >= 1700000000UL) {
            g_clock.set(epoch, millis());
            g_clockFromCab  = false;
            g_clockSavedUtc = epoch;
            g_prefs.begin("tb_m2", false);
            g_prefs.putUInt("utc_lo", epoch);
            g_prefs.end();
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
    (void)g_cliLock.allowed(millis()); // Closes the console in time even when nobody types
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
        g_ble.beginDuplex(blelr2::kPktTypeCab);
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
    g_ble.beginDuplex(blelr2::kPktTypeCab);

    // Check supply rail and start dual PCM1808 only if external 9-36 V supply is present
    g_vinV    = sampleVinVolts();
    g_usbOnly = (g_vinV < pins_v2::kVinUsbOnlyMaxV);
    if (g_vinV >= pins_v2::kVinTruck24vMinV) g_seen24vTruck = true;
    if (!g_usbOnly) {
        g_i2s.begin();
    }

    char bootMsg[112];
    std::snprintf(bootMsg, sizeof(bootMsg), "BOOT_V2 id=%s fw=%s vin=%.1fV usb=%u ble=%s fkey=%u",
                  g_deviceId, kFirmwareVersion, g_vinV, g_usbOnly ? 1U : 0U,
                  g_ble.isReady() ? "DUPLEX" : "ERR",
                  g_fleetKeySet ? 1U : 0U);
    g_sd.logSystemEvent(millis(), bootMsg);
    if (g_rules.config().silentPilotMode) chargePilot(millis());

    printStatus();
}

void loop() {
    pollCli();
    const uint32_t nowMs = millis(); // After the console: its commands take times of their own
    checkPowerSupervision(nowMs);

    if (g_pfailLatched) {
        digitalWrite(pins_v2::PIN_LED_STAT, LOW);
        delay(20);
        return;
    }

    if (g_rules.config().silentPilotMode && nowMs - g_pilotChunkMs >= kPilotChunkMin * 60000U) {
        chargePilot(nowMs);
    }

    // 0. Drain incoming authenticated CAB packets (UTC clock, GPS speed, alarm ACK)
    processIncomingCabPackets(nowMs);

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

    // 2. Once per second: poll ADS1118 BETWEEN vibration windows -> RuleEngine -> SD -> BLE LR v3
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
        if (g_axle2Num > 0U) {
            g_rules.onAxleTelemetry(ax2, isTrailer, nowMs);
        }

        const uint32_t utcSec = currentUtcEpoch(nowMs);
        g_blackBox.pushSample(utcSec, ax1);
        if (g_axle2Num > 0U) {
            g_blackBox.pushSample(utcSec, ax2);
        }

        g_rules.setVehicleSpeed(g_cabSpeedValid, g_cabSpeedKmh);
        const rules::BurstTriggerEvent trig = g_rules.update(nowMs);
        updateActiveAlarmId();
        saveNormIfLearned();
        if (trig.triggered) {
            saveBlackBoxEvent(trig, nowMs);
        }

        // Write full ML-ready CSV snapshot to microSD
        char tsUtc[24];
        rules::BlackBoxBuffer::formatIsoUtc(utcSec, tsUtc);
        g_sd.logTelemetrySnapshot(tsUtc, nowMs, g_vinV, g_temps.cjcLeftC, g_temps.cjcRightC,
                                  g_rules.indicator(), g_rules.nodes(), kMaxTrackedNodes);

        // Spec Section 17.5 & 5.3: Broadcast AES-128-CCM ModulePacketV3 over BLE Coded PHY
        // every 5 s normal, immediately + every 1 s on YELLOW/RED alarm (only when fleet key is provisioned)
        const bool inAlarm = (g_rules.indicator().driverSeverity >= rules::SEV_YELLOW);
        const uint32_t blePeriod = inAlarm ? kBleAlarmPeriodMs : kBleNormalPeriodMs;
        if (g_ble.isReady() && g_fleetKeySet &&
            (trig.triggered || g_lastBleTxMs == 0U || (nowMs - g_lastBleTxMs >= blePeriod))) {
            g_lastBleTxMs = nowMs;
            uint8_t wire[blelr2::kModuleWireSizeV3];
            if (buildAndSealModulePacketV3(nowMs, wire)) {
                g_ble.broadcastRaw(wire, sizeof(wire), inAlarm ? 6U : 4U);
            }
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
