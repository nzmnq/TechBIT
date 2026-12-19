#ifdef ARDUINO

#include "DisplaySt7796.h"

#include <Arduino.h>
#include <SPI.h>
#include <algorithm>
#include "esp32-hal-ledc.h"

#include "board_pins_cab_screen_v2.h"

namespace techbit {
namespace cabhw {

namespace {

static constexpr uint32_t kLcdSpiFreqHz     = 40000000UL; // 40 MHz SPI2 (full frame ~61 ms)
static constexpr uint8_t  kBlLedcChannel    = 0U;
static constexpr uint32_t kBlLedcFreqHz     = 5000UL;
static constexpr uint8_t  kBlLedcResBits    = 8U;
static constexpr uint32_t kBacklightRampMs  = 1000U;      // Spec 6.4 & 8.3: 1 s smooth ramp

// Spec Section 3.4: Two partial draw buffers (480 x 40 RGB565 = 38.4 KB each) in internal SRAM
static constexpr size_t kBufPixels = static_cast<size_t>(DisplaySt7796::kWidth) * 40U;
static uint16_t s_drawBuf1[kBufPixels];
static uint16_t s_drawBuf2[kBufPixels];

DisplaySt7796* s_activeInstance = nullptr;

} // namespace

DisplaySt7796::DisplaySt7796()
    : spi_(nullptr),
      disp_(nullptr),
      ready_(false),
      curPct_(0U),
      startPct_(0U),
      targetPct_(100U),
      rampStartMs_(0U) {}

DisplaySt7796::~DisplaySt7796() {
    if (s_activeInstance == this) {
        s_activeInstance = nullptr;
    }
    delete spi_;
    spi_ = nullptr;
}

void DisplaySt7796::writeCmd(uint8_t cmd) {
    digitalWrite(pins_cab_screen_v2::PIN_LCD_DC, LOW);
    spi_->transfer(cmd);
}

void DisplaySt7796::writeDataByte(uint8_t val) {
    digitalWrite(pins_cab_screen_v2::PIN_LCD_DC, HIGH);
    spi_->transfer(val);
}

void DisplaySt7796::writeData(const uint8_t* data, size_t len) {
    if (!data || len == 0U) return;
    digitalWrite(pins_cab_screen_v2::PIN_LCD_DC, HIGH);
    spi_->writeBytes(data, len);
}

void DisplaySt7796::setAddrWindow(int32_t x0, int32_t y0, int32_t x1, int32_t y1) {
    const uint8_t caset[4] = {
        static_cast<uint8_t>((x0 >> 8) & 0xFF), static_cast<uint8_t>(x0 & 0xFF),
        static_cast<uint8_t>((x1 >> 8) & 0xFF), static_cast<uint8_t>(x1 & 0xFF)
    };
    const uint8_t raset[4] = {
        static_cast<uint8_t>((y0 >> 8) & 0xFF), static_cast<uint8_t>(y0 & 0xFF),
        static_cast<uint8_t>((y1 >> 8) & 0xFF), static_cast<uint8_t>(y1 & 0xFF)
    };
    writeCmd(0x2A);
    writeData(caset, 4U);
    writeCmd(0x2B);
    writeData(raset, 4U);
    writeCmd(0x2C);
}

bool DisplaySt7796::begin() {
    using namespace pins_cab_screen_v2;

    // Hold unused SD_CS HIGH so MSP3525 SD slot never contends on SPI2 bus (spec 3.1)
    pinMode(PIN_LCD_SD_CS, OUTPUT);
    digitalWrite(PIN_LCD_SD_CS, HIGH);

    pinMode(PIN_LCD_CS, OUTPUT);
    pinMode(PIN_LCD_DC, OUTPUT);
    pinMode(PIN_LCD_RST, OUTPUT);
    digitalWrite(PIN_LCD_CS, HIGH);
    digitalWrite(PIN_LCD_DC, HIGH);

    // Backlight PWM starts dark until first LVGL frame is drawn
    ledcSetup(kBlLedcChannel, kBlLedcFreqHz, kBlLedcResBits);
    ledcAttachPin(PIN_LCD_BL, kBlLedcChannel);
    applyPwm(0U);

    if (!spi_) {
        spi_ = new SPIClass(FSPI);
    }
    if (!spi_) return false;
    spi_->begin(PIN_LCD_SCK, PIN_LCD_MISO, PIN_LCD_MOSI, PIN_LCD_CS);

    // Hardware reset pulse
    digitalWrite(PIN_LCD_RST, HIGH);
    delay(10);
    digitalWrite(PIN_LCD_RST, LOW);
    delay(20);
    digitalWrite(PIN_LCD_RST, HIGH);
    delay(120);

    // ST7796U initialization sequence (MSP3525 3.5" IPS 480x320 landscape)
    spi_->beginTransaction(SPISettings(kLcdSpiFreqHz, MSBFIRST, SPI_MODE0));
    digitalWrite(PIN_LCD_CS, LOW);

    writeCmd(0x01); // SWRESET
    digitalWrite(PIN_LCD_CS, HIGH);
    spi_->endTransaction();
    delay(120);

    spi_->beginTransaction(SPISettings(kLcdSpiFreqHz, MSBFIRST, SPI_MODE0));
    digitalWrite(PIN_LCD_CS, LOW);

    writeCmd(0x11); // SLPOUT
    digitalWrite(PIN_LCD_CS, HIGH);
    spi_->endTransaction();
    delay(120);

    spi_->beginTransaction(SPISettings(kLcdSpiFreqHz, MSBFIRST, SPI_MODE0));
    digitalWrite(PIN_LCD_CS, LOW);

    writeCmd(0xF0); writeDataByte(0xC3); // Command set unlock
    writeCmd(0xF0); writeDataByte(0x96);

    // MADCTL: Landscape 480x320 (MV=1, BGR=1 -> 0x28; swap MX/MY on rev A verify if rotated 180)
    writeCmd(0x36); writeDataByte(0x28);
    // COLMOD: 16-bit RGB565
    writeCmd(0x3A); writeDataByte(0x55);
    // Display inversion control & IPS color polarity
    writeCmd(0xB4); writeDataByte(0x01);
    writeCmd(0xB7); writeDataByte(0xC6);
    static constexpr uint8_t kDoca[8] = {0x40, 0x8A, 0x00, 0x00, 0x29, 0x19, 0xA5, 0x33};
    writeCmd(0xE8); writeData(kDoca, sizeof(kDoca));
    writeCmd(0xC1); writeDataByte(0x06);
    writeCmd(0xC2); writeDataByte(0xA7);
    writeCmd(0xC5); writeDataByte(0x18);

    static constexpr uint8_t kPgm[14] = {
        0xF0, 0x09, 0x0B, 0x06, 0x04, 0x15, 0x2F, 0x54, 0x42, 0x3C, 0x17, 0x14, 0x18, 0x1B
    };
    static constexpr uint8_t kNgm[14] = {
        0xE0, 0x09, 0x0B, 0x06, 0x04, 0x03, 0x2B, 0x43, 0x42, 0x3B, 0x16, 0x14, 0x17, 0x1B
    };
    writeCmd(0xE0); writeData(kPgm, sizeof(kPgm));
    writeCmd(0xE1); writeData(kNgm, sizeof(kNgm));

    writeCmd(0xF0); writeDataByte(0x3C); // Command set lock
    writeCmd(0xF0); writeDataByte(0x69);

    writeCmd(0x21); // INVON (required for MSP3525 IPS panel true blacks & colors)
    writeCmd(0x29); // DISPON

    digitalWrite(PIN_LCD_CS, HIGH);
    spi_->endTransaction();
    delay(20);

    // Register LVGL 9 display with double partial buffers in internal SRAM
    s_activeInstance = this;
    disp_ = lv_display_create(kWidth, kHeight);
    if (!disp_) return false;

    lv_display_set_color_format(disp_, LV_COLOR_FORMAT_RGB565);
    lv_display_set_flush_cb(disp_, lvFlushCb);
    lv_display_set_buffers(disp_, s_drawBuf1, s_drawBuf2,
                           sizeof(s_drawBuf1), LV_DISPLAY_RENDER_MODE_PARTIAL);

    ready_ = true;
    return true;
}

void DisplaySt7796::lvFlushCb(lv_display_t* disp, const lv_area_t* area, uint8_t* pxMap) {
    if (s_activeInstance) {
        s_activeInstance->flushArea(area, pxMap);
    }
    lv_display_flush_ready(disp);
}

void DisplaySt7796::flushArea(const lv_area_t* area, uint8_t* pxMap) {
    if (!ready_ || !spi_ || !area || !pxMap) return;
    const uint32_t w = static_cast<uint32_t>(area->x2 - area->x1 + 1);
    const uint32_t h = static_cast<uint32_t>(area->y2 - area->y1 + 1);
    const uint32_t pxCount = w * h;

    // Swap little-endian RGB565 pixels to big-endian SPI wire order in place
    lv_draw_sw_rgb565_swap(pxMap, pxCount);

    spi_->beginTransaction(SPISettings(kLcdSpiFreqHz, MSBFIRST, SPI_MODE0));
    digitalWrite(pins_cab_screen_v2::PIN_LCD_CS, LOW);
    setAddrWindow(area->x1, area->y1, area->x2, area->y2);
    digitalWrite(pins_cab_screen_v2::PIN_LCD_DC, HIGH);
    spi_->writeBytes(pxMap, pxCount * 2U);
    digitalWrite(pins_cab_screen_v2::PIN_LCD_CS, HIGH);
    spi_->endTransaction();
}

void DisplaySt7796::applyPwm(uint8_t pct) {
    const uint8_t clamped = std::min<uint8_t>(100U, pct);
    curPct_ = clamped;
    const uint32_t duty = (static_cast<uint32_t>(clamped) * 255U) / 100U;
    ledcWrite(kBlLedcChannel, duty);
}

void DisplaySt7796::setBrightnessImmediate(uint8_t pct) {
    targetPct_   = std::min<uint8_t>(100U, pct);
    startPct_    = targetPct_;
    rampStartMs_ = millis();
    applyPwm(targetPct_);
}

void DisplaySt7796::setTargetBrightnessPct(uint8_t pct, uint32_t nowMs) {
    const uint8_t clamped = std::min<uint8_t>(100U, pct);
    if (clamped == targetPct_) return;
    startPct_    = curPct_;
    targetPct_   = clamped;
    rampStartMs_ = nowMs;
}

void DisplaySt7796::updateBacklight(uint32_t nowMs) {
    if (curPct_ == targetPct_) return;
    const uint32_t elapsed = nowMs - rampStartMs_;
    if (elapsed >= kBacklightRampMs) {
        applyPwm(targetPct_);
        return;
    }
    const int32_t delta = static_cast<int32_t>(targetPct_) - static_cast<int32_t>(startPct_);
    const int32_t interp = static_cast<int32_t>(startPct_) +
                           (delta * static_cast<int32_t>(elapsed)) / static_cast<int32_t>(kBacklightRampMs);
    applyPwm(static_cast<uint8_t>(std::max<int32_t>(0, std::min<int32_t>(100, interp))));
}

} // namespace cabhw
} // namespace techbit

#endif // ARDUINO
