// Linked into every firmware image: the parts of Arduino, FreeRTOS and Bluedroid that need state.
#include <algorithm>
#include <deque>
#include <vector>

#include "Arduino.h"
#include "LittleFS.h"
#include "SD_MMC.h"
#include "Update.h"
#include "esp32-hal-ledc.h"
#include "esp_bt_main.h"
#include "esp_gap_ble_api.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "mbedtls/sha256.h"

const SimHost* g_sim = nullptr;
HardwareSerial Serial(0);
HardwareSerial Serial1(1);
EspClass ESP;
SdMmcFs SD_MMC;
LittleFsFs LittleFS;
UpdateClass Update;

// --- FreeRTOS ---------------------------------------------------------------------------------
struct SimQueue {
    size_t capacity, itemSize;
    std::deque<std::vector<uint8_t>> items;
};
struct SimMutex {
    bool taken = false;
};

namespace {
template <typename Ready>
bool waitFor(TickType_t ticks, Ready ready) {
    for (TickType_t t = 0; !ready(); ++t) {
        if (t >= ticks) return false;
        delay(1);
    }
    return true;
}
} // namespace

QueueHandle_t xQueueCreate(UBaseType_t length, UBaseType_t itemSize) { return new SimQueue{length, itemSize, {}}; }
BaseType_t xQueueSend(QueueHandle_t q, const void* item, TickType_t ticks) {
    if (!waitFor(ticks, [&] { return q->items.size() < q->capacity; })) return pdFALSE;
    const auto* p = static_cast<const uint8_t*>(item);
    q->items.emplace_back(p, p + q->itemSize);
    return pdTRUE;
}
BaseType_t xQueueReceive(QueueHandle_t q, void* item, TickType_t ticks) {
    if (!waitFor(ticks, [&] { return !q->items.empty(); })) return pdFALSE;
    std::memcpy(item, q->items.front().data(), q->itemSize);
    q->items.pop_front();
    return pdTRUE;
}
SemaphoreHandle_t xSemaphoreCreateMutex() { return new SimMutex; }
BaseType_t xSemaphoreTake(SemaphoreHandle_t m, TickType_t ticks) {
    if (!waitFor(ticks, [&] { return !m->taken; })) return pdFALSE;
    m->taken = true;
    return pdTRUE;
}
BaseType_t xSemaphoreGive(SemaphoreHandle_t m) {
    m->taken = false;
    return pdTRUE;
}

// --- LEDC PWM ---------------------------------------------------------------------------------
namespace {
struct Ledc {
    uint32_t freq = 0, duty = 0;
    float full = 255.0f;
    int pin = -1;
} g_ledc[8];
void pushLedc(const Ledc& c) {
    if (c.pin >= 0) g_sim->ledcWrite(g_sim->ctx, c.pin, c.freq, static_cast<float>(c.duty) / c.full);
}
} // namespace
double ledcSetup(uint8_t ch, double freq, uint8_t bits) {
    g_ledc[ch].freq = static_cast<uint32_t>(freq);
    g_ledc[ch].full = static_cast<float>((1U << bits) - 1U);
    return freq;
}
void ledcAttachPin(uint8_t pin, uint8_t ch) { g_ledc[ch].pin = pin; }
void ledcDetachPin(uint8_t pin) {
    for (auto& c : g_ledc)
        if (c.pin == pin) c.pin = -1;
}
void ledcWrite(uint8_t ch, uint32_t duty) {
    g_ledc[ch].duty = duty;
    pushLedc(g_ledc[ch]);
}

// --- Bluetooth --------------------------------------------------------------------------------
namespace {
esp_gap_ble_cb_t g_gapCb = nullptr;
esp_bluedroid_status_t g_btStatus = ESP_BLUEDROID_STATUS_UNINITIALIZED;

void deliverBleEvent(int event, const uint8_t* data, int len, int rssi) {
    if (!g_gapCb) return;
    static esp_ble_gap_cb_param_t p;
    std::memset(&p, 0, sizeof(p));
    esp_gap_ble_cb_event_t ev = ESP_GAP_BLE_EXT_ADV_REPORT_EVT;
    switch (event) {
        case SIM_BLE_PARAMS_SET:  ev = ESP_GAP_BLE_EXT_ADV_SET_PARAMS_COMPLETE_EVT; break;
        case SIM_BLE_DATA_SET:    ev = ESP_GAP_BLE_EXT_ADV_DATA_SET_COMPLETE_EVT; break;
        case SIM_BLE_ADV_STARTED: ev = ESP_GAP_BLE_EXT_ADV_START_COMPLETE_EVT; break;
        case SIM_BLE_ADV_STOPPED: ev = ESP_GAP_BLE_EXT_ADV_STOP_COMPLETE_EVT; break;
        case SIM_BLE_SCAN_SET:    ev = ESP_GAP_BLE_SET_EXT_SCAN_PARAMS_COMPLETE_EVT; break;
        default: {
            auto& r = p.ext_adv_report.params;
            r.rssi = static_cast<int8_t>(rssi);
            r.adv_data_len = static_cast<uint8_t>(std::min<int>(len, sizeof(r.adv_data)));
            std::memcpy(r.adv_data, data, r.adv_data_len);
        }
    }
    g_gapCb(ev, &p);
}
} // namespace

esp_bluedroid_status_t esp_bluedroid_get_status() { return g_btStatus; }
esp_err_t esp_bluedroid_init() { g_btStatus = ESP_BLUEDROID_STATUS_INITIALIZED; return ESP_OK; }
esp_err_t esp_bluedroid_enable() { g_btStatus = ESP_BLUEDROID_STATUS_ENABLED; return ESP_OK; }
esp_err_t esp_ble_gap_register_callback(esp_gap_ble_cb_t cb) { g_gapCb = cb; return ESP_OK; }
esp_err_t esp_ble_gap_ext_adv_set_params(uint8_t, const esp_ble_gap_ext_adv_params_t* p) {
    g_sim->bleAdvParams(g_sim->ctx, p->interval_min * 625U, p->interval_max * 625U, p->tx_power);
    return ESP_OK;
}
esp_err_t esp_ble_gap_config_ext_adv_data_raw(uint8_t, uint16_t len, const uint8_t* data) {
    g_sim->bleAdvData(g_sim->ctx, data, len);
    return ESP_OK;
}
esp_err_t esp_ble_gap_ext_adv_start(uint8_t, const esp_ble_gap_ext_adv_t* a) {
    g_sim->bleAdvStart(g_sim->ctx, a->max_events, a->duration * 10);
    return ESP_OK;
}
esp_err_t esp_ble_gap_ext_adv_stop(uint8_t, const uint8_t*) { g_sim->bleAdvStop(g_sim->ctx); return ESP_OK; }
esp_err_t esp_ble_gap_set_ext_scan_params(const esp_ble_ext_scan_params_t* p) {
    g_sim->bleScanParams(g_sim->ctx, p->coded_cfg.scan_interval * 625U, p->coded_cfg.scan_window * 625U);
    return ESP_OK;
}
esp_err_t esp_ble_gap_start_ext_scan(uint32_t, uint16_t) { g_sim->bleScan(g_sim->ctx, true); return ESP_OK; }
esp_err_t esp_ble_gap_stop_ext_scan() { g_sim->bleScan(g_sim->ctx, false); return ESP_OK; }

// --- SHA-256 (FIPS 180-4), used only to check an OTA image --------------------------------------
namespace {
constexpr uint32_t kSha[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be,
    0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa,
    0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85,
    0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
    0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f,
    0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
uint32_t ror(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }
void shaBlock(uint32_t h[8], const uint8_t* p) {
    uint32_t w[64], s[8];
    for (int i = 0; i < 16; ++i) w[i] = uint32_t(p[i * 4]) << 24 | uint32_t(p[i * 4 + 1]) << 16 | uint32_t(p[i * 4 + 2]) << 8 | p[i * 4 + 3];
    for (int i = 16; i < 64; ++i)
        w[i] = w[i - 16] + w[i - 7] + (ror(w[i - 15], 7) ^ ror(w[i - 15], 18) ^ (w[i - 15] >> 3)) +
               (ror(w[i - 2], 17) ^ ror(w[i - 2], 19) ^ (w[i - 2] >> 10));
    std::memcpy(s, h, sizeof(s));
    for (int i = 0; i < 64; ++i) {
        const uint32_t t1 = s[7] + (ror(s[4], 6) ^ ror(s[4], 11) ^ ror(s[4], 25)) + ((s[4] & s[5]) ^ (~s[4] & s[6])) + kSha[i] + w[i];
        const uint32_t t2 = (ror(s[0], 2) ^ ror(s[0], 13) ^ ror(s[0], 22)) + ((s[0] & s[1]) ^ (s[0] & s[2]) ^ (s[1] & s[2]));
        for (int k = 7; k > 0; --k) s[k] = s[k - 1];
        s[4] += t1;
        s[0] = t1 + t2;
    }
    for (int i = 0; i < 8; ++i) h[i] += s[i];
}
} // namespace
void mbedtls_sha256_init(mbedtls_sha256_context* c) { std::memset(c, 0, sizeof(*c)); }
void mbedtls_sha256_free(mbedtls_sha256_context*) {}
int mbedtls_sha256_starts_ret(mbedtls_sha256_context* c, int) {
    static constexpr uint32_t h0[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    std::memcpy(c->h, h0, sizeof(h0));
    c->bytes = 0;
    return 0;
}
int mbedtls_sha256_update_ret(mbedtls_sha256_context* c, const unsigned char* d, size_t n) {
    for (size_t i = 0; i < n; ++i) {
        c->buf[c->bytes++ % 64] = d[i];
        if (c->bytes % 64 == 0) shaBlock(c->h, c->buf);
    }
    return 0;
}
int mbedtls_sha256_finish_ret(mbedtls_sha256_context* c, unsigned char* out) {
    const uint64_t bits = c->bytes * 8;
    const uint8_t one = 0x80, zero = 0;
    mbedtls_sha256_update_ret(c, &one, 1);
    while (c->bytes % 64 != 56) mbedtls_sha256_update_ret(c, &zero, 1);
    uint8_t len[8];
    for (int i = 0; i < 8; ++i) len[i] = static_cast<uint8_t>(bits >> (56 - 8 * i));
    mbedtls_sha256_update_ret(c, len, 8);
    for (int i = 0; i < 32; ++i) out[i] = static_cast<uint8_t>(c->h[i / 4] >> (24 - 8 * (i % 4)));
    return 0;
}

// --- Entry point ------------------------------------------------------------------------------
void setup();
void loop();
size_t simProbe(char* json, size_t cap);

extern "C" __attribute__((visibility("default"))) const SimFirmware* sim_firmware(const SimHost* host) {
    g_sim = host;
    static const SimFirmware fw{setup, loop, deliverBleEvent, simProbe};
    return &fw;
}
