#include <Arduino.h>
#include <Preferences.h>
#include <WiFi.h>
#include <atomic>
#include <cstring>
#include "esp_now.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#include "BlackBoxBuffer.h"
#include "CanBusManager.h"
#include "InstallerBleService.h"
#include "LinkHealth.h"
#include "OtaManager.h"
#include "RoundDisplayGc9a01.h"
#include "RuleConfig.h"
#include "RuleEngine.h"
#include "SdCardLogger.h"
#include "board_pins.h"
#include "can_protocol_v2.h"
#include "esp_now_protocol.h"
#include "techbit_config.h"

#if TECHBIT_ENABLE_LTE
#include "LteOfflineQueue.h"
#endif

using namespace techbit;

namespace {

CanBusManager           g_can;
rules::RuleEngine       g_rules;
rules::BlackBoxBuffer   g_blackBox;
#if TECHBIT_ENABLE_LTE
LteOfflineQueue         g_lte;
#endif
InstallerBleService     g_ble;
RoundDisplayGc9a01      g_display;
SdCardLogger            g_sd;
Preferences             g_prefs;

QueueHandle_t           g_canRxQueue    = nullptr;
QueueHandle_t           g_espNowQueue   = nullptr;

char                    g_deviceId[16]  = "S3_000000";
uint32_t                g_bootId        = 0;   // Power-cycle counter (NVS); orders the SD log sessions
uint32_t                g_eventSeq      = 0;
uint32_t                g_lastEvalMs    = 0;
uint32_t                g_lastDispMs    = 0;
bool                    g_dispDirty     = true;
#if TECHBIT_ENABLE_LTE
uint32_t                g_lastLteHbMs   = 0;
#endif
uint32_t                g_lastSdRetryMs = 0;
uint32_t                g_lineSeq       = 0;   // Counter "n" on every Serial JSON line: a gap is a loss on USB
bool                    g_clockSet      = false; // Wall clock received from the host ("time <epoch>")
uint32_t                g_clockBaseEpoch = 0;
uint32_t                g_clockBaseMs   = 0;
uint32_t                g_lastBtnMs     = 0;
uint32_t                g_ledTestEndMs  = 0;
bool                    g_buzzerMuted   = false;
char                    g_lastRedWheel[8] = "";
char                    g_cmdBuf[256];
size_t                  g_cmdLen        = 0;

struct EspNowRxItem {
    uint8_t mac[6];
    int     rssi;
    size_t  len;
    uint8_t data[250];
};

// Reassembly cache for incoming Tractor CAN extended frames (two frames per node)
can2::AxleTelemetry     g_tractorNodes[kMaxTrackedNodes];

// Stage 2 health accounting (Spec 4.1): queue drops (written from Core 0 canRxTask),
// peak active loop() duration per second, and per-node link/uptime diagnostics.
std::atomic<uint32_t>   g_canQueueDropped{0U};
uint32_t                g_maxLoopMs         = 0U;
uint32_t                g_lastMaxLoopMs     = 0U;
health::NodeLinkDiag    g_nodeDiag[kMaxTrackedNodes];

health::NodeLinkDiag* findOrCreateNodeDiag(uint32_t nodeId) {
    if (nodeId == 0U) return nullptr;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (g_nodeDiag[i].nodeId == nodeId) return &g_nodeDiag[i];
        if (g_nodeDiag[i].nodeId == 0U) {
            health::resetNodeDiag(g_nodeDiag[i], nodeId);
            return &g_nodeDiag[i];
        }
    }
    return nullptr;
}

const health::NodeLinkDiag* findNodeDiag(uint32_t nodeId) {
    if (nodeId == 0U) return nullptr;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (g_nodeDiag[i].nodeId == nodeId) return &g_nodeDiag[i];
    }
    return nullptr;
}

// Learned wheel norms persist in NVS per C3 node so ignition cycles do not force relearning
// on a wheel that is already wearing out. Learning stops after 1 h (kBaselineMatureSamples).
struct S3NormBlob {
    uint32_t             version;
    uint8_t              slot;
    uint8_t              side;
    uint8_t              vehicleClass;
    uint8_t              reserved;
    rules::SavedAxleNorm norm;
};
static constexpr uint32_t kS3NormBlobVersion = 1U;
static constexpr uint32_t kS3NormSaveSamples = 240U; // ~2 min of driving on dual-channel / ~4 min on single-channel
uint32_t                  g_normSavedNodeIds[kMaxTrackedNodes] = {};
uint32_t                  g_normSavedSamples[kMaxTrackedNodes] = {};

uint32_t* findOrAllocNormSavedCounter(uint32_t nodeId) {
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (g_normSavedNodeIds[i] == nodeId) return &g_normSavedSamples[i];
    }
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (g_normSavedNodeIds[i] == 0U) {
            g_normSavedNodeIds[i] = nodeId;
            g_normSavedSamples[i] = 0U;
            return &g_normSavedSamples[i];
        }
    }
    return nullptr;
}

void formatNormKey(uint32_t nodeId, char out[16]) {
    std::snprintf(out, 16, "b_%06X", static_cast<unsigned>(nodeId & 0xFFFFFFU));
}

void loadNodeNormFromNvs(uint32_t nodeId, rules::WheelSlot slot, rules::WheelSide side) {
    if (nodeId == 0U || slot == rules::SLOT_UNASSIGNED) return;
    char key[16];
    formatNormKey(nodeId, key);
    static S3NormBlob blob;
    g_prefs.begin("tb_s3", true);
    const bool ok = (g_prefs.getBytesLength(key) == sizeof(blob)) &&
                    (g_prefs.getBytes(key, &blob, sizeof(blob)) == sizeof(blob));
    g_prefs.end();
    if (!ok ||
        blob.version != kS3NormBlobVersion ||
        blob.slot != static_cast<uint8_t>(slot) ||
        blob.side != static_cast<uint8_t>(side) ||
        blob.vehicleClass != static_cast<uint8_t>(g_rules.config().vehicleClass)) {
        return;
    }
    if (g_rules.importNorm(nodeId, blob.norm)) {
        if (uint32_t* saved = findOrAllocNormSavedCounter(nodeId)) {
            *saved = blob.norm.wheel[0].samples + blob.norm.wheel[1].samples;
        }
    }
}

void saveNodeNormsIfLearned() {
    const auto* nodes = g_rules.nodes();
    static S3NormBlob blob;
    bool prefsOpen = false;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const auto& n = nodes[i];
        if (!n.used || !n.online || n.slot == rules::SLOT_UNASSIGNED) continue;
        const uint32_t nid = n.telemetry.nodeId;
        if (nid == 0U) continue;

        blob = S3NormBlob{};
        if (!g_rules.exportNorm(nid, blob.norm)) continue;
        const uint32_t samples = blob.norm.wheel[0].samples + blob.norm.wheel[1].samples;
        uint32_t* saved = findOrAllocNormSavedCounter(nid);
        if (!saved || samples < *saved + kS3NormSaveSamples) continue;

        blob.version      = kS3NormBlobVersion;
        blob.slot         = static_cast<uint8_t>(n.slot);
        blob.side         = static_cast<uint8_t>(n.side);
        blob.vehicleClass = static_cast<uint8_t>(g_rules.config().vehicleClass);

        if (!prefsOpen) {
            g_prefs.begin("tb_s3", false);
            prefsOpen = true;
        }
        char key[16];
        formatNormKey(nid, key);
        if (g_prefs.putBytes(key, &blob, sizeof(blob)) == sizeof(blob)) {
            *saved = samples;
        }
    }
    if (prefsOpen) {
        g_prefs.end();
    }
}

void forgetAllNodeNorms() {
    g_rules.resetBaselines();
    g_prefs.begin("tb_s3", false);
    const auto* nodes = g_rules.nodes();
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (nodes[i].used && nodes[i].telemetry.nodeId != 0U) {
            char key[16];
            formatNormKey(nodes[i].telemetry.nodeId, key);
            if (g_prefs.isKey(key)) g_prefs.remove(key);
        }
        if (g_normSavedNodeIds[i] != 0U) {
            char key[16];
            formatNormKey(g_normSavedNodeIds[i], key);
            if (g_prefs.isKey(key)) g_prefs.remove(key);
            g_normSavedSamples[i] = 0U;
        }
    }
    g_prefs.end();
}

// Re-apply the axle slot saved for this node (BLE "MAP:" or CLI "map") the first time it is seen
// after power-up. Without this the saved mapping was never read back, and front / rear depended on
// which node happened to transmit first.
void restoreNodeSlotFromNvs(uint32_t nodeId) {
    char key[16];
    std::snprintf(key, sizeof(key), "n_%06X", static_cast<unsigned>(nodeId));
    g_prefs.begin("tb_s3", true);
    const uint8_t packed = g_prefs.getUChar(key, 0);
    g_prefs.end();
    // Low nibble = slot (1..5), bits 4..5 = wheel side (0 both, 1 left, 2 right). Values written by
    // older firmware are plain slots, i.e. side "both".
    const uint8_t slot = packed & 0x0FU;
    const uint8_t side = (packed >> 4) & 0x03U;
    if (slot >= rules::SLOT_TRACTOR_A1 && slot <= rules::SLOT_TRAILER_A3 && side <= rules::SIDE_RIGHT) {
        const auto wheelSlot = static_cast<rules::WheelSlot>(slot);
        const auto wheelSide = static_cast<rules::WheelSide>(side);
        g_rules.assignNodeSlot(nodeId, wheelSlot, wheelSide);
        loadNodeNormFromNvs(nodeId, wheelSlot, wheelSide);
    }
}

can2::AxleTelemetry* getOrCreateCanNode(uint32_t nodeId) {
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (g_tractorNodes[i].nodeId == nodeId) {
            return &g_tractorNodes[i];
        }
        if (g_tractorNodes[i].nodeId == 0U) {
            g_tractorNodes[i].nodeId = nodeId;
            restoreNodeSlotFromNvs(nodeId);
            return &g_tractorNodes[i];
        }
    }
    return nullptr;
}

// Wall clock. Without a modem the unit has no time source at all, so the epoch restarts at
// 1970-01-01T00:00:00Z on every power-up: the timestamps are plainly "time since boot", and
// g_bootId (also in the SD file names) is what orders the sessions. A host on USB can supply the real
// time with the "time <epoch>" command; from then on events and SD files carry real dates.
uint32_t currentUtcEpoch(uint32_t nowMs) {
    if (g_clockSet) {
        return g_clockBaseEpoch + (nowMs - g_clockBaseMs) / 1000U;
    }
#if TECHBIT_ENABLE_LTE
    return g_lte.currentUtcEpoch(nowMs);
#else
    return nowMs / 1000U;
#endif
}

bool lteModemOnline() {
#if TECHBIT_ENABLE_LTE
    return g_lte.isModemOnline();
#else
    return false;
#endif
}

unsigned ltePendingCount() {
#if TECHBIT_ENABLE_LTE
    return static_cast<unsigned>(g_lte.pendingCount());
#else
    return 0U;
#endif
}

// Cabin LEDs / buzzer: no-ops when the hardware is not fitted (TECHBIT_ENABLE_* = 0).
void setStatusLeds(bool green, bool yellow, bool red) {
#if TECHBIT_ENABLE_STATUS_LEDS
    digitalWrite(PIN_LED_GREEN, green ? HIGH : LOW);
    digitalWrite(PIN_LED_YELLOW, yellow ? HIGH : LOW);
    digitalWrite(PIN_LED_RED, red ? HIGH : LOW);
#else
    (void)green;
    (void)yellow;
    (void)red;
#endif
}

void setBuzzer(bool on) {
#if TECHBIT_ENABLE_BUZZER
    digitalWrite(PIN_BUZZER, on ? HIGH : LOW);
#else
    (void)on;
#endif
}

void deriveS3DeviceId() {
    uint8_t mac[6] = {};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    std::snprintf(g_deviceId, sizeof(g_deviceId), "S3_%02X%02X%02X", mac[3], mac[4], mac[5]);
}

void saveMappingAndIdsToNvs() {
    g_prefs.begin("tb_s3", false);
    g_prefs.putString("tractor_id", g_rules.tractorId());
    g_prefs.putString("trailer_id", g_rules.trailerId());
    const auto* nodes = g_rules.nodes();
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (!nodes[i].used) continue;
        char key[16];
        std::snprintf(key, sizeof(key), "n_%06X", static_cast<unsigned>(nodes[i].telemetry.nodeId));
        if (nodes[i].slot != rules::SLOT_UNASSIGNED) {
            g_prefs.putUChar(key, static_cast<uint8_t>(static_cast<uint8_t>(nodes[i].slot) |
                                                       (static_cast<uint8_t>(nodes[i].side) << 4)));
        } else if (g_prefs.isKey(key)) {
            g_prefs.remove(key); // Node lost its slot to another one: do not restore the stale mapping
        }
    }
    g_prefs.end();
}

void loadStateFromNvs() {
    g_prefs.begin("tb_s3", false);
    String trId = g_prefs.getString("tractor_id", "TR_001");
    String tlId = g_prefs.getString("trailer_id", "");
    g_rules.setAssetIds(trId.c_str(), tlId.c_str());

    rules::RuleConfig& cfg = g_rules.config();
    cfg.vehicleClass        = (g_prefs.getUChar("veh_cls", static_cast<uint8_t>(cfg.vehicleClass)) == 1)
                                  ? rules::VEHICLE_TRUCK
                                  : rules::VEHICLE_CROSSOVER;
#if TECHBIT_ENABLE_TEMP
    cfg.tempWarnC           = g_prefs.getFloat("t_warn", cfg.tempWarnC);
    cfg.tempCritC           = g_prefs.getFloat("t_crit", cfg.tempCritC);
    cfg.axleTempDeltaWarnC  = g_prefs.getFloat("dt_warn", cfg.axleTempDeltaWarnC);
    cfg.axleTempDeltaCritC  = g_prefs.getFloat("dt_crit", cfg.axleTempDeltaCritC);
#else
    cfg.tempRulesEnabled    = false;
#endif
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

    g_bootId = g_prefs.getUInt("boot_n", 0) + 1U;
    g_prefs.putUInt("boot_n", g_bootId);
    g_prefs.end();
}

void saveConfigToNvs() {
    const rules::RuleConfig& cfg = g_rules.config();
    g_prefs.begin("tb_s3", false);
    g_prefs.putUChar("veh_cls", static_cast<uint8_t>(cfg.vehicleClass));
#if TECHBIT_ENABLE_TEMP
    g_prefs.putFloat("t_warn", cfg.tempWarnC);
    g_prefs.putFloat("t_crit", cfg.tempCritC);
    g_prefs.putFloat("dt_warn", cfg.axleTempDeltaWarnC);
    g_prefs.putFloat("dt_crit", cfg.axleTempDeltaCritC);
#endif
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

void onEspNowRecvCb(const uint8_t* mac, const uint8_t* data, int len) {
    if (!mac || !data || len <= 0 || len > 250 || !g_espNowQueue) return;
    EspNowRxItem item{};
    std::memcpy(item.mac, mac, 6);
    item.len = static_cast<size_t>(len);
    std::memcpy(item.data, data, item.len);
    xQueueSendFromISR(g_espNowQueue, &item, nullptr);
}

void pairWithBridgeMac(const uint8_t bridgeMac[6], const char* trailerId) {
    if (!esp_now_is_peer_exist(bridgeMac)) {
        esp_now_peer_info_t peer = {};
        std::memcpy(peer.peer_addr, bridgeMac, 6);
        peer.channel = kEspNowChannel;
        peer.ifidx   = WIFI_IF_STA;
        if (kEspNowEnableEncryption) {
            peer.encrypt = true;
            std::memcpy(peer.lmk, kEspNowLmk, 16);
        }
        esp_now_add_peer(&peer);
    }

    uint8_t ack[8] = {
        espnow2::kMagicByte0, espnow2::kMagicByte1, kProtocolVersion, espnow2::PKT_PAIR_ACK, 0, 0, 0, 0
    };
    esp_now_send(bridgeMac, ack, sizeof(ack));
    if (trailerId && trailerId[0] != '\0') {
        g_rules.setAssetIds(g_rules.tractorId(), trailerId);
    }
}

void canRxTask(void* /*param*/) {
    CanFrame frame{};
    for (;;) {
        while (g_can.receiveFrame(frame)) {
            if (g_canRxQueue != nullptr) {
                if (xQueueSend(g_canRxQueue, &frame, 0) != pdTRUE) {
                    g_canQueueDropped.fetch_add(1U, std::memory_order_relaxed);
                }
            }
        }
        g_can.serviceRecovery();
        vTaskDelay(pdMS_TO_TICKS(2));
    }
}

void updateCabinMiniLedIndicator(const rules::CabinIndicatorState& ind, uint32_t nowMs) {
    if (nowMs < g_ledTestEndMs) {
        const bool blink = ((nowMs / 150U) % 2U) == 0U;
        setStatusLeds(false, blink, !blink);
        setBuzzer(false);
        return;
    }

    switch (ind.driverSeverity) {
        case rules::SEV_RED:
            setStatusLeds(false, false, true);
            setBuzzer(!g_buzzerMuted && ((nowMs % 600U) < 250U));
            break;
        case rules::SEV_YELLOW:
            setStatusLeds(false, true, false);
            setBuzzer(false);
            break;
        case rules::SEV_GREEN:
        case rules::SEV_SHADOW: // Strictly hidden from driver!
        default:
            setStatusLeds(ind.activeNodeCount > 0 || ((nowMs / 700U) % 2U) == 0U, false, false);
            setBuzzer(false);
            break;
    }
}

void triggerBlackBoxUpload(const rules::BurstTriggerEvent& trig, uint32_t nowMs) {
    const uint32_t epochSec = currentUtcEpoch(nowMs);
    char tsUtc[24];
    char uuid[40];
    rules::BlackBoxBuffer::formatIsoUtc(epochSec, tsUtc);
    // Without a real clock epochSec and the per-boot sequence both repeat after every power-up,
    // so the boot counter is mixed in to keep event UUIDs unique across ignition cycles.
    ++g_eventSeq;
    rules::BlackBoxBuffer::makeEventUuid(epochSec, trig.triggerNodeId, (g_bootId << 16) ^ g_eventSeq, uuid);

    can2::AxleTelemetry summaries[kMaxTrackedNodes];
    const uint8_t sumCount = g_rules.collectSummaries(summaries, kMaxTrackedNodes);

    const char* sevStr = (trig.severity == rules::SEV_RED)
                             ? "RED"
                             : (trig.severity == rules::SEV_SHADOW ? "SHADOW" : "YELLOW");

    static char jsonBuf[2400];
    g_blackBox.buildAnomalyBurstJson(
        jsonBuf, sizeof(jsonBuf),
        g_deviceId,
        g_rules.tractorId(),
        g_rules.trailerId(),
        tsUtc,
        uuid,
        sevStr,
        trig.triggerNodeId,
        trig.reason,
        summaries,
        sumCount);

#if TECHBIT_ENABLE_LTE
    g_lte.enqueuePayload(jsonBuf);
#endif
    g_sd.saveAnomalyBurst(g_eventSeq, trig.wheelCode, sevStr, jsonBuf);

    // Ask trigger C3 Node for raw detail chunk burst as well
    uint8_t cmd[8];
    can2::packMasterCmdFrame(can2::CMD_REQUEST_RAW_BURST, trig.triggerNodeId, cmd);
    g_can.sendExtendedFrame(can2::makeExtId(can2::MSG_MASTER_CMD, 0xFFFFFFU), cmd, 8);

    Serial.printf("\n[S3 BLACK BOX] %s Wheel=%s Reason=%s UTC=%s\n%s\n",
                  sevStr, trig.wheelCode, trig.reason, tsUtc, jsonBuf);
}

bool                    g_serialJson    = true;

void publishS3WorkbenchJson(uint32_t nowMs) {
    const auto& ind = g_rules.indicator();
    const char* sev = (ind.driverSeverity == rules::SEV_RED)
                          ? "RED"
                          : (ind.driverSeverity == rules::SEV_YELLOW ? "YELLOW" : "GREEN");
    const char* veh = (g_rules.config().vehicleClass == rules::VEHICLE_TRUCK) ? "truck" : "crossover";
    const uint32_t canRxSnap = g_can.rxCount();
    static char buf[4608]; // Summary + up to 12 nodes + Stage 2 health block
    size_t pos = 0U;
    auto appendChecked = [&](int n) {
        if (pos >= sizeof(buf) - 1U) return;
        if (n < 0) {
            buf[pos] = '\0';
            return;
        }
        const size_t avail = (sizeof(buf) - 1U) - pos;
        const size_t wrote = (static_cast<size_t>(n) < avail) ? static_cast<size_t>(n) : avail;
        pos += wrote;
    };

    appendChecked(std::snprintf(
        buf, sizeof(buf),
        "{\"type\":\"techbit_s3_master\",\"n\":%lu,\"boot\":%lu,\"tMs\":%lu,\"utc\":%lu,\"timeSet\":%s,"
        "\"fw\":\"%s\",\"mcu\":\"ESP32-S3\",\"deviceId\":\"%s\","
        "\"vehicleClass\":\"%s\",\"tractorId\":\"%s\",\"trailerId\":\"%s\",\"severity\":\"%s\",\"wheelCode\":\"%s\","
        "\"buzzerOn\":%s,\"activeNodes\":%u,\"offlineNodes\":%u,\"blackBoxRecs\":%u,"
        "\"bleActive\":%s,\"lteOnline\":%s,\"pendingQueue\":%u,\"shadow\":%s,\"silentPilot\":%s,"
        "\"sdMounted\":%s,\"sdEvents\":%lu,\"canRx\":%lu,\"nodes\":[",
        static_cast<unsigned long>(++g_lineSeq),
        static_cast<unsigned long>(g_bootId),
        static_cast<unsigned long>(nowMs),
        static_cast<unsigned long>(currentUtcEpoch(nowMs)),
        g_clockSet ? "true" : "false",
        kFirmwareVersion,
        g_deviceId,
        veh,
        g_rules.tractorId(),
        g_rules.trailerId()[0] ? g_rules.trailerId() : "",
        sev,
        ind.wheelCode,
        ind.buzzerOn ? "true" : "false",
        static_cast<unsigned>(ind.activeNodeCount),
        static_cast<unsigned>(ind.offlineNodeCount),
        static_cast<unsigned>(g_blackBox.size()),
        g_ble.isActive() ? "true" : "false",
        lteModemOnline() ? "true" : "false",
        ltePendingCount(),
        g_rules.config().shadowModeEnabled ? "true" : "false",
        g_rules.config().silentPilotMode ? "true" : "false",
        g_sd.isMounted() ? "true" : "false",
        static_cast<unsigned long>(g_sd.savedEvents()),
        static_cast<unsigned long>(canRxSnap)));

    bool first = true;
    const auto* nodes = g_rules.nodes();
    // Reserve ~1400 bytes at tail for the Stage 2 "health" block so it never truncates.
    for (uint8_t i = 0; i < kMaxTrackedNodes && pos + 1620U < sizeof(buf); ++i) {
        if (!nodes[i].used) continue;
        char nid[12];
        can2::formatNodeIdString(nodes[i].telemetry.nodeId, nid);
        appendChecked(std::snprintf(
            buf + pos, sizeof(buf) - pos,
            "%s{\"id\":\"%s\",\"slot\":%u,\"online\":%s,\"trailer\":%s,"
            "\"tL\":%.1f,\"tR\":%.1f,\"vL\":%.2f,\"vR\":%.2f,\"fL\":%u,\"fR\":%u,"
            "\"kL\":%.2f,\"kR\":%.2f,\"hfL\":%.2f,\"hfR\":%.2f,\"zL\":%.2f,\"zR\":%.2f,\"bReady\":%s}",
            first ? "" : ",",
            nid,
            static_cast<unsigned>(nodes[i].slot),
            nodes[i].online ? "true" : "false",
            nodes[i].fromTrailer ? "true" : "false",
            nodes[i].telemetry.tempLeftC,
            nodes[i].telemetry.tempRightC,
            nodes[i].telemetry.vibRmsLeft,
            nodes[i].telemetry.vibRmsRight,
            static_cast<unsigned>(nodes[i].telemetry.domFreqLeftHz),
            static_cast<unsigned>(nodes[i].telemetry.domFreqRightHz),
            nodes[i].telemetry.kurtosisLeft,
            nodes[i].telemetry.kurtosisRight,
            nodes[i].telemetry.hfEnergyLeft,
            nodes[i].telemetry.hfEnergyRight,
            nodes[i].baseLeft.lastZScore,
            nodes[i].baseRight.lastZScore,
            (nodes[i].baseLeft.ready || nodes[i].baseRight.ready) ? "true" : "false"));
        first = false;
    }
    appendChecked(std::snprintf(buf + pos, sizeof(buf) - pos, "]"));

    health::BusHealthSnapshot hSnap{};
    hSnap.canRx        = canRxSnap;
    hSnap.canDropped   = g_canQueueDropped.load(std::memory_order_relaxed);
    hSnap.canBusOff    = g_can.busOffRecoveries();
    hSnap.canRxMissed  = g_can.rxMissed();
    hSnap.canRxOverrun = g_can.rxOverrun();
    hSnap.maxLoopMs    = g_lastMaxLoopMs;
    hSnap.freeHeap     = ESP.getFreeHeap();
    hSnap.sdMounted    = g_sd.isMounted();

    pos = health::appendHealthJson(buf, sizeof(buf) - 1U, pos, hSnap, g_nodeDiag, kMaxTrackedNodes);
    appendChecked(std::snprintf(buf + pos, sizeof(buf) - pos, "}"));
    Serial.println(buf);
}

// One line per tracked node per second with everything the node sent and the state the rules hold
// for it. The summary line above is kept as it is for the workbench; these lines are what a host
// logger records, so a drive can be analysed (or replayed through the rules) without loss.
void publishAxleLines(uint32_t nowMs) {
    static char buf[800];
    const auto* nodes = g_rules.nodes();
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const rules::TrackedAxleNode& nd = nodes[i];
        if (!nd.used) continue;
        const can2::AxleTelemetry& t = nd.telemetry;
        const health::NodeLinkDiag* diag = findNodeDiag(t.nodeId);
        char nid[12];
        can2::formatNodeIdString(t.nodeId, nid);
        const char* side = (nd.side == rules::SIDE_LEFT) ? "L" : ((nd.side == rules::SIDE_RIGHT) ? "R" : "B");
        std::snprintf(
            buf, sizeof(buf),
            "{\"type\":\"techbit_axle\",\"n\":%lu,\"boot\":%lu,\"tMs\":%lu,\"id\":\"%s\",\"slot\":%u,\"side\":\"%s\","
            "\"paired\":%s,\"online\":%s,\"trailer\":%s,\"seq\":%u,\"flags\":%u,\"up\":%lu,"
            "\"tL\":%.2f,\"tR\":%.2f,\"vL\":%.3f,\"vR\":%.3f,\"pkL\":%.2f,\"pkR\":%.2f,\"crL\":%.2f,\"crR\":%.2f,"
            "\"fL\":%u,\"fR\":%u,\"kL\":%.2f,\"kR\":%.2f,\"hfL\":%.3f,\"hfR\":%.3f,"
            "\"tonL\":%.2f,\"tonR\":%.2f,\"lowL\":%.3f,\"lowR\":%.3f,"
            "\"zL\":%.2f,\"zR\":%.2f,\"bL\":%s,\"bR\":%s,\"mvL\":%s,\"mvR\":%s,\"silL\":%s,\"silR\":%s,\"yMs\":%lu,\"rMs\":%lu,\"yLatch\":%s,\"rLatch\":%s,"
            "\"hotR\":%s,\"reason\":\"%s\",\"rx\":%lu,\"lost\":%lu,\"resync\":%lu,\"offlineSec\":%lu}",
            static_cast<unsigned long>(++g_lineSeq),
            static_cast<unsigned long>(g_bootId),
            static_cast<unsigned long>(nowMs),
            nid,
            static_cast<unsigned>(nd.slot),
            side,
            nd.pairedNow ? "true" : "false",
            nd.online ? "true" : "false",
            nd.fromTrailer ? "true" : "false",
            static_cast<unsigned>(t.seq),
            static_cast<unsigned>(t.statusFlags),
            static_cast<unsigned long>(nd.uptimeSec),
            t.tempLeftC, t.tempRightC, t.vibRmsLeft, t.vibRmsRight,
            t.vibPeakLeft, t.vibPeakRight, t.crestLeft, t.crestRight,
            static_cast<unsigned>(t.domFreqLeftHz), static_cast<unsigned>(t.domFreqRightHz),
            t.kurtosisLeft, t.kurtosisRight, t.hfEnergyLeft, t.hfEnergyRight,
            t.tonalityLeft, t.tonalityRight, t.bandLowLeft, t.bandLowRight,
            nd.baseLeft.lastZScore, nd.baseRight.lastZScore,
            nd.baseLeft.ready ? "true" : "false",
            nd.baseRight.ready ? "true" : "false",
            nd.baseLeft.moving ? "true" : "false",
            nd.baseRight.moving ? "true" : "false",
            nd.baseLeft.silent ? "true" : "false",
            nd.baseRight.silent ? "true" : "false",
            static_cast<unsigned long>(nd.yellowAccumMs),
            static_cast<unsigned long>(nd.redAccumMs),
            nd.yellowLatched ? "true" : "false",
            nd.redLatched ? "true" : "false",
            nd.rightIsHotSide ? "true" : "false",
            nd.lastReason[0] ? nd.lastReason : "NORMAL",
            static_cast<unsigned long>(diag ? diag->rxFrames : 0U),
            static_cast<unsigned long>(diag ? diag->lostTelemetry : 0U),
            static_cast<unsigned long>(diag ? diag->resyncs : 0U),
            static_cast<unsigned long>(diag ? diag->offlineSec : 0U));
        Serial.println(buf);
    }
}

void printStatus() {
    const auto& ind = g_rules.indicator();
    const auto& cfg = g_rules.config();
    Serial.printf("\n=== TechBIT S3 Master (%s) Tractor=%s Trailer=%s ===\n",
                  g_deviceId, g_rules.tractorId(),
                  g_rules.trailerId()[0] ? g_rules.trailerId() : "NONE");
    Serial.printf("LED=%u(det=%u) Code=%s ActiveNodes=%u Offline=%u BlackBoxRecs=%u BLE=%s LTE=%s PendingQ=%u Shadow=%s SilentPilot=%s CfgV=%lu\n",
                  static_cast<unsigned>(ind.driverSeverity),
                  static_cast<unsigned>(ind.detectedSeverity),
                  ind.wheelCode,
                  ind.activeNodeCount,
                  ind.offlineNodeCount,
                  g_blackBox.size(),
                  g_ble.isActive() ? "ON(15m)" : "OFF",
                  TECHBIT_ENABLE_LTE ? (lteModemOnline() ? "ONLINE" : "OFFLINE") : "DISABLED",
                  ltePendingCount(),
                  cfg.shadowModeEnabled ? "ON" : "OFF",
                  cfg.silentPilotMode ? "ON" : "OFF",
                  static_cast<unsigned long>(cfg.configVersion));
    Serial.printf("Boot=%lu TFT=%s(%s) SD=%s(%lu/%luMB rows=%lu events=%lu) CAN_RX=%lu drop=%lu busOff=%lu miss=%lu ovr=%lu loopMax=%lums heap=%luB\n",
                  static_cast<unsigned long>(g_bootId),
                  g_display.isReady() ? "OK" : "ERR",
                  g_display.usingPsram() ? "PSRAM" : "BAND",
                  g_sd.isMounted() ? "MOUNTED" : "ABSENT",
                  static_cast<unsigned long>(g_sd.usedMb()),
                  static_cast<unsigned long>(g_sd.totalMb()),
                  static_cast<unsigned long>(g_sd.loggedRows()),
                  static_cast<unsigned long>(g_sd.savedEvents()),
                  static_cast<unsigned long>(g_can.rxCount()),
                  static_cast<unsigned long>(g_canQueueDropped.load(std::memory_order_relaxed)),
                  static_cast<unsigned long>(g_can.busOffRecoveries()),
                  static_cast<unsigned long>(g_can.rxMissed()),
                  static_cast<unsigned long>(g_can.rxOverrun()),
                  static_cast<unsigned long>(g_lastMaxLoopMs),
                  static_cast<unsigned long>(ESP.getFreeHeap()));
#if TECHBIT_ENABLE_TEMP
    Serial.printf("Class=%s tWarn=%.0fC dtWarn=%.0fC kurt=%.1f hf=%.2f z=%.1f/%.1f blMin=%lus yMs=%lu\n",
                  (cfg.vehicleClass == rules::VEHICLE_TRUCK) ? "TRUCK" : "CROSSOVER",
                  cfg.tempWarnC, cfg.axleTempDeltaWarnC, cfg.kurtosisWarn, cfg.hfEnergyWarn,
                  cfg.zScoreWarn, cfg.zScoreCrit,
                  static_cast<unsigned long>(cfg.baselineMinSamples),
                  static_cast<unsigned long>(cfg.yellowConfirmMs));
#else
    Serial.printf("Class=%s Mode=VIB_ONLY vib=%.1f/%.1f kurt=%.1f hf=%.2f z=%.1f/%.1f blMin=%lus yMs=%lu\n",
                  (cfg.vehicleClass == rules::VEHICLE_TRUCK) ? "TRUCK" : "CROSSOVER",
                  cfg.vibWarnRmsMmS, cfg.vibCritRmsMmS, cfg.kurtosisWarn, cfg.hfEnergyWarn,
                  cfg.zScoreWarn, cfg.zScoreCrit,
                  static_cast<unsigned long>(cfg.baselineMinSamples),
                  static_cast<unsigned long>(cfg.yellowConfirmMs));
#endif
    const auto* nodes = g_rules.nodes();
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (!nodes[i].used) continue;
        char nid[12];
        char code[12];
        can2::formatNodeIdString(nodes[i].telemetry.nodeId, nid);
        if (nodes[i].slot == rules::SLOT_UNASSIGNED) {
            std::snprintf(code, sizeof(code), "UNMAPPED");
        } else {
            rules::formatWheelCode(nodes[i].slot, nodes[i].side == rules::SIDE_RIGHT, code);
            if (nodes[i].side == rules::SIDE_BOTH) code[2] = '\0'; // Two-channel axle node: "T1", not "T1-L"
        }
        Serial.printf("  node %s slot=%u (%s)%s %s\n",
                      nid, static_cast<unsigned>(nodes[i].slot), code,
                      nodes[i].pairedNow ? " paired L+R" : "",
                      nodes[i].online ? "ONLINE" : "OFFLINE");
    }
    Serial.println("CLI: status | ack | time <epoch> | map <nodeId> <1..5> [L|R] | shadow on|off | pilot silent on|off | ble on | ble off | cfg <json> | sd | disp | sim | dump\n");
}

void handleSerialCmd(const char* line) {
    if (std::strcmp(line, "status") == 0) {
        printStatus();
    } else if (std::strcmp(line, "ack") == 0) {
        const bool cleared = g_rules.acknowledgeHeldAlarms();
        g_buzzerMuted = true;
        g_dispDirty   = true;
        Serial.printf("[S3 Master] Alarm acknowledged (heldCleared=%s).\n", cleared ? "YES" : "NO");
    } else if (std::strcmp(line, "json") == 0) {
        g_serialJson = true;
    } else if (std::strcmp(line, "human") == 0) {
        g_serialJson = false;
    } else if (std::strcmp(line, "ble on") == 0) {
        g_ble.enableFor15Min(millis(), &g_rules);
    } else if (std::strcmp(line, "ble off") == 0) {
        g_ble.disable();
    } else if (std::strncmp(line, "tractor ", 8) == 0) {
        const char* id = line + 8;
        if (!rules::isValidAssetId(id, 15U)) {
            Serial.println("[S3 Master] ERR tractor ID must be 1..15 chars matching [A-Za-z0-9_.-]");
        } else {
            g_rules.setAssetIds(id, g_rules.trailerId());
            saveMappingAndIdsToNvs();
        }
    } else if (std::strncmp(line, "trailer ", 8) == 0) {
        const char* id = line + 8;
        if (std::strcmp(id, "none") == 0) {
            g_rules.setAssetIds(g_rules.tractorId(), "");
            saveMappingAndIdsToNvs();
        } else if (!rules::isValidAssetId(id, 15U)) {
            Serial.println("[S3 Master] ERR trailer ID must be 1..15 chars [A-Za-z0-9_.-] or 'none'");
        } else {
            g_rules.setAssetIds(g_rules.tractorId(), id);
            saveMappingAndIdsToNvs();
        }
    } else if (std::strcmp(line, "shadow on") == 0 || std::strcmp(line, "shadow off") == 0) {
        g_rules.config().shadowModeEnabled = (std::strcmp(line, "shadow on") == 0);
        saveConfigToNvs();
        Serial.printf("[S3 Master] Shadow early-drift logging -> %s\n",
                      g_rules.config().shadowModeEnabled ? "ON" : "OFF");
    } else if (std::strcmp(line, "pilot silent on") == 0 || std::strcmp(line, "pilot silent off") == 0) {
        g_rules.config().silentPilotMode = (std::strcmp(line, "pilot silent on") == 0);
        saveConfigToNvs();
        g_sd.logSystemEvent(millis(), g_rules.config().silentPilotMode ? "PILOT_SILENT_ON" : "PILOT_SILENT_OFF");
        Serial.printf("[S3 Master] Silent Pilot mode (record-only, cab GREEN) -> %s\n",
                      g_rules.config().silentPilotMode ? "ON" : "OFF");
    } else if (std::strcmp(line, "relearn") == 0) {
        forgetAllNodeNorms();
        Serial.println("[S3 Master] Auto-Baseline reset, saved norms erased — learning new vehicle norm.");
    } else if (std::strcmp(line, "vehicle crossover") == 0) {
        g_rules.config().vehicleClass = rules::VEHICLE_CROSSOVER;
        forgetAllNodeNorms();
        saveConfigToNvs();
        Serial.println("[S3 Master] Vehicle class -> CROSSOVER (Hyundai Santa Fe MVP)");
    } else if (std::strcmp(line, "vehicle truck") == 0) {
        g_rules.config().vehicleClass = rules::VEHICLE_TRUCK;
        forgetAllNodeNorms();
        saveConfigToNvs();
        Serial.println("[S3 Master] Vehicle class -> TRUCK (40t)");
    } else if (std::strcmp(line, "log features") == 0 || std::strcmp(line, "log fft") == 0 ||
               std::strcmp(line, "log raw") == 0) {
        Serial.printf("[S3 Master] Log mode acknowledged: %s\n", line + 4);
    } else if (std::strncmp(line, "map ", 4) == 0) {
        // map <NODE_ID> <SLOT> [L|R]: e.g. "map C3_A1B2C3 1 L".
        // Slots: 1=T1 (front), 2=T2 (rear), 3..5=P1..P3 (trailer). L / R marks a single-sensor module
        // mounted at that wheel; an L and an R module on the same slot are evaluated as one axle.
        const char* arg = line + 4;
        if (std::strncmp(arg, "C3_", 3) == 0) arg += 3;
        char* end = nullptr;
        const uint32_t nid  = static_cast<uint32_t>(std::strtoul(arg, &end, 16)) & 0xFFFFFFU;
        char* sideArg = nullptr;
        const int slot = (end != nullptr) ? static_cast<int>(std::strtol(end, &sideArg, 10)) : 0;
        rules::WheelSide side = rules::SIDE_BOTH;
        bool sideOk = true;
        while (sideArg != nullptr && *sideArg == ' ') ++sideArg;
        if (sideArg != nullptr && *sideArg != '\0') {
            if ((*sideArg == 'L' || *sideArg == 'l') && sideArg[1] == '\0') {
                side = rules::SIDE_LEFT;
            } else if ((*sideArg == 'R' || *sideArg == 'r') && sideArg[1] == '\0') {
                side = rules::SIDE_RIGHT;
            } else {
                sideOk = false;
            }
        }
        // Only nodes already seen on the bus can be mapped (a mistyped id would otherwise create a
        // phantom entry), and a slot belongs to one node: whoever held it before becomes unassigned.
        bool known = false;
        const auto* tracked = g_rules.nodes();
        for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
            if (tracked[i].used && tracked[i].telemetry.nodeId == nid) known = true;
        }
        if (nid == 0U || slot < 1 || slot > 5 || !sideOk) {
            Serial.println("[S3 Master] Usage: map <NODE_ID> <1..5> [L|R]  (1=T1 front, 2=T2 rear, 3..5=P1..P3; "
                           "L/R = single-sensor module at the left/right wheel)");
        } else if (!known) {
            Serial.printf("[S3 Master] Node C3_%06X has not been seen on the bus yet (see \"status\")\n",
                          static_cast<unsigned>(nid));
        } else {
            g_rules.mapNodeSlotExclusive(nid, static_cast<rules::WheelSlot>(slot), side);
            forgetAllNodeNorms();
            saveMappingAndIdsToNvs();
            Serial.printf("[S3 Master] Node C3_%06X mapped to slot %d%s and saved\n",
                          static_cast<unsigned>(nid), slot,
                          side == rules::SIDE_LEFT ? " (left wheel)" : (side == rules::SIDE_RIGHT ? " (right wheel)" : ""));
        }
    } else if (std::strncmp(line, "cfg ", 4) == 0) {
        if (rules::applyJsonConfigUpdate(line + 4, g_rules.config())) {
            saveConfigToNvs();
            Serial.printf("[S3 Master] Updated remote config to v%lu\n",
                          static_cast<unsigned long>(g_rules.config().configVersion));
        }
    } else if (std::strncmp(line, "time ", 5) == 0) {
        // time <UNIX_EPOCH_SECONDS>: the unit has no clock of its own, the host logger sets it on connect
        const uint32_t epoch = static_cast<uint32_t>(std::strtoul(line + 5, nullptr, 10));
        if (epoch >= 1700000000UL) {
            const uint32_t nowMs = millis();
            g_clockSet       = true;
            g_clockBaseEpoch = epoch;
            g_clockBaseMs    = nowMs;
            char iso[24];
            rules::BlackBoxBuffer::formatIsoUtc(epoch, iso);
            Serial.printf("{\"type\":\"techbit_time\",\"n\":%lu,\"boot\":%lu,\"tMs\":%lu,\"utc\":%lu,\"iso\":\"%s\"}\n",
                          static_cast<unsigned long>(++g_lineSeq),
                          static_cast<unsigned long>(g_bootId),
                          static_cast<unsigned long>(nowMs),
                          static_cast<unsigned long>(epoch), iso);
            char msg[48];
            std::snprintf(msg, sizeof(msg), "TIME_SET %s", iso);
            g_sd.logSystemEvent(nowMs, msg);
        } else {
            Serial.println("[S3 Master] Usage: time <unix_epoch_seconds>");
        }
    } else if (std::strcmp(line, "sd") == 0) {
        if (!g_sd.isMounted()) {
            g_sd.remount();
        } else {
            g_sd.refreshUsageStats();
        }
        Serial.printf("[S3 SD] mounted=%s totalMB=%lu usedMB=%lu rows=%lu events=%lu\n",
                      g_sd.isMounted() ? "true" : "false",
                      static_cast<unsigned long>(g_sd.totalMb()),
                      static_cast<unsigned long>(g_sd.usedMb()),
                      static_cast<unsigned long>(g_sd.loggedRows()),
                      static_cast<unsigned long>(g_sd.savedEvents()));
    } else if (std::strcmp(line, "disp") == 0) {
        g_ledTestEndMs = millis() + 3000U;
        g_lastDispMs   = 0U;
        Serial.println("[S3 TFT] Display & LED self-test active for 3s.");
    } else if (std::strcmp(line, "sim") == 0) {
        rules::BurstTriggerEvent sim{};
        sim.triggered     = true;
        sim.severity      = rules::SEV_YELLOW;
        sim.triggerNodeId = 0x998877U;
        std::snprintf(sim.wheelCode, sizeof(sim.wheelCode), "P2-L");
#if TECHBIT_ENABLE_TEMP
        std::snprintf(sim.reason, sizeof(sim.reason), "TEMP_DELTA_HIGH");
#else
        std::snprintf(sim.reason, sizeof(sim.reason), "ML_BEARING_IMPULSE");
#endif
        triggerBlackBoxUpload(sim, millis());
    } else if (std::strcmp(line, "dump") == 0) {
        printStatus();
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

} // namespace

void setup() {
    pinMode(PIN_TFT_CS, OUTPUT);
    digitalWrite(PIN_TFT_CS, HIGH);
    pinMode(PIN_SD_CS, OUTPUT);
    digitalWrite(PIN_SD_CS, HIGH);

    OtaManager::confirmAppValidAfterSelfTest();

#if TECHBIT_ENABLE_STATUS_LEDS
    pinMode(PIN_LED_GREEN, OUTPUT);
    pinMode(PIN_LED_YELLOW, OUTPUT);
    pinMode(PIN_LED_RED, OUTPUT);
#endif
#if TECHBIT_ENABLE_BUZZER
    pinMode(PIN_BUZZER, OUTPUT);
#endif
    pinMode(PIN_BTN_SERVICE, INPUT_PULLUP);

    Serial.setTxBufferSize(6144);
    Serial.begin(115200);
    delay(350);

    deriveS3DeviceId();
    g_rules.init();
    loadStateFromNvs();
    g_blackBox.reset();

    WiFi.mode(WIFI_STA);
    if (kEspNowUseLongRange) {
        esp_wifi_set_protocol(WIFI_IF_STA,
                              WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N | WIFI_PROTOCOL_LR);
    }
    esp_wifi_set_channel(kEspNowChannel, WIFI_SECOND_CHAN_NONE);

    if (esp_now_init() == ESP_OK) {
        if (kEspNowEnableEncryption) {
            esp_now_set_pmk(kEspNowPmk);
        }
        esp_now_register_recv_cb(onEspNowRecvCb);
    }

    if (!g_can.begin(PIN_CAN_TX, PIN_CAN_RX)) {
        Serial.println("[S3 Master] ERROR: Failed to initialize TWAI CAN @ 500 kbps!");
    }
#if TECHBIT_ENABLE_LTE
    g_lte.begin(PIN_LTE_RX, PIN_LTE_TX, PIN_LTE_PWRKEY, kDefaultIngestUrl);
#endif
    g_display.begin();
    g_sd.begin(g_bootId);
    {
        char bootMsg[96];
        std::snprintf(bootMsg, sizeof(bootMsg), "BOOT device=%s fw=%s can=%s tft=%s",
                      g_deviceId, kFirmwareVersion,
                      g_can.isReady() ? "OK" : "ERR",
                      g_display.isReady() ? "OK" : "ERR");
        g_sd.logSystemEvent(millis(), bootMsg);
    }

    g_canRxQueue  = xQueueCreate(48, sizeof(CanFrame));
    g_espNowQueue = xQueueCreate(16, sizeof(EspNowRxItem));
    xTaskCreatePinnedToCore(canRxTask, "can_rx_task", 4096, nullptr, 3, nullptr, 0);

    g_lastEvalMs = millis();
    printStatus();
}

void loop() {
    const uint32_t nowMs = millis();

    // 1. Ingest Tractor CAN frames (Front + Rear C3 Nodes)
    CanFrame canRx{};
    while (g_canRxQueue && xQueueReceive(g_canRxQueue, &canRx, 0) == pdTRUE) {
        if (!canRx.extended) continue;
        const uint8_t  type   = can2::extractMsgType(canRx.id);
        const uint32_t nodeId = can2::extractNodeId(canRx.id);

        if (type == can2::MSG_HEARTBEAT) {
            can2::NodeHeartbeat hb{};
            hb.nodeId = nodeId;
            can2::unpackHeartbeatFrame(canRx.data, hb);
            g_rules.onNodeHeartbeat(hb, false, nowMs);
            getOrCreateCanNode(nodeId);
            if (health::NodeLinkDiag* diag = findOrCreateNodeDiag(nodeId)) {
                ++diag->rxFrames;
                health::noteHeartbeatUptime(*diag, hb.uptimeSec, nowMs);
            }
        } else if (type == can2::MSG_AXLE_VIB ||
                   type == can2::MSG_AXLE_ML_FEATURES ||
                   type == can2::MSG_AXLE_TEMP_META) {
            can2::AxleTelemetry* t = getOrCreateCanNode(nodeId);
            if (t) {
                health::NodeLinkDiag* diag = findOrCreateNodeDiag(nodeId);
                if (diag) ++diag->rxFrames;
                if (type == can2::MSG_AXLE_VIB) {
                    can2::unpackAxleVibFrame(canRx.data, *t);
                } else if (type == can2::MSG_AXLE_ML_FEATURES) {
                    can2::unpackAxleMlFeaturesFrame(canRx.data, *t);
                } else {
                    can2::unpackAxleTempFrame(canRx.data, *t);
                    if (diag) health::noteTelemetrySeq(*diag, t->seq, nowMs);
                    g_rules.onAxleTelemetry(*t, false, nowMs);
                }
            }
        }
    }

    // 2. Ingest Trailer ESP-NOW packets
    EspNowRxItem espRx{};
    while (g_espNowQueue && xQueueReceive(g_espNowQueue, &espRx, 0) == pdTRUE) {
        espnow2::TrailerTelemetryPacket tp{};
        if (espnow2::validateTelemetryPacket(espRx.data, espRx.len, tp)) {
            const uint8_t cnt = (tp.nodeCount <= espnow2::kMaxNodesPerBridgePacket)
                                    ? tp.nodeCount
                                    : espnow2::kMaxNodesPerBridgePacket;
            // Restore saved NVS slot once when a trailer node is first seen after reboot
            const auto* existingNodes = g_rules.nodes();
            for (uint8_t i = 0; i < cnt; ++i) {
                const uint32_t nid = tp.nodes[i].nodeId;
                if (nid == 0U) continue;
                bool seen = false;
                for (uint8_t j = 0; j < kMaxTrackedNodes; ++j) {
                    if (existingNodes[j].used && existingNodes[j].telemetry.nodeId == nid) {
                        seen = true;
                        break;
                    }
                }
                if (!seen) {
                    restoreNodeSlotFromNvs(nid);
                }
            }
            g_rules.onTrailerEspNowPacket(tp, nowMs);
            for (uint8_t i = 0; i < cnt; ++i) {
                const uint32_t nid = tp.nodes[i].nodeId;
                if (nid == 0U) continue;
                if (health::NodeLinkDiag* diag = findOrCreateNodeDiag(nid)) {
                    // Trailer bridge re-sends cached records with unchanged seq for up to 5s after a node drops
                    if (!diag->haveSeq || tp.nodes[i].seq != diag->lastSeq) {
                        ++diag->rxFrames;
                        health::noteTelemetrySeq(*diag, tp.nodes[i].seq, nowMs);
                    }
                }
            }
        } else if (espRx.len == sizeof(espnow2::TrailerDiscoveryPacket) &&
                   espRx.data[0] == espnow2::kMagicByte0 &&
                   espRx.data[3] == espnow2::PKT_DISCOVERY) {
            // Auto-pair in Service BLE Mode or if no trailer paired yet
            const auto* dp = reinterpret_cast<const espnow2::TrailerDiscoveryPacket*>(espRx.data);
            if (g_ble.isActive() || g_rules.trailerId()[0] == '\0') {
                pairWithBridgeMac(espRx.mac, dp->trailerId);
            }
        }
    }

    // 3. Enclosure Button: acknowledges active/held alarm first, otherwise toggles 15 min BLE Installer Mode
    if (digitalRead(PIN_BTN_SERVICE) == LOW && (nowMs - g_lastBtnMs > 400U)) {
        g_lastBtnMs = nowMs;
        if (g_rules.indicator().driverSeverity >= rules::SEV_YELLOW) {
            g_rules.acknowledgeHeldAlarms();
            g_buzzerMuted = true;
            g_dispDirty   = true;
        } else if (g_ble.isActive()) {
            g_ble.disable();
        } else {
            g_ble.enableFor15Min(nowMs, &g_rules);
        }
    }
    g_ble.service(nowMs);
    if (g_ble.consumePendingConfigSave()) {
        forgetAllNodeNorms();
        saveMappingAndIdsToNvs();
    }
    if (g_ble.consumeLedTestRequest()) {
        g_ledTestEndMs = nowMs + 3000U;
    }

    pollSerialCli();

    // 4. Periodic 1-Hz Black Box Snapshot + Rule Engine Evaluation + Cabin LED
    if (nowMs - g_lastEvalMs >= 1000U) {
        const uint32_t elapsedSec = (nowMs - g_lastEvalMs) / 1000U;
        g_lastEvalMs += elapsedSec * 1000U;
        g_dispDirty   = true;

        // Snapshot and reset per-second peak active loop duration unconditionally (works in both json and human modes)
        g_lastMaxLoopMs = g_maxLoopMs;
        g_maxLoopMs     = 0U;

        const uint32_t utcSec = currentUtcEpoch(nowMs);
        can2::AxleTelemetry sums[kMaxTrackedNodes];
        const uint8_t sCnt = g_rules.collectSummaries(sums, kMaxTrackedNodes);
        for (uint8_t i = 0; i < sCnt; ++i) {
            g_blackBox.pushSample(utcSec, sums[i]);
        }

        const rules::BurstTriggerEvent trig = g_rules.update(nowMs);
        saveNodeNormsIfLearned();
        const auto& postInd = g_rules.indicator();
        if (postInd.driverSeverity == rules::SEV_RED) {
            if (std::strcmp(postInd.wheelCode, g_lastRedWheel) != 0) {
                g_buzzerMuted = false; // Each new RED wheel re-enables the buzzer
                std::snprintf(g_lastRedWheel, sizeof(g_lastRedWheel), "%.7s", postInd.wheelCode);
            }
        } else {
            g_buzzerMuted     = false;
            g_lastRedWheel[0] = '\0';
        }
        if (trig.triggered) {
            triggerBlackBoxUpload(trig, nowMs);
        }
        // Account cumulative offline seconds only for nodes that have actually transmitted at least once
        const auto* trackedNodes = g_rules.nodes();
        for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
            if (!trackedNodes[i].used || trackedNodes[i].lastRxMs == 0U) continue;
            if (health::NodeLinkDiag* diag = findOrCreateNodeDiag(trackedNodes[i].telemetry.nodeId)) {
                health::tickNodeOffline(*diag, trackedNodes[i].online, elapsedSec);
            }
        }
        if (sCnt > 0U) {
            char tsUtc[24];
            rules::BlackBoxBuffer::formatIsoUtc(utcSec, tsUtc);
            g_sd.logTelemetrySnapshot(tsUtc, nowMs, g_rules.indicator(), g_rules.nodes(), kMaxTrackedNodes);
        }
        if (g_serialJson) {
            publishS3WorkbenchJson(nowMs);
            publishAxleLines(nowMs);
        }

        // A card that dropped out (vibration, re-insert) used to stay unmounted until the CLI "sd" command
        if (!g_sd.isMounted() && (nowMs - g_lastSdRetryMs >= 30000U)) {
            g_lastSdRetryMs = nowMs;
            if (g_sd.remount()) {
                g_sd.logSystemEvent(nowMs, "SD_REMOUNTED");
            }
        }
    }

    // Adaptive display refresh: 5 Hz when animating (self-test, RED flash, searching spinner),
    // 2 Hz / on new 1 Hz telemetry when steady GREEN — cuts idle SPI traffic ~2.5x.
    const auto& dispInd = g_rules.indicator();
    const bool dispAnimating = (nowMs < g_ledTestEndMs) ||
                               (dispInd.driverSeverity == rules::SEV_RED) ||
                               (dispInd.activeNodeCount == 0U);
    const uint32_t dispPeriodMs = dispAnimating ? 200U : 500U;
    if (g_lastDispMs == 0U || g_dispDirty || (nowMs - g_lastDispMs >= dispPeriodMs)) {
        g_lastDispMs = nowMs;
        g_dispDirty  = false;
        g_display.renderDashboard(
            dispInd,
            g_rules.config(),
            g_rules.nodes(),
            kMaxTrackedNodes,
            g_can.rxCount(),
            g_sd.isMounted(),
            g_sd.savedEvents(),
            g_ble.isActive(),
            g_blackBox.size(),
            nowMs < g_ledTestEndMs,
            nowMs);
    }

    updateCabinMiniLedIndicator(g_rules.indicator(), nowMs);

#if TECHBIT_ENABLE_LTE
    // 5. Lightweight LTE Periodic Heartbeat (1-5 min) + Offline Queue Flush
    if (nowMs - g_lastLteHbMs >= kLteHeartbeatPeriodMs) {
        g_lastLteHbMs = nowMs;
        can2::AxleTelemetry sums[kMaxTrackedNodes];
        const uint8_t sCnt = g_rules.collectSummaries(sums, kMaxTrackedNodes);
        if (sCnt > 0U) {
            char tsUtc[24];
            char hbBuf[1200];
            rules::BlackBoxBuffer::formatIsoUtc(g_lte.currentUtcEpoch(nowMs), tsUtc);
            g_blackBox.buildHeartbeatJson(hbBuf, sizeof(hbBuf), g_deviceId,
                                            g_rules.tractorId(), g_rules.trailerId(),
                                            tsUtc, sums, sCnt, g_rules.config().configVersion);
            g_lte.enqueuePayload(hbBuf);
        }
    }
    g_lte.service(nowMs);
#endif

    // Record active iteration duration (excluding the intentional idle delay) for Stage 2 health
    const uint32_t loopWorkMs = millis() - nowMs;
    if (loopWorkMs > g_maxLoopMs) {
        g_maxLoopMs = loopWorkMs;
    }

    delay(5);
}
