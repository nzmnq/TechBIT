#pragma once

#include <cstddef>
#include <cstdint>

#include "Pairing.h"
#include "QueueCodec.h"
#include "RuleConfig.h"
#include "SunClock.h"
#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace cab {

static constexpr uint8_t  kMaxAxlesPerUnit        = 4U;
static constexpr uint8_t  kMaxWheelsPerUnit       = kMaxAxlesPerUnit * 2U; // 8 max per unit
static constexpr uint8_t  kMaxTotalWheels         = kMaxWheelsPerUnit * 2U; // 16 slots total (0..7 tractor, 8..15 trailer)
static constexpr uint32_t kModuleStaleMs          = 15000U;  // Spec 6.2: 15 s -> stale
static constexpr uint32_t kModuleLostMs           = 120000U; // Spec 6.2: 2 min -> no data + beep + event
static constexpr uint32_t kRedStopConfirmMs       = 30000U;  // Spec 6.3: <3 km/h for 30 s -> stopped
static constexpr uint32_t kRedReminderPeriodMs    = 300000U; // Spec 6.3: 5 min reminder while moving
static constexpr uint32_t kParkedTimeoutMs        = 300000U; // Spec 6.4: 5 min -> screen off
static constexpr uint32_t kTripEndMs              = 10000U;  // Ignition off this long -> the trip is over
static constexpr uint32_t kTripStartMs            = 60000U;    // Driving this long in a row ends a stop
static constexpr uint32_t kLongRestMs             = 28800000U; // Standing this long too: the ignition wire is optional
static constexpr uint32_t kSelectionTimeoutMs     = 10000U;  // Spec 7: 10 s frame timeout / red-return
static constexpr uint32_t kSelectionPinnedMs      = 60000U;  // Spec 7: 60 s pinned wheel panel
static constexpr uint32_t kLowVbusConfirmMs       = 2000U;   // Spec 6.5: <4.6 V for 2 s
static constexpr uint32_t kCutoffVbusConfirmMs    = 1000U;   // Spec 6.5: <4.3 V -> modem off
static constexpr uint16_t kStoppedSpeedX10        = 30U;     // 3.0 km/h
static constexpr uint16_t kWakeSpeedX10           = 50U;     // 5.0 km/h
static constexpr uint16_t kMovingRedSpeedX10      = 100U;    // 10.0 km/h
static constexpr uint32_t kStateRecordPeriodMs    = 60000U;  // Spec 9.2: 1 state record / min
static constexpr uint32_t kFirstRecordWaitMs      = 15000U;  // The first record waits this long for our modules...
static constexpr uint32_t kFirstFixWaitMs         = 55000U;  // ...and for a GPS fix until just before the first upload
static constexpr uint32_t kGnssOverruleMs         = 30000U;  // GPS says 0 but the wheels roll this long -> GPS is wrong
static constexpr uint16_t kMaxPlausibleSpeedX10   = 2200U;   // 220 km/h, the same limit as on the server
static constexpr uint8_t  kUnboundRecordBurst     = 6U;      // Alarms of other trucks: this many at once...
static constexpr uint8_t  kSensorRecordBurst      = 4U;      // Cut and repaired sensors: this many at once...
static constexpr uint32_t kRecordRefillMs         = 60000U;  // ...and then one a minute
static constexpr uint32_t kRedFiguresSaveMs       = 60000U;  // New figures of a saved red alarm go to flash this often

enum WheelVisualState : uint8_t {
    WHL_NO_SENSOR   = 0, // Axle without sensors, e.g. the lift axle of a trailer (thin outline, no text)
    WHL_NO_DATA     = 1, // Module silent > 2 min or never heard (outline, "—")
    WHL_STALE       = 2, // Module silent 15 s..2 min (dim temp with "~")
    WHL_OK          = 3, // Healthy green
    WHL_WARN        = 4, // Yellow + "!"
    WHL_DANGER      = 5, // Red + thick frame + "✕"
    WHL_SENSOR_OPEN = 6  // TEMP_OPEN (color follows severity, sensor icon instead of temp)
};

enum ModuleLinkState : uint8_t {
    MOD_LINK_NONE   = 0,
    MOD_LINK_OK     = 1,
    MOD_LINK_STALE  = 2,
    MOD_LINK_LOST   = 3
};

enum BuzzerPattern : uint8_t {
    BUZ_OFF            = 0,
    BUZ_YELLOW_ONCE    = 1, // 150 ms single beep
    BUZ_MODULE_LOST    = 2, // 2 x 80 ms beeps
    BUZ_RED_CONTINUOUS = 3, // 250 ms ON / 350 ms OFF infinite
    BUZ_RED_REMINDER   = 4  // 3 x 250 ms every 5 min while moving
};

enum ThemeMode : uint8_t {
    THEME_AUTO  = 0,
    THEME_DAY   = 1,
    THEME_NIGHT = 2
};

enum ScreenId : uint8_t {
    SCR_UNCONFIGURED = 0, // Tractor not bound yet
    SCR_MAIN         = 1, // Schematic + right panel (calm / selected / yellow / prompt / red banner)
    SCR_RED_FULL     = 2, // Full-screen red "СТІЙ"
    SCR_MENU         = 3, // Driver menu
    SCR_MENU_TRAILER = 4, // Driver trailer picker
    SCR_MENU_ABOUT   = 5, // About device screen
    SCR_SERVICE_MENU = 6, // Service menu (3 s hold on "Сервіс")
    SCR_SVC_TRACTOR  = 7, // Service: bind tractor
    SCR_SVC_AXLES    = 8, // Service: axle geometry info
    SCR_SVC_RADIO    = 9, // Service: module RSSI & link stats
    SCR_SVC_MODEM    = 10,// Service: modem & GNSS details
    SCR_SVC_VIB      = 11,// Service: raw vibration numbers
    SCR_SELFTEST     = 12 // 5 s button hold or service self-test
};

struct WheelUiInfo {
    bool             exists;       // Physical wheel exists on schematic
    bool             hasSensor;    // Sensor installed on this axle
    bool             isTrailer;
    uint8_t          axleNum;      // 1-based physical axle (1..4)
    bool             isRight;
    WheelVisualState visual;
    uint8_t          severity;     // rules::AlertSeverity (0=GREEN, 2=YELLOW, 3=RED)
    bool             held;         // Only the cab holds this alarm, the module does not report it any more
    bool             tempOpen;
    bool             moving;
    bool             silentSensor;
    float            tempC;
    float            deltaAxleC;   // This wheel minus opposite wheel on same axle
    bool             deltaValid;
    float            vibRmsMmS;
    uint8_t          vibLevel;     // 0=normal, 1=elevated, 2=high
    float            kurtosis;
    uint8_t          hfPct;
    uint16_t         domFreqHz;
    char             code[8];      // e.g. "T1-L", "P3-R"
};

struct UnitTelemetryState {
    uint32_t        moduleId24;
    char            assetId[8];   // For the screen: the name that the module told, before that a placeholder
    ModuleLinkState link;
    bool            everHeard;
    bool            assetKnown;   // assetId is not a placeholder
    bool            alarmsMuted;  // The module records alarms but does not raise them (pilot mode)
    uint32_t        watchSinceMs; // When we started to wait for this module: power-on or pairing
    uint32_t        lastRxMs;
    uint32_t        lastBootCount;
    uint32_t        lastSeq;
    int8_t          rssi;
    float           vinVolts;
    uint8_t         moduleFlags;
    uint8_t         axleTotalCount;
    uint8_t         axle1Num;
    uint8_t         axle2Num;
    uint8_t         driverSeverity;
    uint16_t        alarmId;
    uint8_t         reasonCode;
    char            alarmWheelCode[8];
    bool            lostReported;
    uint8_t         reportedFaults; // Cut and silent sensors as the last record told them to the server, 0xFF = not yet
};

struct GnssTelemetry {
    uint8_t  quality;       // 0=none, 1=2D, 2=3D
    uint8_t  satellites;
    double   latDeg;
    double   lonDeg;
    uint16_t speedKmhX10;   // blelr2::kSpeedUnknown when invalid
    uint32_t utcSec;
    uint16_t utcMs;
    uint32_t lastUpdateMs;
};

struct ModemStatusInfo {
    bool     poweredOn;
    bool     registered;
    bool     simPresent;
    bool     tlsReady;
    int8_t   lteRssiDbm;
    uint32_t queueStateCount;
    uint32_t queueAlarmCount;
    uint32_t txSuccessCount;
    uint32_t txFailCount;
};

struct CabSettings {
    ThemeMode themeMode;
    uint8_t   dayBrightnessPct;   // Default 100
    uint8_t   nightBrightnessPct; // Default 25
    bool      animationsEnabled;  // Default true
    bool      lastResolvedDay;    // Fallback before first GNSS fix
};

struct CabSnapshot {
    // Identity & modes
    char              devId[16];
    char              fwVersion[16];
    bool              demoMode;
    bool              fleetKeySet;
    char              fleetKeyFp[5];

    // Screen & navigation
    ScreenId          screen;
    bool              isDayTheme;
    uint8_t           targetBacklightPct;
    bool              parkedScreenOff;
    bool              redBannerMode;

    // Selection & menus
    int8_t            selectedWheelIdx; // -1 = none, 0..15 index into wheels[]
    bool              selectionPinned;
    uint8_t           menuCursor;
    uint8_t           subMenuCursor;
    bool              rehookChoiceYes;

    // Power & radio status
    float             vbusVolts;
    bool              lowVbusWarn;
    bool              modemOffLowVbus;
    GnssTelemetry     gnss;
    ModemStatusInfo   modem;
    uint16_t          effectiveSpeedKmhX10;

    // Modules & wheels
    UnitTelemetryState tractor;
    UnitTelemetryState trailer;
    WheelUiInfo        wheels[kMaxTotalWheels]; // [0..7] tractor axles 1..4 L/R; [8..15] trailer axles 1..4 L/R
    RehookPromptState  rehookPrompt;

    // Active top alarm
    uint8_t           highestSeverity;     // rules::AlertSeverity
    bool              alarmIsTrailer;
    uint8_t           alarmAxleNum;
    bool              alarmIsRight;
    char              alarmWheelCode[8];
    uint8_t           alarmReasonCode;
    uint16_t          alarmId;
    float             alarmTempC;
    float             alarmDeltaC;         // Against the partner wheel or the other axles, -1 = not measured
    float             alarmVibRmsMmS;
    bool              alarmTempValid;
    bool              redAcked;
    bool              alarmHeld;        // Only the cab holds this alarm, the module does not report it any more: a red
                                        // one that waits for the driver's "heard", or "check the bearing" after it

    // Buzzer command
    BuzzerPattern     buzzerPattern;
    uint32_t          buzzerTriggerSeq; // Increments on every new one-shot/re-triggered sound

    // Settings
    CabSettings       settings;
    uint32_t          uptimeSec;
    uint32_t          snapshotMs;
};

// The red alarms that wait for the driver's "heard", as flash keeps them while the screen has no power. All zeros: none.
struct SavedRedAlarms {
    static constexpr uint8_t kVersion   = 1U;
    static constexpr uint8_t kTempValid = 0x01U;
    static constexpr uint8_t kPartner   = 0x02U;

    struct Wheel {
        int16_t  tempDeciC;
        int16_t  deltaDeciC; // -10 = not measured
        uint16_t vibRmsX100;
        uint16_t alarmId;
        uint8_t  reason;
        uint8_t  vibReason;
        uint8_t  flags;
        uint8_t  reserved;
    };

    uint8_t  version;
    int8_t   shownWheel;  // The one on the screen
    uint16_t waitsMask;   // Wheels that wait for "heard"
    uint16_t dangerMask;  // ...and those of them that were still red by the last word of their module
    uint16_t reserved;
    uint32_t tractorId24; // The alarm belongs to the module, not to the place in the scheme
    uint32_t trailerId24;
    Wheel    wheels[kMaxTotalWheels];
};
static_assert(sizeof(SavedRedAlarms) == 208U, "The layout is stored in flash: change kVersion together with it");

// The modem task stamps GNSS with its own millis(), often a few ms after the caller took nowMs.
// A plain unsigned age would wrap around to 2^32 then, so updates up to 1 s "in the future"
// count as fresh while updates older than 10 s are rejected as stale.
inline bool gnssIsRecent(uint32_t nowMs, uint32_t updatedMs) {
    static constexpr uint32_t kMaxAgeMs = 10000U;
    static constexpr uint32_t kSkewMs   = 1000U;
    return nowMs + kSkewMs - updatedMs <= kMaxAgeMs + kSkewMs;
}

// Speed for the CAB packet and the records. A value no truck can reach is a broken or faked reading.
inline uint16_t gnssSpeedToX10(double kmh) {
    if (!(kmh >= 0.0 && kmh * 10.0 <= static_cast<double>(kMaxPlausibleSpeedX10))) return blelr2::kSpeedUnknown;
    return static_cast<uint16_t>(kmh * 10.0 + 0.5);
}

// Pure C++17 state machine for `cab_screen_v2` (zero Arduino/LVGL dependencies).
class CabState {
public:
    static constexpr size_t kPendingRecordCap = 16U;

    CabState();

    void init(uint32_t cabId24, uint32_t bootCount, const char* fwVersion = "3.0.0");

    // Provisioning / configuration setters
    void setFleetKeyStatus(bool isSet, const char* fp4 = nullptr);
    void setDemoMode(bool enabled);
    void setPairedTractor(uint32_t moduleId24, const char* assetId = nullptr);
    void setPairedTrailer(uint32_t moduleId24, const char* assetId = nullptr);
    void setTrailerAxleLayout(uint8_t totalAxles, uint8_t ax1, uint8_t ax2);
    void setSettings(const CabSettings& s);
    void setVibThresholds(float warnMmS, float critMmS);

    // Sensor / radio / modem inputs
    void onModulePacket(const blelr2::PacketHeaderV3& hdr,
                        const blelr2::ModulePayloadV3& body,
                        int8_t rssi,
                        uint32_t nowMs);
    void onGnssUpdate(const GnssTelemetry& gnss, uint32_t nowMs);
    void onModemStatus(const ModemStatusInfo& status);
    void onVbusSample(float vbusVolts, bool modemActive, uint32_t nowMs);

    // User controls (spec Section 7)
    void onKnobRotate(int8_t steps, uint32_t nowMs);
    void onKnobPress(uint32_t nowMs);
    void onKnobLongPress3s(uint32_t nowMs);
    void onButtonShort(uint32_t nowMs);
    void onButtonLong5s(uint32_t nowMs);

    // Periodic tick (call every ~50..100 ms or in deterministic simulation steps)
    void update(uint32_t nowMs);

    // Snapshot & outputs
    CabSnapshot snapshot() const;
    void fillSnapshot(CabSnapshot& out) const;
    bool isDemoMode() const { return demoMode_; }
    blelr2::CabPayloadV3 buildCabPayload(uint32_t nowMs) const;
    bool consumeImmediateCabTxRequest();
    bool consumeImmediateUploadRequest(); // A state record is waiting that should not wait for the minute
    bool popPendingRecord(IngestRecordBin& out);
    bool consumeSettingsDirty();
    bool consumePairingDirty();
    bool consumeSelftestRequest();

    // A red alarm that nobody has answered outlives a restart of the cab. Returns true when `out` has to go to flash:
    // at once when an alarm comes, calms down or is answered, once a minute when only its figures change.
    bool consumeRedAlarmsDirty(SavedRedAlarms& out, uint32_t nowMs);
    // After power-on, when the pairing is known. Alarms of modules that are not ours any more are dropped.
    void restoreRedAlarms(const SavedRedAlarms& saved);

    const PairingManager& pairing() const { return pairing_; }
    // UTC from fresh GNSS or the network, 0 when unknown
    uint32_t utcNow(uint32_t nowMs) const { return computeBestUtcSec(nowMs); }
    uint32_t pairedTractorId() const { return tractor_.moduleId24; }
    uint32_t pairedTrailerId() const { return trailer_.moduleId24; }
    const CabSettings& settings() const { return settings_; }

    // Helper: returns next traversable wheel index (skipping unsensed/non-existent wheels)
    int8_t nextTraversableWheel(int8_t currentIdx, int8_t dir) const;

private:
    void rebuildWheelGrid();
    void updateModuleSilence(UnitTelemetryState& u, bool isTrailer, uint32_t nowMs);
    void evaluateAlarmsAndBuzzer(uint32_t nowMs);
    void evaluateParkingAndBacklight(uint32_t nowMs);
    void evaluateTheme(uint32_t nowMs);
    void pushRecord(IngestRecType type, bool unbound, uint32_t nowMs,
                    const char* wheelCodeOverride = nullptr,
                    uint8_t reasonOverride = 0U,
                    uint16_t alarmIdOverride = 0U,
                    uint8_t severityOverride = rules::SEV_GREEN);
    uint16_t computeEffectiveSpeedX10(uint32_t nowMs) const;
    uint32_t computeBestUtcSec(uint32_t nowMs, uint16_t* outUtcMs = nullptr) const;
    bool anyPairedModuleMoving() const;
    void checkGnssAgainstWheels(uint32_t nowMs);
    static bool takeRecordToken(uint8_t& tokens, uint32_t& refillMs, uint8_t burst, uint32_t nowMs);
    bool refreshAssetName(UnitTelemetryState& u, bool isTrailer);
    bool firstRecordWaits(uint32_t nowMs) const;
    void makeRoomForRecord();
    bool wakeFromParkedIfNeeded(uint32_t nowMs);
    bool truckStands(uint32_t nowMs) const;
    void watchIgnition(bool wasOn, bool isOn, uint32_t nowMs);
    void watchLongRest(uint32_t nowMs);
    bool rehookMayAsk() const;
    void emitBuzzer(BuzzerPattern pat);
    uint8_t classifyVibLevel(float rmsMmS) const;

    // Preserved per-unit alarm & last valid wheel metrics so an active alarm survives
    // module silence (MOD_LINK_LOST) or open thermocouple until the driver confirms it.
    struct HeldAlarmInfo {
        bool     active;
        bool     isTrailer;
        uint8_t  severity;
        uint8_t  reasonCode;
        uint16_t alarmId;
        char     wheelCode[8];
        uint16_t redWheelMask; // Red by the module: now, or when it got lost
        float    wheelTempC[kMaxWheelsPerUnit];
        float    wheelDeltaC[kMaxWheelsPerUnit];
        float    wheelVibRms[kMaxWheelsPerUnit];
        bool     wheelTempValid[kMaxWheelsPerUnit];
        bool     partnerSeen[kMaxWheelsPerUnit]; // The partner wheel was measured during this alarm
        uint8_t  redReason[kMaxWheelsPerUnit]; // The last word of the module about this wheel while it was red
        uint16_t redAlarmId[kMaxWheelsPerUnit];
        uint8_t  vibReason[kMaxWheelsPerUnit]; // The last vibration reason since the wheel left green, 0 = none
    };
    void refreshHeldAlarm(const UnitTelemetryState& u, bool isTrailer, HeldAlarmInfo& held);
    void forgetRelearnedWheels(const UnitTelemetryState& u, bool isTrailer,
                               const blelr2::WheelCompactV2 before[4], const blelr2::WheelCompactV2 now[4]);
    void noteAlarmReasons(const UnitTelemetryState& u, int base, uint16_t redMask, uint16_t alarmMask,
                          HeldAlarmInfo& held);
    void holdRedAlarms(uint16_t unitMask, uint16_t redMask, uint16_t alarmMask, HeldAlarmInfo& held);
    void dropHeldAlarms(uint16_t wheels);
    uint16_t moduleRedMask() const { return heldTractor_.redWheelMask | heldTrailer_.redWheelMask; }
    void showWheelAlarm(int8_t wheelIdx, uint8_t severity);
    void closeRedAlarm();
    SavedRedAlarms collectRedAlarms() const;

    struct PreDemoBackup {
        bool     valid;
        uint32_t tractorId24;
        char     tractorAsset[8];
        uint32_t trailerId24;
        char     trailerAsset[8];
        uint8_t  trailerAxleTotal;
        uint8_t  trailerAxle1;
        uint8_t  trailerAxle2;
        bool     fleetKeySet;
        char     fleetKeyFp[5];
    };
    PreDemoBackup       preDemoBackup_;

    uint32_t            cabId24_;
    uint32_t            bootCount_;
    uint32_t            recSeq_;
    char                devId_[16];
    char                fwVersion_[16];
    bool                demoMode_;
    bool                fleetKeySet_;
    char                fleetKeyFp_[5];

    PairingManager      pairing_;
    CabSettings         settings_;
    float               vibWarnMmS_;
    float               vibCritMmS_;

    UnitTelemetryState  tractor_;
    UnitTelemetryState  trailer_;
    blelr2::WheelCompactV2 tractorRawWheels_[4];
    blelr2::WheelCompactV2 trailerRawWheels_[4];
    WheelUiInfo         wheels_[kMaxTotalWheels];

    GnssTelemetry       gnss_;
    bool                gnssDoubted_;      // GPS says standstill, the wheels say otherwise
    uint32_t            gnssDoubtSinceMs_;
    bool                gnssOverruled_;    // ...and it lasted long enough to believe the wheels
    ModemStatusInfo     modem_;
    float               vbusVolts_;
    bool                lowVbusWarn_;
    uint32_t            lowVbusSinceMs_;
    bool                modemOffLowVbus_;
    uint32_t            cutoffVbusSinceMs_;

    // Screen & UI navigation
    ScreenId            screen_;
    bool                isDayTheme_;
    bool                parkedScreenOff_;
    uint32_t            lowSpeedSinceMs_;
    bool                lowSpeedTracking_;
    bool                standing_;             // For the end of the trip: only driving ends it, no touch and no alarm
    uint32_t            standingSinceMs_;
    uint32_t            drivesSinceMs_;
    int8_t              selectedWheelIdx_;
    bool                selectionPinned_;
    uint32_t            selectionLastTouchMs_;
    bool                redBannerMode_;
    uint32_t            redBannerTouchMs_;
    uint8_t             menuCursor_;
    uint8_t             subMenuCursor_;
    bool                rehookChoiceYes_;
    uint32_t            selftestStartMs_;

    // Alarm & buzzer state
    uint8_t             highestSev_;
    bool                alarmIsTrailer_;
    uint8_t             alarmAxleNum_;
    bool                alarmIsRight_;
    char                alarmWheelCode_[8];
    uint8_t             alarmReasonCode_;
    uint16_t            alarmId_;
    float               alarmTempC_;
    float               alarmDeltaC_;
    float               alarmVibRmsMmS_;
    bool                alarmTempValid_;
    bool                alarmHeld_;

    bool                redActive_;
    bool                redAcked_;
    char                ackedRedWheel_[8];
    uint16_t            ackedRedAlarmId_;
    uint16_t            ackedRedMask_;         // Per-wheel live siren ack mask across wheels_[0..15]
    uint16_t            dismissedLostRedMask_; // Per-wheel confirmation mask for MOD_LINK_LOST held REDs
    uint16_t            heldRedMask_;          // Red until the driver's "heard", the module does not report it any more
    uint16_t            calmingMask_;          // "Heard", but the module still reports the wheel as yellow
    uint16_t            checkBearingMask_;     // "Check the bearing", what a red alarm about vibration leaves then
    uint16_t            restMask_;             // ...and those of them that were there when the truck stopped
    uint16_t            ignitionOffMask_;      // ...or when the ignition went off
    uint32_t            ignitionOffMs_;
    uint32_t            alarmsCheckedMs_;      // The newest time that the timers of the red alarm have seen
    int8_t              activeRedWheelIdx_;    // Wheel index currently displayed on SCR_RED_FULL
    int8_t              lastAlertedRedIdx_;    // Last wheel index that fired BUZ_RED_CONTINUOUS
    HeldAlarmInfo       heldTractor_;
    HeldAlarmInfo       heldTrailer_;
    bool                stoppedDuringRed_;
    uint32_t            redStopSinceMs_;
    uint32_t            lastRedReminderMs_;
    bool                yellowWasActive_;
    uint16_t            lastYellowAlarmId_;

    BuzzerPattern       buzzerPattern_;
    uint32_t            buzzerTriggerSeq_;

    // Immediate CAB TX & dirty flags
    bool                immediateCabTx_;
    bool                immediateUpload_;
    bool                settingsDirty_;
    bool                pairingDirty_;
    bool                selftestRequested_;
    SavedRedAlarms      savedRed_;             // What flash has
    uint32_t            savedRedMs_;
    uint32_t            lastStateRecordMs_;
    uint32_t            lastUpdateMs_;

    // Pending ingest records ring
    IngestRecordBin     pendingRecs_[kPendingRecordCap];
    size_t              pendingHead_;
    size_t              pendingCount_;

    // Deduplication table for concurrent foreign unbound alarm forwarding
    struct UnboundDedupeSlot {
        uint32_t senderId24;
        uint16_t alarmId;
        uint8_t  severity;
    };
    static constexpr size_t kUnboundDedupeCap = 16U;
    UnboundDedupeSlot   unboundDedupe_[kUnboundDedupeCap];
    size_t              unboundDedupeNext_;
    uint8_t             unboundTokens_;
    uint8_t             sensorTokens_;
    uint32_t            unboundRefillMs_;
    uint32_t            sensorRefillMs_;
};

// Safety gate for cab_screen_v2 HTTPS OTA: only permits update when parked,
// calm (no active YELLOW/RED alarm), healthy VBUS (>= 4.7 V), not in demo mode,
// and offered firmware semver is strictly newer than currentFw.
bool canStartOtaNow(const CabSnapshot& snap, const char* currentFw, const OtaOffer& offer);

} // namespace cab
} // namespace techbit
