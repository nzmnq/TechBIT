#pragma once

#include <cstdint>
#include "lvgl.h"

// ============================================================================
// TechBIT cab_screen_v2 Color & Surface Tokens (Spec Sections 8.3 & 8.4)
// Derived directly from `website/src/app/globals.css`.
// ============================================================================

namespace techbit {
namespace ui {

struct ThemePalette {
    uint32_t bg;
    uint32_t surface;
    uint32_t surfaceMuted;
    uint32_t text;
    uint32_t textSecondary;
    uint32_t divider;
    uint32_t ok;
    uint32_t okSoft;
    uint32_t warn;
    uint32_t warnSoft;
    uint32_t danger;
    uint32_t dangerSoft;
    uint32_t accent;
    uint32_t noData;
    uint32_t chassis;
};

static constexpr ThemePalette kPaletteDay = {
    0xF8F7F4, // bg
    0xFFFFFF, // surface
    0xF0EEE8, // surfaceMuted
    0x141920, // text
    0x475261, // textSecondary
    0xE2DFD7, // divider
    0x15803D, // ok
    0xDCFCE7, // okSoft
    0xB45309, // warn
    0xFEF3C7, // warnSoft
    0xB91C1C, // danger
    0xFEE2E2, // dangerSoft
    0xC2410C, // accent
    0xC8C3B8, // noData (never looks like green!)
    0xD8D4CA  // chassis
};

static constexpr ThemePalette kPaletteNight = {
    0x11161D, // bg
    0x1A222D, // surface
    0x222C3A, // surfaceMuted
    0xF8F7F4, // text
    0x9AA5B4, // textSecondary
    0x2A3441, // divider
    0x3FB26A, // ok
    0x163827, // okSoft
    0xE0A020, // warn
    0x3B2B10, // warnSoft
    0xE5484D, // danger
    0x3F181C, // dangerSoft
    0xEA580C, // accent
    0x5D6878, // noData
    0x323E4E  // chassis
};

// Full-screen Red Alarm uses constant high-visibility crimson in BOTH themes (spec 8.3)
static constexpr uint32_t kRedScreenBg      = 0xB91C1C;
static constexpr uint32_t kRedScreenPulseBg = 0x991B1B;
static constexpr uint32_t kRedScreenText    = 0xFFFFFF;

// Layout dimensions (480 x 320, spec 8.1)
static constexpr int32_t kScreenW      = 480;
static constexpr int32_t kScreenH      = 320;
static constexpr int32_t kStatusBarH   = 32;
static constexpr int32_t kSchematicW   = 208;
static constexpr int32_t kPanelW       = 272;
static constexpr int32_t kBodyH        = kScreenH - kStatusBarH; // 288

// Spec 8.4 nested surface radii: outer = inner + gap + border
static constexpr int32_t kWheelW       = 22;
static constexpr int32_t kWheelH       = 40;
static constexpr int32_t kWheelRadius  = 6;
static constexpr int32_t kSelGap       = 3;
static constexpr int32_t kSelBorder    = 2;
static constexpr int32_t kSelRadius    = kWheelRadius + kSelGap + kSelBorder; // 11 px
static constexpr int32_t kPanelRadius  = 12;
static constexpr int32_t kPanelPad     = 8;
static constexpr int32_t kBadgeRadius  = 4;

inline const ThemePalette& paletteFor(bool isDay) {
    return isDay ? kPaletteDay : kPaletteNight;
}

inline lv_color_t c(uint32_t hex) {
    return lv_color_hex(hex);
}

} // namespace ui
} // namespace techbit
