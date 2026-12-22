#pragma once
#include "Arduino.h"
struct esp_partition_t { int slot; };
enum esp_ota_img_states_t { ESP_OTA_IMG_NEW, ESP_OTA_IMG_PENDING_VERIFY, ESP_OTA_IMG_VALID, ESP_OTA_IMG_UNDEFINED = -1 };
inline const esp_partition_t* esp_ota_get_running_partition() {
    static const esp_partition_t p{0};
    return &p;
}
inline esp_err_t esp_ota_get_state_partition(const esp_partition_t*, esp_ota_img_states_t* s) {
    *s = ESP_OTA_IMG_VALID;
    return ESP_OK;
}
inline esp_err_t esp_ota_mark_app_valid_cancel_rollback() { return ESP_OK; }
inline void esp_ota_mark_app_invalid_rollback_and_reboot() { ESP.restart(); }
