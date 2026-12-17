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

namespace techbit {
namespace blelr2 {

namespace {

static constexpr uint8_t kExtAdvInstance = 0;

QueueHandle_t g_rxQueue       = nullptr;
volatile bool g_paramsReady   = false;
volatile bool g_dataReady     = false;
volatile bool g_scanReady     = false;
volatile bool g_isAdvActive   = false;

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
            if (!g_rxQueue) break;
            const auto& rep = param->ext_adv_report.params;
            TelemetryPacketV2 pkt{};
            if (parseExtAdvPayload(rep.adv_data, rep.adv_data_len, pkt)) {
                ReceivedPacketV2 item{};
                item.pkt  = pkt;
                item.rssi = rep.rssi;
                item.rxMs = millis();
                xQueueSend(g_rxQueue, &item, 0);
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
      isScanner_(false),
      txCount_(0),
      rxCount_(0) {}

bool BleLrRadioV2::initStack() {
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

bool BleLrRadioV2::beginBroadcaster() {
    isScanner_ = false;
    if (!initStack()) return false;

    esp_ble_gap_ext_adv_params_t params{};
    params.type          = ESP_BLE_GAP_SET_EXT_ADV_PROP_NONCONN_NONSCANNABLE_UNDIRECTED;
    params.interval_min  = 0x00A0; // 100 ms (0xA0 * 0.625 ms)
    params.interval_max  = 0x00C0; // 120 ms
    params.channel_map   = ADV_CHNL_ALL;
    params.own_addr_type = BLE_ADDR_TYPE_PUBLIC;
    params.peer_addr_type = BLE_ADDR_TYPE_PUBLIC;
    params.filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY;
    params.tx_power      = 9; // +9 dBm (max ESP32-S3 TX power for truck-to-cab reach)
    params.primary_phy   = ESP_BLE_GAP_PRI_PHY_CODED;
    params.secondary_phy = ESP_BLE_GAP_PHY_CODED;
    params.max_skip      = 0;
    params.sid           = 1;
    params.scan_req_notif = false;

    g_paramsReady = false;
    if (esp_ble_gap_ext_adv_set_params(kExtAdvInstance, &params) != ESP_OK) {
        return false;
    }
    ready_ = waitFlag(g_paramsReady, 400U);
    return ready_;
}

bool BleLrRadioV2::broadcastPacket(const TelemetryPacketV2& pkt, uint8_t repeatCount) {
    if (!ready_ || isScanner_) return false;

    uint8_t rawAd[128];
    const size_t adLen = buildExtAdvPayload(pkt, rawAd, sizeof(rawAd));
    if (adLen == 0U) return false;

    // Stop previous burst if still running before updating payload
    if (g_isAdvActive) {
        const uint8_t inst = kExtAdvInstance;
        esp_ble_gap_ext_adv_stop(1, &inst);
        delay(5);
    }

    g_dataReady = false;
    if (esp_ble_gap_config_ext_adv_data_raw(kExtAdvInstance, static_cast<uint16_t>(adLen), rawAd) != ESP_OK) {
        return false;
    }
    if (!waitFlag(g_dataReady, 200U)) {
        return false;
    }

    esp_ble_gap_ext_adv_t startCfg{};
    startCfg.instance   = kExtAdvInstance;
    startCfg.duration   = 80; // 800 ms max burst window (units of 10 ms)
    startCfg.max_events = (repeatCount > 0U) ? static_cast<int>(repeatCount) : 4;

    if (esp_ble_gap_ext_adv_start(1, &startCfg) != ESP_OK) {
        return false;
    }
    ++txCount_;
    return true;
}

bool BleLrRadioV2::beginScanner() {
    isScanner_ = true;
    if (!g_rxQueue) {
        g_rxQueue = xQueueCreate(16, sizeof(ReceivedPacketV2));
    }
    if (!g_rxQueue) return false;
    if (!initStack()) return false;

    esp_ble_ext_scan_params_t scan{};
    scan.own_addr_type  = BLE_ADDR_TYPE_PUBLIC;
    scan.filter_policy  = BLE_SCAN_FILTER_ALLOW_ALL;
    scan.scan_duplicate = BLE_SCAN_DUPLICATE_DISABLE; // Receive every new sequence number
    scan.cfg_mask       = ESP_BLE_GAP_EXT_SCAN_CFG_CODE_MASK; // Listen on LE Coded PHY (Long Range)
    scan.coded_cfg.scan_type     = BLE_SCAN_TYPE_PASSIVE;
    scan.coded_cfg.scan_interval = 0x00A0; // 100 ms
    scan.coded_cfg.scan_window   = 0x0080; // 80 ms (80% duty cycle)

    g_scanReady = false;
    if (esp_ble_gap_set_ext_scan_params(&scan) != ESP_OK) {
        return false;
    }
    ready_ = waitFlag(g_scanReady, 400U);
    return ready_;
}

bool BleLrRadioV2::pollReceived(ReceivedPacketV2& out) {
    if (!ready_ || !isScanner_ || !g_rxQueue) return false;
    if (xQueueReceive(g_rxQueue, &out, 0) == pdTRUE) {
        ++rxCount_;
        return true;
    }
    return false;
}

void BleLrRadioV2::stopRadio() {
    if (!ready_) return;
    if (isScanner_) {
        esp_ble_gap_stop_ext_scan();
    } else {
        const uint8_t inst = kExtAdvInstance;
        esp_ble_gap_ext_adv_stop(1, &inst);
    }
    g_isAdvActive = false;
    ready_ = false;
}

} // namespace blelr2
} // namespace techbit

#endif // ARDUINO
