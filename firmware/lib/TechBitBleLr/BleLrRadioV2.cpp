#ifdef ARDUINO

#include "BleLrRadioV2.h"

#include <Arduino.h>
#include <cstring>

#include "esp32-hal-bt.h"
#include "esp_bt.h"
#include "esp_bt_main.h"
#include "esp_gap_ble_api.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"

namespace techbit {
namespace blelr2 {

namespace {

static constexpr uint8_t kExtAdvInstance = 0;

QueueHandle_t     g_rxV2Queue     = nullptr;
QueueHandle_t     g_rxRawQueue    = nullptr;
SemaphoreHandle_t g_txMutex       = nullptr;
volatile uint8_t  g_rxTypeFilter  = 0U;
volatile bool     g_paramsReady   = false;
volatile bool     g_dataReady     = false;
volatile bool     g_scanReady     = false;
volatile bool     g_isAdvActive   = false;
volatile uint32_t g_rxDropped     = 0U;

void gapEventCallback(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t* param) {
    switch (event) {
        case ESP_GAP_BLE_EXT_ADV_SET_PARAMS_COMPLETE_EVT:
            g_paramsReady = (param->ext_adv_set_params.status == ESP_BT_STATUS_SUCCESS);
            break;
        case ESP_GAP_BLE_EXT_ADV_DATA_SET_COMPLETE_EVT:
            g_dataReady = (param->ext_adv_data_set.status == ESP_BT_STATUS_SUCCESS);
            break;
        case ESP_GAP_BLE_EXT_ADV_START_COMPLETE_EVT:
            if (param->ext_adv_start.status == ESP_BT_STATUS_SUCCESS) {
                g_isAdvActive = true;
            }
            break;
        case ESP_GAP_BLE_EXT_ADV_STOP_COMPLETE_EVT:
            g_isAdvActive = false;
            break;
        case ESP_GAP_BLE_SET_EXT_SCAN_PARAMS_COMPLETE_EVT:
            g_scanReady = (param->set_ext_scan_params.status == ESP_BT_STATUS_SUCCESS);
            if (g_scanReady) {
                esp_ble_gap_start_ext_scan(0, 0); // Continuous scan on Coded PHY
            }
            break;
        case ESP_GAP_BLE_EXT_ADV_REPORT_EVT: {
            const auto& rep = param->ext_adv_report.params;
            const uint8_t* payload = nullptr;
            size_t payloadLen = 0U;
            if (!extractExtAdvMfgPayload(rep.adv_data, rep.adv_data_len, payload, payloadLen)) {
                break;
            }

            // Legacy v2 queue (for cab_unit_v2)
            if (g_rxV2Queue && payloadLen >= sizeof(TelemetryPacketV2) &&
                payload[2] == kProtocolVer) {
                TelemetryPacketV2 pkt{};
                if (validatePacket(payload, payloadLen, pkt)) {
                    ReceivedPacketV2 item{};
                    item.pkt  = pkt;
                    item.rssi = rep.rssi;
                    item.rxMs = millis();
                    if (xQueueSend(g_rxV2Queue, &item, 0) != pdTRUE) {
                        ++g_rxDropped;
                    }
                }
            }

            // Generic raw queue (for v3 encrypted/authenticated CAB & MODULE frames)
            if (g_rxRawQueue && payloadLen <= kMaxRawFrameBytes) {
                const uint8_t filter = g_rxTypeFilter;
                // v3 packets carry version at [2] and type at [3]
                if (filter == 0U || (payloadLen >= sizeof(PacketHeaderV3) &&
                                     payload[2] == kProtocolVerV3 &&
                                     payload[3] == filter)) {
                    ReceivedRawFrameV2 raw{};
                    std::memcpy(raw.data, payload, payloadLen);
                    raw.len  = static_cast<uint8_t>(payloadLen);
                    raw.rssi = rep.rssi;
                    raw.rxMs = millis();
                    if (xQueueSend(g_rxRawQueue, &raw, 0) != pdTRUE) {
                        ++g_rxDropped;
                    }
                }
            }
            break;
        }
        default:
            break;
    }
}

bool waitFlag(volatile bool& flag, uint32_t timeoutMs) {
    const uint32_t t0 = millis();
    while (!flag && (millis() - t0) < timeoutMs) {
        delay(2);
    }
    return flag;
}

} // namespace

BleLrRadioV2::BleLrRadioV2()
    : ready_(false),
      canAdv_(false),
      canScan_(false),
      txCount_(0),
      rxCount_(0) {}

uint32_t BleLrRadioV2::rxDropped() const {
    return g_rxDropped;
}

bool BleLrRadioV2::initStack() {
    if (!g_txMutex) {
        g_txMutex = xSemaphoreCreateMutex();
    }
    if (!btStart()) {
        return false;
    }
    if (esp_bluedroid_get_status() == ESP_BLUEDROID_STATUS_UNINITIALIZED) {
        if (esp_bluedroid_init() != ESP_OK) return false;
    }
    if (esp_bluedroid_get_status() != ESP_BLUEDROID_STATUS_ENABLED) {
        if (esp_bluedroid_enable() != ESP_OK) return false;
    }
    if (esp_ble_gap_register_callback(gapEventCallback) != ESP_OK) {
        return false;
    }
    return true;
}

bool BleLrRadioV2::configureExtAdv() {
    esp_ble_gap_ext_adv_params_t params{};
    params.type           = ESP_BLE_GAP_SET_EXT_ADV_PROP_NONCONN_NONSCANNABLE_UNDIRECTED;
    params.interval_min   = 0x00A0; // 100 ms (0xA0 * 0.625 ms)
    params.interval_max   = 0x00C0; // 120 ms
    params.channel_map    = ADV_CHNL_ALL;
    params.own_addr_type  = BLE_ADDR_TYPE_PUBLIC;
    params.peer_addr_type = BLE_ADDR_TYPE_PUBLIC;
    params.filter_policy  = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY;
    params.tx_power       = 9; // +9 dBm (max ESP32-S3 TX power for truck-to-cab reach)
    params.primary_phy    = ESP_BLE_GAP_PRI_PHY_CODED;
    params.secondary_phy  = ESP_BLE_GAP_PHY_CODED;
    params.max_skip       = 0;
    params.sid            = 1;
    params.scan_req_notif = false;

    g_paramsReady = false;
    if (esp_ble_gap_ext_adv_set_params(kExtAdvInstance, &params) != ESP_OK) {
        return false;
    }
    return waitFlag(g_paramsReady, 400U);
}

bool BleLrRadioV2::configureExtScan(bool duplexDuty) {
    esp_ble_ext_scan_params_t scan{};
    scan.own_addr_type           = BLE_ADDR_TYPE_PUBLIC;
    scan.filter_policy           = BLE_SCAN_FILTER_ALLOW_ALL;
    scan.scan_duplicate          = BLE_SCAN_DUPLICATE_DISABLE; // Receive every new sequence number
    scan.cfg_mask                = ESP_BLE_GAP_EXT_SCAN_CFG_CODE_MASK; // Listen on LE Coded PHY
    scan.coded_cfg.scan_type     = BLE_SCAN_TYPE_PASSIVE;
    scan.coded_cfg.scan_interval = 0x00A0; // 100 ms
    // Duplex leaves 40 ms/100 ms scheduler headroom for Coded PHY TX bursts
    scan.coded_cfg.scan_window   = duplexDuty ? 0x0060 : 0x0080;

    g_scanReady = false;
    if (esp_ble_gap_set_ext_scan_params(&scan) != ESP_OK) {
        return false;
    }
    return waitFlag(g_scanReady, 400U);
}

bool BleLrRadioV2::beginBroadcaster() {
    canAdv_  = true;
    canScan_ = false;
    if (!initStack()) return false;
    ready_ = configureExtAdv();
    return ready_;
}

bool BleLrRadioV2::beginScanner() {
    canAdv_  = false;
    canScan_ = true;
    if (!g_rxV2Queue) {
        g_rxV2Queue = xQueueCreate(16, sizeof(ReceivedPacketV2));
    }
    if (!g_rxV2Queue) return false;
    if (!initStack()) return false;
    ready_ = configureExtScan(false);
    return ready_;
}

bool BleLrRadioV2::beginDuplex(uint8_t rxTypeFilter) {
    canAdv_        = true;
    canScan_       = true;
    g_rxTypeFilter = rxTypeFilter;
    if (!g_rxRawQueue) {
        g_rxRawQueue = xQueueCreate(24, sizeof(ReceivedRawFrameV2));
    }
    if (!g_rxRawQueue) return false;
    if (!initStack()) return false;

    const bool advOk  = configureExtAdv();
    const bool scanOk = configureExtScan(true);
    ready_ = advOk && scanOk;
    return ready_;
}

bool BleLrRadioV2::broadcastRaw(const uint8_t* wire, size_t wireLen, uint8_t repeatCount) {
    if (!ready_ || !canAdv_ || !wire || wireLen == 0U) return false;

    uint8_t rawAd[160];
    const size_t adLen = buildExtAdvRaw(wire, wireLen, rawAd, sizeof(rawAd));
    if (adLen == 0U) return false;

    if (g_txMutex && xSemaphoreTake(g_txMutex, pdMS_TO_TICKS(100)) != pdTRUE) {
        return false;
    }

    // Stop previous burst if still running before updating payload
    if (g_isAdvActive) {
        const uint8_t inst = kExtAdvInstance;
        esp_ble_gap_ext_adv_stop(1, &inst);
        delay(5);
    }

    g_dataReady = false;
    bool ok = (esp_ble_gap_config_ext_adv_data_raw(kExtAdvInstance, static_cast<uint16_t>(adLen), rawAd) == ESP_OK);
    if (ok) {
        ok = waitFlag(g_dataReady, 200U);
    }

    if (ok) {
        esp_ble_gap_ext_adv_t startCfg{};
        startCfg.instance   = kExtAdvInstance;
        startCfg.duration   = 80; // 800 ms max burst window (units of 10 ms)
        startCfg.max_events = (repeatCount > 0U) ? static_cast<int>(repeatCount) : 4;
        ok = (esp_ble_gap_ext_adv_start(1, &startCfg) == ESP_OK);
    }

    if (ok) {
        ++txCount_;
    }

    if (g_txMutex) {
        xSemaphoreGive(g_txMutex);
    }
    return ok;
}

bool BleLrRadioV2::broadcastPacket(const TelemetryPacketV2& pkt, uint8_t repeatCount) {
    return broadcastRaw(reinterpret_cast<const uint8_t*>(&pkt), sizeof(TelemetryPacketV2), repeatCount);
}

bool BleLrRadioV2::pollReceived(ReceivedPacketV2& out) {
    if (!ready_ || !canScan_ || !g_rxV2Queue) return false;
    if (xQueueReceive(g_rxV2Queue, &out, 0) == pdTRUE) {
        ++rxCount_;
        return true;
    }
    return false;
}

bool BleLrRadioV2::pollRawFrame(ReceivedRawFrameV2& out) {
    if (!ready_ || !canScan_ || !g_rxRawQueue) return false;
    if (xQueueReceive(g_rxRawQueue, &out, 0) == pdTRUE) {
        ++rxCount_;
        return true;
    }
    return false;
}

void BleLrRadioV2::stopRadio() {
    if (!ready_) return;
    if (canScan_) {
        esp_ble_gap_stop_ext_scan();
    }
    if (canAdv_) {
        const uint8_t inst = kExtAdvInstance;
        esp_ble_gap_ext_adv_stop(1, &inst);
    }
    g_isAdvActive = false;
    ready_        = false;
}

} // namespace blelr2
} // namespace techbit

#endif // ARDUINO
