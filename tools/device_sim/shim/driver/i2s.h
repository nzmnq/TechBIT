// Legacy I2S driver of ESP-IDF 4.4 (Arduino-ESP32 2.0.17).
//
// Receive path as found in that library's libdriver.a (i2s.c.obj): the DMA interrupt puts each
// finished buffer in a queue of dma_buf_count - 1 entries and drops the oldest one when it is full;
// i2s_zero_dma_buffer() only memset()s the buffers and leaves the queue as it is.
#pragma once
#include "../Arduino.h"

enum i2s_port_t { I2S_NUM_0 = 0, I2S_NUM_1 = 1 };
enum i2s_mode_t { I2S_MODE_MASTER = 1, I2S_MODE_SLAVE = 2, I2S_MODE_TX = 4, I2S_MODE_RX = 8 };
enum i2s_bits_per_sample_t { I2S_BITS_PER_SAMPLE_32BIT = 32 };
enum i2s_bits_per_chan_t { I2S_BITS_PER_CHAN_32BIT = 32 };
enum i2s_channel_fmt_t { I2S_CHANNEL_FMT_RIGHT_LEFT };
enum i2s_comm_format_t { I2S_COMM_FORMAT_STAND_I2S = 1 };
enum i2s_mclk_multiple_t { I2S_MCLK_MULTIPLE_256 = 256 };
#define I2S_PIN_NO_CHANGE (-1)
#define ESP_INTR_FLAG_LEVEL1 (1 << 1)

struct i2s_config_t {
    i2s_mode_t mode;
    uint32_t sample_rate;
    i2s_bits_per_sample_t bits_per_sample;
    i2s_channel_fmt_t channel_format;
    i2s_comm_format_t communication_format;
    int intr_alloc_flags;
    int dma_buf_count;
    int dma_buf_len;
    bool use_apll;
    bool tx_desc_auto_clear;
    int fixed_mclk;
    i2s_mclk_multiple_t mclk_multiple;
    i2s_bits_per_chan_t bits_per_chan;
};
struct i2s_pin_config_t {
    int mck_io_num, bck_io_num, ws_io_num, data_out_num, data_in_num;
};

inline esp_err_t i2s_driver_install(i2s_port_t port, const i2s_config_t* c, int, void*) {
    return g_sim->i2sInstall(g_sim->ctx, port, c->dma_buf_count, c->dma_buf_len, static_cast<int>(c->sample_rate),
                             (c->mode & I2S_MODE_MASTER) != 0) == 0 ? ESP_OK : ESP_FAIL;
}
inline esp_err_t i2s_driver_uninstall(i2s_port_t port) {
    g_sim->i2sUninstall(g_sim->ctx, port);
    return ESP_OK;
}
inline esp_err_t i2s_set_pin(i2s_port_t, const i2s_pin_config_t*) { return ESP_OK; }
inline esp_err_t i2s_zero_dma_buffer(i2s_port_t port) {
    g_sim->i2sZero(g_sim->ctx, port);
    return ESP_OK;
}
inline esp_err_t i2s_read(i2s_port_t port, void* dst, size_t bytes, size_t* got, uint32_t ticks) {
    *got = g_sim->i2sRead(g_sim->ctx, port, static_cast<int32_t*>(dst), bytes / 8U, ticks) * 8U;
    return ESP_OK;
}
