#pragma once

// ============================================================================
// TechBIT cab_screen_v2 (rev A) Pin Map — Matched 1:1 to
// `hardware/v2/scripts/gen_cab_screen_v2.py` (S3_NETS / S3_LOCAL)
// Controller: ESP32-S3-WROOM-1-N8R2 (8 MB QIO Flash + 2 MB QSPI PSRAM)
// Display:    MSP3525 3.5" IPS 480x320 ST7796U SPI (no touch)
// Modem:      SIMCom A7670E-FASE (LTE Cat-1 + GNSS)
// Free GPIOs: 1, 2, 8, 42, 48 (plus 35-37 on N8R2)
// ============================================================================

namespace techbit {
namespace pins_cab_screen_v2 {

// Boot / debug
static constexpr int PIN_BOOT          = 0;  // Service pinhole; never polled by firmware
static constexpr int PIN_UART0_TX      = 43; // Backup UART0 TX (TP5)
static constexpr int PIN_UART0_RX      = 44; // Backup UART0 RX (TP6)

// Power & Audio
static constexpr int PIN_VBUS_SENSE    = 4;  // ADC1_CH3: 100k/100k divider = VBUS * 0.5
static constexpr int PIN_BUZZER        = 5;  // Active buzzer TMB12A05 via Q4 AO3400A (1 = ON)

// Modem A7670E-FASE (UART1 + discrete power/reset/status)
static constexpr int PIN_MODEM_PWR_EN  = 6;  // TPS63020 3.83 V buck-boost EN (1 = ON; wait >=3s OFF)
static constexpr int PIN_MODEM_STATUS_N = 7; // Open-collector Q10 + 10k pull-up (0 = running)
static constexpr int PIN_MODEM_PWRKEY  = 15; // NPN Q6 pulls PWRKEY low (1 = pulse: 50-100ms ON)
static constexpr int PIN_MODEM_RESET   = 16; // NPN Q7 pulls MDM_RST low (1 = emergency reset 2.5s)
static constexpr int PIN_MODEM_UART_RX = 17; // ESP32 RX <- MDM_TXD_3V3
static constexpr int PIN_MODEM_UART_TX = 18; // ESP32 TX -> MDM_RXD_3V3

// Display MSP3525 (ST7796U SPI2)
static constexpr int PIN_LCD_RST       = 9;
static constexpr int PIN_LCD_CS        = 10;
static constexpr int PIN_LCD_MOSI      = 11;
static constexpr int PIN_LCD_SCK       = 12;
static constexpr int PIN_LCD_MISO      = 13;
static constexpr int PIN_LCD_DC        = 14;
static constexpr int PIN_LCD_BL        = 21; // PWM backlight (1 = ON)
static constexpr int PIN_LCD_SD_CS     = 47; // Unused SD slot on display module; hold HIGH!

// Rotary Encoder EC11E15244B2 + Tactile Button (external 10k pull-ups + RC filters, active LOW)
static constexpr int PIN_ENC_A         = 38;
static constexpr int PIN_ENC_B         = 39;
static constexpr int PIN_ENC_SW        = 40; // 0 = pressed
static constexpr int PIN_BTN           = 41; // 0 = pressed

// Analog voltage divider constants
static constexpr float kVbusDividerRatio = 0.5f;  // R3=100k, R4=100k
static constexpr float kVbusWarnVolts    = 4.6f;  // Warn "Слабка зарядка або кабель" after 2 s
static constexpr float kVbusCutoffVolts  = 4.3f;  // Power down modem below 4.3 V; keep screen + BLE

} // namespace pins_cab_screen_v2
} // namespace techbit
