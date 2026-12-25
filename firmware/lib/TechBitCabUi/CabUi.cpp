#include "CabUi.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

#include "CabTheme.h"
#include "strings_uk.h"
#include "tb_fonts.h"

namespace techbit {
namespace ui {

namespace {

void stripObjDefaults(lv_obj_t* o) {
    lv_obj_set_style_border_width(o, 0, 0);
    lv_obj_set_style_outline_width(o, 0, 0);
    lv_obj_set_style_shadow_width(o, 0, 0);
    lv_obj_set_style_pad_all(o, 0, 0);
    lv_obj_set_style_radius(o, 0, 0);
#if LV_VERSION_CHECK(9, 6, 0)
    lv_obj_set_scrollable(o, false);
#else
    lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
#endif
}

lv_obj_t* makeBox(lv_obj_t* parent, int32_t x, int32_t y, int32_t w, int32_t h) {
    lv_obj_t* o = lv_obj_create(parent);
    stripObjDefaults(o);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    return o;
}

lv_obj_t* makeLabel(lv_obj_t* parent, const lv_font_t* font, const char* text = "") {
    lv_obj_t* l = lv_label_create(parent);
    lv_obj_set_style_text_font(l, font, 0);
    lv_label_set_text(l, text);
    return l;
}

void setVisible(lv_obj_t* o, bool vis) {
    if (!o) return;
#if LV_VERSION_CHECK(9, 6, 0)
    lv_obj_set_hidden(o, !vis);
#else
    if (vis) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
#endif
}

void animOpaCb(void* var, int32_t v) {
    lv_obj_set_style_opa(static_cast<lv_obj_t*>(var), static_cast<lv_opa_t>(v), 0);
}

void animYCb(void* var, int32_t v) {
    lv_obj_set_style_translate_y(static_cast<lv_obj_t*>(var), v, 0);
}

// Compute schematic Y coordinate for tractor/trailer axles (nose-up inside 208x288 pane)
int32_t axleCenterY(bool isTrailer, uint8_t axleNum, uint8_t totalAxles) {
    if (!isTrailer) {
        // Tractor axles (typically 2): y = 44, 96
        if (totalAxles <= 1U) return 70;
        if (totalAxles == 2U) return (axleNum == 1U) ? 44 : 96;
        return 34 + static_cast<int32_t>(axleNum - 1U) * 38;
    }
    // Trailer axles (typically 3): y = 166, 212, 258
    if (totalAxles <= 1U) return 212;
    if (totalAxles == 2U) return (axleNum == 1U) ? 182 : 242;
    if (totalAxles == 3U) return 164 + static_cast<int32_t>(axleNum - 1U) * 46;
    return 152 + static_cast<int32_t>(axleNum - 1U) * 38;
}

// First wheel whose module reported a broken sensor. A quiet module keeps its last report, a lost one has none.
const cab::WheelUiInfo* findBrokenSensor(const cab::CabSnapshot& snap) {
    for (const cab::WheelUiInfo& w : snap.wheels) {
        if (w.hasSensor && w.visual != cab::WHL_NO_DATA && (w.tempOpen || w.silentSensor)) return &w;
    }
    return nullptr;
}

// Below zero: there was nothing to compare with. When all wheels are evenly hot, a difference says nothing.
bool hasAlarmDelta(const cab::CabSnapshot& snap) {
    return snap.alarmDeltaC >= 0.0f && snap.alarmReasonCode != blelr2::REASON_ALL_WHEELS_HOT;
}

const char* redReason(const cab::CabSnapshot& snap) {
    const char* reason = trReason(snap.alarmReasonCode);
    return reason[0] ? reason : "Критична несправність колеса";
}

} // namespace

CabUi::CabUi()
    : root_(nullptr),
      themeApplied_(false),
      currentDay_(true),
      lastScreen_(cab::SCR_UNCONFIGURED),
      redPulseAlt_(false),
      lastPulseMs_(0U),
      statusBar_(nullptr),
      lblTopLeft_(nullptr),
      demoPill_(nullptr),
      lblDemo_(nullptr),
      pillNoKey_(nullptr),
      pillVbus_(nullptr),
      pillGnss_(nullptr),
      pillLte_(nullptr),
      dotTractor_(nullptr),
      dotTrailer_(nullptr),
      scrUnconf_(nullptr),
      lblUnconfBrand_(nullptr),
      lblUnconfTitle_(nullptr),
      lblUnconfHint_(nullptr),
      scrMain_(nullptr),
      paneSchem_(nullptr),
      tractorCab_(nullptr),
      tractorChassis_(nullptr),
      hitchBar_(nullptr),
      trailerChassis_(nullptr),
      selFrame_(nullptr),
      rightCard_(nullptr),
      paneCalm_(nullptr),
      calmBadge_(nullptr),
      lblCalmTitle_(nullptr),
      calmCardHot_(nullptr),
      lblHotCaption_(nullptr),
      lblHotVal_(nullptr),
      calmCardDelta_(nullptr),
      lblDeltaCaption_(nullptr),
      lblDeltaVal_(nullptr),
      lblCalmFooter_(nullptr),
      paneWheel_(nullptr),
      lblWhlLoc_(nullptr),
      lblWhlCode_(nullptr),
      lblWhlPin_(nullptr),
      lblWhlTemp_(nullptr),
      lblWhlDeg_(nullptr),
      lblWhlDelta_(nullptr),
      lblWhlVibCap_(nullptr),
      lblWhlVibWord_(nullptr),
      lblWhlStatusNote_(nullptr),
      paneYellow_(nullptr),
      yellowBadge_(nullptr),
      lblYellowBadge_(nullptr),
      lblYellowCode_(nullptr),
      lblYellowLoc_(nullptr),
      lblYellowReason_(nullptr),
      lblYellowNote_(nullptr),
      lblYellowMetrics_(nullptr),
      panePrompt_(nullptr),
      lblPromptTitle_(nullptr),
      lblPromptHint_(nullptr),
      btnPromptYes_(nullptr),
      lblPromptYes_(nullptr),
      btnPromptNo_(nullptr),
      lblPromptNo_(nullptr),
      scrRed_(nullptr),
      redStopBox_(nullptr),
      lblRedStop_(nullptr),
      lblRedLoc_(nullptr),
      lblRedReason_(nullptr),
      lblRedMetrics_(nullptr),
      redAckPill_(nullptr),
      lblRedAck_(nullptr),
      scrMenu_(nullptr),
      lblMenuTitle_(nullptr),
      lblMenuBack_(nullptr),
      scrDetail_(nullptr),
      lblDetailTitle_(nullptr),
      lblDetailBack_(nullptr),
      detailCard_(nullptr),
      lblDetailBody_(nullptr) {
    std::memset(axleBars_, 0, sizeof(axleBars_));
    std::memset(wheelBoxes_, 0, sizeof(wheelBoxes_));
    std::memset(wheelSyms_, 0, sizeof(wheelSyms_));
    std::memset(wheelTemps_, 0, sizeof(wheelTemps_));
    std::memset(vibSegs_, 0, sizeof(vibSegs_));
    std::memset(menuRows_, 0, sizeof(menuRows_));
    std::memset(menuRowLeft_, 0, sizeof(menuRowLeft_));
    std::memset(menuRowRight_, 0, sizeof(menuRowRight_));
}

void CabUi::init(lv_obj_t* rootScreen) {
    root_ = rootScreen;
    stripObjDefaults(root_);
    lv_obj_set_size(root_, kScreenW, kScreenH);

    buildStatusBar(root_);
    buildUnconfiguredScreen(root_);
    buildMainScreen(root_);
    buildRedScreen(root_);
    buildMenuScreen(root_);
    buildDetailScreen(root_);

    themeApplied_ = false;
    applyTheme(true);
}

void CabUi::buildStatusBar(lv_obj_t* parent) {
    statusBar_ = makeBox(parent, 0, 0, kScreenW, kStatusBarH);
    lv_obj_set_style_border_side(statusBar_, LV_BORDER_SIDE_BOTTOM, 0);
    lv_obj_set_style_border_width(statusBar_, 1, 0);

    lblTopLeft_ = makeLabel(statusBar_, &tb_font_16, "TechBIT");
    lv_obj_set_pos(lblTopLeft_, 10, 6);

    demoPill_ = makeBox(statusBar_, 180, 5, 58, 22);
    lv_obj_set_style_radius(demoPill_, kBadgeRadius, 0);
    lblDemo_ = makeLabel(demoPill_, &tb_font_16, tr(STR_DEMO_BADGE));
    lv_obj_center(lblDemo_);
    setVisible(demoPill_, false);

    // Conditional fault pills (right-aligned before the two always-visible module dots)
    auto makeStatusPill = [&](int32_t x, int32_t w, const char* txt) -> lv_obj_t* {
        lv_obj_t* p = makeBox(statusBar_, x, 5, w, 22);
        lv_obj_set_style_radius(p, kBadgeRadius, 0);
        lv_obj_t* l = makeLabel(p, &tb_font_16, txt);
        lv_obj_set_style_text_color(l, c(0xFFFFFF), 0);
        lv_obj_center(l);
        setVisible(p, false);
        return p;
    };

    pillNoKey_ = makeStatusPill(242, 48, "KEY");
    pillVbus_  = makeStatusPill(294, 52, "USB!");
    pillGnss_  = makeStatusPill(350, 48, "GPS");
    pillLte_   = makeStatusPill(402, 38, "LTE");

    // Two always-visible module link dots (tractor & trailer)
    dotTractor_ = makeBox(statusBar_, 446, 10, 11, 11);
    lv_obj_set_style_radius(dotTractor_, 6, 0);
    dotTrailer_ = makeBox(statusBar_, 462, 10, 11, 11);
    lv_obj_set_style_radius(dotTrailer_, 6, 0);
}

void CabUi::buildUnconfiguredScreen(lv_obj_t* parent) {
    scrUnconf_ = makeBox(parent, 0, kStatusBarH, kScreenW, kBodyH);

    lblUnconfBrand_ = makeLabel(scrUnconf_, &tb_font_28, tr(STR_BRAND));
    lv_obj_align(lblUnconfBrand_, LV_ALIGN_CENTER, 0, -54);

    lblUnconfTitle_ = makeLabel(scrUnconf_, &tb_font_28, tr(STR_UNCONFIGURED_TITLE));
    lv_obj_align(lblUnconfTitle_, LV_ALIGN_CENTER, 0, -6);

    lblUnconfHint_ = makeLabel(scrUnconf_, &tb_font_20, tr(STR_UNCONFIGURED_HINT));
    lv_obj_align(lblUnconfHint_, LV_ALIGN_CENTER, 0, 38);
    setVisible(scrUnconf_, false);
}

void CabUi::buildMainScreen(lv_obj_t* parent) {
    scrMain_ = makeBox(parent, 0, kStatusBarH, kScreenW, kBodyH);

    // --- Left schematic pane (208 x 288, nose-up) ---
    paneSchem_ = makeBox(scrMain_, 0, 0, kSchematicW, kBodyH);
    lv_obj_set_style_bg_opa(paneSchem_, LV_OPA_TRANSP, 0);

    // Tractor cab silhouette + frame (centered at x = 104)
    tractorCab_ = makeBox(paneSchem_, 76, 10, 56, 32);
    lv_obj_set_style_radius(tractorCab_, 10, 0);

    tractorChassis_ = makeBox(paneSchem_, 86, 36, 36, 80);
    lv_obj_set_style_radius(tractorChassis_, 4, 0);

    // Fifth-wheel hitch coupler
    hitchBar_ = makeBox(paneSchem_, 99, 116, 10, 22);
    lv_obj_set_style_radius(hitchBar_, 3, 0);

    // Trailer chassis outline
    trailerChassis_ = makeBox(paneSchem_, 82, 138, 44, 140);
    lv_obj_set_style_radius(trailerChassis_, 6, 0);

    // Axle crossbars behind wheels
    for (int i = 0; i < 6; ++i) {
        axleBars_[i] = makeBox(paneSchem_, 72, 0, 64, 4);
        lv_obj_set_style_radius(axleBars_[i], 2, 0);
        setVisible(axleBars_[i], false);
    }

    // Selection frame (nested radius: 6 + 3 + 2 = 11 px, spec 8.4)
    selFrame_ = makeBox(paneSchem_, 0, 0,
                        kWheelW + 2 * (kSelGap + kSelBorder),
                        kWheelH + 2 * (kSelGap + kSelBorder));
    lv_obj_set_style_bg_opa(selFrame_, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(selFrame_, kSelBorder, 0);
    lv_obj_set_style_radius(selFrame_, kSelRadius, 0);
    setVisible(selFrame_, false);

    // 16 wheel slots + inner symbol + fixed-width temperature labels
    for (int i = 0; i < cab::kMaxTotalWheels; ++i) {
        const bool isRight = ((i & 1) != 0);
        wheelBoxes_[i] = makeBox(paneSchem_, 0, 0, kWheelW, kWheelH);
        lv_obj_set_style_radius(wheelBoxes_[i], kWheelRadius, 0);

        wheelSyms_[i] = makeLabel(wheelBoxes_[i], &tb_font_16, "");
        lv_obj_set_style_text_color(wheelSyms_[i], c(0xFFFFFF), 0);
        lv_obj_center(wheelSyms_[i]);

        wheelTemps_[i] = makeLabel(paneSchem_, &tb_font_16, "");
        lv_obj_set_width(wheelTemps_[i], 52);
        lv_obj_set_style_text_align(wheelTemps_[i],
                                    isRight ? LV_TEXT_ALIGN_LEFT : LV_TEXT_ALIGN_RIGHT, 0);

        setVisible(wheelBoxes_[i], false);
        setVisible(wheelTemps_[i], false);
    }

    // --- Right panel card (256 x 272 inside 272 x 288) ---
    rightCard_ = makeBox(scrMain_, kSchematicW + 4, 8, kPanelW - 12, kBodyH - 16);
    lv_obj_set_style_radius(rightCard_, kPanelRadius, 0);
    lv_obj_set_style_pad_all(rightCard_, 12, 0);

    const int32_t innerW = (kPanelW - 12) - 24; // 236 px
    const int32_t innerH = (kBodyH - 16) - 24;  // 248 px

    // 1. Calm pane
    paneCalm_ = makeBox(rightCard_, 0, 0, innerW, innerH);
    lv_obj_set_style_bg_opa(paneCalm_, LV_OPA_TRANSP, 0);

    calmBadge_ = makeBox(paneCalm_, 0, 2, 12, 12);
    lv_obj_set_style_radius(calmBadge_, 6, 0);
    lblCalmTitle_ = makeLabel(paneCalm_, &tb_font_28, tr(STR_ALL_OK));
    lv_obj_set_pos(lblCalmTitle_, 20, -4);

    calmCardHot_ = makeBox(paneCalm_, 0, 44, innerW, 74);
    lv_obj_set_style_radius(calmCardHot_, kBadgeRadius + 4, 0);
    lv_obj_set_style_pad_all(calmCardHot_, 10, 0);
    lblHotCaption_ = makeLabel(calmCardHot_, &tb_font_16, tr(STR_HOTTEST_WHEEL));
    lv_obj_set_pos(lblHotCaption_, 0, 0);
    lblHotVal_ = makeLabel(calmCardHot_, &tb_font_20, "—");
    lv_obj_set_pos(lblHotVal_, 0, 26);

    calmCardDelta_ = makeBox(paneCalm_, 0, 128, innerW, 74);
    lv_obj_set_style_radius(calmCardDelta_, kBadgeRadius + 4, 0);
    lv_obj_set_style_pad_all(calmCardDelta_, 10, 0);
    lblDeltaCaption_ = makeLabel(calmCardDelta_, &tb_font_16, tr(STR_MAX_DELTA));
    lv_obj_set_pos(lblDeltaCaption_, 0, 0);
    lblDeltaVal_ = makeLabel(calmCardDelta_, &tb_font_20, "—");
    lv_obj_set_pos(lblDeltaVal_, 0, 26);

    lblCalmFooter_ = makeLabel(paneCalm_, &tb_font_16, "");
    lv_obj_set_pos(lblCalmFooter_, 0, 220);

    // 2. Selected wheel pane
    paneWheel_ = makeBox(rightCard_, 0, 0, innerW, innerH);
    lv_obj_set_style_bg_opa(paneWheel_, LV_OPA_TRANSP, 0);

    lblWhlLoc_ = makeLabel(paneWheel_, &tb_font_16, "");
    lv_obj_set_pos(lblWhlLoc_, 0, 2);
    lv_obj_set_width(lblWhlLoc_, innerW - 48);

    lblWhlCode_ = makeLabel(paneWheel_, &tb_font_16, "T1-L");
    lv_obj_set_pos(lblWhlCode_, innerW - 46, 2);
    lv_obj_set_width(lblWhlCode_, 46);
    lv_obj_set_style_text_align(lblWhlCode_, LV_TEXT_ALIGN_RIGHT, 0);

    lblWhlPin_ = makeLabel(paneWheel_, &tb_font_16, tr(STR_PINNED_60S));
    lv_obj_set_pos(lblWhlPin_, 0, 26);
    setVisible(lblWhlPin_, false);

    // Optically centered 56 px temperature with hanging degree sign (spec 8.4)
    lblWhlTemp_ = makeLabel(paneWheel_, &tb_font_56, "45");
    lv_obj_set_width(lblWhlTemp_, 150);
    lv_obj_set_style_text_align(lblWhlTemp_, LV_TEXT_ALIGN_RIGHT, 0);
    lv_obj_set_pos(lblWhlTemp_, 8, 52);

    lblWhlDeg_ = makeLabel(paneWheel_, &tb_font_28, "°C");
    lv_obj_set_pos(lblWhlDeg_, 162, 60);

    lblWhlDelta_ = makeLabel(paneWheel_, &tb_font_20, "");
    lv_obj_set_pos(lblWhlDelta_, 0, 128);

    lblWhlVibCap_ = makeLabel(paneWheel_, &tb_font_16, tr(STR_VIBRATION));
    lv_obj_set_pos(lblWhlVibCap_, 0, 162);

    lblWhlVibWord_ = makeLabel(paneWheel_, &tb_font_20, tr(STR_VIB_NORM));
    lv_obj_set_pos(lblWhlVibWord_, 76, 159);
    lv_obj_set_width(lblWhlVibWord_, innerW - 76);
    lv_obj_set_style_text_align(lblWhlVibWord_, LV_TEXT_ALIGN_RIGHT, 0);

    for (int i = 0; i < 3; ++i) {
        vibSegs_[i] = makeBox(paneWheel_, i * 79, 192, 72, 12);
        lv_obj_set_style_radius(vibSegs_[i], kBadgeRadius, 0);
    }

    lblWhlStatusNote_ = makeLabel(paneWheel_, &tb_font_16, "");
    lv_obj_set_pos(lblWhlStatusNote_, 0, 204); // Two lines end exactly at the bottom of the pane
    lv_obj_set_width(lblWhlStatusNote_, innerW);
    setVisible(paneWheel_, false);

    // 3. Yellow warning pane
    paneYellow_ = makeBox(rightCard_, 0, 0, innerW, innerH);
    lv_obj_set_style_bg_opa(paneYellow_, LV_OPA_TRANSP, 0);

    yellowBadge_ = makeBox(paneYellow_, 0, 0, 114, 30);
    lv_obj_set_style_radius(yellowBadge_, kBadgeRadius + 2, 0);
    lblYellowBadge_ = makeLabel(yellowBadge_, &tb_font_20, "! УВАГА");
    lv_obj_set_style_text_color(lblYellowBadge_, c(0xFFFFFF), 0);
    lv_obj_center(lblYellowBadge_);

    lblYellowCode_ = makeLabel(paneYellow_, &tb_font_20, "P3-L");
    lv_obj_set_pos(lblYellowCode_, innerW - 70, 4);
    lv_obj_set_width(lblYellowCode_, 70);
    lv_obj_set_style_text_align(lblYellowCode_, LV_TEXT_ALIGN_RIGHT, 0);

    lblYellowLoc_ = makeLabel(paneYellow_, &tb_font_20, "");
    lv_obj_set_pos(lblYellowLoc_, 0, 44);
    lv_obj_set_width(lblYellowLoc_, innerW);

    lblYellowReason_ = makeLabel(paneYellow_, &tb_font_20, "");
    lv_obj_set_pos(lblYellowReason_, 0, 82);
    lv_obj_set_width(lblYellowReason_, innerW);
    lv_label_set_long_mode(lblYellowReason_, LV_LABEL_LONG_WRAP);

    lblYellowNote_ = makeLabel(paneYellow_, &tb_font_16, "");
    lv_obj_set_pos(lblYellowNote_, 0, 164);
    lv_obj_set_width(lblYellowNote_, innerW);

    lblYellowMetrics_ = makeLabel(paneYellow_, &tb_font_28, "");
    lv_obj_set_pos(lblYellowMetrics_, 0, 176);
    lv_obj_set_width(lblYellowMetrics_, innerW);
    setVisible(paneYellow_, false);

    // 4. Prompt / System alert pane
    panePrompt_ = makeBox(rightCard_, 0, 0, innerW, innerH);
    lv_obj_set_style_bg_opa(panePrompt_, LV_OPA_TRANSP, 0);

    lblPromptTitle_ = makeLabel(panePrompt_, &tb_font_28, "");
    lv_obj_set_pos(lblPromptTitle_, 0, 10);
    lv_obj_set_width(lblPromptTitle_, innerW);
    lv_label_set_long_mode(lblPromptTitle_, LV_LABEL_LONG_WRAP);

    lblPromptHint_ = makeLabel(panePrompt_, &tb_font_20, "");
    lv_obj_set_pos(lblPromptHint_, 0, 96);
    lv_obj_set_width(lblPromptHint_, innerW);
    lv_label_set_long_mode(lblPromptHint_, LV_LABEL_LONG_WRAP);

    btnPromptYes_ = makeBox(panePrompt_, 0, 184, 110, 44);
    lv_obj_set_style_radius(btnPromptYes_, 8, 0);
    lblPromptYes_ = makeLabel(btnPromptYes_, &tb_font_20, tr(STR_YES));
    lv_obj_center(lblPromptYes_);

    btnPromptNo_ = makeBox(panePrompt_, 124, 184, 110, 44);
    lv_obj_set_style_radius(btnPromptNo_, 8, 0);
    lblPromptNo_ = makeLabel(btnPromptNo_, &tb_font_20, tr(STR_NO));
    lv_obj_center(lblPromptNo_);
    setVisible(panePrompt_, false);
}

void CabUi::buildRedScreen(lv_obj_t* parent) {
    scrRed_ = makeBox(parent, 0, kStatusBarH, kScreenW, kBodyH);
    lv_obj_set_style_bg_color(scrRed_, c(kRedScreenBg), 0);
    lv_obj_set_style_bg_opa(scrRed_, LV_OPA_COVER, 0);

    redStopBox_ = makeBox(scrRed_, 24, 6, kScreenW - 48, 96);
    lv_obj_set_style_radius(redStopBox_, 12, 0);
    lv_obj_set_style_bg_color(redStopBox_, c(kRedScreenBg), 0);
    lv_obj_set_style_bg_opa(redStopBox_, LV_OPA_COVER, 0);

    lblRedStop_ = makeLabel(redStopBox_, &tb_font_96, tr(STR_STOP_BIG));
    lv_obj_set_style_text_color(lblRedStop_, c(kRedScreenText), 0);
    lv_obj_align(lblRedStop_, LV_ALIGN_CENTER, 0, 7); // lower than the middle: the box cut the mark above "Й"

    lblRedLoc_ = makeLabel(scrRed_, &tb_font_28, "");
    lv_obj_set_style_text_color(lblRedLoc_, c(kRedScreenText), 0);
    lv_obj_set_width(lblRedLoc_, kScreenW - 32);
    lv_obj_set_style_text_align(lblRedLoc_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(lblRedLoc_, 16, 108);

    lblRedReason_ = makeLabel(scrRed_, &tb_font_20, "");
    lv_obj_set_style_text_color(lblRedReason_, c(kRedScreenText), 0);
    lv_obj_set_width(lblRedReason_, kScreenW - 40);
    lv_obj_set_style_text_align(lblRedReason_, LV_TEXT_ALIGN_CENTER, 0);
    lv_label_set_long_mode(lblRedReason_, LV_LABEL_LONG_WRAP);
    lv_obj_set_pos(lblRedReason_, 20, 144);

    lblRedMetrics_ = makeLabel(scrRed_, &tb_font_20, "");
    lv_obj_set_style_text_color(lblRedMetrics_, c(0xFEE2E2), 0);
    lv_obj_set_width(lblRedMetrics_, kScreenW - 40);
    lv_obj_set_style_text_align(lblRedMetrics_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(lblRedMetrics_, 20, 200);

    redAckPill_ = makeBox(scrRed_, 60, 234, kScreenW - 120, 42);
    lv_obj_set_style_radius(redAckPill_, 10, 0);
    lv_obj_set_style_bg_color(redAckPill_, c(0xFFFFFF), 0);
    lv_obj_set_style_bg_opa(redAckPill_, LV_OPA_COVER, 0);

    lblRedAck_ = makeLabel(redAckPill_, &tb_font_20, tr(STR_PRESS_ACK));
    lv_obj_set_style_text_color(lblRedAck_, c(kRedScreenBg), 0);
    lv_obj_center(lblRedAck_);

    setVisible(scrRed_, false);
}

void CabUi::buildMenuScreen(lv_obj_t* parent) {
    scrMenu_ = makeBox(parent, 0, kStatusBarH, kScreenW, kBodyH);

    lblMenuTitle_ = makeLabel(scrMenu_, &tb_font_28, tr(STR_MENU_TITLE));
    lv_obj_set_pos(lblMenuTitle_, 16, 6);

    lblMenuBack_ = makeLabel(scrMenu_, &tb_font_16, tr(STR_BACK_HINT));
    lv_obj_set_pos(lblMenuBack_, kScreenW - 160, 14);
    lv_obj_set_width(lblMenuBack_, 144);
    lv_obj_set_style_text_align(lblMenuBack_, LV_TEXT_ALIGN_RIGHT, 0);

    for (size_t i = 0; i < kMaxMenuRows; ++i) {
        menuRows_[i] = makeBox(scrMenu_, 14, 44 + static_cast<int32_t>(i) * 34, kScreenW - 28, 30);
        lv_obj_set_style_radius(menuRows_[i], 6, 0);
        lv_obj_set_style_pad_hor(menuRows_[i], 12, 0);

        menuRowLeft_[i] = makeLabel(menuRows_[i], &tb_font_20, "");
        lv_obj_align(menuRowLeft_[i], LV_ALIGN_LEFT_MID, 0, 0);

        menuRowRight_[i] = makeLabel(menuRows_[i], &tb_font_16, "");
        lv_obj_align(menuRowRight_[i], LV_ALIGN_RIGHT_MID, 0, 0);
    }
    setVisible(scrMenu_, false);
}

void CabUi::buildDetailScreen(lv_obj_t* parent) {
    scrDetail_ = makeBox(parent, 0, kStatusBarH, kScreenW, kBodyH);

    lblDetailTitle_ = makeLabel(scrDetail_, &tb_font_28, "");
    lv_obj_set_pos(lblDetailTitle_, 16, 8);

    lblDetailBack_ = makeLabel(scrDetail_, &tb_font_16, tr(STR_BACK_HINT));
    lv_obj_set_pos(lblDetailBack_, kScreenW - 160, 14);
    lv_obj_set_width(lblDetailBack_, 144);
    lv_obj_set_style_text_align(lblDetailBack_, LV_TEXT_ALIGN_RIGHT, 0);

    detailCard_ = makeBox(scrDetail_, 14, 46, kScreenW - 28, kBodyH - 60);
    lv_obj_set_style_radius(detailCard_, kPanelRadius, 0);
    lv_obj_set_style_pad_all(detailCard_, 14, 0);

    lblDetailBody_ = makeLabel(detailCard_, &tb_font_20, "");
    lv_obj_set_width(lblDetailBody_, kScreenW - 56);
    lv_label_set_long_mode(lblDetailBody_, LV_LABEL_LONG_WRAP);
    lv_obj_set_pos(lblDetailBody_, 0, 0);

    // Vibration numbers: a row per wheel, digits under digits
    static constexpr int16_t kVibColX[4] = {0, 90, 200, 310};
    static constexpr int16_t kVibColW[4] = {90, 90, 90, 90};
    for (int i = 0; i < 4; ++i) {
        lblVib_[i] = makeLabel(detailCard_, &tb_font_16, "");
        lv_obj_set_width(lblVib_[i], kVibColW[i]);
        lv_obj_set_style_text_align(lblVib_[i], i ? LV_TEXT_ALIGN_RIGHT : LV_TEXT_ALIGN_LEFT, 0);
        lv_obj_set_pos(lblVib_[i], kVibColX[i], 0);
        setVisible(lblVib_[i], false);
    }
    setVisible(scrDetail_, false);
}

void CabUi::applyTheme(bool isDay) {
    if (themeApplied_ && currentDay_ == isDay) return;
    themeApplied_ = true;
    currentDay_   = isDay;
    const ThemePalette& p = paletteFor(isDay);

    lv_obj_set_style_bg_color(root_, c(p.bg), 0);
    lv_obj_set_style_bg_opa(root_, LV_OPA_COVER, 0);

    // Screens background
    lv_obj_t* scrs[4] = {scrUnconf_, scrMain_, scrMenu_, scrDetail_};
    for (lv_obj_t* s : scrs) {
        lv_obj_set_style_bg_color(s, c(p.bg), 0);
        lv_obj_set_style_bg_opa(s, LV_OPA_COVER, 0);
    }

    // Status bar (normal state)
    lv_obj_set_style_border_color(statusBar_, c(p.divider), 0);
    lv_obj_set_style_bg_color(demoPill_, c(p.accent), 0);
    lv_obj_set_style_bg_opa(demoPill_, LV_OPA_COVER, 0);
    lv_obj_set_style_text_color(lblDemo_, c(0xFFFFFF), 0);
    lv_obj_set_style_bg_color(pillNoKey_, c(p.danger), 0);
    lv_obj_set_style_bg_opa(pillNoKey_, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(pillVbus_, c(p.warn), 0);
    lv_obj_set_style_bg_opa(pillVbus_, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(pillGnss_, c(p.textSecondary), 0);
    lv_obj_set_style_bg_opa(pillGnss_, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(pillLte_, c(p.textSecondary), 0);
    lv_obj_set_style_bg_opa(pillLte_, LV_OPA_COVER, 0);

    // Unconfigured
    lv_obj_set_style_text_color(lblUnconfBrand_, c(p.accent), 0);
    lv_obj_set_style_text_color(lblUnconfTitle_, c(p.text), 0);
    lv_obj_set_style_text_color(lblUnconfHint_, c(p.textSecondary), 0);

    // Schematic chassis
    lv_obj_set_style_bg_color(tractorCab_, c(p.chassis), 0);
    lv_obj_set_style_bg_opa(tractorCab_, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(tractorChassis_, c(p.chassis), 0);
    lv_obj_set_style_bg_opa(tractorChassis_, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(hitchBar_, c(p.noData), 0);
    lv_obj_set_style_bg_opa(hitchBar_, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(trailerChassis_, c(p.surfaceMuted), 0);
    lv_obj_set_style_bg_opa(trailerChassis_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(trailerChassis_, 1, 0);
    lv_obj_set_style_border_color(trailerChassis_, c(p.divider), 0);
    for (lv_obj_t* b : axleBars_) {
        lv_obj_set_style_bg_color(b, c(p.noData), 0);
        lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
    }
    lv_obj_set_style_border_color(selFrame_, c(p.accent), 0);

    // Right card (1 px border in Day, lighter elevated surface in Night, ZERO shadows per spec 8.4)
    lv_obj_set_style_bg_color(rightCard_, c(p.surface), 0);
    lv_obj_set_style_bg_opa(rightCard_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(rightCard_, isDay ? 1 : 0, 0);
    lv_obj_set_style_border_color(rightCard_, c(p.divider), 0);

    lv_obj_set_style_bg_color(calmBadge_, c(p.ok), 0);
    lv_obj_set_style_bg_opa(calmBadge_, LV_OPA_COVER, 0);
    lv_obj_set_style_text_color(lblCalmTitle_, c(p.text), 0);
    lv_obj_set_style_bg_color(calmCardHot_, c(p.surfaceMuted), 0);
    lv_obj_set_style_bg_opa(calmCardHot_, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(calmCardDelta_, c(p.surfaceMuted), 0);
    lv_obj_set_style_bg_opa(calmCardDelta_, LV_OPA_COVER, 0);
    lv_obj_set_style_text_color(lblHotCaption_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblHotVal_, c(p.text), 0);
    lv_obj_set_style_text_color(lblDeltaCaption_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblDeltaVal_, c(p.text), 0);
    lv_obj_set_style_text_color(lblCalmFooter_, c(p.textSecondary), 0);

    // Wheel pane labels
    lv_obj_set_style_text_color(lblWhlLoc_, c(p.text), 0);
    lv_obj_set_style_text_color(lblWhlCode_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblWhlPin_, c(p.accent), 0);
    lv_obj_set_style_text_color(lblWhlTemp_, c(p.text), 0);
    lv_obj_set_style_text_color(lblWhlDeg_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblWhlDelta_, c(p.text), 0);
    lv_obj_set_style_text_color(lblWhlVibCap_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblWhlVibWord_, c(p.text), 0);
    lv_obj_set_style_text_color(lblWhlStatusNote_, c(p.warn), 0);

    // Yellow pane
    lv_obj_set_style_bg_color(yellowBadge_, c(p.warn), 0);
    lv_obj_set_style_bg_opa(yellowBadge_, LV_OPA_COVER, 0);
    lv_obj_set_style_text_color(lblYellowCode_, c(p.warn), 0);
    lv_obj_set_style_text_color(lblYellowLoc_, c(p.text), 0);
    lv_obj_set_style_text_color(lblYellowReason_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblYellowNote_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblYellowMetrics_, c(p.warn), 0);

    // Prompt pane
    lv_obj_set_style_text_color(lblPromptTitle_, c(p.text), 0);
    lv_obj_set_style_text_color(lblPromptHint_, c(p.textSecondary), 0);

    // Menu & Detail
    lv_obj_set_style_text_color(lblMenuTitle_, c(p.text), 0);
    lv_obj_set_style_text_color(lblMenuBack_, c(p.textSecondary), 0);
    lv_obj_set_style_text_color(lblDetailTitle_, c(p.text), 0);
    lv_obj_set_style_text_color(lblDetailBack_, c(p.textSecondary), 0);
    lv_obj_set_style_bg_color(detailCard_, c(p.surface), 0);
    lv_obj_set_style_bg_opa(detailCard_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(detailCard_, isDay ? 1 : 0, 0);
    lv_obj_set_style_border_color(detailCard_, c(p.divider), 0);
    lv_obj_set_style_text_color(lblDetailBody_, c(p.text), 0);
    for (lv_obj_t* label : lblVib_) lv_obj_set_style_text_color(label, c(p.text), 0);
}

void CabUi::startRedEntranceAnim(bool animationsEnabled) {
    if (!animationsEnabled) {
        lv_obj_set_style_opa(redStopBox_, LV_OPA_COVER, 0);
        lv_obj_set_style_opa(lblRedLoc_, LV_OPA_COVER, 0);
        lv_obj_set_style_opa(lblRedReason_, LV_OPA_COVER, 0);
        lv_obj_set_style_opa(lblRedMetrics_, LV_OPA_COVER, 0);
        lv_obj_set_style_opa(redAckPill_, LV_OPA_COVER, 0);
        lv_obj_set_style_translate_y(redStopBox_, 0, 0);
        lv_obj_set_style_translate_y(lblRedLoc_, 0, 0);
        lv_obj_set_style_translate_y(lblRedReason_, 0, 0);
        lv_obj_set_style_translate_y(redAckPill_, 0, 0);
        return;
    }

    // Spec 8.6: Red background immediate on frame 1; 4 groups enter with 100 ms stagger,
    // 300 ms ease-out, opacity 0->255 + translate_y 12->0
    lv_obj_t* groups[4] = {redStopBox_, lblRedLoc_, lblRedReason_, redAckPill_};
    for (int i = 0; i < 4; ++i) {
        lv_anim_t aOpa;
        lv_anim_init(&aOpa);
        lv_anim_set_var(&aOpa, groups[i]);
        lv_anim_set_exec_cb(&aOpa, animOpaCb);
        lv_anim_set_values(&aOpa, 0, 255);
        lv_anim_set_delay(&aOpa, i * 100);
        lv_anim_set_duration(&aOpa, 300);
        lv_anim_set_path_cb(&aOpa, lv_anim_path_ease_out);
        lv_anim_start(&aOpa);

        lv_anim_t aY;
        lv_anim_init(&aY);
        lv_anim_set_var(&aY, groups[i]);
        lv_anim_set_exec_cb(&aY, animYCb);
        lv_anim_set_values(&aY, 12, 0);
        lv_anim_set_delay(&aY, i * 100);
        lv_anim_set_duration(&aY, 300);
        lv_anim_set_path_cb(&aY, lv_anim_path_ease_out);
        lv_anim_start(&aY);
    }
}

void CabUi::updateStatusBar(const cab::CabSnapshot& snap) {
    const ThemePalette& p = paletteFor(snap.isDayTheme);

    if (snap.redBannerMode && snap.highestSeverity == rules::SEV_RED) {
        // Spec 8.1: Top bar turns solid red with "СТІЙ · Причіп · вісь 3 · ліве"
        lv_obj_set_style_bg_color(statusBar_, c(kRedScreenBg), 0);
        lv_obj_set_style_bg_opa(statusBar_, LV_OPA_COVER, 0);
        lv_obj_set_style_text_color(lblTopLeft_, c(0xFFFFFF), 0);

        char loc[64], banner[80];
        formatWheelLocationUk(snap.alarmIsTrailer, snap.alarmAxleNum, snap.alarmIsRight, loc, sizeof(loc));
        std::snprintf(banner, sizeof(banner), "%s · %s", tr(STR_STOP_BIG), loc);
        lv_label_set_text(lblTopLeft_, banner);
        setVisible(demoPill_, false);
    } else {
        lv_obj_set_style_bg_color(statusBar_, c(p.surface), 0);
        lv_obj_set_style_bg_opa(statusBar_, LV_OPA_COVER, 0);
        lv_obj_set_style_text_color(lblTopLeft_, c(p.text), 0);

        char topIds[48];
        if (snap.tractor.moduleId24 == 0U) {
            std::snprintf(topIds, sizeof(topIds), "%s", tr(STR_BRAND));
        } else if (snap.trailer.moduleId24 != 0U) {
            std::snprintf(topIds, sizeof(topIds), "%s · %s",
                          snap.tractor.assetId[0] ? snap.tractor.assetId : "TR",
                          snap.trailer.assetId[0] ? snap.trailer.assetId : "TL");
        } else {
            std::snprintf(topIds, sizeof(topIds), "%s",
                          snap.tractor.assetId[0] ? snap.tractor.assetId : "TR");
        }
        lv_label_set_text(lblTopLeft_, topIds);
        setVisible(demoPill_, snap.demoMode);
    }

    // Problem icons visible ONLY when something is wrong (spec 8.1)
    const bool gnssFresh = (snap.gnss.quality >= 1U) &&
                           (snap.snapshotMs == 0U || cab::gnssIsRecent(snap.snapshotMs, snap.gnss.lastUpdateMs));
    setVisible(pillNoKey_, !snap.fleetKeySet && !snap.demoMode);
    setVisible(pillVbus_, snap.lowVbusWarn);
    setVisible(pillGnss_, !gnssFresh);
    setVisible(pillLte_, !snap.modem.registered && !snap.demoMode);

    auto styleDot = [&](lv_obj_t* dot, cab::ModuleLinkState link, uint32_t modId) {
        if (modId == 0U || link == cab::MOD_LINK_NONE || link == cab::MOD_LINK_LOST) {
            lv_obj_set_style_bg_opa(dot, LV_OPA_TRANSP, 0);
            lv_obj_set_style_border_width(dot, 2, 0);
            lv_obj_set_style_border_color(dot, c(snap.redBannerMode ? 0xFFFFFF : p.noData), 0);
        } else if (link == cab::MOD_LINK_STALE) {
            lv_obj_set_style_border_width(dot, 0, 0);
            lv_obj_set_style_bg_color(dot, c(p.warn), 0);
            lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
        } else {
            lv_obj_set_style_border_width(dot, 0, 0);
            lv_obj_set_style_bg_color(dot, c(snap.redBannerMode ? 0xFFFFFF : p.ok), 0);
            lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
        }
    };
    styleDot(dotTractor_, snap.tractor.link, snap.tractor.moduleId24);
    styleDot(dotTrailer_, snap.trailer.link, snap.trailer.moduleId24);
}

void CabUi::updateSchematic(const cab::CabSnapshot& snap) {
    const ThemePalette& p = paletteFor(snap.isDayTheme);
    const bool hasTrailer = (snap.trailer.moduleId24 != 0U);
    setVisible(hitchBar_, hasTrailer);
    setVisible(trailerChassis_, hasTrailer);

    // Position axle bars
    int barIdx = 0;
    for (int i = 0; i < 6; ++i) setVisible(axleBars_[i], false);
    for (uint8_t ax = 1U; ax <= snap.tractor.axleTotalCount && barIdx < 6; ++ax) {
        if (snap.tractor.moduleId24 == 0U) break;
        const int32_t cy = axleCenterY(false, ax, snap.tractor.axleTotalCount);
        lv_obj_set_pos(axleBars_[barIdx], 66, cy - 2);
        lv_obj_set_width(axleBars_[barIdx], 76);
        setVisible(axleBars_[barIdx], true);
        ++barIdx;
    }
    if (hasTrailer) {
        for (uint8_t ax = 1U; ax <= snap.trailer.axleTotalCount && barIdx < 6; ++ax) {
            const int32_t cy = axleCenterY(true, ax, snap.trailer.axleTotalCount);
            lv_obj_set_pos(axleBars_[barIdx], 66, cy - 2);
            lv_obj_set_width(axleBars_[barIdx], 76);
            setVisible(axleBars_[barIdx], true);
            ++barIdx;
        }
    }

    setVisible(selFrame_, false);

    for (int i = 0; i < cab::kMaxTotalWheels; ++i) {
        const cab::WheelUiInfo& w = snap.wheels[i];
        if (!w.exists) {
            setVisible(wheelBoxes_[i], false);
            setVisible(wheelTemps_[i], false);
            continue;
        }

        const uint8_t totAx = w.isTrailer ? snap.trailer.axleTotalCount : snap.tractor.axleTotalCount;
        const int32_t cy = axleCenterY(w.isTrailer, w.axleNum, totAx);
        const int32_t wx = w.isRight ? 128 : 58; // Symmetric around x=104 (58..80, 128..150)
        const int32_t wy = cy - (kWheelH / 2);

        lv_obj_t* wb = wheelBoxes_[i];
        lv_obj_set_pos(wb, wx, wy);
        setVisible(wb, true);

        // Style wheel box strictly per Spec 6.1 (color + distinct shape/symbol for accessibility)
        const char* sym = "";
        uint32_t symColor = 0xFFFFFF;
        char tempStr[12] = "";
        uint32_t tempColor = p.text;

        switch (w.visual) {
            case cab::WHL_NO_SENSOR:
                lv_obj_set_style_bg_opa(wb, LV_OPA_TRANSP, 0);
                lv_obj_set_style_border_width(wb, 1, 0);
                lv_obj_set_style_border_color(wb, c(p.noData), 0);
                tempStr[0] = '\0';
                break;

            case cab::WHL_NO_DATA:
                lv_obj_set_style_bg_opa(wb, LV_OPA_TRANSP, 0);
                lv_obj_set_style_border_width(wb, 2, 0);
                lv_obj_set_style_border_color(wb, c(p.noData), 0);
                std::snprintf(tempStr, sizeof(tempStr), "%s", tr(STR_NO_DATA_DASH));
                tempColor = p.textSecondary;
                break;

            case cab::WHL_STALE: {
                const uint32_t col = (w.severity == rules::SEV_RED)
                                         ? p.danger
                                         : (w.severity == rules::SEV_YELLOW ? p.warn : p.ok);
                lv_obj_set_style_bg_color(wb, c(col), 0);
                lv_obj_set_style_bg_opa(wb, LV_OPA_50, 0);
                const bool broken = w.tempOpen || (w.silentSensor && w.severity < rules::SEV_YELLOW);
                lv_obj_set_style_border_width(wb, broken ? 2 : 1, 0);
                lv_obj_set_style_border_color(wb, c(broken ? p.warn : col), 0);
                if (broken) sym = "?";
                symColor = p.text; // White is hard to see on the pale wheel of the day theme
                if (w.tempOpen) {
                    std::snprintf(tempStr, sizeof(tempStr), "?"); // The reading is a stand-in, not a temperature
                    tempColor = p.warn;
                } else {
                    std::snprintf(tempStr, sizeof(tempStr), "~%.0f°", w.tempC);
                    tempColor = p.textSecondary;
                }
                break;
            }

            case cab::WHL_SENSOR_OPEN: {
                const uint32_t col = (w.severity == rules::SEV_RED)
                                         ? p.danger
                                         : (w.severity == rules::SEV_YELLOW ? p.warn : p.ok);
                lv_obj_set_style_bg_color(wb, c(col), 0);
                lv_obj_set_style_bg_opa(wb, LV_OPA_COVER, 0);
                lv_obj_set_style_border_width(wb, 2, 0);
                lv_obj_set_style_border_color(wb, c(p.warn), 0);
                sym = "?";
                std::snprintf(tempStr, sizeof(tempStr), "?");
                tempColor = p.warn;
                break;
            }

            case cab::WHL_DANGER:
                lv_obj_set_style_bg_color(wb, c(p.danger), 0);
                lv_obj_set_style_bg_opa(wb, LV_OPA_COVER, 0);
                lv_obj_set_style_border_width(wb, 2, 0);
                lv_obj_set_style_border_color(wb, c(snap.isDayTheme ? 0x7F1D1D : 0xFFFFFF), 0);
                sym = "×";
                std::snprintf(tempStr, sizeof(tempStr), "%.0f°", w.tempC);
                tempColor = p.danger;
                break;

            case cab::WHL_WARN:
                lv_obj_set_style_bg_color(wb, c(p.warn), 0);
                lv_obj_set_style_bg_opa(wb, LV_OPA_COVER, 0);
                lv_obj_set_style_border_width(wb, 0, 0);
                sym = "!";
                std::snprintf(tempStr, sizeof(tempStr), "%.0f°", w.tempC);
                tempColor = p.warn;
                break;

            case cab::WHL_OK:
            default:
                lv_obj_set_style_bg_color(wb, c(p.ok), 0);
                lv_obj_set_style_bg_opa(wb, LV_OPA_COVER, 0);
                lv_obj_set_style_border_width(wb, w.silentSensor ? 2 : 0, 0);
                lv_obj_set_style_border_color(wb, c(p.warn), 0);
                if (w.silentSensor) sym = "?";
                std::snprintf(tempStr, sizeof(tempStr), "%.0f°", w.tempC);
                tempColor = p.text;
                break;
        }

        lv_label_set_text(wheelSyms_[i], sym);
        lv_obj_set_style_text_color(wheelSyms_[i], c(symColor), 0);
        lv_obj_set_style_text_color(wheelTemps_[i], c(tempColor), 0);
        lv_label_set_text(wheelTemps_[i], tempStr);

        if (tempStr[0] != '\0') {
            const int32_t tx = w.isRight ? (wx + kWheelW + 6) : (wx - 58);
            lv_obj_set_pos(wheelTemps_[i], tx, cy - 9);
            setVisible(wheelTemps_[i], true);
        } else {
            setVisible(wheelTemps_[i], false);
        }

        // Selection frame positioned around active selected wheel (instant, zero animation per spec 8.6)
        if (snap.selectedWheelIdx == i) {
            const int32_t pad = kSelGap + kSelBorder;
            lv_obj_set_pos(selFrame_, wx - pad, wy - pad);
            setVisible(selFrame_, true);
        }
    }
}

void CabUi::updateRightPanel(const cab::CabSnapshot& snap) {
    const ThemePalette& p = paletteFor(snap.isDayTheme);

    const bool showWheel   = (snap.selectedWheelIdx >= 0 && snap.selectedWheelIdx < cab::kMaxTotalWheels &&
                              snap.wheels[snap.selectedWheelIdx].exists);
    // "Check the bearing" lasts for the whole trip, so it gives way to the question about a new trailer
    const bool showYellow  = !showWheel && (snap.highestSeverity == rules::SEV_YELLOW) &&
                             !(snap.alarmHeld && snap.rehookPrompt.active);
    const bool tractorLost = (snap.tractor.moduleId24 != 0U && snap.tractor.link == cab::MOD_LINK_LOST);
    const bool trailerLost = (snap.trailer.moduleId24 != 0U && snap.trailer.link == cab::MOD_LINK_LOST);
    const bool tractorWaits = (snap.tractor.moduleId24 != 0U && snap.tractor.link == cab::MOD_LINK_NONE);
    const bool trailerWaits = (snap.trailer.moduleId24 != 0U && snap.trailer.link == cab::MOD_LINK_NONE);
    const bool alarmsMuted = snap.tractor.alarmsMuted || snap.trailer.alarmsMuted;
    const cab::WheelUiInfo* broken = findBrokenSensor(snap);
    const bool showRed     = (snap.highestSeverity == rules::SEV_RED); // Under the red bar
    const bool showPrompt  = !showWheel && !showYellow &&
                             (showRed || snap.rehookPrompt.active || snap.lowVbusWarn ||
                              (!snap.fleetKeySet && !snap.demoMode) ||
                              tractorLost || trailerLost || broken != nullptr ||
                              tractorWaits || trailerWaits || alarmsMuted);
    const bool showCalm    = !showWheel && !showYellow && !showPrompt;

    setVisible(paneWheel_, showWheel);
    setVisible(paneYellow_, showYellow);
    setVisible(panePrompt_, showPrompt);
    setVisible(paneCalm_, showCalm);

    if (showWheel) {
        const cab::WheelUiInfo& w = snap.wheels[snap.selectedWheelIdx];
        char loc[64];
        formatWheelLocationUk(w.isTrailer, w.axleNum, w.isRight, loc, sizeof(loc));
        lv_label_set_text(lblWhlLoc_, loc);
        lv_label_set_text(lblWhlCode_, w.code);
        setVisible(lblWhlPin_, snap.selectionPinned);

        lv_obj_set_style_text_color(lblWhlTemp_, c(w.tempOpen ? p.warn : p.text), 0);
        if (w.visual == cab::WHL_NO_DATA) {
            lv_label_set_text(lblWhlTemp_, tr(STR_NO_DATA_DASH));
            lv_label_set_text(lblWhlDeg_, "");
            lv_label_set_text(lblWhlDelta_, "Різниця на осі: —");
        } else if (w.tempOpen) {
            lv_label_set_text(lblWhlTemp_, "?");
            lv_label_set_text(lblWhlDeg_, "");
            lv_label_set_text(lblWhlDelta_, tr(STR_SENSOR_OPEN_SHORT));
        } else {
            char tBuf[16];
            std::snprintf(tBuf, sizeof(tBuf), "%s%.0f", (w.visual == cab::WHL_STALE) ? "~" : "", w.tempC);
            lv_label_set_text(lblWhlTemp_, tBuf);
            lv_label_set_text(lblWhlDeg_, "°C");
            char dBuf[48];
            if (w.deltaValid) {
                std::snprintf(dBuf, sizeof(dBuf), "%s: %+.1f°", tr(STR_AXLE_DELTA), w.deltaAxleC);
            } else {
                std::snprintf(dBuf, sizeof(dBuf), "%s: —", tr(STR_AXLE_DELTA));
            }
            lv_label_set_text(lblWhlDelta_, dBuf);
        }

        // Spec 8.1: Vibration shown ONLY as 3-segment bar + Ukrainian word (no raw numbers!)
        StrKey vibKey = (w.vibLevel >= 2U) ? STR_VIB_HIGH
                                           : (w.vibLevel == 1U ? STR_VIB_ELEVATED : STR_VIB_NORM);
        uint32_t vibCol = (w.vibLevel >= 2U) ? p.danger
                                             : (w.vibLevel == 1U ? p.warn : p.ok);
        // The level of an alarm stays on the page even if its sensor goes silent later
        const bool vibSilent = w.silentSensor && (w.vibLevel == 0U || w.severity < rules::SEV_YELLOW);
        if (vibSilent) {
            vibKey = STR_VIB_SILENT;
            vibCol = p.warn;
        }
        lv_label_set_text(lblWhlVibWord_, (w.visual == cab::WHL_NO_DATA) ? "—" : tr(vibKey));
        lv_obj_set_style_text_color(lblWhlVibWord_, c((w.visual == cab::WHL_NO_DATA) ? p.textSecondary : vibCol), 0);

        for (int s = 0; s < 3; ++s) {
            const bool active = (w.visual != cab::WHL_NO_DATA) && !vibSilent && (s <= static_cast<int>(w.vibLevel));
            lv_obj_set_style_bg_color(vibSegs_[s], c(active ? vibCol : p.divider), 0);
            lv_obj_set_style_bg_opa(vibSegs_[s], LV_OPA_COVER, 0);
        }

        if (w.held && w.severity == rules::SEV_YELLOW) {
            lv_label_set_text(lblWhlStatusNote_, tr(STR_CHECK_BEARING));
        } else if (w.tempOpen || w.silentSensor) {
            lv_label_set_text(lblWhlStatusNote_, trReason(blelr2::REASON_SENSOR_WEAK_SIGNAL));
        } else if (w.visual == cab::WHL_STALE) {
            lv_label_set_text(lblWhlStatusNote_, "Дані застаріли (> 15 с)");
        } else {
            lv_label_set_text(lblWhlStatusNote_, "");
        }
    } else if (showYellow) {
        char loc[64];
        formatWheelLocationUk(snap.alarmIsTrailer, snap.alarmAxleNum, snap.alarmIsRight, loc, sizeof(loc));
        lv_label_set_text(lblYellowCode_, snap.alarmWheelCode);
        lv_label_set_text(lblYellowLoc_, loc);
        // "Check the bearing": what to do is large. The wheel is calm, its temperature stands on the scheme.
        lv_obj_set_style_text_font(lblYellowReason_, snap.alarmHeld ? &tb_font_28 : &tb_font_20, 0);
        lv_obj_set_style_text_color(lblYellowReason_, c(snap.alarmHeld ? p.text : p.textSecondary), 0);
        setVisible(lblYellowNote_, snap.alarmHeld);
        setVisible(lblYellowMetrics_, !snap.alarmHeld);

        const bool yUnitLost =
            (snap.alarmIsTrailer ? snap.trailer.link : snap.tractor.link) == cab::MOD_LINK_LOST;
        if (snap.alarmHeld) {
            lv_label_set_text(lblYellowReason_, tr(STR_CHECK_BEARING));
            // This page hides the message about a lost module, so the note repeats it
            lv_label_set_text(lblYellowNote_, (tractorLost && trailerLost) ? tr(STR_BOTH_LOST_TITLE)
                                              : tractorLost                ? tr(STR_TRACTOR_LOST_TITLE)
                                              : trailerLost                ? tr(STR_TRAILER_LOST_TITLE)
                                                                           : trPastReason(snap.alarmReasonCode));
        } else if (yUnitLost) {
            lv_label_set_text(lblYellowReason_, tr(STR_YELLOW_LOST_HINT));
        } else {
            lv_label_set_text(lblYellowReason_, trReason(snap.alarmReasonCode));
        }

        char met[64];
        if (snap.alarmTempValid && !hasAlarmDelta(snap)) {
            std::snprintf(met, sizeof(met), "%.0f°C", snap.alarmTempC);
        } else if (snap.alarmTempValid) {
            std::snprintf(met, sizeof(met), "%.0f°C  ·  Δ %.0f°", snap.alarmTempC, snap.alarmDeltaC);
        } else {
            std::snprintf(met, sizeof(met), "%s", tr(STR_TEMP_SENSOR_FAULT));
        }
        lv_label_set_text(lblYellowMetrics_, met);
    } else if (showPrompt) {
        if (snap.rehookPrompt.active && !showRed) {
            char title[48];
            std::snprintf(title, sizeof(title), tr(STR_NEW_TRAILER_FMT), snap.rehookPrompt.candidateAsset);
            lv_label_set_text(lblPromptTitle_, title);
            lv_label_set_text(lblPromptHint_, "Крути ручку — вибір · Натисни — підтвердити");
            setVisible(btnPromptYes_, true);
            setVisible(btnPromptNo_, true);

            lv_obj_set_style_bg_color(btnPromptYes_, c(snap.rehookChoiceYes ? p.accent : p.surfaceMuted), 0);
            lv_obj_set_style_bg_opa(btnPromptYes_, LV_OPA_COVER, 0);
            lv_obj_set_style_text_color(lblPromptYes_, c(snap.rehookChoiceYes ? 0xFFFFFF : p.text), 0);

            lv_obj_set_style_bg_color(btnPromptNo_, c(!snap.rehookChoiceYes ? p.accent : p.surfaceMuted), 0);
            lv_obj_set_style_bg_opa(btnPromptNo_, LV_OPA_COVER, 0);
            lv_obj_set_style_text_color(lblPromptNo_, c(!snap.rehookChoiceYes ? 0xFFFFFF : p.text), 0);
        } else {
            setVisible(btnPromptYes_, false);
            setVisible(btnPromptNo_, false);
            if (showRed) {
                char loc[64];
                formatWheelLocationUk(snap.alarmIsTrailer, snap.alarmAxleNum, snap.alarmIsRight, loc, sizeof(loc));
                lv_label_set_text(lblPromptTitle_, loc);
                lv_label_set_text(lblPromptHint_, redReason(snap));
            } else if (snap.lowVbusWarn) {
                lv_label_set_text(lblPromptTitle_, tr(STR_LOW_VBUS_TITLE));
                char h[64];
                std::snprintf(h, sizeof(h), "Напруга %.2f В (норма ≥ 4,6 В)", snap.vbusVolts);
                lv_label_set_text(lblPromptHint_, h);
            } else if (!snap.fleetKeySet && !snap.demoMode) {
                lv_label_set_text(lblPromptTitle_, tr(STR_NO_KEY_TITLE));
                lv_label_set_text(lblPromptHint_, tr(STR_NO_KEY_HINT));
            } else if (tractorLost && trailerLost) {
                lv_label_set_text(lblPromptTitle_, tr(STR_BOTH_LOST_TITLE));
                lv_label_set_text(lblPromptHint_, tr(STR_BOTH_LOST_HINT));
            } else if (tractorLost) {
                lv_label_set_text(lblPromptTitle_, tr(STR_TRACTOR_LOST_TITLE));
                lv_label_set_text(lblPromptHint_, tr(STR_TRAILER_LOST_HINT));
            } else if (trailerLost) {
                lv_label_set_text(lblPromptTitle_, tr(STR_TRAILER_LOST_TITLE));
                lv_label_set_text(lblPromptHint_, tr(STR_TRAILER_LOST_HINT));
            } else if (broken) {
                char loc[64];
                formatWheelLocationUk(broken->isTrailer, broken->axleNum, broken->isRight, loc, sizeof(loc));
                const char* fault = trReason(blelr2::REASON_SENSOR_WEAK_SIGNAL);
                if (alarmsMuted) {
                    char h[128];
                    std::snprintf(h, sizeof(h), "%s\n%s", loc, fault);
                    lv_label_set_text(lblPromptTitle_, tr(STR_MUTED_TITLE));
                    lv_label_set_text(lblPromptHint_, h);
                } else {
                    lv_label_set_text(lblPromptTitle_, loc);
                    lv_label_set_text(lblPromptHint_, fault);
                }
            } else if (tractorWaits || trailerWaits) {
                lv_label_set_text(lblPromptTitle_, tr(STR_WAITING));
                lv_label_set_text(lblPromptHint_, (tractorWaits && trailerWaits) ? ""
                                                  : tr(trailerWaits ? STR_TRAILER : STR_TRACTOR));
            } else {
                lv_label_set_text(lblPromptTitle_, tr(STR_MUTED_TITLE));
                lv_label_set_text(lblPromptHint_, tr(STR_MUTED_HINT));
            }
        }
    } else {
        // Calm state: find hottest live wheel & max axle delta
        int hotIdx = -1;
        float maxTemp = -999.0f;
        float maxDelta = 0.0f;
        bool anyLive = false;
        for (int i = 0; i < cab::kMaxTotalWheels; ++i) {
            const cab::WheelUiInfo& w = snap.wheels[i];
            if (!w.exists || !w.hasSensor || w.visual == cab::WHL_NO_DATA || w.tempOpen) continue;
            anyLive = true;
            if (w.tempC > maxTemp) {
                maxTemp = w.tempC;
                hotIdx  = i;
            }
            if (w.deltaValid && std::fabs(w.deltaAxleC) > maxDelta) {
                maxDelta = std::fabs(w.deltaAxleC);
            }
        }

        if (anyLive && hotIdx >= 0) {
            char hotStr[64];
            std::snprintf(hotStr, sizeof(hotStr), "%.0f°C · %s", maxTemp, snap.wheels[hotIdx].code);
            lv_label_set_text(lblHotVal_, hotStr);
            char dStr[32];
            std::snprintf(dStr, sizeof(dStr), "+%.1f°C", maxDelta);
            lv_label_set_text(lblDeltaVal_, dStr);
        } else {
            lv_label_set_text(lblHotVal_, tr(STR_WAITING));
            lv_label_set_text(lblDeltaVal_, "—");
        }

        char foot[64];
        const bool gnssFresh = (snap.gnss.quality >= 1U) &&
                               (snap.snapshotMs == 0U || cab::gnssIsRecent(snap.snapshotMs, snap.gnss.lastUpdateMs));
        if (gnssFresh && snap.gnss.speedKmhX10 != blelr2::kSpeedUnknown) {
            std::snprintf(foot, sizeof(foot), "%.0f км/год · Ручка — колесо",
                          static_cast<double>(snap.gnss.speedKmhX10) * 0.1);
        } else {
            std::snprintf(foot, sizeof(foot), "Крути ручку — огляд коліс");
        }
        lv_label_set_text(lblCalmFooter_, foot);
    }
}

void CabUi::updateRedScreen(const cab::CabSnapshot& snap, uint32_t nowMs) {
    char loc[64], locWithCode[80];
    formatWheelLocationUk(snap.alarmIsTrailer, snap.alarmAxleNum, snap.alarmIsRight, loc, sizeof(loc));
    std::snprintf(locWithCode, sizeof(locWithCode), "%s · %s", loc, snap.alarmWheelCode);
    lv_label_set_text(lblRedLoc_, locWithCode);

    lv_label_set_text(lblRedReason_, redReason(snap));

    const bool alarmUnitLost =
        (snap.alarmIsTrailer ? snap.trailer.link : snap.tractor.link) == cab::MOD_LINK_LOST;
    char met[80];
    if (!snap.alarmTempValid) {
        std::snprintf(met, sizeof(met), "%s",
                      tr(alarmUnitLost ? STR_TEMP_SENSOR_AND_LOST : STR_TEMP_SENSOR_FAULT));
    } else if (alarmUnitLost) {
        std::snprintf(met, sizeof(met), tr(hasAlarmDelta(snap) ? STR_RED_METRICS_LOST_FMT : STR_RED_TEMP_LOST_FMT),
                      snap.alarmTempC, snap.alarmDeltaC);
    } else if (!hasAlarmDelta(snap)) {
        std::snprintf(met, sizeof(met), "%.0f°C", snap.alarmTempC);
    } else {
        std::snprintf(met, sizeof(met), tr(STR_RED_METRICS_FMT), snap.alarmTempC, snap.alarmDeltaC);
    }
    lv_label_set_text(lblRedMetrics_, met);

    lv_label_set_text(lblRedAck_, tr((snap.redAcked && !alarmUnitLost) ? STR_ACKED_HINT : STR_PRESS_ACK));

    // Spec 8.6: Before "почув", СТІЙ block pulses between two crimson tones once per second
    if (!snap.redAcked) {
        if (nowMs - lastPulseMs_ >= 1000U) {
            lastPulseMs_ = nowMs;
            redPulseAlt_ = !redPulseAlt_;
        }
        lv_obj_set_style_bg_color(redStopBox_, c(redPulseAlt_ ? kRedScreenPulseBg : kRedScreenBg), 0);
    } else {
        lv_obj_set_style_bg_color(redStopBox_, c(kRedScreenBg), 0);
    }
}

void CabUi::updateMenuScreen(const cab::CabSnapshot& snap,
                             const cab::HeardModuleInfo* heardTractors,
                             size_t heardTractorCount,
                             const cab::HeardModuleInfo* heardTrailers,
                             size_t heardTrailerCount) {
    const ThemePalette& p = paletteFor(snap.isDayTheme);
    size_t rowCount = 0U;
    uint8_t cursor = 0U;

    auto setRow = [&](size_t idx, const char* left, const char* right) {
        if (idx >= kMaxMenuRows) return;
        setVisible(menuRows_[idx], true);
        lv_label_set_text(menuRowLeft_[idx], left);
        lv_label_set_text(menuRowRight_[idx], right);
    };

    for (size_t i = 0; i < kMaxMenuRows; ++i) setVisible(menuRows_[i], false);

    if (snap.screen == cab::SCR_MENU) {
        lv_label_set_text(lblMenuTitle_, tr(STR_MENU_TITLE));
        cursor   = snap.menuCursor;
        rowCount = 7U;

        const char* themeStr = (snap.settings.themeMode == cab::THEME_DAY)
                                   ? tr(STR_THEME_DAY)
                                   : (snap.settings.themeMode == cab::THEME_NIGHT ? tr(STR_THEME_NIGHT)
                                                                                  : tr(STR_THEME_AUTO));
        char bDay[16], bNight[16];
        std::snprintf(bDay, sizeof(bDay), "%u%%", static_cast<unsigned>(snap.settings.dayBrightnessPct));
        std::snprintf(bNight, sizeof(bNight), "%u%%", static_cast<unsigned>(snap.settings.nightBrightnessPct));

        setRow(0, tr(STR_MENU_TRAILER), snap.trailer.assetId[0] ? snap.trailer.assetId : tr(STR_NO_TRAILER));
        setRow(1, tr(STR_MENU_THEME), themeStr);
        setRow(2, tr(STR_MENU_BRIGHT_DAY), bDay);
        setRow(3, tr(STR_MENU_BRIGHT_NIGHT), bNight);
        setRow(4, tr(STR_MENU_ANIMATIONS), snap.settings.animationsEnabled ? tr(STR_YES) : tr(STR_NO));
        setRow(5, tr(STR_MENU_ABOUT), snap.fwVersion);
        setRow(6, tr(STR_MENU_SERVICE), tr(STR_SVC_HOLD_HINT));
    } else if (snap.screen == cab::SCR_SERVICE_MENU) {
        lv_label_set_text(lblMenuTitle_, tr(STR_SVC_TITLE));
        cursor   = snap.subMenuCursor;
        rowCount = 6U;

        char axStr[24];
        std::snprintf(axStr, sizeof(axStr), "%u (%u,%u)",
                      static_cast<unsigned>(snap.trailer.axleTotalCount),
                      static_cast<unsigned>(snap.trailer.axle1Num),
                      static_cast<unsigned>(snap.trailer.axle2Num));

        setRow(0, tr(STR_SVC_TRACTOR), snap.tractor.assetId[0] ? snap.tractor.assetId : "—");
        setRow(1, tr(STR_SVC_AXLES), axStr);
        setRow(2, tr(STR_SVC_RADIO), "BLE LR");
        setRow(3, tr(STR_SVC_MODEM), snap.modem.registered ? "LTE OK" : "OFF");
        setRow(4, tr(STR_SVC_VIB), "мм/с");
        setRow(5, tr(STR_SVC_SELFTEST), "OK");
    } else if (snap.screen == cab::SCR_MENU_TRAILER) {
        lv_label_set_text(lblMenuTitle_, tr(STR_MENU_TRAILER));
        cursor = snap.subMenuCursor;
        const size_t maxShown = std::min<size_t>(heardTrailerCount, kMaxMenuRows - 1U);
        for (size_t i = 0; i < maxShown; ++i) {
            char rssiStr[24];
            std::snprintf(rssiStr, sizeof(rssiStr), "%d dBm", static_cast<int>(heardTrailers[i].rssi));
            setRow(i, heardTrailers[i].assetId[0] ? heardTrailers[i].assetId : "TL", rssiStr);
        }
        setRow(maxShown, tr(STR_NO_TRAILER), "");
        rowCount = maxShown + 1U;
    } else if (snap.screen == cab::SCR_SVC_TRACTOR) {
        lv_label_set_text(lblMenuTitle_, tr(STR_SVC_TRACTOR));
        cursor = snap.subMenuCursor;
        const size_t maxShown = std::min<size_t>(heardTractorCount, kMaxMenuRows);
        for (size_t i = 0; i < maxShown; ++i) {
            char rssiStr[24];
            std::snprintf(rssiStr, sizeof(rssiStr), "%d dBm", static_cast<int>(heardTractors[i].rssi));
            setRow(i, heardTractors[i].assetId[0] ? heardTractors[i].assetId : "TR", rssiStr);
        }
        if (maxShown == 0U) {
            setRow(0, "Модулів тягача не чути", "—");
            rowCount = 1U;
        } else {
            rowCount = maxShown;
        }
    }

    for (size_t i = 0; i < rowCount && i < kMaxMenuRows; ++i) {
        const bool sel = (i == cursor);
        lv_obj_set_style_bg_color(menuRows_[i], c(sel ? p.accent : p.surface), 0);
        lv_obj_set_style_bg_opa(menuRows_[i], LV_OPA_COVER, 0);
        lv_obj_set_style_text_color(menuRowLeft_[i], c(sel ? 0xFFFFFF : p.text), 0);
        lv_obj_set_style_text_color(menuRowRight_[i], c(sel ? 0xFEE2E2 : p.textSecondary), 0);
    }
}

void CabUi::updateDetailScreen(const cab::CabSnapshot& snap) {
    char body[512] = {};
    switch (snap.screen) {
        case cab::SCR_MENU_ABOUT:
            lv_label_set_text(lblDetailTitle_, tr(STR_MENU_ABOUT));
            std::snprintf(body, sizeof(body),
                          "TechBIT Кабінний прилад\n"
                          "ID: %s\n"
                          "Прошивка: v%s\n"
                          "Ключ парку: %s (%s)\n"
                          "Живлення USB: %.2f В\n"
                          "Час роботи: %lu с",
                          snap.devId, snap.fwVersion,
                          snap.fleetKeySet ? "встановлено" : "немає",
                          snap.fleetKeyFp,
                          snap.vbusVolts,
                          static_cast<unsigned long>(snap.uptimeSec));
            break;

        case cab::SCR_SVC_AXLES:
            lv_label_set_text(lblDetailTitle_, tr(STR_SVC_AXLES));
            std::snprintf(body, sizeof(body),
                          "Причіп: %s\n"
                          "Всього осей: %u\n"
                          "Датчики на осях: %u і %u\n\n"
                          "Натисни ручку, щоб перемкнути схему\n(приймається також із пакета модуля)",
                          snap.trailer.assetId[0] ? snap.trailer.assetId : "—",
                          static_cast<unsigned>(snap.trailer.axleTotalCount),
                          static_cast<unsigned>(snap.trailer.axle1Num),
                          static_cast<unsigned>(snap.trailer.axle2Num));
            break;

        case cab::SCR_SVC_RADIO:
            lv_label_set_text(lblDetailTitle_, tr(STR_SVC_RADIO));
            std::snprintf(body, sizeof(body),
                          "Тягач %s (0x%06X):\n"
                          "  RSSI %d dBm · %.1f В · seq %lu\n\n"
                          "Причіп %s (0x%06X):\n"
                          "  RSSI %d dBm · %.1f В · seq %lu",
                          snap.tractor.assetId, static_cast<unsigned>(snap.tractor.moduleId24),
                          static_cast<int>(snap.tractor.rssi), snap.tractor.vinVolts,
                          static_cast<unsigned long>(snap.tractor.lastSeq),
                          snap.trailer.assetId, static_cast<unsigned>(snap.trailer.moduleId24),
                          static_cast<int>(snap.trailer.rssi), snap.trailer.vinVolts,
                          static_cast<unsigned long>(snap.trailer.lastSeq));
            break;

        case cab::SCR_SVC_MODEM:
            lv_label_set_text(lblDetailTitle_, tr(STR_SVC_MODEM));
            std::snprintf(body, sizeof(body),
                          "LTE: %s (RSSI %d dBm) · SIM: %s\n"
                          "GNSS: %uD (%u супут.) · %.1f км/год\n"
                          "Коорд.: %.4f, %.4f\n"
                          "Черга: стан %lu · тривоги %lu\n"
                          "USB VBUS: %.2f В",
                          snap.modem.registered ? "OK" : "НЕМАЄ",
                          static_cast<int>(snap.modem.lteRssiDbm),
                          snap.modem.simPresent ? "OK" : "—",
                          static_cast<unsigned>(snap.gnss.quality),
                          static_cast<unsigned>(snap.gnss.satellites),
                          snap.gnss.speedKmhX10 == blelr2::kSpeedUnknown
                              ? 0.0 : static_cast<double>(snap.gnss.speedKmhX10) * 0.1,
                          snap.gnss.latDeg, snap.gnss.lonDeg,
                          static_cast<unsigned long>(snap.modem.queueStateCount),
                          static_cast<unsigned long>(snap.modem.queueAlarmCount),
                          snap.vbusVolts);
            break;

        case cab::SCR_SVC_VIB: {
            lv_label_set_text(lblDetailTitle_, tr(STR_SVC_VIB));
            char col[4][160] = {"Колесо", "мм/с", "Удари", "ВЧ, %"};
            for (int i = 0; i < cab::kMaxTotalWheels; ++i) {
                const cab::WheelUiInfo& w = snap.wheels[i];
                if (!w.exists || !w.hasSensor) continue;
                size_t end[4];
                for (int k = 0; k < 4; ++k) end[k] = std::strlen(col[k]);
                std::snprintf(col[0] + end[0], sizeof(col[0]) - end[0], "\n%s", w.code);
                std::snprintf(col[1] + end[1], sizeof(col[1]) - end[1], "\n%.2f", static_cast<double>(w.vibRmsMmS));
                std::snprintf(col[2] + end[2], sizeof(col[2]) - end[2], "\n%.1f", static_cast<double>(w.kurtosis));
                std::snprintf(col[3] + end[3], sizeof(col[3]) - end[3], "\n%u", static_cast<unsigned>(w.hfPct));
            }
            for (int i = 0; i < 4; ++i) lv_label_set_text(lblVib_[i], col[i]);
            break;
        }

        case cab::SCR_SELFTEST:
        default:
            lv_label_set_text(lblDetailTitle_, tr(STR_SELFTEST_TITLE));
            std::snprintf(body, sizeof(body),
                          "%s\n\n"
                          "Екран: 480x320 ST7796 OK\n"
                          "Ключ парку: %s (%s)\n"
                          "USB живлення: %.2f В",
                          tr(STR_SELFTEST_OK),
                          snap.fleetKeySet ? "OK" : "НЕМАЄ",
                          snap.fleetKeyFp,
                          snap.vbusVolts);
            break;
    }
    lv_label_set_text(lblDetailBody_, body);
    for (lv_obj_t* label : lblVib_) setVisible(label, snap.screen == cab::SCR_SVC_VIB);
}

void CabUi::render(const cab::CabSnapshot& snap,
                   const cab::HeardModuleInfo* heardTractors,
                   size_t heardTractorCount,
                   const cab::HeardModuleInfo* heardTrailers,
                   size_t heardTrailerCount,
                   uint32_t nowMs) {
    if (!root_) return;

    // Spec 8.3: Theme switches in a single frame with zero color transitions
    applyTheme(snap.isDayTheme);
    updateStatusBar(snap);

    const bool isUnconf = (snap.screen == cab::SCR_UNCONFIGURED);
    const bool isMain   = (snap.screen == cab::SCR_MAIN);
    const bool isRed    = (snap.screen == cab::SCR_RED_FULL);
    const bool isMenu   = (snap.screen == cab::SCR_MENU ||
                           snap.screen == cab::SCR_MENU_TRAILER ||
                           snap.screen == cab::SCR_SERVICE_MENU ||
                           snap.screen == cab::SCR_SVC_TRACTOR);
    const bool isDetail = (snap.screen == cab::SCR_MENU_ABOUT ||
                           snap.screen == cab::SCR_SVC_AXLES ||
                           snap.screen == cab::SCR_SVC_RADIO ||
                           snap.screen == cab::SCR_SVC_MODEM ||
                           snap.screen == cab::SCR_SVC_VIB ||
                           snap.screen == cab::SCR_SELFTEST);

    setVisible(scrUnconf_, isUnconf);
    setVisible(scrMain_, isMain);
    setVisible(scrRed_, isRed);
    setVisible(scrMenu_, isMenu);
    setVisible(scrDetail_, isDetail);

    if (isRed && lastScreen_ != cab::SCR_RED_FULL) {
        startRedEntranceAnim(snap.settings.animationsEnabled);
    }
    lastScreen_ = snap.screen;

    if (isMain) {
        updateSchematic(snap);
        updateRightPanel(snap);
    } else if (isRed) {
        updateRedScreen(snap, nowMs);
    } else if (isMenu) {
        updateMenuScreen(snap, heardTractors, heardTractorCount, heardTrailers, heardTrailerCount);
    } else if (isDetail) {
        updateDetailScreen(snap);
    }
}

} // namespace ui
} // namespace techbit
