#pragma once

#include <cstdint>
#include "lvgl.h"

class SPIClass;

namespace techbit {
namespace cabhw {

// MSP3525 3.5" 480x320 IPS SPI Display (ST7796U, no touch) + PWM Backlight Ramp
// Pinout: `board_pins_cab_screen_v2.h` (SPI2 @ 40 MHz, partial double-buffered 480x40 RGB565)
class DisplaySt7796 {
public:
    static constexpr int32_t kWidth  = 480;
    static constexpr int32_t kHeight = 320;

    DisplaySt7796();
    ~DisplaySt7796();

    bool begin();
    lv_display_t* lvDisplay() const { return disp_; }

    // Smooth 1-second backlight brightness ramp (Spec 6.4 & 8.3)
    void setTargetBrightnessPct(uint8_t pct, uint32_t nowMs);
    void setBrightnessImmediate(uint8_t pct);
    void updateBacklight(uint32_t nowMs);
    uint8_t currentBrightnessPct() const { return curPct_; }

private:
    static void lvFlushCb(lv_display_t* disp, const lv_area_t* area, uint8_t* pxMap);
    void flushArea(const lv_area_t* area, uint8_t* pxMap);

    void writeCmd(uint8_t cmd);
    void writeData(const uint8_t* data, size_t len);
    void writeDataByte(uint8_t val);
    void setAddrWindow(int32_t x0, int32_t y0, int32_t x1, int32_t y1);
    void applyPwm(uint8_t pct);

    SPIClass*     spi_;
    lv_display_t* disp_;
    bool          ready_;

    uint8_t       curPct_;
    uint8_t       startPct_;
    uint8_t       targetPct_;
    uint32_t      rampStartMs_;
};

} // namespace cabhw
} // namespace techbit
