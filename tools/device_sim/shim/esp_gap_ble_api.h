// Bluedroid GAP calls used by BleLrRadioV2.cpp.
#pragma once
#include "Arduino.h"

enum esp_bt_status_t { ESP_BT_STATUS_SUCCESS = 0, ESP_BT_STATUS_FAIL };
enum esp_gap_ble_cb_event_t {
    ESP_GAP_BLE_EXT_ADV_SET_PARAMS_COMPLETE_EVT,
    ESP_GAP_BLE_EXT_ADV_DATA_SET_COMPLETE_EVT,
    ESP_GAP_BLE_EXT_ADV_START_COMPLETE_EVT,
    ESP_GAP_BLE_EXT_ADV_STOP_COMPLETE_EVT,
    ESP_GAP_BLE_SET_EXT_SCAN_PARAMS_COMPLETE_EVT,
    ESP_GAP_BLE_EXT_ADV_REPORT_EVT
};
#define ADV_CHNL_ALL 0x07
#define BLE_ADDR_TYPE_PUBLIC 0
#define ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY 0
#define ESP_BLE_GAP_SET_EXT_ADV_PROP_NONCONN_NONSCANNABLE_UNDIRECTED 0
#define ESP_BLE_GAP_PRI_PHY_CODED 3
#define ESP_BLE_GAP_PHY_CODED 3
#define BLE_SCAN_FILTER_ALLOW_ALL 0
#define BLE_SCAN_DUPLICATE_DISABLE 0
#define BLE_SCAN_TYPE_PASSIVE 0
#define ESP_BLE_GAP_EXT_SCAN_CFG_CODE_MASK 0x02

struct esp_ble_gap_ext_adv_params_t {
    uint16_t type;
    uint32_t interval_min, interval_max;
    int channel_map, own_addr_type, peer_addr_type;
    uint8_t peer_addr[6];
    int filter_policy;
    int8_t tx_power;
    int primary_phy;
    uint8_t max_skip;
    int secondary_phy;
    uint8_t sid;
    bool scan_req_notif;
};
struct esp_ble_gap_ext_adv_t {
    uint8_t instance;
    int duration;
    int max_events;
};
struct esp_ble_ext_scan_cfg_t {
    int scan_type;
    uint16_t scan_interval, scan_window;
};
struct esp_ble_ext_scan_params_t {
    int own_addr_type, filter_policy, scan_duplicate;
    uint8_t cfg_mask;
    esp_ble_ext_scan_cfg_t uncoded_cfg, coded_cfg;
};
union esp_ble_gap_cb_param_t {
    struct { esp_bt_status_t status; } ext_adv_set_params, ext_adv_data_set, ext_adv_start, ext_adv_stop, set_ext_scan_params;
    struct {
        struct {
            int8_t rssi;
            uint8_t adv_data_len;
            uint8_t adv_data[251];
        } params;
    } ext_adv_report;
};
typedef void (*esp_gap_ble_cb_t)(esp_gap_ble_cb_event_t, esp_ble_gap_cb_param_t*);

esp_err_t esp_ble_gap_register_callback(esp_gap_ble_cb_t cb);
esp_err_t esp_ble_gap_ext_adv_set_params(uint8_t instance, const esp_ble_gap_ext_adv_params_t* p);
esp_err_t esp_ble_gap_config_ext_adv_data_raw(uint8_t instance, uint16_t len, const uint8_t* data);
esp_err_t esp_ble_gap_ext_adv_start(uint8_t num, const esp_ble_gap_ext_adv_t* adv);
esp_err_t esp_ble_gap_ext_adv_stop(uint8_t num, const uint8_t* instances);
esp_err_t esp_ble_gap_set_ext_scan_params(const esp_ble_ext_scan_params_t* p);
esp_err_t esp_ble_gap_start_ext_scan(uint32_t duration, uint16_t period);
esp_err_t esp_ble_gap_stop_ext_scan();
