#pragma once

#include <cstdint>
#include "RuleConfig.h"
#include "can_protocol_v2.h"
#include "esp_now_protocol.h"
#include "techbit_config.h"

namespace techbit {
namespace rules {

enum AlertSeverity : uint8_t {
    SEV_GREEN  = 0,
    SEV_SHADOW = 1, // Recorded in cloud Black Box, NOT shown on cab driver LED
    SEV_YELLOW = 2, // Pre-warning (> 60s sustained or ΔT > 18°C), shows wheel code
    SEV_RED    = 3  // Critical hazard -> Red LED + wheel code + cab buzzer
};

enum WheelSlot : uint8_t {
    SLOT_UNASSIGNED = 0,
    SLOT_TRACTOR_A1 = 1, // Codes: T1-L / T1-R
    SLOT_TRACTOR_A2 = 2, // Codes: T2-L / T2-R
    SLOT_TRAILER_A1 = 3, // Codes: P1-L / P1-R
    SLOT_TRAILER_A2 = 4, // Codes: P2-L / P2-R
    SLOT_TRAILER_A3 = 5  // Codes: P3-L / P3-R
};

// Which wheel(s) of its axle a node measures.
// SIDE_BOTH  : classic axle node with a left and a right sensor channel.
// SIDE_LEFT / SIDE_RIGHT : single-sensor node (one piezo + one SHT40, reported on its "left" channel)
//   mounted at that wheel. A LEFT and a RIGHT node mapped to the same slot are evaluated together
//   as one axle, so the L-vs-R rules (temperature delta, vibration ratio) work across two modules.
enum WheelSide : uint8_t {
    SIDE_BOTH  = 0,
    SIDE_LEFT  = 1,
    SIDE_RIGHT = 2
};

inline void formatWheelCode(WheelSlot slot, bool isRightWheel, char out[8]) {
    const char side = isRightWheel ? 'R' : 'L';
    switch (slot) {
        case SLOT_TRACTOR_A1: std::snprintf(out, 8, "T1-%c", side); break;
        case SLOT_TRACTOR_A2: std::snprintf(out, 8, "T2-%c", side); break;
        case SLOT_TRAILER_A1: std::snprintf(out, 8, "P1-%c", side); break;
        case SLOT_TRAILER_A2: std::snprintf(out, 8, "P2-%c", side); break;
        case SLOT_TRAILER_A3: std::snprintf(out, 8, "P3-%c", side); break;
        default:              std::snprintf(out, 8, "U-%c", side); break;
    }
}

// Per-wheel online Welford Auto-Baseline (learns each vehicle's own healthy noise norm,
// solving the Crossover [Hyundai Santa Fe] vs 40t Truck Domain Shift problem!)
struct WheelBaseline {
    uint32_t samples;
    float    meanRms;
    float    m2Rms;
    float    stdRms;
    float    lastZScore;
    bool     ready;

    // Is this sensor feeling the road at all? (added after the first recorded drives, 2026-12-06:
    // the norm had been learned while parked, and one sensor never reacted to the road)
    float    idleFloor;      // Level the sensor shows when the wheel is not rolling (adapts by itself)
    bool     floorInit;
    bool     moving;         // This second is clearly above the idle floor
    float    winMin;         // Lowest / highest RMS in the current activity window
    float    winMax;
    uint8_t  silentWindows;  // Consecutive windows without any reaction while the partner swung
    bool     silent;         // Sensor is not coupled to the wheel: its channel cannot be trusted
    bool     silentReported;
};

struct TrackedAxleNode {
    bool              used;
    bool              online;
    bool              fromTrailer;
    uint32_t          lastRxMs;
    uint32_t          uptimeSec;
    WheelSlot         slot;
    WheelSide         side;      // SIDE_BOTH unless mapped as a single-wheel node
    bool              pairedNow; // Single-wheel node currently evaluated together with its axle partner
    can2::AxleTelemetry telemetry;

    // Online Auto-Baseline per wheel (L & R)
    WheelBaseline     baseLeft;
    WheelBaseline     baseRight;

    // Sustained rule accumulation
    uint32_t          yellowAccumMs;
    uint32_t          redAccumMs;
    bool              yellowLatched;
    bool              redLatched;
    bool              thermalAlarmLatched; // Latched from temperature -> held if hot thermocouple opens
    bool              thermalDeltaLatched; // Latched from L-vs-R ΔT -> held if either axle thermocouple opens
    uint32_t          redLatchOrder;       // Monotonic order so newly latched RED wheel wins wheelCode
    bool              shadowTriggered;
    bool              rightIsHotSide;
    char              lastReason[32];
    uint32_t          activityWindowMs; // Time accumulated in the current activity window
    float             lastRoadRange;    // How strongly the road shook the axle in the window before it

    // An alarm goes out only after a stretch of calm, never the second its condition drops
    uint32_t          redCalmMs;
    uint32_t          yellowCalmMs;
    bool              vibAlarmLatched;     // Latched from vibration -> calm is only evidence while the wheel rolls
    bool              thermalOddLatched;   // Latched because this wheel or axle is hotter than the others (not even heat)
    bool              thermalAxleLatched;  // Latched from axle-vs-axle only
    bool              thermalAllLatched;   // Latched from even heat across all wheels (ALL_WHEELS_HOT)
    bool              mayAcknowledge;      // Readings are calm again: only the clear-out time keeps the alarm up
    uint32_t          evenHotMs;           // How long every wheel has been evenly above tempCritC
};

// What a wheel has learned about its own healthy vibration, in the form that survives a power cut.
struct SavedWheelNorm {
    float    meanRms;
    float    m2Rms;
    float    idleFloor;
    uint32_t samples;
};

struct SavedAxleNorm {
    SavedWheelNorm wheel[2]; // left, right
};

struct BurstTriggerEvent {
    bool          triggered;
    AlertSeverity severity;
    uint32_t      triggerNodeId;
    char          wheelCode[8];
    char          reason[32];
};

struct CabinIndicatorState {
    AlertSeverity driverSeverity;       // NEVER equals SEV_SHADOW; held SEV_GREEN when silentPilotMode is ON
    char          wheelCode[8];         // e.g. "T1-R", "P2-L", or "OK"
    bool          buzzerOn;
    uint8_t       activeNodeCount;
    uint8_t       offlineNodeCount;
    AlertSeverity detectedSeverity;     // Underlying rule severity even when silentPilotMode holds driverSeverity GREEN
    char          detectedWheelCode[8]; // Underlying stressed wheel code for SD CSV logging in Silent Pilot mode
    bool          alarmsMuted;          // Set by cab_unit_v2: a module records alarms but does not raise them
};

// Domain-Invariant Rule & Auto-Baseline Evaluator (C++17, zero heap allocation).
class RuleEngine {
public:
    RuleEngine();

    void init();
    void resetBaselines();
    void setAssetIds(const char* tractorId, const char* trailerId);
    const char* tractorId() const { return tractorId_; }
    const char* trailerId() const { return trailerId_; }

    RuleConfig& config() { return cfg_; }
    const RuleConfig& config() const { return cfg_; }

    bool assignNodeSlot(uint32_t nodeId, WheelSlot slot, WheelSide side = SIDE_BOTH);
    // Maps a node to `slot` + `side` while evicting any conflicting occupant on the same slot
    // (a slot holds either one SIDE_BOTH node, or one SIDE_LEFT plus one SIDE_RIGHT node).
    bool mapNodeSlotExclusive(uint32_t nodeId, WheelSlot slot, WheelSide side = SIDE_BOTH);

    void onAxleTelemetry(const can2::AxleTelemetry& t, bool fromTrailer, uint32_t nowMs);
    void onNodeHeartbeat(const can2::NodeHeartbeat& hb, bool fromTrailer, uint32_t nowMs);
    void onTrailerEspNowPacket(const espnow2::TrailerTelemetryPacket& pkt, uint32_t nowMs);

    // Road speed from the cab. A known speed proves that the wheel rolls; a known standstill only
    // counts while vibration agrees, because GPS can be faked.
    void setVehicleSpeed(bool known, float kmh);

    // Learned norm of a tracked node (two-channel v1.1/v2 or single-channel v1 L/R), to be kept in NVS.
    // Export fails until something is learned; import rejects invalid values and leaves learning fresh.
    bool exportNorm(uint32_t nodeId, SavedAxleNorm& out) const;
    bool importNorm(uint32_t nodeId, const SavedAxleNorm& in);

    BurstTriggerEvent update(uint32_t nowMs);
    // Clears latched alarms that nothing confirms any more: the node went offline, the thermocouple
    // opened, or the readings are calm again and the alarm is only waiting out its calm time.
    bool acknowledgeHeldAlarms();

    const CabinIndicatorState& indicator() const { return indicator_; }
    uint8_t collectSummaries(can2::AxleTelemetry* outArr, uint8_t maxCount) const;
    const TrackedAxleNode* nodes() const { return nodes_; }

private:
    int  findOrCreateNode(uint32_t nodeId);
    int  findAxlePartner(int leftIdx) const;
    can2::AxleTelemetry axleView(int primaryIdx, int partnerIdx) const;
    void updateWheelBaseline(WheelBaseline& b, float rms, bool allowLearn, bool bothWheelsRose);
    void updateWheelActivity(WheelBaseline& b, float rms) const;

    RuleConfig          cfg_;
    char                tractorId_[16];
    char                trailerId_[16];
    TrackedAxleNode     nodes_[kMaxTrackedNodes];
    CabinIndicatorState indicator_;
    uint32_t            lastUpdateMs_;
    bool                hasLastUpdate_;
    uint32_t            nextRedOrder_;
    bool                speedKnown_;
    float               speedKmh_;
};

// Parses Web Bluetooth installer command:
//   MAP:[C3_]<HEX_NODE_ID>=<SLOT_1..5>[[:| ]<L|R|B>]
// Examples: "MAP:998877=1", "MAP:998877=1L", "MAP:C3_998877=2:R", "MAP:998877=4 L"
bool parseBleMapCommand(const char* cmd, uint32_t& nodeIdOut, WheelSlot& slotOut, WheelSide& sideOut);

} // namespace rules
} // namespace techbit
