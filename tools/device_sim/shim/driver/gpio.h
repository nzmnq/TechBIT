#pragma once
#include "../Arduino.h"
typedef int gpio_num_t;
enum gpio_drive_cap_t { GPIO_DRIVE_CAP_0 };
inline esp_err_t gpio_set_drive_capability(gpio_num_t, gpio_drive_cap_t) { return ESP_OK; }
