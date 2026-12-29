#include "CabState.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace techbit {
namespace cab {

namespace {

static constexpr uint8_t kMainMenuCount    = 7U; // Причіп, Тема, Яскр.дня, Яскр.ночі, Анімації, Про прилад, Сервіс
static constexpr uint8_t kServiceMenuCount = 6U; // Тягач, Осі причепа, Сигнал, Модем і GNSS, Вібрація, Самоперевірка
static constexpr uint32_t kSelftestDurMs   = 4000U;
static constexpr float    kDeltaUnknown    = -1.0f;
static constexpr uint8_t  kNothingReported = 0xFFU;

void initDefaultUnit(UnitTelemetryState& u, bool isTrailer) {
    std::memset(&u, 0, sizeof(u));
    u.link           = MOD_LINK_NONE;
    u.axleTotalCount = isTrailer ? 3U : 2U;
    u.axle1Num       = isTrailer ? 2U : 1U; // Trailer axle 1 is the lift axle: no sensors there
    u.axle2Num       = isTrailer ? 3U : 2U;
    std::snprintf(u.alarmWheelCode, sizeof(u.alarmWheelCode), "OK");
    u.reportedFaults = kNothingReported;
}

bool parseWheelCodeParts(const char* code, bool& isTrailer, uint8_t& axleNum, bool& isRight) {
    if (!code || std::strlen(code) < 4U) return false;
    if (code[0] == 'T') isTrailer = false;
    else if (code[0] == 'P') isTrailer = true;
    else return false;
    if (code[1] < '1' || code[1] > '4') return false;
    axleNum = static_cast<uint8_t>(code[1] - '0');
    if (code[2] != '-') return false;
    if (code[3] == 'L') isRight = false;
    else if (code[3] == 'R') isRight = true;
    else return false;
    return true;
}

int8_t wheelCodeToIndex(const char* code) {
    bool isTrailer = false;
    uint8_t ax = 0U;
    bool isRight = false;
    if (!parseWheelCodeParts(code, isTrailer, ax, isRight)) return -1;
    if (ax < 1U || ax > kMaxAxlesPerUnit) return -1;
    return static_cast<int8_t>((isTrailer ? kMaxWheelsPerUnit : 0) +
                               static_cast<int>(ax - 1U) * 2 + (isRight ? 1 : 0));
}

uint16_t wheelBit(int idx) {
    return static_cast<uint16_t>(1U << idx);
}

void indexToWheelParts(int8_t idx, bool& isTrailer, uint8_t& ax, bool& isRight, char out[8]) {
    if (idx < 0 || idx >= kMaxTotalWheels) {
        isTrailer = false;
        ax        = 1U;
        isRight   = false;
        std::snprintf(out, 8, "OK");
        return;
    }
    isTrailer = (idx >= kMaxWheelsPerUnit);
    const int local = idx - (isTrailer ? kMaxWheelsPerUnit : 0);
    ax      = static_cast<uint8_t>((local / 2) + 1);
    isRight = ((local & 1) != 0);
    std::snprintf(out, 8, "%c%u-%c", isTrailer ? 'P' : 'T',
                  static_cast<unsigned>(ax), isRight ? 'R' : 'L');
}

uint8_t toCanonicalWheelSev(const WheelUiInfo& w) {
    switch (w.visual) {
        case WHL_DANGER:      return 3U; // Red
        case WHL_WARN:        return 2U; // Yellow
        case WHL_SENSOR_OPEN: return (w.severity == rules::SEV_RED) ? 3U : 2U;
        case WHL_STALE:       return 1U; // Stale
        case WHL_OK:
        default:              return 0U; // Green
    }
}

bool isVibrationReason(uint8_t reasonCode) {
    return reasonCode == blelr2::REASON_ML_BEARING_IMPULSE || reasonCode == blelr2::REASON_BASELINE_ZSCORE ||
           reasonCode == blelr2::REASON_VIB_SPIKE;
}

// What the module checks before it says ML_BEARING_IMPULSE
bool hasBearingImpulse(const WheelUiInfo& w, const WheelUiInfo& partner) {
    return w.moving && !w.silentSensor && !partner.silentSensor && w.kurtosis >= kDefaultKurtosisWarn &&
           static_cast<float>(w.hfPct) >= kDefaultHfEnergyWarn * 100.0f &&
           w.vibRmsMmS >= kVibRatioBearingMin * std::max(kTruckSideVibFloorMmS, partner.vibRmsMmS);
}

// One bit per wheel of the module: bits 0..3 cut thermocouples, bits 4..7 knock sensors that are not heard
uint8_t sensorFaults(const blelr2::WheelCompactV2 raw[4]) {
    unsigned bits = 0U;
    for (unsigned i = 0U; i < 4U; ++i) {
        if ((raw[i].wheelFlags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U) bits |= 0x01U << i;
        if ((raw[i].wheelFlags & blelr2::WHL_FLAG_SILENT) != 0U) bits |= 0x10U << i;
    }
    return static_cast<uint8_t>(bits);
}

void parseFwVersionBytes(const char* fwStr, uint8_t& maj, uint8_t& min, uint8_t& pat) {
    unsigned a = 3U, b = 0U, c = 0U;
    if (fwStr && std::sscanf(fwStr, "%u.%u.%u", &a, &b, &c) == 3) {
        maj = static_cast<uint8_t>(a & 0xFFU);
        min = static_cast<uint8_t>(b & 0xFFU);
        pat = static_cast<uint8_t>(c & 0xFFU);
    } else {
        maj = 3U;
        min = 0U;
        pat = 0U;
    }
}

} // namespace

CabState::CabState() {
    init(0U, 1U, "3.0.0");
}

void CabState::init(uint32_t cabId24, uint32_t bootCount, const char* fwVersion) {
    cabId24_   = cabId24 & 0xFFFFFFU;
    bootCount_ = (bootCount > 0U) ? bootCount : 1U;
    recSeq_    = 0U;
    std::snprintf(devId_, sizeof(devId_), "CAB_%06X", static_cast<unsigned>(cabId24_));
    std::snprintf(fwVersion_, sizeof(fwVersion_), "%.15s", fwVersion ? fwVersion : "3.0.0");

    demoMode_       = false;
    preDemoBackup_  = PreDemoBackup{};
    fleetKeySet_    = false;
    std::snprintf(fleetKeyFp_, sizeof(fleetKeyFp_), "NONE");

    pairing_.reset();

    settings_.themeMode          = THEME_AUTO;
    settings_.dayBrightnessPct   = 100U;
    settings_.nightBrightnessPct = 25U;
    settings_.animationsEnabled  = true;
    settings_.lastResolvedDay    = true;

    vibWarnMmS_ = kDefaultVibWarnRmsMmS;
    vibCritMmS_ = kDefaultVibCritRmsMmS;

    initDefaultUnit(tractor_, false);
    initDefaultUnit(trailer_, true);
    std::memset(tractorRawWheels_, 0, sizeof(tractorRawWheels_));
    std::memset(trailerRawWheels_, 0, sizeof(trailerRawWheels_));

    gnss_               = GnssTelemetry{};
    gnss_.speedKmhX10   = blelr2::kSpeedUnknown;
    gnssDoubted_        = false;
    gnssDoubtSinceMs_   = 0U;
    gnssOverruled_      = false;
    modem_              = ModemStatusInfo{};
    vbusVolts_          = 5.0f;
    lowVbusWarn_        = false;
    lowVbusSinceMs_     = 0U;
    modemOffLowVbus_    = false;
    cutoffVbusSinceMs_  = 0U;

    screen_             = SCR_UNCONFIGURED;
    isDayTheme_         = true;
    parkedScreenOff_    = false;
    lowSpeedSinceMs_    = 0U;
    lowSpeedTracking_   = false;
    standing_           = false;
    standingSinceMs_    = 0U;
    drivesSinceMs_      = 0U;
    selectedWheelIdx_   = -1;
    selectionPinned_    = false;
    selectionLastTouchMs_ = 0U;
    redBannerMode_      = false;
    redBannerTouchMs_   = 0U;
    menuCursor_         = 0U;
    subMenuCursor_      = 0U;
    rehookChoiceYes_    = true;
    selftestStartMs_    = 0U;

    highestSev_         = rules::SEV_GREEN;
    alarmIsTrailer_     = false;
    alarmAxleNum_       = 1U;
    alarmIsRight_       = false;
    std::snprintf(alarmWheelCode_, sizeof(alarmWheelCode_), "OK");
    alarmReasonCode_    = blelr2::REASON_NORMAL;
    alarmId_            = 0U;
    alarmTempC_         = 0.0f;
    alarmDeltaC_        = 0.0f;
    alarmVibRmsMmS_     = 0.0f;
    alarmTempValid_     = false;
    alarmHeld_          = false;

    redActive_            = false;
    redAcked_             = false;
    ackedRedWheel_[0]     = '\0';
    ackedRedAlarmId_      = 0U;
    ackedRedMask_         = 0U;
    dismissedLostRedMask_ = 0U;
    heldRedMask_          = 0U;
    calmingMask_          = 0U;
    checkBearingMask_     = 0U;
    restMask_             = 0U;
    ignitionOffMask_      = 0U;
    ignitionOffMs_        = 0U;
    alarmsCheckedMs_      = 0U;
    activeRedWheelIdx_    = -1;
    lastAlertedRedIdx_  = -1;
    heldTractor_        = HeldAlarmInfo{};
    heldTrailer_        = HeldAlarmInfo{};
    stoppedDuringRed_   = false;
    redStopSinceMs_     = 0U;
    lastRedReminderMs_  = 0U;
    yellowWasActive_    = false;
    lastYellowAlarmId_  = 0U;

    buzzerPattern_      = BUZ_OFF;
    buzzerTriggerSeq_   = 0U;

    immediateCabTx_     = false;
    immediateUpload_    = false;
    settingsDirty_      = false;
    pairingDirty_       = false;
    selftestRequested_  = false;
    savedRed_           = SavedRedAlarms{};
    savedRedMs_         = 0U;
    lastStateRecordMs_  = 0U;
    lastUpdateMs_       = 0U;

    pendingHead_        = 0U;
    pendingCount_       = 0U;

    std::memset(unboundDedupe_, 0, sizeof(unboundDedupe_));
    unboundDedupeNext_  = 0U;
    unboundTokens_      = kUnboundRecordBurst;
    sensorTokens_       = kSensorRecordBurst;
    unboundRefillMs_    = 0U;
    sensorRefillMs_     = 0U;

    rebuildWheelGrid();
}

void CabState::setFleetKeyStatus(bool isSet, const char* fp4) {
    fleetKeySet_ = isSet;
    if (isSet && fp4 && fp4[0] != '\0') {
        std::snprintf(fleetKeyFp_, sizeof(fleetKeyFp_), "%.4s", fp4);
    } else {
        std::snprintf(fleetKeyFp_, sizeof(fleetKeyFp_), "NONE");
    }
}

void CabState::setDemoMode(bool enabled) {
    if (enabled == demoMode_) return;

    if (enabled) {
        // Snapshot real pairing & fleet key status so demo mode can never overwrite or lose them
        preDemoBackup_ = PreDemoBackup{};
        preDemoBackup_.valid            = true;
        preDemoBackup_.tractorId24      = pairing_.pairedTractorId();
        std::snprintf(preDemoBackup_.tractorAsset, sizeof(preDemoBackup_.tractorAsset),
                      "%.7s", pairing_.pairedTractorAsset());
        preDemoBackup_.trailerId24      = pairing_.pairedTrailerId();
        std::snprintf(preDemoBackup_.trailerAsset, sizeof(preDemoBackup_.trailerAsset),
                      "%.7s", pairing_.pairedTrailerAsset());
        preDemoBackup_.trailerAxleTotal = trailer_.axleTotalCount;
        preDemoBackup_.trailerAxle1     = trailer_.axle1Num;
        preDemoBackup_.trailerAxle2     = trailer_.axle2Num;
        preDemoBackup_.fleetKeySet      = fleetKeySet_;
        std::snprintf(preDemoBackup_.fleetKeyFp, sizeof(preDemoBackup_.fleetKeyFp), "%.4s", fleetKeyFp_);

        demoMode_     = true;
        pairingDirty_ = false;
        return;
    }

    // Exiting demo mode: discard all demo runtime state and restore pre-demo pairing cleanly
    // without touching bootCount_, recSeq_, settings_, or queued production records.
    demoMode_       = false;
    pairingDirty_   = false;
    immediateCabTx_ = false;

    pairing_.reset();
    initDefaultUnit(tractor_, false);
    initDefaultUnit(trailer_, true);
    std::memset(tractorRawWheels_, 0, sizeof(tractorRawWheels_));
    std::memset(trailerRawWheels_, 0, sizeof(trailerRawWheels_));

    gnss_               = GnssTelemetry{};
    gnss_.speedKmhX10   = blelr2::kSpeedUnknown;
    gnssDoubted_        = false;
    gnssOverruled_      = false;
    modem_              = ModemStatusInfo{};
    selectedWheelIdx_   = -1;
    selectionPinned_    = false;
    redBannerMode_      = false;
    highestSev_         = rules::SEV_GREEN;
    alarmReasonCode_    = blelr2::REASON_NORMAL;
    alarmId_            = 0U;
    alarmTempValid_     = false;
    alarmHeld_          = false;
    std::snprintf(alarmWheelCode_, sizeof(alarmWheelCode_), "OK");
    redActive_            = false;
    redAcked_             = false;
    ackedRedWheel_[0]     = '\0';
    ackedRedAlarmId_      = 0U;
    ackedRedMask_         = 0U;
    dismissedLostRedMask_ = 0U;
    dropHeldAlarms(0xFFFFU);
    activeRedWheelIdx_    = -1;
    lastAlertedRedIdx_    = -1;
    heldTractor_          = HeldAlarmInfo{};
    heldTrailer_          = HeldAlarmInfo{};
    stoppedDuringRed_     = false;
    redStopSinceMs_       = 0U;
    yellowWasActive_      = false;
    lastYellowAlarmId_    = 0U;
    buzzerPattern_        = BUZ_OFF;

    if (preDemoBackup_.valid) {
        setFleetKeyStatus(preDemoBackup_.fleetKeySet, preDemoBackup_.fleetKeyFp);
        setPairedTractor(preDemoBackup_.tractorId24,
                         preDemoBackup_.tractorAsset[0] ? preDemoBackup_.tractorAsset : nullptr);
        setPairedTrailer(preDemoBackup_.trailerId24,
                         preDemoBackup_.trailerAsset[0] ? preDemoBackup_.trailerAsset : nullptr);
        setTrailerAxleLayout(preDemoBackup_.trailerAxleTotal,
                             preDemoBackup_.trailerAxle1,
                             preDemoBackup_.trailerAxle2);
        preDemoBackup_.valid = false;
    } else {
        rebuildWheelGrid();
    }
    screen_ = pairing_.isTractorBound() ? SCR_MAIN : SCR_UNCONFIGURED;
    const SavedRedAlarms saved = savedRed_; // The demo was no answer to a real alarm
    restoreRedAlarms(saved);
}

void CabState::setPairedTractor(uint32_t moduleId24, const char* assetId) {
    pairing_.setPairedTractor(moduleId24, assetId);
    initDefaultUnit(tractor_, false);
    tractor_.watchSinceMs = lastUpdateMs_;
    tractor_.moduleId24 = pairing_.pairedTractorId();
    refreshAssetName(tractor_, false);
    std::memset(tractorRawWheels_, 0, sizeof(tractorRawWheels_));
    heldTractor_          = HeldAlarmInfo{};
    ackedRedMask_        &= 0xFF00U;
    dismissedLostRedMask_ &= 0xFF00U;
    dropHeldAlarms(0x00FFU);
    ignitionOffMask_ = 0U; // The new module says itself when the ignition goes off
    if (pairing_.isTractorBound() && screen_ == SCR_UNCONFIGURED) {
        screen_ = SCR_MAIN;
    } else if (!pairing_.isTractorBound()) {
        screen_ = SCR_UNCONFIGURED;
    }
    rebuildWheelGrid();
    evaluateAlarmsAndBuzzer(lastUpdateMs_);
}

void CabState::setPairedTrailer(uint32_t moduleId24, const char* assetId) {
    pairing_.setPairedTrailer(moduleId24, assetId);
    initDefaultUnit(trailer_, true);
    trailer_.watchSinceMs = lastUpdateMs_;
    trailer_.moduleId24 = pairing_.pairedTrailerId();
    refreshAssetName(trailer_, true);
    std::memset(trailerRawWheels_, 0, sizeof(trailerRawWheels_));
    heldTrailer_          = HeldAlarmInfo{};
    ackedRedMask_        &= 0x00FFU;
    dismissedLostRedMask_ &= 0x00FFU;
    dropHeldAlarms(0xFF00U);
    rebuildWheelGrid();
    evaluateAlarmsAndBuzzer(lastUpdateMs_);
}

// Returns true if the module told a name that was not known before
bool CabState::refreshAssetName(UnitTelemetryState& u, bool isTrailer) {
    const char* name  = isTrailer ? pairing_.pairedTrailerAsset() : pairing_.pairedTractorAsset();
    const bool  known = name[0] != '\0';
    const bool  isNew = known && (!u.assetKnown || std::strcmp(u.assetId, name) != 0);
    u.assetKnown = known;
    if (known || u.moduleId24 == 0U) {
        std::snprintf(u.assetId, sizeof(u.assetId), "%.7s", name);
    } else {
        formatPlaceholderAssetId(isTrailer, u.moduleId24, u.assetId);
    }
    return isNew;
}

void CabState::setTrailerAxleLayout(uint8_t totalAxles, uint8_t ax1, uint8_t ax2) {
    if (totalAxles < 1U || totalAxles > kMaxAxlesPerUnit) return;
    if (ax1 < 1U || ax1 > totalAxles || ax2 > totalAxles) return;
    trailer_.axleTotalCount = totalAxles;
    trailer_.axle1Num       = ax1;
    trailer_.axle2Num       = ax2;
    rebuildWheelGrid();
}

void CabState::setSettings(const CabSettings& s) {
    settings_ = s;
    if (settings_.dayBrightnessPct < 20U) settings_.dayBrightnessPct = 20U;
    if (settings_.dayBrightnessPct > 100U) settings_.dayBrightnessPct = 100U;
    if (settings_.nightBrightnessPct < 5U) settings_.nightBrightnessPct = 5U;
    if (settings_.nightBrightnessPct > 60U) settings_.nightBrightnessPct = 60U;
}

void CabState::setVibThresholds(float warnMmS, float critMmS) {
    if (warnMmS > 0.1f) vibWarnMmS_ = warnMmS;
    if (critMmS > vibWarnMmS_) vibCritMmS_ = critMmS;
}

uint8_t CabState::classifyVibLevel(float rmsMmS) const {
    if (rmsMmS >= vibCritMmS_) return 2U;
    if (rmsMmS >= vibWarnMmS_) return 1U;
    return 0U;
}

void CabState::emitBuzzer(BuzzerPattern pat) {
    buzzerPattern_ = pat;
    if (pat != BUZ_OFF) {
        ++buzzerTriggerSeq_;
    }
}

void CabState::onModulePacket(const blelr2::PacketHeaderV3& hdr,
                              const blelr2::ModulePayloadV3& body,
                              int8_t rssi,
                              uint32_t nowMs) {
    const uint32_t id = hdr.senderId24 & 0xFFFFFFU;
    pairing_.onModuleHeard(id, body, rssi, nowMs);

    const bool isOurTractor = (id != 0U && id == pairing_.pairedTractorId());
    const bool isOurTrailer = (id != 0U && id == pairing_.pairedTrailerId());

    if (!isOurTractor && !isOurTrailer) {
        // Spec 5.2: Never show unbound module alarm to driver; forward to server flagged `unbound`.
        // Multi-slot dedupe suppresses repeated 1 Hz packets even when multiple neighboring trucks alarm.
        if (body.driverSeverity >= rules::SEV_YELLOW && !demoMode_) {
            int matchIdx = -1;
            for (size_t i = 0U; i < kUnboundDedupeCap; ++i) {
                if (unboundDedupe_[i].senderId24 == id) {
                    matchIdx = static_cast<int>(i);
                    break;
                }
            }
            const bool isNewUnbound =
                (matchIdx < 0) ||
                (body.alarmId != unboundDedupe_[matchIdx].alarmId) ||
                (body.driverSeverity > unboundDedupe_[matchIdx].severity);
            if (isNewUnbound && takeRecordToken(unboundTokens_, unboundRefillMs_, kUnboundRecordBurst, nowMs)) {
                const size_t slotIdx = (matchIdx >= 0) ? static_cast<size_t>(matchIdx) : unboundDedupeNext_;
                unboundDedupe_[slotIdx] = {id, body.alarmId, body.driverSeverity};
                if (matchIdx < 0) {
                    unboundDedupeNext_ = (unboundDedupeNext_ + 1U) % kUnboundDedupeCap;
                }
                pushRecord(REC_ALARM, true, nowMs, body.wheelCode, body.reasonCode, body.alarmId, body.driverSeverity);
            }
        }
        return;
    }

    UnitTelemetryState& u = isOurTractor ? tractor_ : trailer_;
    blelr2::WheelCompactV2* rawW = isOurTractor ? tractorRawWheels_ : trailerRawWheels_;

    const uint8_t prevSev = u.driverSeverity;
    const uint16_t prevAlarmId = u.alarmId;
    char prevWheelCode[8] = {};
    std::snprintf(prevWheelCode, sizeof(prevWheelCode), "%.7s", u.alarmWheelCode);

    if (isOurTractor) { // A trailer has no ignition wire
        watchIgnition((u.moduleFlags & blelr2::MOD_FLAG_KL15_ON) != 0U,
                      (body.moduleFlags & blelr2::MOD_FLAG_KL15_ON) != 0U, nowMs);
    }
    if (hdr.bootCount == u.lastBootCount) { // After a restart a module can be without its norm for a while
        forgetRelearnedWheels(u, !isOurTractor, rawW, body.wheels);
    }

    u.moduleId24     = id;
    // Flash wears out, so the pairing is saved for a new name only, not with every packet
    if (refreshAssetName(u, !isOurTractor) && !demoMode_) pairingDirty_ = true;
    u.link           = MOD_LINK_OK;
    u.everHeard      = true;
    u.lastRxMs       = nowMs;
    u.lastBootCount  = hdr.bootCount;
    u.lastSeq        = hdr.seq;
    u.rssi           = rssi;
    u.vinVolts       = static_cast<float>(body.vinDeciV) * 0.1f;
    u.moduleFlags    = body.moduleFlags;
    const bool wasMuted = u.alarmsMuted;
    u.alarmsMuted    = (body.extFlags & blelr2::MOD_EXT_ALARMS_MUTED) != 0U;
    if (body.axleTotalCount >= 1U && body.axleTotalCount <= kMaxAxlesPerUnit) {
        u.axleTotalCount = body.axleTotalCount;
        u.axle1Num       = (body.axle1Num >= 1U && body.axle1Num <= body.axleTotalCount) ? body.axle1Num : 1U;
        u.axle2Num       = (body.axle2Num <= body.axleTotalCount) ? body.axle2Num : 0U;
    }
    u.driverSeverity = body.driverSeverity;
    u.alarmId        = body.alarmId;
    u.reasonCode     = body.reasonCode;
    std::snprintf(u.alarmWheelCode, sizeof(u.alarmWheelCode), "%.7s", body.wheelCode);
    u.lostReported   = false;

    for (int i = 0; i < 4; ++i) {
        rawW[i] = body.wheels[i];
    }

    // Rebuild wheel grid and alarm state BEFORE serializing REC_ALARM so the pushed
    // ingest record carries the live hot temperature & canonical severity from this packet!
    rebuildWheelGrid();
    evaluateAlarmsAndBuzzer(nowMs);

    // Spec 5.3: Trigger immediate CAB broadcast when a module escalates into/within YELLOW/RED
    if (body.driverSeverity >= rules::SEV_YELLOW &&
        (body.driverSeverity > prevSev ||
         (body.alarmId != 0U && body.alarmId != prevAlarmId) ||
         std::strcmp(u.alarmWheelCode, prevWheelCode) != 0)) {
        immediateCabTx_ = true;
        if (!demoMode_) {
            pushRecord(REC_ALARM, false, nowMs, body.wheelCode, body.reasonCode, body.alarmId, body.driverSeverity);
        }
    }

    if (lastStateRecordMs_ == 0U || demoMode_) return;
    // The server learns of a cut or repaired sensor and of a new module at once. We compare with what it was told, not
    // with the last packet, so a change that found no token is only late, not lost.
    const bool isNews = sensorFaults(rawW) != u.reportedFaults &&
                        takeRecordToken(sensorTokens_, sensorRefillMs_, kSensorRecordBurst, nowMs);
    if (isNews) immediateUpload_ = true;
    // It gets it within a minute that this truck stopped warning its driver (or warns again)
    if (isNews || u.alarmsMuted != wasMuted) pushRecord(REC_STATE, false, nowMs);
}

// Lets `burst` records through at once and then one a minute
bool CabState::takeRecordToken(uint8_t& tokens, uint32_t& refillMs, uint8_t burst, uint32_t nowMs) {
    while (tokens < burst && nowMs - refillMs >= kRecordRefillMs) {
        ++tokens;
        refillMs += kRecordRefillMs;
    }
    if (tokens >= burst) refillMs = nowMs; // A full budget saves no quiet time for later
    if (tokens == 0U) return false;
    --tokens;
    return true;
}

void CabState::onGnssUpdate(const GnssTelemetry& gnss, uint32_t nowMs) {
    gnss_ = gnss;
    if (gnss_.speedKmhX10 != blelr2::kSpeedUnknown && gnss_.speedKmhX10 > kMaxPlausibleSpeedX10) {
        gnss_.speedKmhX10 = blelr2::kSpeedUnknown;
    }
    if (!(std::fabs(gnss_.latDeg) <= 90.0 && std::fabs(gnss_.lonDeg) <= 180.0)) { // also catches NaN
        gnss_.quality     = 0U;
        gnss_.latDeg      = 0.0;
        gnss_.lonDeg      = 0.0;
        gnss_.speedKmhX10 = blelr2::kSpeedUnknown;
    }
    // Preserve hardware acquisition timestamp from ModemTask so periodic polling while the modem
    // is hung cannot refresh stale GPS coordinates/speed. Callers that build a fresh GnssTelemetry
    // with lastUpdateMs == 0 (unit tests / DemoScript) still receive nowMs.
    if (gnss_.lastUpdateMs == 0U && (gnss_.quality >= 1U || gnss_.utcSec >= 1700000000UL)) {
        gnss_.lastUpdateMs = nowMs;
    }
}

void CabState::onModemStatus(const ModemStatusInfo& status) {
    modem_ = status;
}

void CabState::onVbusSample(float vbusVolts, bool modemActive, uint32_t nowMs) {
    vbusVolts_ = vbusVolts;

    // Spec 6.5: < 4.6 V for 2 s while modem active -> weak charger warning
    if (modemActive && vbusVolts < 4.6f) {
        if (lowVbusSinceMs_ == 0U) lowVbusSinceMs_ = nowMs;
        if (nowMs - lowVbusSinceMs_ >= kLowVbusConfirmMs) {
            lowVbusWarn_ = true;
        }
    } else if (vbusVolts >= 4.7f) {
        lowVbusSinceMs_ = 0U;
        lowVbusWarn_    = false;
    }

    // Spec 6.5: < 4.3 V -> power down modem, keep screen & BLE running
    if (vbusVolts < 4.3f) {
        if (cutoffVbusSinceMs_ == 0U) cutoffVbusSinceMs_ = nowMs;
        if (nowMs - cutoffVbusSinceMs_ >= kCutoffVbusConfirmMs) {
            modemOffLowVbus_ = true;
            lowVbusWarn_     = true;
        }
    } else if (vbusVolts >= 4.7f) {
        cutoffVbusSinceMs_ = 0U;
        modemOffLowVbus_   = false;
    }
}

uint16_t CabState::computeEffectiveSpeedX10(uint32_t nowMs) const {
    const bool gnssFresh = (gnss_.quality >= 1U) &&
                           (gnss_.speedKmhX10 != blelr2::kSpeedUnknown) &&
                           gnssIsRecent(nowMs, gnss_.lastUpdateMs);
    if (gnssFresh && gnssOverruled_) {
        // GPS insists on a standstill while the wheels roll. Enough to keep the screen and the beeps on, but
        // below "drove off with a RED alarm": a shaking engine at a parking place must not start the siren.
        return 50U;
    }
    if (gnssFresh) {
        return gnss_.speedKmhX10;
    }
    // Spec 6.3 rule 5: without GNSS, tractor module's moving flag substitutes (>10 km/h vs 0)
    if (tractor_.link == MOD_LINK_OK || tractor_.link == MOD_LINK_STALE) {
        for (int i = 0; i < 4; ++i) {
            if ((tractorRawWheels_[i].wheelFlags & blelr2::WHL_FLAG_MOVING) != 0U) {
                return 150U; // 15.0 km/h proxy (> 10 km/h)
            }
        }
    }
    return 0U;
}

// A faked GPS standstill would darken the screen and mute the yellow beep. The trailer is far from
// the truck's engine, so its word counts first; the tractor is asked only when there is no live trailer.
void CabState::checkGnssAgainstWheels(uint32_t nowMs) {
    const auto rolls = [](const blelr2::WheelCompactV2 raw[4]) {
        for (int i = 0; i < 4; ++i) {
            if ((raw[i].wheelFlags & blelr2::WHL_FLAG_MOVING) != 0U) return true;
        }
        return false;
    };
    const bool gnssStill = (gnss_.quality >= 1U) && (gnss_.speedKmhX10 < kStoppedSpeedX10) &&
                           gnssIsRecent(nowMs, gnss_.lastUpdateMs);
    const bool wheelsRoll = (trailer_.link == MOD_LINK_OK) ? rolls(trailerRawWheels_)
                                                           : (tractor_.link == MOD_LINK_OK && rolls(tractorRawWheels_));
    if (!gnssStill || !wheelsRoll) {
        gnssDoubted_   = false;
        gnssOverruled_ = false;
        return;
    }
    if (!gnssDoubted_) {
        gnssDoubted_      = true;
        gnssDoubtSinceMs_ = nowMs;
    }
    gnssOverruled_ = (nowMs - gnssDoubtSinceMs_ >= kGnssOverruleMs);
}

bool CabState::anyPairedModuleMoving() const {
    auto checkUnit = [](const UnitTelemetryState& u, const blelr2::WheelCompactV2 raw[4]) {
        if (u.moduleId24 == 0U || (u.link != MOD_LINK_OK && u.link != MOD_LINK_STALE)) return false;
        for (int i = 0; i < 4; ++i) {
            if ((raw[i].wheelFlags & blelr2::WHL_FLAG_MOVING) != 0U) return true;
        }
        return false;
    };
    return checkUnit(tractor_, tractorRawWheels_) || checkUnit(trailer_, trailerRawWheels_);
}

void CabState::rebuildWheelGrid() {
    std::memset(wheels_, 0, sizeof(wheels_));

    auto fillUnit = [&](const UnitTelemetryState& u,
                        const blelr2::WheelCompactV2 raw[4],
                        bool isTrailer,
                        int baseIdx) {
        const bool unitConfigured = (u.moduleId24 != 0U);
        const uint8_t totAx = unitConfigured ? std::min<uint8_t>(u.axleTotalCount, kMaxAxlesPerUnit) : 0U;
        const bool anyExplicitRed =
            ((raw[0].wheelFlags | raw[1].wheelFlags | raw[2].wheelFlags | raw[3].wheelFlags) &
             blelr2::WHL_FLAG_ALARM_RED) != 0U;

        for (uint8_t ax = 1U; ax <= totAx; ++ax) {
            const int idxL = baseIdx + static_cast<int>(ax - 1U) * 2;
            const int idxR = idxL + 1;
            const bool isCh1 = (ax == u.axle1Num);
            const bool isCh2 = (u.axle2Num > 0U && ax == u.axle2Num);
            const bool hasSensor = isCh1 || isCh2;

            for (int side = 0; side < 2; ++side) {
                WheelUiInfo& w = wheels_[side == 0 ? idxL : idxR];
                w.exists    = true;
                w.hasSensor = hasSensor;
                w.isTrailer = isTrailer;
                w.axleNum   = ax;
                w.isRight   = (side == 1);
                std::snprintf(w.code, sizeof(w.code), "%c%u-%c",
                              isTrailer ? 'P' : 'T',
                              static_cast<unsigned>(ax),
                              w.isRight ? 'R' : 'L');

                if (!hasSensor) {
                    w.visual = WHL_NO_SENSOR;
                    continue;
                }

                if (!u.everHeard || u.link == MOD_LINK_NONE || u.link == MOD_LINK_LOST) {
                    w.visual = WHL_NO_DATA;
                    continue;
                }

                const int rawIdx = (isCh1 ? 0 : 2) + side;
                const blelr2::WheelCompactV2& rw = raw[rawIdx];
                w.tempC        = static_cast<float>(rw.tempDeciC) * 0.1f;
                w.vibRmsMmS    = static_cast<float>(rw.vibRmsX100) * 0.01f;
                w.vibLevel     = classifyVibLevel(w.vibRmsMmS);
                w.kurtosis     = static_cast<float>(rw.kurtX10) * 0.1f;
                w.hfPct        = rw.hfPct;
                w.domFreqHz    = rw.domFreqHz;
                w.tempOpen     = (rw.wheelFlags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U;
                w.moving       = (rw.wheelFlags & blelr2::WHL_FLAG_MOVING) != 0U;
                w.silentSensor = (rw.wheelFlags & blelr2::WHL_FLAG_SILENT) != 0U;

                const bool isHot = (rw.wheelFlags & blelr2::WHL_FLAG_ALARM_HOT) != 0U;
                const bool isRed = (rw.wheelFlags & blelr2::WHL_FLAG_ALARM_RED) != 0U;
                if (u.driverSeverity == rules::SEV_RED && (anyExplicitRed ? isRed : isHot)) {
                    w.severity = rules::SEV_RED;
                } else if (isHot && u.driverSeverity >= rules::SEV_YELLOW) {
                    w.severity = rules::SEV_YELLOW;
                } else {
                    w.severity = rules::SEV_GREEN;
                }

                if (u.link == MOD_LINK_STALE) {
                    w.visual = WHL_STALE;
                } else if (w.tempOpen) {
                    w.visual = WHL_SENSOR_OPEN;
                } else if (w.severity == rules::SEV_RED) {
                    w.visual = WHL_DANGER;
                } else if (w.severity == rules::SEV_YELLOW) {
                    w.visual = WHL_WARN;
                } else {
                    w.visual = WHL_OK;
                }
            }

            // Compute L-vs-R delta temperature for sensed live axles
            if (hasSensor && (u.link == MOD_LINK_OK || u.link == MOD_LINK_STALE)) {
                WheelUiInfo& wl = wheels_[idxL];
                WheelUiInfo& wr = wheels_[idxR];
                if (!wl.tempOpen && !wr.tempOpen) {
                    wl.deltaAxleC = wl.tempC - wr.tempC;
                    wr.deltaAxleC = wr.tempC - wl.tempC;
                    wl.deltaValid = true;
                    wr.deltaValid = true;
                }
            }
        }
    };

    fillUnit(tractor_, tractorRawWheels_, false, 0);
    fillUnit(trailer_, trailerRawWheels_, true, kMaxWheelsPerUnit);
    refreshHeldAlarm(tractor_, false, heldTractor_);
    refreshHeldAlarm(trailer_, true, heldTrailer_);

    // On top of what the modules say comes what only the cab still holds
    for (int i = 0; i < kMaxTotalWheels; ++i) {
        WheelUiInfo& w = wheels_[i];
        if (!w.hasSensor) continue;
        const bool waits = (heldRedMask_ & wheelBit(i)) != 0U;
        if (waits || ((checkBearingMask_ & wheelBit(i)) != 0U && w.severity < rules::SEV_YELLOW)) {
            w.held     = true;
            w.severity = waits ? rules::SEV_RED : rules::SEV_YELLOW;
            if (w.visual == WHL_OK || w.visual == WHL_WARN) w.visual = waits ? WHL_DANGER : WHL_WARN;
        }
        // The module also knows a bad bearing by its hits and high frequencies, long before mm/s grow. When the bearing
        // gets hot, it names only the heat, so the word stays until the alarm of the wheel ends.
        const HeldAlarmInfo& held = w.isTrailer ? heldTrailer_ : heldTractor_;
        if (w.vibLevel == 0U && w.severity >= rules::SEV_YELLOW && held.vibReason[i % kMaxWheelsPerUnit] != 0U) {
            w.vibLevel = 1U;
        }
    }
}

void CabState::updateModuleSilence(UnitTelemetryState& u, bool isTrailer, uint32_t nowMs) {
    if (u.moduleId24 == 0U) {
        u.link = MOD_LINK_NONE;
        return;
    }
    // A module that has been silent since power-on is as lost as one that fell silent on the way
    const uint32_t sinceMs = u.everHeard ? u.lastRxMs : u.watchSinceMs;
    if (static_cast<int32_t>(nowMs - sinceMs) < 0) {
        return; // The packet came after this update had read the clock
    }

    const uint32_t age = nowMs - sinceMs;
    if (!u.everHeard && age < kModuleLostMs) {
        u.link = MOD_LINK_NONE;
        return;
    }
    if (age >= kModuleLostMs) {
        u.link = MOD_LINK_LOST;
        if (!u.lostReported) {
            u.lostReported = true;
            if (!parkedScreenOff_ && buzzerPattern_ != BUZ_RED_CONTINUOUS) {
                emitBuzzer(BUZ_MODULE_LOST);
            }
            if (!demoMode_) {
                pushRecord(REC_MODULE_LOST, false, nowMs, isTrailer ? "P0" : "T0",
                           blelr2::REASON_NORMAL, 0U);
            }
        }
    } else if (age >= kModuleStaleMs) {
        u.link = MOD_LINK_STALE;
    } else {
        u.link = MOD_LINK_OK;
    }
}

// `relearn` on the module drops the norm of its wheels: they are repaired, there is nothing left to check
void CabState::forgetRelearnedWheels(const UnitTelemetryState& u, bool isTrailer,
                                     const blelr2::WheelCompactV2 before[4], const blelr2::WheelCompactV2 now[4]) {
    for (int i = 0; i < 4; ++i) {
        const uint8_t axle = (i < 2) ? u.axle1Num : u.axle2Num;
        const bool    lost = (before[i].wheelFlags & ~now[i].wheelFlags & blelr2::WHL_FLAG_BASE_READY) != 0;
        if (axle == 0U || !lost) continue;
        const int      k   = (axle - 1) * 2 + (i & 1);
        const uint16_t bit = wheelBit(k + (isTrailer ? kMaxWheelsPerUnit : 0));
        (isTrailer ? heldTrailer_ : heldTractor_).vibReason[k] = 0U;
        checkBearingMask_ &= ~bit;
    }
}

// A packet has one reason, and it is about the wheel that the packet names
void CabState::noteAlarmReasons(const UnitTelemetryState& u, int base, uint16_t redMask, uint16_t alarmMask,
                                HeldAlarmInfo& held) {
    const int      named   = (u.driverSeverity >= rules::SEV_YELLOW) ? wheelCodeToIndex(u.alarmWheelCode) - base : -1;
    const uint16_t inAlarm = alarmMask | held.redWheelMask | heldRedMask_ | calmingMask_ | checkBearingMask_;
    for (int k = 0; k < kMaxWheelsPerUnit; ++k) {
        const uint16_t bit = wheelBit(base + k);
        if (k == named && isVibrationReason(u.reasonCode)) {
            held.vibReason[k] = u.reasonCode;
        } else if ((inAlarm & bit) == 0U) {
            held.vibReason[k] = 0U; // The wheel is green, its next alarm is another one
        } else if ((alarmMask & bit) != 0U && held.vibReason[k] == 0U &&
                   hasBearingImpulse(wheels_[base + k], wheels_[base + (k ^ 1)])) {
            // The module names one wheel, and its heat before its hits. What it leaves out is in the numbers.
            held.vibReason[k] = blelr2::REASON_ML_BEARING_IMPULSE;
        }
        // A hot axle is one alarm about both its wheels; ALL_WHEELS_HOT covers every red wheel of this unit.
        const bool isAbout = k == named ||
                             (u.reasonCode == blelr2::REASON_AXLE_TEMP_HIGH && k == (named ^ 1)) ||
                             u.reasonCode == blelr2::REASON_ALL_WHEELS_HOT;
        if ((redMask & bit) != 0U && (isAbout || (held.redWheelMask & bit) == 0U)) {
            held.redReason[k]  = u.reasonCode;
            held.redAlarmId[k] = u.alarmId;
        }
    }
}

// Every red alarm needs the driver's "heard", also one that the module has stopped reporting. When it has that and the
// module says nothing more about the wheel, an alarm about vibration leaves "check the bearing": the wheel can be calm
// only because its sensor has slipped.
void CabState::holdRedAlarms(uint16_t unitMask, uint16_t redMask, uint16_t alarmMask, HeldAlarmInfo& held) {
    const uint16_t ended = (heldRedMask_ | held.redWheelMask) & unitMask & ~redMask;
    const uint16_t heard = ended & ackedRedMask_;
    heldRedMask_         = (heldRedMask_ & ~unitMask) | (ended & ~heard);
    held.redWheelMask    = redMask;

    calmingMask_          = (calmingMask_ | heard) & ~redMask;
    const uint16_t isCalm = calmingMask_ & unitMask & ~alarmMask;
    calmingMask_         &= ~isCalm;
    checkBearingMask_    &= ~redMask; // A new red alarm needs a new answer
    for (int i = 0; i < kMaxTotalWheels; ++i) {
        const bool aboutVibration = held.vibReason[i % kMaxWheelsPerUnit] != 0U;
        if ((isCalm & wheelBit(i)) != 0U && aboutVibration) checkBearingMask_ |= wheelBit(i);
    }
}

void CabState::dropHeldAlarms(uint16_t wheels) {
    heldRedMask_      &= ~wheels;
    calmingMask_      &= ~wheels;
    checkBearingMask_ &= ~wheels;
}

void CabState::refreshHeldAlarm(const UnitTelemetryState& u, bool isTrailer, HeldAlarmInfo& held) {
    const int      base     = isTrailer ? kMaxWheelsPerUnit : 0;
    const uint16_t unitMask = isTrailer ? 0xFF00U : 0x00FFU;

    if (u.link == MOD_LINK_OK || u.link == MOD_LINK_STALE) {
        // Unit is live again: clear any prior lost-module dismissal bits for this unit
        if (u.link == MOD_LINK_OK) {
            dismissedLostRedMask_ &= ~unitMask;
        }

        uint16_t alarmMask = 0U; // The wheels that the module reports as yellow or red
        uint16_t redMask   = 0U;
        for (int i = base; i < base + kMaxWheelsPerUnit; ++i) {
            if (wheels_[i].severity >= rules::SEV_YELLOW) alarmMask |= wheelBit(i);
            if (wheels_[i].severity == rules::SEV_RED) redMask |= wheelBit(i);
        }
        const int8_t codeIdx = wheelCodeToIndex(u.alarmWheelCode);
        if (u.driverSeverity >= rules::SEV_YELLOW && codeIdx >= base && codeIdx < base + kMaxWheelsPerUnit) {
            alarmMask |= wheelBit(codeIdx);
            if (u.driverSeverity == rules::SEV_RED) redMask |= wheelBit(codeIdx);
        }
        if (u.driverSeverity == rules::SEV_RED && redMask == 0U) {
            redMask = wheelBit(base);
        }
        const uint16_t redAgain = heldRedMask_ & redMask; // A new alarm: the module had taken the old one back
        noteAlarmReasons(u, base, redMask, alarmMask, held);
        holdRedAlarms(unitMask, redMask, alarmMask, held);

        // Snapshot the latest valid readings of every wheel in alarm while the module is alive, so that a thermocouple
        // that opens during the alarm or a subsequent link loss keeps meaningful figures on screen. One that was open
        // before the alarm leaves none. A red alarm that waits for the driver keeps the figures of its last packet.
        const uint16_t inAlarm = alarmMask | redMask | heldRedMask_ | calmingMask_;
        for (int k = 0; k < kMaxWheelsPerUnit; ++k) {
            const WheelUiInfo& w = wheels_[base + k];
            if ((redAgain & wheelBit(base + k)) != 0U) held.wheelTempValid[k] = held.partnerSeen[k] = false;
            if (!w.exists || !w.hasSensor || w.visual == WHL_NO_DATA) continue;
            if ((heldRedMask_ & wheelBit(base + k)) != 0U) continue;
            held.wheelVibRms[k] = w.vibRmsMmS;
            if ((inAlarm & wheelBit(base + k)) == 0U) {
                held.wheelTempValid[k] = false;
                held.partnerSeen[k]    = false;
            } else if (!w.tempOpen) {
                float delta = w.deltaValid ? std::fabs(w.deltaAxleC) : kDeltaUnknown;
                if (u.reasonCode == blelr2::REASON_AXLE_TEMP_HIGH && codeIdx >= 0 && codeIdx / 2 == (base + k) / 2) {
                    // Both wheels of the axle are hot, so left-vs-right would show "+1". Compare with the other axles.
                    float sum = 0.0f;
                    int   cnt = 0;
                    for (int o = 0; o < kMaxWheelsPerUnit; ++o) {
                        const WheelUiInfo& other = wheels_[base + o];
                        if (o / 2 == k / 2 || !other.exists || !other.hasSensor || other.tempOpen ||
                            other.visual == WHL_NO_DATA) continue;
                        sum += other.tempC;
                        ++cnt;
                    }
                    if (cnt > 0) delta = std::fabs(w.tempC - sum / static_cast<float>(cnt));
                }
                held.wheelTempC[k]     = w.tempC;
                held.wheelTempValid[k] = true;
                held.partnerSeen[k]    = held.partnerSeen[k] || w.deltaValid;
                if (delta >= 0.0f || !held.partnerSeen[k]) held.wheelDeltaC[k] = delta;
            }
        }

        if (u.driverSeverity >= rules::SEV_YELLOW) {
            held.active     = true;
            held.isTrailer  = isTrailer;
            held.severity   = u.driverSeverity;
            held.reasonCode = u.reasonCode;
            held.alarmId    = u.alarmId;
            std::snprintf(held.wheelCode, sizeof(held.wheelCode), "%.7s", u.alarmWheelCode);
        } else {
            // Live module confirmed GREEN -> clear alarm latch for this unit
            held.active   = false;
            held.severity = rules::SEV_GREEN;
        }
    } else if (u.link == MOD_LINK_LOST) {
        // Module went silent: HOLD any active alarm (even if siren was already silenced while live!)
        // until the driver explicitly confirms/dismisses it after link loss.
        const uint16_t redMask = held.redWheelMask & ~dismissedLostRedMask_;
        if (held.active && held.severity == rules::SEV_RED && redMask == 0U) {
            held.active   = false;
            held.severity = rules::SEV_GREEN;
        }
        // Held YELLOW stays active until driver presses knob or module returns GREEN
        const bool yellow = held.active && held.severity == rules::SEV_YELLOW;
        holdRedAlarms(unitMask, redMask, yellow ? unitMask : redMask, held);
        const uint16_t still = redMask | heldRedMask_ | calmingMask_ | checkBearingMask_;
        for (int k = 0; k < kMaxWheelsPerUnit; ++k) {
            if (!yellow && (still & wheelBit(base + k)) == 0U) held.vibReason[k] = 0U;
        }
    } else if (((held.redWheelMask | heldRedMask_ | calmingMask_ | checkBearingMask_) & unitMask) != 0U) {
        // Not heard since power-on: an alarm from flash goes on until the module or the driver says something
        holdRedAlarms(unitMask, held.redWheelMask, held.redWheelMask, held);
    } else {
        held = HeldAlarmInfo{};
    }

    // The demo is a story without a driver, and a module in pilot mode warns nobody
    if (demoMode_ || u.alarmsMuted) dropHeldAlarms(unitMask);
    restMask_        &= checkBearingMask_;
    ignitionOffMask_ &= checkBearingMask_;
}

// Puts an alarm of one wheel on the screen and into the records
void CabState::showWheelAlarm(int8_t wheelIdx, uint8_t severity) {
    indexToWheelParts(wheelIdx, alarmIsTrailer_, alarmAxleNum_, alarmIsRight_, alarmWheelCode_);
    const HeldAlarmInfo& src = alarmIsTrailer_ ? heldTrailer_ : heldTractor_;
    const int k = wheelIdx % kMaxWheelsPerUnit;
    highestSev_      = severity;
    alarmReasonCode_ = (severity == rules::SEV_RED) ? src.redReason[k] : src.vibReason[k];
    alarmId_         = src.redAlarmId[k];
    alarmTempValid_  = src.wheelTempValid[k];
    alarmTempC_      = alarmTempValid_ ? src.wheelTempC[k] : 0.0f;
    alarmDeltaC_     = alarmTempValid_ ? src.wheelDeltaC[k] : kDeltaUnknown;
    alarmVibRmsMmS_  = src.wheelVibRms[k];
}

// No wheel is red any more
void CabState::closeRedAlarm() {
    redActive_         = false;
    redAcked_          = false;
    activeRedWheelIdx_ = -1;
    lastAlertedRedIdx_ = -1;
    redBannerMode_     = false;
    if (buzzerPattern_ == BUZ_RED_CONTINUOUS || buzzerPattern_ == BUZ_RED_REMINDER) {
        buzzerPattern_ = BUZ_OFF;
    }
    if (screen_ == SCR_RED_FULL) {
        screen_ = pairing_.isTractorBound() ? SCR_MAIN : SCR_UNCONFIGURED;
    }
}

void CabState::evaluateAlarmsAndBuzzer(uint32_t nowMs) {
    // A packet has the time of its arrival, so when its turn comes it can be a few ms older than the last update.
    // The timers below would take that for 49 days.
    static constexpr uint32_t kSkewMs = 1000U;
    if (alarmsCheckedMs_ - nowMs < kSkewMs) nowMs = alarmsCheckedMs_;
    alarmsCheckedMs_ = nowMs;

    const uint16_t moduleRed = moduleRedMask();
    const uint16_t speedX10  = computeEffectiveSpeedX10(nowMs);
    // Spec 6.3 rule 4: Drove off (>10 km/h) with active RED -> alarm as NEW + server event!
    const bool droveOff = redActive_ && stoppedDuringRed_ && speedX10 > kMovingRedSpeedX10;

    // Automatically clear acknowledgement bits for wheels that are no longer RED so a
    // recurring overheat on a cooled wheel alerts fresh.
    ackedRedMask_ = droveOff ? 0U : (ackedRedMask_ & moduleRed);
    const uint16_t sirenMask = moduleRed & ~ackedRedMask_;

    if (moduleRed != 0U || heldRedMask_ != 0U) {
        // A danger that the driver has not heard of goes first, then a past one, then what he has heard.
        // Among equals the wheel on the screen stays, otherwise the one that its module names.
        const uint16_t candidates  = sirenMask != 0U ? sirenMask : (heldRedMask_ != 0U ? heldRedMask_ : moduleRed);
        const auto     isCandidate = [candidates](int8_t i) { return i >= 0 && (candidates & wheelBit(i)) != 0U; };
        int8_t chosenIdx = activeRedWheelIdx_;
        if (!isCandidate(chosenIdx)) chosenIdx = wheelCodeToIndex(heldTrailer_.wheelCode);
        if (!isCandidate(chosenIdx)) chosenIdx = wheelCodeToIndex(heldTractor_.wheelCode);
        for (int8_t i = 0; !isCandidate(chosenIdx); ++i) chosenIdx = i;

        // Spec 6.3 rule 2: Every new RED wheel (tractor or trailer, same or different axle) sounds as fresh alarm
        const bool siren      = (sirenMask != 0U);
        const bool hasUnacked = siren || heldRedMask_ != 0U;
        const bool isNewRed   = !redActive_ || droveOff || (siren && alarmHeld_) ||
                                (hasUnacked && (redAcked_ || chosenIdx != lastAlertedRedIdx_));

        activeRedWheelIdx_ = chosenIdx;
        redAcked_          = !hasUnacked;
        alarmHeld_         = (heldRedMask_ & wheelBit(chosenIdx)) != 0U;
        showWheelAlarm(chosenIdx, rules::SEV_RED);

        // Spec 6.4: Red alarm always wakes parked screen. One that only waits for the driver does not.
        if (moduleRed != 0U) parkedScreenOff_ = false;

        if (!siren && buzzerPattern_ == BUZ_RED_CONTINUOUS) {
            buzzerPattern_ = BUZ_OFF;
        }

        if (isNewRed) {
            redActive_         = true;
            lastAlertedRedIdx_ = chosenIdx;
            stoppedDuringRed_  = false;
            redStopSinceMs_    = 0U;
            lastRedReminderMs_ = nowMs;
            redBannerMode_     = false;
            screen_            = SCR_RED_FULL;
            if (siren) {
                emitBuzzer(BUZ_RED_CONTINUOUS);
            } else if (droveOff) {
                emitBuzzer(BUZ_RED_REMINDER);
            }
            if (droveOff && !demoMode_) {
                pushRecord(REC_MOVING_WITH_RED, false, nowMs, alarmWheelCode_, alarmReasonCode_, alarmId_);
            }
        } else {
            // Track stop (speed < 3 km/h for 30 s) per Spec 6.3 rule 3
            if (speedX10 < kStoppedSpeedX10) {
                if (redStopSinceMs_ == 0U) redStopSinceMs_ = nowMs;
                if (nowMs - redStopSinceMs_ >= kRedStopConfirmMs) {
                    stoppedDuringRed_ = true;
                }
            } else {
                redStopSinceMs_ = 0U;
            }

            // Spec 6.3: Reminder 3 x 250 ms every 5 min after the siren while moving (> 3 km/h)
            if (siren) {
                buzzerPattern_     = BUZ_RED_CONTINUOUS;
                lastRedReminderMs_ = nowMs;
            } else if (!stoppedDuringRed_ && speedX10 > kStoppedSpeedX10) {
                if (nowMs - lastRedReminderMs_ >= kRedReminderPeriodMs) {
                    lastRedReminderMs_ = nowMs;
                    emitBuzzer(BUZ_RED_REMINDER);
                }
            } else {
                lastRedReminderMs_ = nowMs;
            }
        }
        return;
    }

    // No RED alarm active -> check YELLOW (including held YELLOW on a lost module)
    const HeldAlarmInfo* yellowSrc = nullptr;
    if (heldTractor_.active && heldTractor_.severity == rules::SEV_YELLOW) {
        yellowSrc = &heldTractor_;
    }
    if (heldTrailer_.active && heldTrailer_.severity == rules::SEV_YELLOW) {
        if (!yellowSrc || (tractor_.link == MOD_LINK_LOST && trailer_.link != MOD_LINK_LOST)) {
            yellowSrc = &heldTrailer_;
        }
    }

    if (yellowSrc != nullptr) {
        closeRedAlarm();

        highestSev_      = rules::SEV_YELLOW;
        alarmHeld_       = false;
        alarmIsTrailer_  = yellowSrc->isTrailer;
        alarmReasonCode_ = yellowSrc->reasonCode;
        alarmId_         = yellowSrc->alarmId;
        std::snprintf(alarmWheelCode_, sizeof(alarmWheelCode_), "%.7s", yellowSrc->wheelCode);

        bool parsedTl = yellowSrc->isTrailer;
        uint8_t parsedAx = yellowSrc->isTrailer ? trailer_.axle1Num : tractor_.axle1Num;
        bool parsedR = false;
        parseWheelCodeParts(alarmWheelCode_, parsedTl, parsedAx, parsedR);
        alarmIsTrailer_ = parsedTl;
        alarmAxleNum_   = parsedAx;
        alarmIsRight_   = parsedR;

        const int localK = static_cast<int>(parsedAx > 0U ? parsedAx - 1U : 0U) * 2 + (parsedR ? 1 : 0);
        if (localK >= 0 && localK < kMaxWheelsPerUnit) {
            alarmTempValid_ = yellowSrc->wheelTempValid[localK];
            alarmTempC_     = alarmTempValid_ ? yellowSrc->wheelTempC[localK] : 0.0f;
            alarmDeltaC_    = alarmTempValid_ ? yellowSrc->wheelDeltaC[localK] : kDeltaUnknown;
            alarmVibRmsMmS_ = yellowSrc->wheelVibRms[localK];
        } else {
            alarmTempValid_ = false;
            alarmTempC_     = 0.0f;
            alarmDeltaC_    = kDeltaUnknown;
            alarmVibRmsMmS_ = 0.0f;
        }

        const bool isNewYellow = !yellowWasActive_ || (alarmId_ != 0U && alarmId_ != lastYellowAlarmId_);
        if (isNewYellow) {
            yellowWasActive_   = true;
            lastYellowAlarmId_ = alarmId_;
            if (!parkedScreenOff_) {
                emitBuzzer(BUZ_YELLOW_ONCE);
            }
        }
        return;
    }

    closeRedAlarm();
    yellowWasActive_ = false;

    // "Check the bearing" has no sound of its own: the driver has heard the red alarm before it
    for (int8_t i = 0; i < kMaxTotalWheels; ++i) {
        if (!wheels_[i].held) continue;
        alarmHeld_ = true;
        showWheelAlarm(i, rules::SEV_YELLOW);
        return;
    }

    // Calm GREEN
    highestSev_        = rules::SEV_GREEN;
    alarmHeld_         = false;
    alarmReasonCode_   = blelr2::REASON_NORMAL;
    alarmId_           = 0U;
    alarmTempValid_    = false;
    std::snprintf(alarmWheelCode_, sizeof(alarmWheelCode_), "OK");
    ackedRedWheel_[0]  = '\0';
    ackedRedAlarmId_   = 0U;
    stoppedDuringRed_  = false;
    redStopSinceMs_    = 0U;
}

bool CabState::truckStands(uint32_t nowMs) const {
    const bool gnssFresh = (gnss_.quality >= 1U) && (gnss_.speedKmhX10 != blelr2::kSpeedUnknown) &&
                           gnssIsRecent(nowMs, gnss_.lastUpdateMs);
    return gnssFresh ? (computeEffectiveSpeedX10(nowMs) < kStoppedSpeedX10) : !anyPairedModuleMoving();
}

// "Check the bearing" lasts until the end of the trip. The ignition says it: the starter takes it away for a moment
// and silence proves nothing, so a later packet has to confirm it.
void CabState::watchIgnition(bool wasOn, bool isOn, uint32_t nowMs) {
    if (isOn) {
        ignitionOffMask_ = 0U;
    } else if (wasOn) {
        ignitionOffMask_ = checkBearingMask_;
        ignitionOffMs_   = nowMs;
    } else if (nowMs - ignitionOffMs_ >= kTripEndMs) {
        checkBearingMask_ &= ~ignitionOffMask_;
        ignitionOffMask_ = 0U;
    }
}

// Or a long rest says it. The trip ended with the stop: what has started on the parking place is for the next one.
void CabState::watchLongRest(uint32_t nowMs) {
    const bool stands = truckStands(nowMs);
    const bool drives = !stands && (computeEffectiveSpeedX10(nowMs) > kWakeSpeedX10 || anyPairedModuleMoving());
    if (!drives) drivesSinceMs_ = nowMs;
    if (!standing_) {
        standing_        = stands;
        restMask_        = checkBearingMask_;
        standingSinceMs_ = nowMs;
    } else if (drives && nowMs - drivesSinceMs_ >= kTripStartMs) {
        standing_ = false; // No jump of the GPS position and no move across the yard
    } else if (nowMs - standingSinceMs_ >= kLongRestMs) {
        checkBearingMask_ &= ~restMask_;
    }
}

void CabState::evaluateParkingAndBacklight(uint32_t nowMs) {
    const uint16_t speedX10 = computeEffectiveSpeedX10(nowMs);

    // Spec 6.4: Speed > 5 km/h wakes screen
    if (speedX10 > kWakeSpeedX10) {
        parkedScreenOff_  = false;
        lowSpeedTracking_ = false;
        return;
    }

    if (truckStands(nowMs) && moduleRedMask() == 0U) {
        if (!lowSpeedTracking_) {
            lowSpeedTracking_ = true;
            lowSpeedSinceMs_  = nowMs;
        } else if (nowMs - lowSpeedSinceMs_ >= kParkedTimeoutMs) {
            parkedScreenOff_ = true;
        }
    } else {
        lowSpeedTracking_ = false;
        if (moduleRedMask() != 0U) {
            parkedScreenOff_ = false;
        }
    }
}

void CabState::evaluateTheme(uint32_t nowMs) {
    (void)nowMs;
    if (settings_.themeMode == THEME_DAY) {
        isDayTheme_ = true;
        settings_.lastResolvedDay = true;
    } else if (settings_.themeMode == THEME_NIGHT) {
        isDayTheme_ = false;
        settings_.lastResolvedDay = false;
    } else {
        // Spec 8.3: Never auto-switch Day/Night theme during active red alarm. One that waits for the driver can stay
        // until the morning, and nobody sees the brightness of the night in the sun.
        if (moduleRedMask() != 0U) return;
        isDayTheme_ = isDaytimeTheme(gnss_.utcSec, gnss_.latDeg, gnss_.lonDeg, settings_.lastResolvedDay);
        settings_.lastResolvedDay = isDayTheme_;
    }
}

bool CabState::wakeFromParkedIfNeeded(uint32_t nowMs) {
    if (!parkedScreenOff_) return false;
    // Spec 6.4: First input ONLY wakes screen and does nothing else
    parkedScreenOff_  = false;
    lowSpeedTracking_ = true;
    lowSpeedSinceMs_  = nowMs;
    return true;
}

int8_t CabState::nextTraversableWheel(int8_t currentIdx, int8_t dir) const {
    const int step = (dir < 0) ? -1 : 1;
    // If none selected yet, start at first valid sensed wheel (forward) or last (backward)
    int start = (currentIdx < 0 || currentIdx >= kMaxTotalWheels)
                    ? (step > 0 ? 0 : kMaxTotalWheels - 1)
                    : (currentIdx + step + kMaxTotalWheels) % kMaxTotalWheels;

    for (int i = 0; i < kMaxTotalWheels; ++i) {
        const int idx = (start + i * step + kMaxTotalWheels * 2) % kMaxTotalWheels;
        if (wheels_[idx].exists && wheels_[idx].hasSensor) {
            return static_cast<int8_t>(idx);
        }
    }
    return -1;
}

// The question about a new trailer waits for the alarms of the modules, but not for "check the bearing": that can stay
// for the whole trip, and until the answer nobody sees the alarms of the new trailer
bool CabState::rehookMayAsk() const {
    return pairing_.rehookPrompt().active && selectedWheelIdx_ < 0 &&
           (highestSev_ < rules::SEV_YELLOW || (highestSev_ == rules::SEV_YELLOW && alarmHeld_));
}

void CabState::onKnobRotate(int8_t steps, uint32_t nowMs) {
    if (steps == 0) return;
    if (wakeFromParkedIfNeeded(nowMs)) return;

    const int8_t dir = (steps > 0) ? 1 : -1;
    // A quick turn arrives as several clicks at once; every click moves the menu cursor by one row
    const auto moveCursor = [steps](uint8_t cursor, int count) {
        const int next = (static_cast<int>(cursor) + steps) % count;
        return static_cast<uint8_t>(next < 0 ? next + count : next);
    };

    switch (screen_) {
        case SCR_RED_FULL:
            // Spec 7: Before ack, rotate does nothing; after ack, switches to schematic with red bar
            if (redAcked_) {
                redBannerMode_    = true;
                redBannerTouchMs_ = nowMs;
                screen_           = SCR_MAIN;
                selectedWheelIdx_ = nextTraversableWheel(-1, dir);
                selectionPinned_  = false;
                selectionLastTouchMs_ = nowMs;
            }
            break;

        case SCR_MAIN:
            if (redBannerMode_) {
                redBannerTouchMs_ = nowMs;
            }
            if (rehookMayAsk()) {
                rehookChoiceYes_ = !rehookChoiceYes_;
                break;
            }
            {
                const int count = (steps > 0) ? steps : -steps;
                for (int i = 0; i < count; ++i) {
                    selectedWheelIdx_ = nextTraversableWheel(selectedWheelIdx_, dir);
                }
                selectionPinned_      = false;
                selectionLastTouchMs_ = nowMs;
            }
            break;

        case SCR_MENU:
            menuCursor_ = moveCursor(menuCursor_, kMainMenuCount);
            break;

        case SCR_SERVICE_MENU:
            subMenuCursor_ = moveCursor(subMenuCursor_, kServiceMenuCount);
            break;

        case SCR_MENU_TRAILER: {
            HeardModuleInfo list[kMaxHeardModules];
            const size_t n = pairing_.listHeardByRole(blelr2::ROLE_TRAILER, list, kMaxHeardModules, nowMs);
            const int total = static_cast<int>(n) + 1; // +1 for "Без причепа"
            subMenuCursor_ = moveCursor(subMenuCursor_, total);
            break;
        }

        case SCR_SVC_TRACTOR: {
            HeardModuleInfo list[kMaxHeardModules];
            const size_t n = pairing_.listHeardByRole(blelr2::ROLE_TRACTOR, list, kMaxHeardModules, nowMs);
            if (n > 0U) {
                subMenuCursor_ = moveCursor(subMenuCursor_, static_cast<int>(n));
            }
            break;
        }

        default:
            break;
    }
}

void CabState::onKnobPress(uint32_t nowMs) {
    if (wakeFromParkedIfNeeded(nowMs)) return;

    switch (screen_) {
        case SCR_UNCONFIGURED:
            screen_        = SCR_SERVICE_MENU;
            subMenuCursor_ = 0U;
            break;

        case SCR_RED_FULL: {
            // Spec 6.3 rule 1: "почув" acknowledges the displayed RED wheel.
            // - If unacked on a live unit: silences siren and stays on SCR_RED_FULL (or jumps to next unacked wheel).
            // - If the displayed RED wheel's module is MOD_LINK_LOST: confirms & dismisses it to SCR_MAIN ("Немає зв'язку"),
            //   whether it was unacked or already silenced before the module died.
            const bool curUnitLost =
                (activeRedWheelIdx_ >= 0 && activeRedWheelIdx_ < kMaxTotalWheels) &&
                (((activeRedWheelIdx_ >= kMaxWheelsPerUnit) ? trailer_.link : tractor_.link) == MOD_LINK_LOST);
            if (!redAcked_ || curUnitLost) {
                if (activeRedWheelIdx_ >= 0 && activeRedWheelIdx_ < kMaxTotalWheels) {
                    uint16_t bit = static_cast<uint16_t>(1U << activeRedWheelIdx_);
                    if (alarmReasonCode_ == blelr2::REASON_AXLE_TEMP_HIGH) {
                        bit |= static_cast<uint16_t>(1U << (activeRedWheelIdx_ ^ 1)); // One alarm about both wheels
                    } else if (alarmReasonCode_ == blelr2::REASON_ALL_WHEELS_HOT) {
                        const int unitBase = (activeRedWheelIdx_ >= kMaxWheelsPerUnit) ? kMaxWheelsPerUnit : 0;
                        for (int k = 0; k < kMaxWheelsPerUnit; ++k) {
                            const int idx = unitBase + k;
                            const uint16_t wBit = static_cast<uint16_t>(1U << idx);
                            if (wheels_[idx].severity == rules::SEV_RED || (heldRedMask_ & wBit) != 0U) {
                                bit |= wBit; // One alarm about every hot wheel of this unit
                            }
                        }
                    }
                    ackedRedMask_ |= bit;
                    if (curUnitLost) {
                        dismissedLostRedMask_ |= bit;
                    }
                }
                redAcked_          = true;
                std::snprintf(ackedRedWheel_, sizeof(ackedRedWheel_), "%.7s", alarmWheelCode_);
                ackedRedAlarmId_   = alarmId_;
                lastRedReminderMs_ = nowMs;
                buzzerPattern_     = BUZ_OFF;
                immediateCabTx_    = true;
                rebuildWheelGrid(); // An alarm that only the cab holds ends with this press
                evaluateAlarmsAndBuzzer(nowMs);
            }
            break;
        }

        case SCR_MAIN:
            if (selectedWheelIdx_ < 0 && highestSev_ == rules::SEV_YELLOW &&
                ((alarmIsTrailer_ && heldTrailer_.active && trailer_.link == MOD_LINK_LOST) ||
                 (!alarmIsTrailer_ && heldTractor_.active && tractor_.link == MOD_LINK_LOST))) {
                // Driver confirmation dismisses ONLY the currently displayed lost-module YELLOW alarm
                HeldAlarmInfo& target = alarmIsTrailer_ ? heldTrailer_ : heldTractor_;
                target.active   = false;
                target.severity = rules::SEV_GREEN;
                rebuildWheelGrid();
                evaluateAlarmsAndBuzzer(nowMs);
            } else if (rehookMayAsk()) {
                if (rehookChoiceYes_) {
                    if (pairing_.acceptRehookPrompt()) {
                        char acceptedAsset[8];
                        std::snprintf(acceptedAsset, sizeof(acceptedAsset), "%.7s", pairing_.pairedTrailerAsset());
                        setPairedTrailer(pairing_.pairedTrailerId(), acceptedAsset);
                        if (!demoMode_) {
                            pairingDirty_   = true;
                            immediateCabTx_ = true;
                            pushRecord(REC_TRAILER_CHANGED, false, nowMs);
                        }
                    }
                } else {
                    pairing_.dismissRehookPrompt();
                }
            } else if (selectedWheelIdx_ >= 0) {
                // Spec 7: Pin wheel details panel for 60 s
                selectionPinned_      = true;
                selectionLastTouchMs_ = nowMs;
            }
            break;

        case SCR_MENU:
            switch (menuCursor_) {
                case 0: // Причіп
                    screen_        = SCR_MENU_TRAILER;
                    subMenuCursor_ = 0U;
                    break;
                case 1: // Тема (авто / день / ніч)
                    settings_.themeMode = static_cast<ThemeMode>((static_cast<uint8_t>(settings_.themeMode) + 1U) % 3U);
                    settingsDirty_ = true;
                    evaluateTheme(nowMs);
                    break;
                case 2: // Яскравість дня (20..100 step 10)
                    settings_.dayBrightnessPct = (settings_.dayBrightnessPct >= 100U)
                                                     ? 20U
                                                     : static_cast<uint8_t>(settings_.dayBrightnessPct + 10U);
                    settingsDirty_ = true;
                    break;
                case 3: // Яскравість ночі (5..60 step 5)
                    settings_.nightBrightnessPct = (settings_.nightBrightnessPct >= 60U)
                                                       ? 5U
                                                       : static_cast<uint8_t>(settings_.nightBrightnessPct + 5U);
                    settingsDirty_ = true;
                    break;
                case 4: // Анімації
                    settings_.animationsEnabled = !settings_.animationsEnabled;
                    settingsDirty_ = true;
                    break;
                case 5: // Про прилад
                    screen_ = SCR_MENU_ABOUT;
                    break;
                case 6: // Сервіс (requires 3s hold; short press stays)
                    break;
            }
            break;

        case SCR_MENU_TRAILER: {
            HeardModuleInfo list[kMaxHeardModules];
            const size_t n = pairing_.listHeardByRole(blelr2::ROLE_TRAILER, list, kMaxHeardModules, nowMs);
            if (subMenuCursor_ < n) {
                setPairedTrailer(list[subMenuCursor_].moduleId24, list[subMenuCursor_].assetId);
                if (list[subMenuCursor_].axleTotalCount > 0U) {
                    setTrailerAxleLayout(list[subMenuCursor_].axleTotalCount,
                                         list[subMenuCursor_].axle1Num,
                                         list[subMenuCursor_].axle2Num);
                }
            } else {
                // Last row: "Без причепа"
                setPairedTrailer(0U, nullptr);
            }
            if (!demoMode_) {
                pairingDirty_   = true;
                immediateCabTx_ = true;
                pushRecord(REC_TRAILER_CHANGED, false, nowMs);
            }
            screen_ = pairing_.isTractorBound() ? SCR_MAIN : SCR_UNCONFIGURED;
            break;
        }

        case SCR_SERVICE_MENU:
            switch (subMenuCursor_) {
                case 0: screen_ = SCR_SVC_TRACTOR; subMenuCursor_ = 0U; break;
                case 1: screen_ = SCR_SVC_AXLES;   break;
                case 2: screen_ = SCR_SVC_RADIO;   break;
                case 3: screen_ = SCR_SVC_MODEM;   break;
                case 4: screen_ = SCR_SVC_VIB;     break;
                case 5:
                    screen_            = SCR_SELFTEST;
                    selftestStartMs_   = nowMs;
                    selftestRequested_ = true;
                    break;
            }
            break;

        case SCR_SVC_TRACTOR: {
            HeardModuleInfo list[kMaxHeardModules];
            const size_t n = pairing_.listHeardByRole(blelr2::ROLE_TRACTOR, list, kMaxHeardModules, nowMs);
            if (subMenuCursor_ < n) {
                setPairedTractor(list[subMenuCursor_].moduleId24, list[subMenuCursor_].assetId);
                if (!demoMode_) {
                    pairingDirty_   = true;
                    immediateCabTx_ = true;
                }
                screen_         = SCR_MAIN;
            }
            break;
        }

        case SCR_SVC_AXLES: {
            // Cycle trailer layouts: 3 axles (2,3), lift axle in front -> 3 axles (1,3) -> 3 axles (1,2) -> 2 axles (1,2)
            if (trailer_.axleTotalCount == 3U && trailer_.axle1Num == 2U) {
                setTrailerAxleLayout(3U, 1U, 3U);
            } else if (trailer_.axleTotalCount == 3U && trailer_.axle2Num == 3U) {
                setTrailerAxleLayout(3U, 1U, 2U);
            } else if (trailer_.axleTotalCount == 3U && trailer_.axle2Num == 2U) {
                setTrailerAxleLayout(2U, 1U, 2U);
            } else {
                setTrailerAxleLayout(3U, 2U, 3U);
            }
            if (!demoMode_) {
                pairingDirty_ = true;
            }
            break;
        }

        default:
            break;
    }
}

void CabState::onKnobLongPress3s(uint32_t nowMs) {
    if (wakeFromParkedIfNeeded(nowMs)) return;

    // Spec 7: Hold knob 3 s on "Сервіс" (menuCursor == 6) or on SCR_UNCONFIGURED
    if ((screen_ == SCR_MENU && menuCursor_ == 6U) || screen_ == SCR_UNCONFIGURED) {
        screen_        = SCR_SERVICE_MENU;
        subMenuCursor_ = 0U;
    }
}

void CabState::onButtonShort(uint32_t nowMs) {
    if (wakeFromParkedIfNeeded(nowMs)) return;

    switch (screen_) {
        case SCR_UNCONFIGURED:
            screen_        = SCR_SERVICE_MENU;
            subMenuCursor_ = 0U;
            break;

        case SCR_MAIN:
            if (selectedWheelIdx_ >= 0) {
                // Spec 7: Clear wheel selection
                selectedWheelIdx_ = -1;
                selectionPinned_  = false;
            } else {
                // Spec 7: Open driver menu
                screen_     = SCR_MENU;
                menuCursor_ = 0U;
            }
            break;

        case SCR_RED_FULL:
            // Spec 7: After ack, button opens menu
            if (redAcked_) {
                screen_     = SCR_MENU;
                menuCursor_ = 0U;
            }
            break;

        case SCR_MENU:
            screen_ = (redActive_ && !redBannerMode_) ? SCR_RED_FULL
                                                      : (pairing_.isTractorBound() ? SCR_MAIN : SCR_UNCONFIGURED);
            break;

        case SCR_MENU_TRAILER:
        case SCR_MENU_ABOUT:
        case SCR_SERVICE_MENU:
            screen_ = SCR_MENU;
            break;

        case SCR_SVC_TRACTOR:
        case SCR_SVC_AXLES:
        case SCR_SVC_RADIO:
        case SCR_SVC_MODEM:
        case SCR_SVC_VIB:
            screen_ = SCR_SERVICE_MENU;
            break;

        case SCR_SELFTEST:
            screen_ = pairing_.isTractorBound() ? SCR_MAIN : SCR_UNCONFIGURED;
            break;
    }
}

void CabState::onButtonLong5s(uint32_t nowMs) {
    if (wakeFromParkedIfNeeded(nowMs)) return;
    if (screen_ == SCR_MAIN || screen_ == SCR_UNCONFIGURED) {
        screen_            = SCR_SELFTEST;
        selftestStartMs_   = nowMs;
        selftestRequested_ = true;
    }
}

void CabState::update(uint32_t nowMs) {
    lastUpdateMs_ = nowMs;

    updateModuleSilence(tractor_, false, nowMs);
    updateModuleSilence(trailer_, true, nowMs);
    checkGnssAgainstWheels(nowMs);

    const uint16_t speedX10 = computeEffectiveSpeedX10(nowMs);
    const bool ownTrailerSilentOver2Min =
        (pairing_.pairedTrailerId() == 0U) ||
        (trailer_.link == MOD_LINK_LOST);
    pairing_.update(nowMs, ownTrailerSilentOver2Min, speedX10);

    watchLongRest(nowMs);
    rebuildWheelGrid();
    evaluateParkingAndBacklight(nowMs);
    evaluateAlarmsAndBuzzer(nowMs);
    evaluateTheme(nowMs);

    // Selection frame timeout (10 s normal, 60 s pinned)
    if (selectedWheelIdx_ >= 0) {
        const uint32_t limit = selectionPinned_ ? kSelectionPinnedMs : kSelectionTimeoutMs;
        if (nowMs - selectionLastTouchMs_ >= limit) {
            selectedWheelIdx_ = -1;
            selectionPinned_  = false;
        }
    }

    // Spec 7: Return from red-banner schematic back to full red screen after 10 s inactivity
    if (redActive_ && redBannerMode_ && screen_ == SCR_MAIN &&
        (nowMs - redBannerTouchMs_ >= kSelectionTimeoutMs)) {
        redBannerMode_    = false;
        selectedWheelIdx_ = -1;
        selectionPinned_  = false;
        screen_           = SCR_RED_FULL;
    }

    // Auto-close selftest after 4 s
    if (screen_ == SCR_SELFTEST && (nowMs - selftestStartMs_ >= kSelftestDurMs)) {
        screen_ = redActive_ ? SCR_RED_FULL : (pairing_.isTractorBound() ? SCR_MAIN : SCR_UNCONFIGURED);
    }

    // Spec 9.2: 1 periodic state record per minute (outside demo mode)
    const bool stateDue = (lastStateRecordMs_ == 0U) ? !firstRecordWaits(nowMs)
                                                     : (nowMs - lastStateRecordMs_ >= kStateRecordPeriodMs);
    if (!demoMode_ && stateDue) {
        lastStateRecordMs_ = nowMs;
        pushRecord(REC_STATE, false, nowMs);
    }
}

// Right after power-on nothing is known yet: a record would show the server a truck without wheels, place and time
bool CabState::firstRecordWaits(uint32_t nowMs) const {
    const auto awaited = [nowMs](const UnitTelemetryState& u) {
        return u.moduleId24 != 0U && !u.everHeard && nowMs - u.watchSinceMs < kFirstRecordWaitMs;
    };
    const bool noFix = gnss_.quality == 0U || !gnssIsRecent(nowMs, gnss_.lastUpdateMs);
    return awaited(tractor_) || awaited(trailer_) || (noFix && nowMs < kFirstFixWaitMs);
}

uint32_t CabState::computeBestUtcSec(uint32_t nowMs, uint16_t* outUtcMs) const {
    if (outUtcMs) *outUtcMs = 0U;
    if (gnss_.utcSec < 1700000000UL) return 0U;

    const bool gnssFresh = (gnss_.quality >= 1U) && gnssIsRecent(nowMs, gnss_.lastUpdateMs);
    if (gnssFresh) {
        const int32_t ageMs = static_cast<int32_t>(nowMs - gnss_.lastUpdateMs);
        const uint32_t elapsedMs = ageMs > 0 ? static_cast<uint32_t>(ageMs) : 0U;
        if (outUtcMs) {
            *outUtcMs = static_cast<uint16_t>((gnss_.utcMs + (elapsedMs % 1000U)) % 1000U);
        }
        return gnss_.utcSec + (elapsedMs / 1000U);
    }

    // Fallback network clock (+CCLK, polled every 10 s): extrapolate while fresh (< 60 s), else 0
    static constexpr uint32_t kClockMaxAgeMs = 60000U;
    static constexpr uint32_t kSkewMs        = 1000U;
    if (nowMs + kSkewMs - gnss_.lastUpdateMs <= kClockMaxAgeMs + kSkewMs) {
        const int32_t ageMs = static_cast<int32_t>(nowMs - gnss_.lastUpdateMs);
        const uint32_t elapsedMs = ageMs > 0 ? static_cast<uint32_t>(ageMs) : 0U;
        return gnss_.utcSec + (elapsedMs / 1000U);
    }
    return 0U;
}

void CabState::pushRecord(IngestRecType type,
                          bool unbound,
                          uint32_t nowMs,
                          const char* wheelCodeOverride,
                          uint8_t reasonOverride,
                          uint16_t alarmIdOverride,
                          uint8_t severityOverride) {
    const bool gnssFresh = (gnss_.quality >= 1U) && gnssIsRecent(nowMs, gnss_.lastUpdateMs);
    if (pendingCount_ == kPendingRecordCap) {
        if (unbound) return; // The news about another truck must not cost us our own
        makeRoomForRecord();
    }

    IngestRecordBin r{};
    r.type        = static_cast<uint8_t>(type);
    r.bootCount   = bootCount_;
    r.recSeq      = ++recSeq_;
    r.utcSec      = computeBestUtcSec(nowMs);
    // Zero coordinates when GNSS is stale/absent so server never plots frozen coordinates from a hung modem
    r.latE6       = gnssFresh ? static_cast<int32_t>(gnss_.latDeg * 1e6) : 0;
    r.lonE6       = gnssFresh ? static_cast<int32_t>(gnss_.lonDeg * 1e6) : 0;
    // Only a measured speed. What computeEffectiveSpeedX10 puts in place of an unknown one is for the cab itself.
    r.speedKmhX10 = (gnssFresh && !gnssOverruled_) ? gnss_.speedKmhX10 : blelr2::kSpeedUnknown;
    r.vbusMv      = static_cast<uint16_t>(std::max(0.0f, std::min(65.0f, vbusVolts_)) * 1000.0f);
    r.tractorRssi = tractor_.rssi;
    r.trailerRssi = trailer_.rssi;

    uint8_t fl = 0U;
    if (unbound) fl |= REC_FLAG_UNBOUND;
    if (gnssFresh) fl |= REC_FLAG_GNSS_VALID;
    if (tractor_.link == MOD_LINK_OK) fl |= REC_FLAG_TRACTOR_ONLINE;
    if (trailer_.link == MOD_LINK_OK) fl |= REC_FLAG_TRAILER_ONLINE;
    if (lowVbusWarn_) fl |= REC_FLAG_LOW_VBUS;
    if (tractor_.alarmsMuted || trailer_.alarmsMuted) fl |= REC_FLAG_ALARMS_MUTED;
    r.flags      = fl;
    r.reasonCode = reasonOverride ? reasonOverride : alarmReasonCode_;
    r.alarmId    = alarmIdOverride ? alarmIdOverride : alarmId_;
    r.alarmSev   = severityOverride ? severityOverride : highestSev_;

    // An empty trailer name means that there is no trailer, so an unknown one needs a sign of its own
    const bool trailerUnknown = pairing_.pairedTrailerId() != 0U && pairing_.pairedTrailerAsset()[0] == '\0';
    std::snprintf(r.tractorAsset, sizeof(r.tractorAsset), "%.7s", pairing_.pairedTractorAsset());
    std::snprintf(r.trailerAsset, sizeof(r.trailerAsset), "%.7s", trailerUnknown ? "?" : pairing_.pairedTrailerAsset());
    std::snprintf(r.alarmWheelCode, sizeof(r.alarmWheelCode), "%.5s",
                  (wheelCodeOverride && wheelCodeOverride[0] != '\0') ? wheelCodeOverride : alarmWheelCode_);

    for (size_t i = 0; i < 8U; ++i) {
        r.wheels[i].slotMeta = 0xFFU;
    }
    size_t outW = 0U;
    for (int i = 0; i < kMaxTotalWheels && outW < 8U; ++i) {
        const WheelUiInfo& w = wheels_[i];
        if (!w.exists || !w.hasSensor || w.visual == WHL_NO_DATA || w.visual == WHL_NO_SENSOR) continue;
        IngestWheelBin& bw = r.wheels[outW++];
        bw.tempDeciC  = w.tempOpen
                            ? 0
                            : static_cast<int16_t>(std::max(-550.0f, std::min(6500.0f, w.tempC * 10.0f)));
        bw.vibRmsX100 = static_cast<uint16_t>(std::max(0.0f, std::min(65000.0f, w.vibRmsMmS * 100.0f)));
        bw.vibLevel   = w.vibLevel;
        bw.sev        = w.held ? w.severity : toCanonicalWheelSev(w); // What only the cab holds is never stale
        bw.slotMeta   = packSlotMeta(w.isTrailer, w.axleNum, w.isRight);
        bw.flags      = (w.tempOpen ? blelr2::WHL_FLAG_TEMP_OPEN : blelr2::WHL_FLAG_TEMP_OK) |
                        (w.moving ? blelr2::WHL_FLAG_MOVING : 0U) |
                        (w.silentSensor ? blelr2::WHL_FLAG_SILENT : 0U);
    }
    if (!unbound) { // From the alarm of another truck the server does not take our wheels
        if (tractor_.everHeard) tractor_.reportedFaults = sensorFaults(tractorRawWheels_);
        if (trailer_.everHeard) trailer_.reportedFaults = sensorFaults(trailerRawWheels_);
    }

    parseFwVersionBytes(fwVersion_, r.fwMajor, r.fwMinor, r.fwPatch);
    finalizeIngestRecord(r);

    const size_t tail = (pendingHead_ + pendingCount_) % kPendingRecordCap;
    pendingRecs_[tail] = r;
    ++pendingCount_;
}

// Drops the least valuable waiting record: another truck's alarm, then a state record, then the oldest one.
void CabState::makeRoomForRecord() {
    size_t victim = 0U;
    int    best   = 0;
    for (size_t i = 0U; i < pendingCount_; ++i) {
        const IngestRecordBin& r = pendingRecs_[(pendingHead_ + i) % kPendingRecordCap];
        const int worth = (r.flags & REC_FLAG_UNBOUND) != 0U ? 2 : (r.type == REC_STATE ? 1 : 0);
        if (worth > best) {
            best   = worth;
            victim = i;
        }
    }
    for (size_t i = victim; i > 0U; --i) {
        pendingRecs_[(pendingHead_ + i) % kPendingRecordCap] =
            pendingRecs_[(pendingHead_ + i - 1U) % kPendingRecordCap];
    }
    pendingHead_ = (pendingHead_ + 1U) % kPendingRecordCap;
    --pendingCount_;
}

bool CabState::popPendingRecord(IngestRecordBin& out) {
    if (pendingCount_ == 0U) return false;
    out = pendingRecs_[pendingHead_];
    pendingHead_ = (pendingHead_ + 1U) % kPendingRecordCap;
    --pendingCount_;
    return true;
}

bool CabState::consumeImmediateCabTxRequest() {
    const bool v = immediateCabTx_;
    immediateCabTx_ = false;
    return v;
}

bool CabState::consumeImmediateUploadRequest() {
    const bool v = immediateUpload_;
    immediateUpload_ = false;
    return v;
}

bool CabState::consumeSettingsDirty() {
    const bool v = settingsDirty_;
    settingsDirty_ = false;
    return v;
}

bool CabState::consumePairingDirty() {
    const bool v = pairingDirty_;
    pairingDirty_ = false;
    return v;
}

bool CabState::consumeSelftestRequest() {
    const bool v = selftestRequested_;
    selftestRequested_ = false;
    return v;
}

SavedRedAlarms CabState::collectRedAlarms() const {
    SavedRedAlarms s{};
    const uint16_t danger = moduleRedMask() & ~ackedRedMask_;
    const uint16_t waits  = danger | heldRedMask_;
    if (waits == 0U) return s;
    s.version     = SavedRedAlarms::kVersion;
    s.shownWheel  = activeRedWheelIdx_;
    s.waitsMask   = waits;
    s.dangerMask  = danger;
    s.tractorId24 = tractor_.moduleId24;
    s.trailerId24 = trailer_.moduleId24;
    for (int i = 0; i < kMaxTotalWheels; ++i) {
        if ((waits & wheelBit(i)) == 0U) continue;
        const HeldAlarmInfo&   held = (i >= kMaxWheelsPerUnit) ? heldTrailer_ : heldTractor_;
        const int              k    = i % kMaxWheelsPerUnit;
        SavedRedAlarms::Wheel& w    = s.wheels[i];
        if (held.wheelTempValid[k]) {
            w.flags      = SavedRedAlarms::kTempValid;
            w.tempDeciC  = static_cast<int16_t>(std::lround(held.wheelTempC[k] * 10.0f));
            w.deltaDeciC = static_cast<int16_t>(std::lround(held.wheelDeltaC[k] * 10.0f));
        }
        if (held.partnerSeen[k]) w.flags |= SavedRedAlarms::kPartner;
        w.vibRmsX100 = static_cast<uint16_t>(std::lround(held.wheelVibRms[k] * 100.0f));
        w.alarmId    = held.redAlarmId[k];
        w.reason     = held.redReason[k];
        w.vibReason  = held.vibReason[k];
    }
    return s;
}

bool CabState::consumeRedAlarmsDirty(SavedRedAlarms& out, uint32_t nowMs) {
    if (demoMode_) return false; // The real alarm stays in flash until the demo is over
    out = collectRedAlarms();
    if (std::memcmp(&out, &savedRed_, sizeof(out)) == 0) return false;
    bool isNews = out.waitsMask != savedRed_.waitsMask || out.dangerMask != savedRed_.dangerMask ||
                  out.tractorId24 != savedRed_.tractorId24 || out.trailerId24 != savedRed_.trailerId24;
    for (int i = 0; i < kMaxTotalWheels; ++i) {
        const SavedRedAlarms::Wheel& a = out.wheels[i];
        const SavedRedAlarms::Wheel& b = savedRed_.wheels[i];
        // The first word about vibration cannot wait: "check the bearing" depends on it
        isNews = isNews || a.alarmId != b.alarmId || (a.vibReason != 0U) != (b.vibReason != 0U);
    }
    if (!isNews && nowMs - savedRedMs_ < kRedFiguresSaveMs) return false; // Flash wears out
    savedRed_   = out;
    savedRedMs_ = nowMs;
    return true;
}

void CabState::restoreRedAlarms(const SavedRedAlarms& saved) {
    savedRed_ = saved; // What is dropped below is then cleared in flash too
    if (saved.version != SavedRedAlarms::kVersion) return;
    bool any = false;
    for (int i = 0; i < kMaxTotalWheels; ++i) {
        const bool     isTrailer = (i >= kMaxWheelsPerUnit);
        const uint32_t ours      = isTrailer ? trailer_.moduleId24 : tractor_.moduleId24;
        const uint32_t owner     = isTrailer ? saved.trailerId24 : saved.tractorId24;
        if ((saved.waitsMask & wheelBit(i)) == 0U || ours == 0U || ours != owner) continue;
        const SavedRedAlarms::Wheel& w    = saved.wheels[i];
        HeldAlarmInfo&               held = isTrailer ? heldTrailer_ : heldTractor_;
        const int                    k    = i % kMaxWheelsPerUnit;
        held.wheelTempValid[k] = (w.flags & SavedRedAlarms::kTempValid) != 0U;
        held.partnerSeen[k]    = (w.flags & SavedRedAlarms::kPartner) != 0U;
        held.wheelTempC[k]     = static_cast<float>(w.tempDeciC) * 0.1f;
        held.wheelDeltaC[k]    = static_cast<float>(w.deltaDeciC) * 0.1f;
        held.wheelVibRms[k]    = static_cast<float>(w.vibRmsX100) * 0.01f;
        held.redAlarmId[k]     = w.alarmId;
        held.redReason[k]      = w.reason;
        held.vibReason[k]      = w.vibReason;
        if ((saved.dangerMask & wheelBit(i)) != 0U) {
            held.redWheelMask |= wheelBit(i); // The last word was "danger", so the siren sounds until there is a better one
        } else {
            heldRedMask_ |= wheelBit(i);
        }
        any = true;
    }
    if (!any) return;
    if (saved.shownWheel >= 0 && saved.shownWheel < kMaxTotalWheels) activeRedWheelIdx_ = saved.shownWheel;
    rebuildWheelGrid();
    evaluateAlarmsAndBuzzer(lastUpdateMs_);
    stoppedDuringRed_ = true; // The screen goes dark with the engine: driving off counts as "drove off with a red alarm"
}

blelr2::CabPayloadV3 CabState::buildCabPayload(uint32_t nowMs) const {
    blelr2::CabPayloadV3 p{};
    const bool gnssFresh = (gnss_.quality >= 1U) && gnssIsRecent(nowMs, gnss_.lastUpdateMs);
    uint16_t utcMs = 0U;
    p.utcSec = computeBestUtcSec(nowMs, &utcMs);
    if (gnssFresh && p.utcSec >= 1700000000UL) {
        p.utcMs       = utcMs;
        p.gnssQuality = gnss_.quality;
        p.speedKmhX10 = gnss_.speedKmhX10;
    } else {
        p.utcMs       = 0U;
        p.gnssQuality = 0U;
        p.speedKmhX10 = blelr2::kSpeedUnknown;
    }

    const uint16_t effSpeed = computeEffectiveSpeedX10(nowMs);
    p.flags = (effSpeed >= kStoppedSpeedX10) ? blelr2::CAB_FLAG_MOVING : 0U;
    p.tractorId24 = pairing_.pairedTractorId();
    p.trailerId24 = pairing_.pairedTrailerId();
    p.ackTractorAlarmId = tractor_.alarmId;
    p.ackTrailerAlarmId = trailer_.alarmId;
    return p;
}

void CabState::fillSnapshot(CabSnapshot& s) const {
    s = CabSnapshot{};
    std::snprintf(s.devId, sizeof(s.devId), "%s", devId_);
    std::snprintf(s.fwVersion, sizeof(s.fwVersion), "%s", fwVersion_);
    s.demoMode    = demoMode_;
    s.fleetKeySet = fleetKeySet_;
    std::snprintf(s.fleetKeyFp, sizeof(s.fleetKeyFp), "%s", fleetKeyFp_);

    s.screen             = screen_;
    s.isDayTheme         = isDayTheme_;
    s.parkedScreenOff    = parkedScreenOff_;
    s.targetBacklightPct = parkedScreenOff_ ? 0U
                                            : (isDayTheme_ ? settings_.dayBrightnessPct : settings_.nightBrightnessPct);
    s.redBannerMode      = redBannerMode_;

    s.selectedWheelIdx = selectedWheelIdx_;
    s.selectionPinned  = selectionPinned_;
    s.menuCursor       = menuCursor_;
    s.subMenuCursor    = subMenuCursor_;
    s.rehookChoiceYes  = rehookChoiceYes_;

    s.vbusVolts            = vbusVolts_;
    s.lowVbusWarn          = lowVbusWarn_;
    s.modemOffLowVbus      = modemOffLowVbus_;
    s.gnss                 = gnss_;
    s.modem                = modem_;
    s.effectiveSpeedKmhX10 = computeEffectiveSpeedX10(lastUpdateMs_);

    s.tractor      = tractor_;
    s.trailer      = trailer_;
    std::memcpy(s.wheels, wheels_, sizeof(s.wheels));
    s.rehookPrompt = pairing_.rehookPrompt();

    s.highestSeverity = highestSev_;
    s.alarmIsTrailer  = alarmIsTrailer_;
    s.alarmAxleNum    = alarmAxleNum_;
    s.alarmIsRight    = alarmIsRight_;
    std::snprintf(s.alarmWheelCode, sizeof(s.alarmWheelCode), "%s", alarmWheelCode_);
    s.alarmReasonCode = alarmReasonCode_;
    s.alarmId         = alarmId_;
    s.alarmTempC      = alarmTempC_;
    s.alarmDeltaC     = alarmDeltaC_;
    s.alarmVibRmsMmS  = alarmVibRmsMmS_;
    s.alarmTempValid  = alarmTempValid_;
    s.redAcked        = redAcked_;
    s.alarmHeld       = alarmHeld_;

    s.buzzerPattern    = buzzerPattern_;
    s.buzzerTriggerSeq = buzzerTriggerSeq_;

    s.settings   = settings_;
    s.uptimeSec  = lastUpdateMs_ / 1000U;
    s.snapshotMs = lastUpdateMs_;
}

CabSnapshot CabState::snapshot() const {
    CabSnapshot s{};
    fillSnapshot(s);
    return s;
}

bool canStartOtaNow(const CabSnapshot& snap, const char* currentFw, const OtaOffer& offer) {
    if (snap.demoMode) return false;
    if (!offer.valid) return false;
    if (offer.sizeBytes < kOtaMinImageBytes || offer.sizeBytes > kOtaMaxImageBytes) return false;
    if (!isNewerSemver(currentFw, offer.ver)) return false;

    // Never touch flash while any wheel warning/danger is active or power rail is sagging
    if (snap.highestSeverity >= rules::SEV_YELLOW) return false;
    if (snap.lowVbusWarn || snap.modemOffLowVbus || snap.vbusVolts < 4.70f) return false;

    // Require zero rolling motion across all sensed wheels
    for (int i = 0; i < kMaxTotalWheels; ++i) {
        const WheelUiInfo& w = snap.wheels[i];
        if (w.exists && w.hasSensor && w.moving) {
            return false;
        }
    }

    // Require explicit parked proof: EITHER valid live (non-stale) GNSS fix < 3 km/h OR parkedScreenOff (>5 min still).
    // Never trust effectiveSpeedKmhX10 == 0 when GNSS has no fix or modem hung (e.g. cold boot on highway or tunnel!).
    const bool gnssFresh = (snap.gnss.quality >= 1U) &&
                           (snap.snapshotMs == 0U || gnssIsRecent(snap.snapshotMs, snap.gnss.lastUpdateMs));
    const bool gnssStopped = gnssFresh &&
                             (snap.gnss.speedKmhX10 != blelr2::kSpeedUnknown) &&
                             (snap.gnss.speedKmhX10 < kStoppedSpeedX10);
    return snap.parkedScreenOff || gnssStopped;
}

} // namespace cab
} // namespace techbit
