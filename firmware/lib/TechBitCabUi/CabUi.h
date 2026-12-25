#pragma once

#include <cstdint>
#include "CabState.h"
#include "lvgl.h"

namespace techbit {
namespace ui {

// Hardware-independent LVGL 9 UI renderer (480 x 320) for `cab_screen_v2`.
// Compiles identically on ESP32-S3 (ST7796 SPI) and PC Simulator (Windows/macOS).
// MUST be called strictly from the single UI task/thread.
class CabUi {
public:
    CabUi();

    void init(lv_obj_t* rootScreen);

    // Renders the latest CabState snapshot (plus optional heard-module lists for pairing menus)
    void render(const cab::CabSnapshot& snap,
                const cab::HeardModuleInfo* heardTractors = nullptr,
                size_t heardTractorCount = 0U,
                const cab::HeardModuleInfo* heardTrailers = nullptr,
                size_t heardTrailerCount = 0U,
                uint32_t nowMs = 0U);

private:
    void buildStatusBar(lv_obj_t* parent);
    void buildUnconfiguredScreen(lv_obj_t* parent);
    void buildMainScreen(lv_obj_t* parent);
    void buildRedScreen(lv_obj_t* parent);
    void buildMenuScreen(lv_obj_t* parent);
    void buildDetailScreen(lv_obj_t* parent);

    void applyTheme(bool isDay);
    void updateStatusBar(const cab::CabSnapshot& snap);
    void updateSchematic(const cab::CabSnapshot& snap);
    void updateRightPanel(const cab::CabSnapshot& snap);
    void updateRedScreen(const cab::CabSnapshot& snap, uint32_t nowMs);
    void updateMenuScreen(const cab::CabSnapshot& snap,
                          const cab::HeardModuleInfo* heardTractors,
                          size_t heardTractorCount,
                          const cab::HeardModuleInfo* heardTrailers,
                          size_t heardTrailerCount);
    void updateDetailScreen(const cab::CabSnapshot& snap);
    void startRedEntranceAnim(bool animationsEnabled);

    lv_obj_t* root_;
    bool      themeApplied_;
    bool      currentDay_;
    cab::ScreenId lastScreen_;
    bool      redPulseAlt_;
    uint32_t  lastPulseMs_;

    // Status bar
    lv_obj_t* statusBar_;
    lv_obj_t* lblTopLeft_;
    lv_obj_t* demoPill_;
    lv_obj_t* lblDemo_;
    lv_obj_t* pillNoKey_;
    lv_obj_t* pillVbus_;
    lv_obj_t* pillGnss_;
    lv_obj_t* pillLte_;
    lv_obj_t* dotTractor_;
    lv_obj_t* dotTrailer_;

    // Top-level screen containers (0, 32, 480, 288)
    lv_obj_t* scrUnconf_;
    lv_obj_t* lblUnconfBrand_;
    lv_obj_t* lblUnconfTitle_;
    lv_obj_t* lblUnconfHint_;

    lv_obj_t* scrMain_;
    lv_obj_t* paneSchem_;
    lv_obj_t* tractorCab_;
    lv_obj_t* tractorChassis_;
    lv_obj_t* hitchBar_;
    lv_obj_t* trailerChassis_;
    lv_obj_t* axleBars_[6];   // 2 tractor + 4 trailer visual axle crossbars
    lv_obj_t* wheelBoxes_[cab::kMaxTotalWheels];
    lv_obj_t* wheelSyms_[cab::kMaxTotalWheels];
    lv_obj_t* wheelTemps_[cab::kMaxTotalWheels];
    lv_obj_t* selFrame_;

    // Right panel card + 4 sub-panes
    lv_obj_t* rightCard_;
    // 1. Calm pane
    lv_obj_t* paneCalm_;
    lv_obj_t* calmBadge_;
    lv_obj_t* lblCalmTitle_;
    lv_obj_t* calmCardHot_;
    lv_obj_t* lblHotCaption_;
    lv_obj_t* lblHotVal_;
    lv_obj_t* calmCardDelta_;
    lv_obj_t* lblDeltaCaption_;
    lv_obj_t* lblDeltaVal_;
    lv_obj_t* lblCalmFooter_;
    // 2. Selected wheel pane
    lv_obj_t* paneWheel_;
    lv_obj_t* lblWhlLoc_;
    lv_obj_t* lblWhlCode_;
    lv_obj_t* lblWhlPin_;
    lv_obj_t* lblWhlTemp_;
    lv_obj_t* lblWhlDeg_;
    lv_obj_t* lblWhlDelta_;
    lv_obj_t* lblWhlVibCap_;
    lv_obj_t* lblWhlVibWord_;
    lv_obj_t* vibSegs_[3];
    lv_obj_t* lblWhlStatusNote_;
    // 3. Yellow warning pane
    lv_obj_t* paneYellow_;
    lv_obj_t* yellowBadge_;
    lv_obj_t* lblYellowBadge_;
    lv_obj_t* lblYellowCode_;
    lv_obj_t* lblYellowLoc_;
    lv_obj_t* lblYellowReason_;
    lv_obj_t* lblYellowNote_;
    lv_obj_t* lblYellowMetrics_;
    // 4. Prompt / System alert pane
    lv_obj_t* panePrompt_;
    lv_obj_t* lblPromptTitle_;
    lv_obj_t* lblPromptHint_;
    lv_obj_t* btnPromptYes_;
    lv_obj_t* lblPromptYes_;
    lv_obj_t* btnPromptNo_;
    lv_obj_t* lblPromptNo_;

    // Full-screen Red Alarm
    lv_obj_t* scrRed_;
    lv_obj_t* redStopBox_;
    lv_obj_t* lblRedStop_;
    lv_obj_t* lblRedLoc_;
    lv_obj_t* lblRedReason_;
    lv_obj_t* lblRedMetrics_;
    lv_obj_t* redAckPill_;
    lv_obj_t* lblRedAck_;

    // Menu / picker screen (up to 7 rows)
    static constexpr size_t kMaxMenuRows = 7U;
    lv_obj_t* scrMenu_;
    lv_obj_t* lblMenuTitle_;
    lv_obj_t* lblMenuBack_;
    lv_obj_t* menuRows_[kMaxMenuRows];
    lv_obj_t* menuRowLeft_[kMaxMenuRows];
    lv_obj_t* menuRowRight_[kMaxMenuRows];

    // Service / About / Selftest detail screen
    lv_obj_t* scrDetail_;
    lv_obj_t* lblDetailTitle_;
    lv_obj_t* lblDetailBack_;
    lv_obj_t* detailCard_;
    lv_obj_t* lblDetailBody_;
    lv_obj_t* lblVib_[4] = {};
};

} // namespace ui
} // namespace techbit
