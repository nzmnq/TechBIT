#include "RuleEngine.h"

#include <algorithm>
#include <cmath>
#include <cstring>

namespace techbit {
namespace rules {

namespace {

// A single-sensor module reports its sensor on the left channel and marks the right one as a copy
// via FLAG_RIGHT_MIRROR. A broken right thermocouple on a 2-channel axle sets FLAG_RIGHT_OPEN
// without FLAG_RIGHT_MIRROR so bearing and L-vs-R vibration rules remain active.
bool rightChannelIsCopy(uint8_t flags) {
    return (flags & can2::FLAG_RIGHT_MIRROR) != 0U;
}

bool tempChannelOpen(uint8_t flags, bool rightSide) {
    const uint8_t openBit = rightSide ? can2::FLAG_RIGHT_OPEN : can2::FLAG_LEFT_OPEN;
    const uint8_t okBit   = rightSide ? can2::FLAG_RIGHT_OK   : can2::FLAG_LEFT_OK;
    return (flags & openBit) != 0U && (flags & okBit) == 0U;
}

float windowRange(const WheelBaseline& b) {
    return (b.winMin > 0.02f) ? (b.winMax / b.winMin) : 1.0f;
}

// How strongly the road shook a whole axle. One loud wheel can be a fault of its own, so both must have
// felt it. A sensor already known to be silent is not asked.
float axleRoadRange(const WheelBaseline& left, const WheelBaseline& right) {
    const float l = left.silent ? 0.0f : windowRange(left);
    const float r = right.silent ? 0.0f : windowRange(right);
    return (left.silent || right.silent) ? std::max(l, r) : std::min(l, r);
}

// "roadRange" is what the road did meanwhile, as told by the partner wheel or by another axle
void judgeSilent(WheelBaseline& own, float roadRange) {
    if (windowRange(own) > kSilentOwnRangeMax) {
        own.silentWindows = 0U;                         // The sensor reacted: it is alive
    } else if (roadRange >= kSilentPartnerRangeMin) {
        if (own.silentWindows < 250U) ++own.silentWindows;
    }                                                   // Everything is quiet: no evidence either way
    own.silent = (own.silentWindows >= kSilentWindowsToFlag);
    if (!own.silent) own.silentReported = false;
}

void restartWindow(WheelBaseline& b) {
    b.winMin = 0.0f;
    b.winMax = 0.0f;
}

void clearAlarmState(TrackedAxleNode& n) {
    n.yellowAccumMs       = 0U;
    n.redAccumMs          = 0U;
    n.yellowLatched       = false;
    n.redLatched          = false;
    n.thermalAlarmLatched = false;
    n.thermalDeltaLatched = false;
    n.thermalOddLatched   = false;
    n.thermalAxleLatched  = false;
    n.thermalAllLatched   = false;
    n.vibAlarmLatched     = false;
    n.mayAcknowledge      = false;
    n.redLatchOrder       = 0U;
    n.redCalmMs           = 0U;
    n.yellowCalmMs        = 0U;
}

// The hotter the brakes run, the larger the difference between healthy wheels: left and right brakes
// never share the work exactly. "coolC" is the cooler side of the comparison.
float allowedGap(float baseC, float coolC) {
    return baseC + kTempGapGrowth * std::max(0.0f, coolC - kTempGapGrowthStartC);
}

// Temperatures of one axle and what they can be compared with
struct ThermalInput {
    float maxC;
    bool  hasPair;      // Both wheels of the axle are measured
    float pairGapC;
    float pairCoolC;
    bool  hasOtherAxle; // Another axle of the same vehicle is measured
    float axleGapC;     // This axle above the others, may be negative
    float otherAxleC;
};

struct ThermalVerdict {
    bool pairWarn, pairCrit;   // One wheel stands out from its partner
    bool axleWarn, axleCrit;   // The whole axle stands out from the others
    bool aloneWarn, aloneCrit; // Nothing to compare with: plain limits
    bool evenWarn, evenCrit;   // Everything is evenly hot
    bool odd() const { return pairWarn || pairCrit || axleWarn || axleCrit || aloneWarn || aloneCrit; }
    bool warn() const { return pairWarn || axleWarn || aloneWarn || evenWarn; }
    bool crit() const { return pairCrit || axleCrit || aloneCrit || evenCrit; }
};

// "factor" 1.0 raises an alarm, kTempHoldFactor keeps one that is already up.
ThermalVerdict judgeThermal(const RuleConfig& cfg, const ThermalInput& in, bool compare, float factor) {
    ThermalVerdict v{};
    const bool overCrit = in.maxC >= factor * cfg.tempCritC;
    if (in.hasPair) {
        v.pairWarn = in.pairGapC >= factor * allowedGap(cfg.axleTempDeltaWarnC, in.pairCoolC);
        v.pairCrit = in.pairGapC >= factor * allowedGap(cfg.axleTempDeltaCritC, in.pairCoolC) ||
                     (overCrit && v.pairWarn);
    }
    if (in.hasOtherAxle) {
        v.axleWarn = in.axleGapC >= factor * allowedGap(cfg.crossAxleDeltaWarnC, in.otherAxleC);
        v.axleCrit = overCrit && in.axleGapC >= factor * allowedGap(cfg.crossAxleDeltaCritC, in.otherAxleC);
    }
    if (compare && (in.hasPair || in.hasOtherAxle)) {
        v.evenWarn = in.maxC >= factor * std::max(cfg.evenHeatWarnC, cfg.tempWarnC);
        v.evenCrit = in.maxC >= factor * std::max(cfg.evenHeatCritC, cfg.tempCritC);
    } else {
        v.aloneWarn = in.maxC >= factor * cfg.tempWarnC;
        v.aloneCrit = overCrit;
    }
    return v;
}

} // namespace

RuleEngine::RuleEngine()
    : lastUpdateMs_(0), hasLastUpdate_(false), nextRedOrder_(0), speedKnown_(false), speedKmh_(0.0f) {
    init();
}

void RuleEngine::init() {
    cfg_ = RuleConfig{};
    std::snprintf(tractorId_, sizeof(tractorId_), "TR_001");
    trailerId_[0] = '\0';
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        nodes_[i] = TrackedAxleNode{};
    }
    indicator_ = CabinIndicatorState{};
    indicator_.driverSeverity   = SEV_GREEN;
    indicator_.detectedSeverity = SEV_GREEN;
    std::snprintf(indicator_.wheelCode, sizeof(indicator_.wheelCode), "OK");
    std::snprintf(indicator_.detectedWheelCode, sizeof(indicator_.detectedWheelCode), "OK");
    lastUpdateMs_  = 0;
    hasLastUpdate_ = false;
    nextRedOrder_  = 0;
    speedKnown_   = false;
    speedKmh_     = 0.0f;
}

void RuleEngine::resetBaselines() {
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        std::memset(&nodes_[i].baseLeft, 0, sizeof(WheelBaseline));
        std::memset(&nodes_[i].baseRight, 0, sizeof(WheelBaseline));
        clearAlarmState(nodes_[i]);
        nodes_[i].shadowTriggered  = false;
        nodes_[i].activityWindowMs = 0U;
        nodes_[i].lastRoadRange    = 0.0f;
        nodes_[i].evenHotMs        = 0U;
    }
}

void RuleEngine::setVehicleSpeed(bool known, float kmh) {
    speedKnown_ = known && std::isfinite(kmh) && kmh >= 0.0f;
    speedKmh_   = speedKnown_ ? kmh : 0.0f;
}

bool RuleEngine::exportNorm(uint32_t nodeId, SavedAxleNorm& out) const {
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const TrackedAxleNode& n = nodes_[i];
        if (!n.used || n.telemetry.nodeId != nodeId) continue;
        const WheelBaseline* b[2] = {&n.baseLeft, &n.baseRight};
        for (int w = 0; w < 2; ++w) {
            out.wheel[w] = SavedWheelNorm{b[w]->meanRms, b[w]->m2Rms, b[w]->idleFloor, b[w]->samples};
        }
        return n.baseLeft.samples > 0U || n.baseRight.samples > 0U;
    }
    return false;
}

bool RuleEngine::importNorm(uint32_t nodeId, const SavedAxleNorm& in) {
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        TrackedAxleNode& n = nodes_[i];
        if (!n.used || n.telemetry.nodeId != nodeId) continue;
        for (const SavedWheelNorm& w : in.wheel) {
            const bool sane = std::isfinite(w.meanRms) && std::isfinite(w.m2Rms) && std::isfinite(w.idleFloor) &&
                              w.meanRms >= 0.0f && w.meanRms < 100.0f && w.m2Rms >= 0.0f &&
                              w.idleFloor >= 0.0f && w.idleFloor < 100.0f && w.samples <= kBaselineMatureSamples &&
                              (w.samples == 0U || w.meanRms >= kBaselineMinSampleRmsMmS);
            if (!sane) return false;
        }
        WheelBaseline* b[2] = {&n.baseLeft, &n.baseRight};
        for (int w = 0; w < 2; ++w) {
            const SavedWheelNorm& src = in.wheel[w];
            *b[w]           = WheelBaseline{};
            b[w]->samples   = src.samples;
            b[w]->meanRms   = src.meanRms;
            b[w]->m2Rms     = src.m2Rms;
            b[w]->stdRms    = (src.samples >= 2U) ? std::sqrt(src.m2Rms / static_cast<float>(src.samples - 1U)) : 0.0f;
            b[w]->ready     = src.samples >= cfg_.baselineMinSamples;
            b[w]->idleFloor = src.idleFloor;
            b[w]->floorInit = src.idleFloor > 0.0f;
        }
        return true;
    }
    return false;
}

void RuleEngine::setAssetIds(const char* tractorId, const char* trailerId) {
    if (tractorId && tractorId != tractorId_ && tractorId[0] != '\0') {
        std::snprintf(tractorId_, sizeof(tractorId_), "%s", tractorId);
    }
    if (trailerId && trailerId != trailerId_) {
        std::snprintf(trailerId_, sizeof(trailerId_), "%s", trailerId);
    }
}

int RuleEngine::findOrCreateNode(uint32_t nodeId) {
    int freeIdx = -1;
    for (int i = 0; i < static_cast<int>(kMaxTrackedNodes); ++i) {
        if (nodes_[i].used && nodes_[i].telemetry.nodeId == nodeId) {
            return i;
        }
        if (!nodes_[i].used && freeIdx < 0) {
            freeIdx = i;
        }
    }
    if (freeIdx >= 0) {
        nodes_[freeIdx]                  = TrackedAxleNode{};
        nodes_[freeIdx].used             = true;
        nodes_[freeIdx].telemetry        = can2::AxleTelemetry{};
        nodes_[freeIdx].telemetry.nodeId = nodeId;
    }
    return freeIdx;
}

bool RuleEngine::assignNodeSlot(uint32_t nodeId, WheelSlot slot, WheelSide side) {
    const int idx = findOrCreateNode(nodeId);
    if (idx < 0) return false;
    nodes_[idx].slot = slot;
    nodes_[idx].side = (slot == SLOT_UNASSIGNED) ? SIDE_BOTH : side;
    return true;
}

bool RuleEngine::mapNodeSlotExclusive(uint32_t nodeId, WheelSlot slot, WheelSide side) {
    if (nodeId == 0U) return false;
    // Verify the node already exists or a free table entry is available BEFORE evicting occupants
    bool canFit = false;
    for (int i = 0; i < kMaxTrackedNodes; ++i) {
        if (!nodes_[i].used || nodes_[i].telemetry.nodeId == nodeId) {
            canFit = true;
            break;
        }
    }
    if (!canFit) return false;

    if (slot != SLOT_UNASSIGNED) {
        for (int i = 0; i < kMaxTrackedNodes; ++i) {
            if (!nodes_[i].used || nodes_[i].telemetry.nodeId == nodeId || nodes_[i].slot != slot) {
                continue;
            }
            if (side == SIDE_BOTH || nodes_[i].side == SIDE_BOTH || nodes_[i].side == side) {
                nodes_[i].slot = SLOT_UNASSIGNED;
                nodes_[i].side = SIDE_BOTH;
            }
        }
    }
    return assignNodeSlot(nodeId, slot, side);
}

bool parseBleMapCommand(const char* cmd, uint32_t& nodeIdOut, WheelSlot& slotOut, WheelSide& sideOut) {
    nodeIdOut = 0U;
    slotOut   = SLOT_UNASSIGNED;
    sideOut   = SIDE_BOTH;
    if (!cmd || std::strncmp(cmd, "MAP:", 4) != 0) return false;

    const char* p = cmd + 4;
    if (std::strncmp(p, "C3_", 3) == 0 || std::strncmp(p, "c3_", 3) == 0) {
        p += 3;
    }

    uint32_t nid = 0U;
    int hexDigits = 0;
    while (*p != '\0' && *p != '=') {
        uint32_t v = 0U;
        if (*p >= '0' && *p <= '9') v = static_cast<uint32_t>(*p - '0');
        else if (*p >= 'a' && *p <= 'f') v = static_cast<uint32_t>(*p - 'a' + 10);
        else if (*p >= 'A' && *p <= 'F') v = static_cast<uint32_t>(*p - 'A' + 10);
        else return false;
        if (++hexDigits > 6) return false;
        nid = (nid << 4) | v;
        ++p;
    }
    if (hexDigits == 0 || nid == 0U || *p != '=') return false;
    ++p;

    if (*p < '1' || *p > '5') return false;
    const WheelSlot slot = static_cast<WheelSlot>(*p - '0');
    ++p;

    while (*p == ':' || *p == ' ' || *p == '\t') ++p;

    WheelSide side = SIDE_BOTH;
    if (*p != '\0' && *p != '\r' && *p != '\n') {
        if (*p == 'L' || *p == 'l') {
            side = SIDE_LEFT;
            ++p;
        } else if (*p == 'R' || *p == 'r') {
            side = SIDE_RIGHT;
            ++p;
        } else if (*p == 'B' || *p == 'b') {
            side = SIDE_BOTH;
            ++p;
        } else {
            return false;
        }
    }

    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
    if (*p != '\0') return false;

    nodeIdOut = nid;
    slotOut   = slot;
    sideOut   = side;
    return true;
}

// Online SIDE_RIGHT node sharing the slot of the given SIDE_LEFT node, or -1.
int RuleEngine::findAxlePartner(int leftIdx) const {
    const TrackedAxleNode& l = nodes_[leftIdx];
    if (l.side != SIDE_LEFT || l.slot == SLOT_UNASSIGNED) return -1;
    for (int j = 0; j < static_cast<int>(kMaxTrackedNodes); ++j) {
        const TrackedAxleNode& r = nodes_[j];
        if (j != leftIdx && r.used && r.online && r.side == SIDE_RIGHT &&
            r.slot == l.slot && r.fromTrailer == l.fromTrailer) {
            return j;
        }
    }
    return -1;
}

// Telemetry of one axle as the rules see it. For a LEFT + RIGHT pair of single-sensor nodes the
// right-hand fields come from the partner's own sensor, which every single-sensor node reports on
// its "left" channel (its right channel is only a mirror).
can2::AxleTelemetry RuleEngine::axleView(int primaryIdx, int partnerIdx) const {
    can2::AxleTelemetry v = nodes_[primaryIdx].telemetry;
    if (partnerIdx >= 0) {
        const can2::AxleTelemetry& r = nodes_[partnerIdx].telemetry;
        v.tempRightC     = r.tempLeftC;
        v.vibRmsRight    = r.vibRmsLeft;
        v.vibPeakRight   = r.vibPeakLeft;
        v.crestRight     = r.crestLeft;
        v.domFreqRightHz = r.domFreqLeftHz;
        v.kurtosisRight  = r.kurtosisLeft;
        v.hfEnergyRight  = r.hfEnergyLeft;
        v.tonalityRight  = r.tonalityLeft;
        v.bandLowRight   = r.bandLowLeft;
        // Merge partner's left-channel sensor flags into the combined axle's right-channel flags
        // and clear FLAG_RIGHT_MIRROR because the right wheel is now measured by the partner.
        uint8_t flags = static_cast<uint8_t>(
            v.statusFlags & ~(can2::FLAG_RIGHT_OK | can2::FLAG_RIGHT_OPEN |
                              can2::FLAG_RIGHT_CLIP | can2::FLAG_RIGHT_MIRROR));
        if (r.statusFlags & can2::FLAG_LEFT_OK)   flags |= can2::FLAG_RIGHT_OK;
        if (r.statusFlags & can2::FLAG_LEFT_OPEN) flags |= can2::FLAG_RIGHT_OPEN;
        if (r.statusFlags & can2::FLAG_LEFT_CLIP) flags |= can2::FLAG_RIGHT_CLIP;
        v.statusFlags = flags;
    }
    return v;
}

void RuleEngine::onAxleTelemetry(const can2::AxleTelemetry& t, bool fromTrailer, uint32_t nowMs) {
    const int idx = findOrCreateNode(t.nodeId);
    if (idx < 0) return;
    TrackedAxleNode& n = nodes_[idx];
    n.telemetry   = t;
    n.fromTrailer = fromTrailer;
    n.online      = true;
    n.lastRxMs    = nowMs;
    // Unmapped nodes stay SLOT_UNASSIGNED ("UNMAPPED") until explicitly bound via `map`,
    // Bluetooth `MAP:`, NVS restore, or `assignModuleAxleSlots()` on main_module_v2.
}

void RuleEngine::onNodeHeartbeat(const can2::NodeHeartbeat& hb, bool fromTrailer, uint32_t nowMs) {
    const int idx = findOrCreateNode(hb.nodeId);
    if (idx < 0) return;
    nodes_[idx].online      = true;
    nodes_[idx].fromTrailer = fromTrailer;
    nodes_[idx].lastRxMs    = nowMs;
    nodes_[idx].uptimeSec   = hb.uptimeSec;
}

void RuleEngine::onTrailerEspNowPacket(const espnow2::TrailerTelemetryPacket& pkt, uint32_t nowMs) {
    if (pkt.trailerId[0] != '\0') {
        std::snprintf(trailerId_, sizeof(trailerId_), "%s", pkt.trailerId);
    }
    const uint8_t n = (pkt.nodeCount <= espnow2::kMaxNodesPerBridgePacket)
                          ? pkt.nodeCount
                          : espnow2::kMaxNodesPerBridgePacket;
    for (uint8_t i = 0; i < n; ++i) {
        can2::AxleTelemetry t = espnow2::fromCompactRecord(pkt.nodes[i]);
        onAxleTelemetry(t, true, nowMs);
    }
}

uint8_t RuleEngine::collectSummaries(can2::AxleTelemetry* outArr, uint8_t maxCount) const {
    if (!outArr || maxCount == 0) return 0;
    uint8_t n = 0;
    for (uint8_t i = 0; i < kMaxTrackedNodes && n < maxCount; ++i) {
        if (nodes_[i].used && nodes_[i].online) {
            outArr[n++] = nodes_[i].telemetry;
        }
    }
    return n;
}

// Tracks the level the sensor shows at rest and tells whether the wheel is rolling right now.
// The floor follows drops quickly (every stop refreshes it) and creeps up very slowly, so a long
// uninterrupted drive only makes the gate stricter, never looser.
void RuleEngine::updateWheelActivity(WheelBaseline& b, float rms) const {
    if (!b.floorInit) {
        b.idleFloor = rms;
        b.floorInit = true;
    } else if (rms < b.idleFloor) {
        b.idleFloor += (rms - b.idleFloor) * 0.25f;
    } else {
        b.idleFloor += (rms - b.idleFloor) * 0.0002f;
    }
    const float margin = (cfg_.vehicleClass == VEHICLE_CROSSOVER) ? kMotionMarginCrossMmS : kMotionMarginTruckMmS;
    // A module that starts up on the motorway has never seen its idle floor, so a GPS speed is enough
    // to call the wheel rolling. The opposite is not: GPS is easy to fake, and "0 km/h" would switch the
    // bearing rules off. A standstill counts only while vibration agrees with it. The running engine of
    // a parked tractor shakes the wheel too, but stays well below what the wheel learned on the road.
    const bool shakes = rms >= std::max(b.idleFloor * kMotionRatio, b.idleFloor + margin);
    if (!speedKnown_) {
        b.moving = shakes;
    } else {
        b.moving = speedKmh_ >= kMovingSpeedKmh ||
                   (shakes && (!b.ready || rms >= kRollingNormShare * b.meanRms));
    }

    if (b.winMax <= 0.0f) {
        b.winMin = rms;
        b.winMax = rms;
    } else {
        b.winMin = std::min(b.winMin, rms);
        b.winMax = std::max(b.winMax, rms);
    }
}

void RuleEngine::updateWheelBaseline(WheelBaseline& b, float rms, bool allowLearn, bool bothWheelsRose) {
    const float stdFloor = (cfg_.vehicleClass == VEHICLE_CROSSOVER)
                               ? kCrossoverBaselineStdFloor
                               : kTruckBaselineStdFloor;

    if (b.ready) {
        const float denom = std::max(b.stdRms, stdFloor);
        b.lastZScore = (rms - b.meanRms) / denom;
    } else {
        b.lastZScore = 0.0f;
    }

    // A mature norm stays as it is. It used to follow the readings with a time constant of ~8 minutes,
    // so a bearing that wears out over weeks simply became the new norm. Tyres and seasons change both
    // wheels alike, and the drift rules also need a difference between the wheels. After a repair the
    // norm is learned again with `relearn`.
    if (!cfg_.autoBaselineEnabled || !allowLearn || rms < kBaselineMinSampleRmsMmS ||
        b.samples >= kBaselineMatureSamples) {
        return;
    }

    // Freeze baseline learning if this wheel alone deviates sharply from its learned norm, so a
    // progressive bearing failure never corrupts the healthy baseline. When both wheels got louder
    // together it is the road or a higher speed, and the norm has to learn that too.
    if (b.ready && !bothWheelsRose && b.lastZScore >= (cfg_.zScoreWarn * kBaselineFreezeZFactor)) {
        return;
    }

    ++b.samples;
    const float delta  = rms - b.meanRms;
    b.meanRms         += delta / static_cast<float>(b.samples);
    const float delta2 = rms - b.meanRms;
    b.m2Rms           += delta * delta2;
    if (b.samples >= 2U) {
        b.stdRms = std::sqrt(b.m2Rms / static_cast<float>(b.samples - 1U));
    }

    if (b.samples >= cfg_.baselineMinSamples) {
        b.ready = true;
        const float denom = std::max(b.stdRms, stdFloor);
        b.lastZScore = (rms - b.meanRms) / denom;
    }
}

BurstTriggerEvent RuleEngine::update(uint32_t nowMs) {
    BurstTriggerEvent evt{};
    evt.triggered = false;

    uint32_t dtMs = 1000U;
    if (hasLastUpdate_) {
        const uint32_t rawDt = nowMs - lastUpdateMs_; // unsigned wraparound-safe across 49.7-day rollover
        dtMs = (rawDt > 0x80000000U) ? 1000U : rawDt;
    }
    if (dtMs > 5000U) dtMs = 5000U;
    lastUpdateMs_  = nowMs;
    hasLastUpdate_ = true;

    // 1. Refresh online state
    uint8_t onlineCount = 0;
    uint8_t offlineCount = 0;

    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        TrackedAxleNode& n = nodes_[i];
        if (!n.used) continue;

        n.online    = ((nowMs - n.lastRxMs) <= kNodeOfflineTimeoutMs);
        n.pairedNow = false;
        if (n.online) {
            ++onlineCount;
        } else {
            ++offlineCount;
        }
    }

    // 1b. Build the evaluation units ("axles"). Normally one online node is one axle. A SIDE_LEFT
    // node with an online SIDE_RIGHT partner on the same slot forms ONE axle together with it, and
    // the partner is not evaluated on its own. Everything below works on these axles, so a pair of
    // single-sensor modules behaves exactly like one two-channel axle node.
    int8_t  unitPrimary[kMaxTrackedNodes];
    int8_t  unitPartner[kMaxTrackedNodes];
    uint8_t unitCount = 0;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (!nodes_[i].used || !nodes_[i].online) continue;
        const int partnerIdx = findAxlePartner(i);
        if (partnerIdx >= 0 && !nodes_[partnerIdx].pairedNow) {
            nodes_[i].pairedNow          = true;
            nodes_[partnerIdx].pairedNow = true;
            unitPrimary[unitCount] = static_cast<int8_t>(i);
            unitPartner[unitCount] = static_cast<int8_t>(partnerIdx);
            ++unitCount;
        }
    }
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const TrackedAxleNode& n = nodes_[i];
        if (!n.used || !n.online || n.pairedNow) continue;
        unitPrimary[unitCount] = static_cast<int8_t>(i);
        unitPartner[unitCount] = -1;
        ++unitCount;
    }

    // 1c. Does each sensor feel the road? The partner wheel is the first witness. When both sensors of an
    // axle are cut, neither can speak for the other, so the other axles are asked too. All axles answer
    // before any window restarts.
    bool  unitMeasured[kMaxTrackedNodes]  = {}; // Both wheels have a sensor of their own
    bool  unitSilent[kMaxTrackedNodes]    = {}; // ...and neither of them feels the road
    float unitRoadRange[kMaxTrackedNodes] = {}; // 0 = cannot tell
    auto rightBase = [&](uint8_t u) -> WheelBaseline& {
        return (unitPartner[u] >= 0) ? nodes_[unitPartner[u]].baseLeft : nodes_[unitPrimary[u]].baseRight;
    };
    for (uint8_t u = 0; u < unitCount; ++u) {
        TrackedAxleNode& n = nodes_[unitPrimary[u]];
        const can2::AxleTelemetry t = axleView(unitPrimary[u], unitPartner[u]);
        unitMeasured[u] = (unitPartner[u] >= 0) || (n.side == SIDE_BOTH && !rightChannelIsCopy(t.statusFlags));
        updateWheelActivity(n.baseLeft, t.vibRmsLeft);
        updateWheelActivity(rightBase(u), t.vibRmsRight);
        n.activityWindowMs += dtMs;
        // Modules wake up one by one, so their windows end at different times. A window that has only
        // begun knows little: until it is half full, the one before it answers.
        if (unitMeasured[u]) {
            unitRoadRange[u] = (n.activityWindowMs >= kActivityWindowMs / 2U) ? axleRoadRange(n.baseLeft, rightBase(u))
                                                                              : n.lastRoadRange;
        }
    }
    uint8_t heardUnits = 0U; // Axles whose vibration can be compared with
    for (uint8_t u = 0; u < unitCount; ++u) {
        TrackedAxleNode& n = nodes_[unitPrimary[u]];
        WheelBaseline& right = rightBase(u);
        if (n.activityWindowMs >= kActivityWindowMs) {
            n.activityWindowMs = 0U;
            n.lastRoadRange    = unitRoadRange[u];
            if (unitMeasured[u]) {
                float otherAxles = 0.0f;
                for (uint8_t v = 0; v < unitCount; ++v) {
                    if (v != u) otherAxles = std::max(otherAxles, unitRoadRange[v]);
                }
                judgeSilent(n.baseLeft, std::max(windowRange(right), otherAxles));
                judgeSilent(right, std::max(windowRange(n.baseLeft), otherAxles));
            }
            restartWindow(n.baseLeft);
            restartWindow(right);
        }
        if (!unitMeasured[u]) {
            n.baseLeft.silent = right.silent = false;
            n.baseLeft.silentWindows = right.silentWindows = 0U;
        }
        unitSilent[u] = n.baseLeft.silent && right.silent;
        if (!unitSilent[u]) ++heardUnits;
    }

    // 1d. Global peer baseline vibration across all axles that are heard
    float vibSum = 0.0f;
    for (uint8_t u = 0; u < unitCount; ++u) {
        if (unitSilent[u]) continue;
        const can2::AxleTelemetry t = axleView(unitPrimary[u], unitPartner[u]);
        vibSum += 0.5f * (t.vibRmsLeft + t.vibRmsRight);
    }

    const float fleetFloor   = (cfg_.vehicleClass == VEHICLE_CROSSOVER)
                                   ? kCrossoverVibFloorMmS
                                   : kTruckVibFloorMmS;
    const float fleetMeanVib = (heardUnits > 0U)
                                   ? std::max(fleetFloor, vibSum / static_cast<float>(heardUnits))
                                   : 1.0f;

    // Rough cobblestone detection:
    // - Multi-axle: >= 2 axles vibrate SYMMETRICALLY high (an axle with one bad wheel does not count!)
    // - Single-axle MVP (e.g., Hyundai Santa Fe front L/R): both wheels vibrate symmetrically high
    uint8_t roughAxleCount = 0;
    const float roughThresh = (cfg_.vehicleClass == VEHICLE_CROSSOVER)
                                  ? std::min(cfg_.vibWarnRmsMmS, kCrossoverRoughRoadCapMmS)
                                  : cfg_.vibWarnRmsMmS;
    const float minSideFloor = (cfg_.vehicleClass == VEHICLE_CROSSOVER)
                                   ? kCrossoverSideVibFloorMmS
                                   : kTruckSideVibFloorMmS;
    for (uint8_t u = 0; u < unitCount; ++u) {
        const can2::AxleTelemetry t = axleView(unitPrimary[u], unitPartner[u]);
        const bool rightCopy = (unitPartner[u] < 0) &&
                               (nodes_[unitPrimary[u]].side != SIDE_BOTH || rightChannelIsCopy(t.statusFlags));
        const float minV = std::max(minSideFloor, std::min(t.vibRmsLeft, t.vibRmsRight));
        const float maxV = std::max(t.vibRmsLeft, t.vibRmsRight);
        const bool symmetricRough =
            rightCopy
                ? (t.vibRmsLeft >= roughThresh && (t.vibRmsLeft / fleetMeanVib) < kVibRatioCobblestoneMax)
                : (t.vibRmsLeft >= roughThresh &&
                   t.vibRmsRight >= roughThresh &&
                   (maxV / minV) < kVibRatioCobblestoneMax);
        if (symmetricRough) {
            ++roughAxleCount;
        }
        if (heardUnits == 1U && !rightCopy && symmetricRough) {
            roughAxleCount = 2U;
        }
    }
    const bool roughRoadAllWheels = (roughAxleCount >= 2U);

    // 1e. Mean temperature of every axle, so that each one can be compared with the others
    float unitTempC[kMaxTrackedNodes]  = {};
    bool  unitHasTemp[kMaxTrackedNodes] = {};
    for (uint8_t u = 0; u < unitCount && cfg_.tempRulesEnabled; ++u) {
        const TrackedAxleNode& n = nodes_[unitPrimary[u]];
        const can2::AxleTelemetry t = axleView(unitPrimary[u], unitPartner[u]);
        const bool rightMeasured = (unitPartner[u] >= 0) ||
                                   (n.side == SIDE_BOTH && !rightChannelIsCopy(t.statusFlags));
        const bool leftOk  = !tempChannelOpen(t.statusFlags, false);
        const bool rightOk = rightMeasured && !tempChannelOpen(t.statusFlags, true);
        unitHasTemp[u] = leftOk || rightOk;
        unitTempC[u]   = (leftOk && rightOk) ? 0.5f * (t.tempLeftC + t.tempRightC)
                                             : (leftOk ? t.tempLeftC : t.tempRightC);
    }

    // 2. Evaluate each online axle node
    AlertSeverity highestDriverSev = SEV_GREEN;
    uint32_t bestRedOrder = 0U;
    char highestWheelCode[8] = "OK";

    for (uint8_t u = 0; u < unitCount; ++u) {
        TrackedAxleNode& n = nodes_[unitPrimary[u]];
        const int partnerIdx = unitPartner[u];
        TrackedAxleNode* partner = (partnerIdx >= 0) ? &nodes_[partnerIdx] : nullptr;

        const can2::AxleTelemetry t = axleView(unitPrimary[u], partnerIdx);

        // If a single-wheel node previously inherited its axle latch from its now-offline partner
        // on the opposite side, drop the inherited copy so only the offline faulty wheel holds it.
        if (partner == nullptr && n.side != SIDE_BOTH && (n.yellowLatched || n.redLatched)) {
            const bool ownIsRight = (n.side == SIDE_RIGHT);
            if (n.rightIsHotSide != ownIsRight) {
                clearAlarmState(n);
                n.rightIsHotSide = ownIsRight;
            }
        }

        // The right wheel of a pair keeps its state in the partner's own (left-channel) slot, so
        // what that wheel has learned survives the pair forming or breaking up.
        WheelBaseline& baseRight = rightBase(u);

        // Two really measured wheels are needed for any L-vs-R rule
        const bool rightMeasured = unitMeasured[u];

        // Protect thermal rules from disconnected SHT40/NTC fallback readings (25.0°C with FLAG_*_OPEN),
        // ignore mirrored single-sensor right channels, and bypass thermal math when tempRulesEnabled is false.
        const bool tempActive    = cfg_.tempRulesEnabled;
        const bool leftTempOpen  = !tempActive || tempChannelOpen(t.statusFlags, false);
        const bool rightTempOpen = !tempActive || !rightMeasured || tempChannelOpen(t.statusFlags, true);
        float maxTemp = 0.0f;
        float tempDelta = 0.0f;
        if (tempActive) {
            if (!leftTempOpen && !rightTempOpen) {
                maxTemp = std::max(t.tempLeftC, t.tempRightC);
            } else if (!leftTempOpen) {
                maxTemp = t.tempLeftC;
            } else if (!rightTempOpen) {
                maxTemp = t.tempRightC;
            }
            tempDelta = (!leftTempOpen && !rightTempOpen)
                            ? std::fabs(t.tempLeftC - t.tempRightC)
                            : 0.0f;
        }
        ThermalInput heat{};
        heat.maxC      = maxTemp;
        heat.hasPair   = tempActive && !leftTempOpen && !rightTempOpen;
        heat.pairGapC  = tempDelta;
        heat.pairCoolC = heat.hasPair ? std::min(t.tempLeftC, t.tempRightC) : 0.0f;
        if (unitHasTemp[u]) {
            float   sum = 0.0f;
            uint8_t cnt = 0U;
            for (uint8_t v = 0; v < unitCount; ++v) {
                if (v == u || !unitHasTemp[v] || nodes_[unitPrimary[v]].fromTrailer != n.fromTrailer) continue;
                sum += unitTempC[v];
                ++cnt;
            }
            if (cnt > 0U) {
                heat.hasOtherAxle = true;
                heat.otherAxleC   = sum / static_cast<float>(cnt);
                heat.axleGapC     = unitTempC[u] - heat.otherAxleC;
            }
        }
        const bool leftSilent  = rightMeasured && n.baseLeft.silent;
        const bool rightSilent = rightMeasured && baseRight.silent;
        // The road shakes both wheels of an axle alike, so only a difference between two live
        // sensors (or against their own norm AND the partner) can point at one wheel.
        const bool hasRoadReference = rightMeasured && !leftSilent && !rightSilent;

        // Identify hot/stressed side cleanly (thermal delta >= kTempHotSideWinDeltaC wins; otherwise vibration/kurtosis).
        // Lock the selected side while an alarm is latched so frame-to-frame noise never bounces L <-> R.
        // Kurtosis only counts on a wheel that is rolling: on a resting sensor it is the kurtosis of
        // amplifier noise (7..11 parked against 3..5 driving on the recorded drives).
        if (!(n.yellowLatched || n.redLatched)) {
            if (tempDelta >= kTempHotSideWinDeltaC) {
                n.rightIsHotSide = (t.tempRightC > t.tempLeftC);
            } else if (!leftTempOpen && rightTempOpen && t.tempLeftC >= cfg_.tempWarnC) {
                n.rightIsHotSide = false;
            } else if (leftTempOpen && !rightTempOpen && t.tempRightC >= cfg_.tempWarnC) {
                n.rightIsHotSide = true;
            } else if (leftSilent != rightSilent) {
                n.rightIsHotSide = leftSilent;
            } else {
                const float scoreL = t.vibRmsLeft +
                    ((n.baseLeft.moving && t.kurtosisLeft >= cfg_.kurtosisWarn) ? kKurtosisHotSideBonus : 0.0f);
                const float scoreR = t.vibRmsRight +
                    ((baseRight.moving && t.kurtosisRight >= cfg_.kurtosisWarn) ? kKurtosisHotSideBonus : 0.0f);
                n.rightIsHotSide = (scoreR > scoreL);
            }
        }

        // A single-wheel node without its partner only knows its own wheel: both of its channels
        // carry the same sensor, so the wheel code must name the side it is mounted on.
        if (partner == nullptr && n.side != SIDE_BOTH) {
            n.rightIsHotSide = (n.side == SIDE_RIGHT);
        }

        const float minSideVib   = std::max(minSideFloor, std::min(t.vibRmsLeft, t.vibRmsRight));
        const float maxSideVib   = std::max(t.vibRmsLeft, t.vibRmsRight);
        // A sensor that does not react to the road would otherwise look like a permanent imbalance
        const float sideRatio    = (leftSilent || rightSilent) ? 1.0f : (maxSideVib / minSideVib);
        const float peerRatio    = maxSideVib / fleetMeanVib;
        // Cobblestone only suppresses axles whose own wheels shake symmetrically (or match peers on
        // single-sensor nodes); a single bad wheel standing out is never hidden by rough road.
        const bool axleRoughSuppressed =
            roughRoadAllWheels &&
            (hasRoadReference ? (sideRatio < kVibRatioCobblestoneMax)
                              : (peerRatio < kVibRatioCobblestoneMax));

        const float hotCrest     = n.rightIsHotSide ? t.crestRight : t.crestLeft;
        const float hotKurtosis  = n.rightIsHotSide ? t.kurtosisRight : t.kurtosisLeft;
        const float hotHfEnergy  = n.rightIsHotSide ? t.hfEnergyRight : t.hfEnergyLeft;

        // Pothole transient shock guard (high crest without sustained thermal build-up or HF bearing resonance)
        const bool transientPothole =
            (hotCrest >= kPotholeCrestThreshold) &&
            (tempDelta < kPotholeMaxTempDeltaC) &&
            (hotHfEnergy < cfg_.hfEnergyWarn);

        // Update per-wheel Auto-Baseline on calm, non-pothole, non-overheating frames
        const bool calmFrame = !transientPothole && !roughRoadAllWheels && (tempDelta < kCalmFrameMaxTempDeltaC);
        // The norm is learned only from seconds in which the wheel is rolling. Learned at standstill
        // it made every later drive look like a 10..20 sigma fault.
        const bool learnFrame = calmFrame && (sideRatio < kVibRatioBaselineFreeze) &&
                                (!speedKnown_ || speedKmh_ >= kBaselineMinSpeedKmh);
        const bool bothWheelsRose = hasRoadReference && (sideRatio < kBaselineRoadRiseMaxRatio);
        updateWheelBaseline(n.baseLeft, t.vibRmsLeft, learnFrame && n.baseLeft.moving, bothWheelsRose);
        updateWheelBaseline(baseRight, t.vibRmsRight, learnFrame && baseRight.moving, bothWheelsRose);

        const WheelBaseline& hotBase = n.rightIsHotSide ? baseRight : n.baseLeft;
        const float hotZScore = hotBase.ready ? hotBase.lastZScore : 0.0f;
        const bool  hotMoving = hotBase.moving;

        // Domain-invariant bearing/spall impulse condition (scale-free: works on Santa Fe AND 40t trucks!)
        // Requires a live road-reference partner and real L/R asymmetry so coarse asphalt shaking both
        // wheels equally never creeps yellowAccumMs upward.
        const bool mlBearingImpulse =
            hotMoving &&
            hasRoadReference &&
            !transientPothole &&
            !axleRoughSuppressed &&
            (hotKurtosis >= cfg_.kurtosisWarn) &&
            (hotHfEnergy >= cfg_.hfEnergyWarn) &&
            (sideRatio >= kVibRatioBearingMin);

        // Domain-invariant Auto-Baseline Z-score condition (detects quiet crossover faults below truck mm/s!)
        // A wheel well above its own norm is not enough: a rougher road does that to a healthy wheel
        // (Z up to 21 on the recorded drives). The partner wheel on the same road is the reference,
        // so the drift rules need two live sensors and a real difference between them.
        const bool baselineDriftWarn =
            cfg_.autoBaselineEnabled &&
            hotBase.ready &&
            hotMoving &&
            hasRoadReference &&
            !transientPothole &&
            !axleRoughSuppressed &&
            (hotZScore >= cfg_.zScoreWarn) &&
            (sideRatio >= kVibRatioZDriftMin);

        const bool baselineDriftCrit =
            cfg_.autoBaselineEnabled &&
            hotBase.ready &&
            hotMoving &&
            hasRoadReference &&
            !transientPothole &&
            !axleRoughSuppressed &&
            (hotZScore >= cfg_.zScoreCrit) &&
            (sideRatio >= cfg_.vibDeltaRatioWarn) &&
            (hotKurtosis >= cfg_.kurtosisWarn || hotHfEnergy >= cfg_.hfEnergyWarn);

        // A wheel is judged by how far it stands out from its partner and its axle from the other axles.
        // Heat alone is not a fault: on a long descent every wheel is hot. Plain limits remain for a wheel
        // that has nothing to be compared with, also when that happens in the middle of an alarm.
        const bool rightRealOpen = rightMeasured && rightTempOpen;
        const bool pairTempOpen  = leftTempOpen || rightRealOpen;
        const bool lostReference = (n.thermalOddLatched && pairTempOpen) ||
                                   (n.thermalAxleLatched && !heat.hasOtherAxle);
        ThermalVerdict hot{};
        ThermalVerdict hotHold{};
        if (tempActive && !(leftTempOpen && rightTempOpen)) {
            hot     = judgeThermal(cfg_, heat, !lostReference, 1.0f);
            hotHold = judgeThermal(cfg_, heat, !lostReference, kTempHoldFactor);
            // Brakes that stay this hot for half an hour are not cooling down after a descent any more
            if (maxTemp >= cfg_.tempCritC) {
                n.evenHotMs = std::min<uint32_t>(n.evenHotMs + dtMs, kEvenHeatLongMs);
            } else if (maxTemp < kTempHoldFactor * cfg_.tempCritC) {
                n.evenHotMs = 0U;
            }
            if (n.evenHotMs >= kEvenHeatLongMs) {
                hot.evenWarn = hotHold.evenWarn = true;
            }
        }
        const bool tempCritCond = hot.crit();
        const bool tempWarnCond = hot.warn();

        const float redRatio = hasRoadReference ? std::max(sideRatio, peerRatio) : peerRatio;
        const bool vibCritCond =
            baselineDriftCrit ||
            (!transientPothole && !axleRoughSuppressed &&
             maxSideVib >= cfg_.vibCritRmsMmS && redRatio >= cfg_.vibDeltaRatioWarn);
        const bool redCond = tempCritCond || vibCritCond;

        // Warning YELLOW condition (sustained > 60 s ignores potholes!)
        const bool vibWarnCond =
            vibCritCond ||
            mlBearingImpulse ||
            baselineDriftWarn ||
            (!transientPothole && !axleRoughSuppressed &&
             sideRatio >= cfg_.vibDeltaRatioWarn && maxSideVib >= cfg_.vibWarnRmsMmS);
        const bool yellowCond = redCond || tempWarnCond || vibWarnCond;

        // Shadow Mode condition (early subtle anomaly: logs to Cloud Black Box silently)
        const bool shadowCond =
            cfg_.shadowModeEnabled &&
            !yellowCond &&
            !transientPothole &&
            !axleRoughSuppressed &&
            // Vibration clauses only for a rolling wheel with a live road-reference partner:
            // resting sensors differ by amplifier noise, and a knock sensor's normal HF floor is ~0.64.
            ((hotMoving && hasRoadReference && sideRatio >= cfg_.shadowVibRatio) ||
             (heat.hasPair &&
              tempDelta >= kShadowTempDeltaFactor * allowedGap(cfg_.axleTempDeltaWarnC, heat.pairCoolC)) ||
             (hotMoving && hasRoadReference && hotBase.ready &&
              hotZScore >= kZScoreShadowSupport && hotHfEnergy >= kShadowHfEnergyMin));

        // Hold an already-latched thermal alarm if the hot wheel's thermocouple opens — or if a
        // ΔT-based thermal alarm loses either real thermocouple on the axle, or if ALL_WHEELS_HOT
        // loses every live thermocouple on the axle (ignores mirrored right!).
        const bool hotTempOpen   = n.rightIsHotSide ? rightRealOpen : leftTempOpen;
        const bool allTcOpen     = leftTempOpen && (!rightMeasured || rightRealOpen);
        const bool tcLossHold    = tempActive &&
                                   ((n.thermalOddLatched && (hotTempOpen || (n.thermalDeltaLatched && pairTempOpen))) ||
                                    (n.thermalAllLatched && allTcOpen));

        // What a latched alarm rests on. The plain limits count as "seen on its own" and survive the
        // loss of the partner sensor, the comparisons do not.
        auto noteCause = [&]() {
            if (tempWarnCond || tempCritCond) {
                n.thermalAlarmLatched = true;
                if (hot.odd()) n.thermalOddLatched = true;
                if ((hot.pairCrit && maxTemp < cfg_.tempCritC) || (hot.pairWarn && maxTemp < cfg_.tempWarnC)) {
                    n.thermalDeltaLatched = true;
                }
                if (hot.axleWarn && !hot.pairWarn) n.thermalAxleLatched = true;
                if (hot.evenWarn || hot.evenCrit) n.thermalAllLatched = true;
            }
            if (vibWarnCond) n.vibAlarmLatched = true;
        };

        // An alarm goes out after kAlarmClearMs of calm in a row. Otherwise a wheel on the edge of a
        // limit made STOP blink: on and off 50 times in 10 minutes. Vibration says nothing about a wheel
        // that stands still or drowns in cobblestones, so there the calm time runs slower.
        const bool holdRed    = n.redLatched && (tcLossHold || (n.thermalAlarmLatched && hotHold.crit()));
        const bool holdYellow = n.yellowLatched && (tcLossHold || (n.thermalAlarmLatched && hotHold.warn()));
        const bool vibBlind   = n.vibAlarmLatched && (!hotMoving || axleRoughSuppressed);
        const uint32_t calmStep = vibBlind ? (dtMs / kAlarmClearParkedDiv) : dtMs;

        if (redCond) {
            n.redAccumMs = std::min<uint32_t>(n.redAccumMs + dtMs, cfg_.redConfirmMs + 5000U);
            n.redCalmMs  = 0U;
        } else if (n.redLatched) {
            n.redCalmMs = holdRed ? 0U : (n.redCalmMs + calmStep);
            if (n.redCalmMs >= kAlarmClearMs) {
                n.redLatched    = false;
                n.redLatchOrder = 0U;
                n.redAccumMs    = 0U;
                n.redCalmMs     = 0U;
            }
        } else {
            const uint32_t dec = dtMs * 2U;
            n.redAccumMs = (n.redAccumMs > dec) ? (n.redAccumMs - dec) : 0U;
        }

        if (yellowCond) {
            n.yellowAccumMs = std::min<uint32_t>(n.yellowAccumMs + dtMs, cfg_.yellowConfirmMs + 5000U);
            n.yellowCalmMs  = 0U;
            if (n.yellowLatched) noteCause();
        } else if (n.yellowLatched) {
            n.yellowCalmMs = holdYellow ? 0U : std::min<uint32_t>(n.yellowCalmMs + calmStep, kAlarmClearMs);
            if (n.yellowCalmMs >= kAlarmClearMs && !n.redLatched) {
                clearAlarmState(n);
            }
        } else {
            const uint32_t dec = transientPothole ? (dtMs / 2U) : (dtMs * 2U);
            n.yellowAccumMs = (n.yellowAccumMs > dec) ? (n.yellowAccumMs - dec) : 0U;
        }

        const bool stillConfirmed = n.redLatched ? (redCond || holdRed) : (yellowCond || holdYellow);
        const uint32_t calmMs     = n.redLatched ? n.redCalmMs : n.yellowCalmMs;
        const uint32_t ackCalmMs  = vibBlind ? (kAlarmAckCalmMs / kAlarmClearParkedDiv) : kAlarmAckCalmMs;
        n.mayAcknowledge = (n.redLatched || n.yellowLatched) && !stillConfirmed && calmMs >= ackCalmMs;

        const char* reason = "NORMAL";
        if ((n.redLatched && !redCond) || (n.yellowLatched && !yellowCond)) {
            reason = nullptr; // The alarm is being held: keep telling the driver what raised it
        } else if (hot.pairCrit || hot.aloneCrit) {
            reason = "TEMP_CRITICAL_BRAKE";
        } else if (hot.axleCrit) {
            reason = "AXLE_TEMP_HIGH";
        } else if (hot.evenCrit) {
            reason = "ALL_WHEELS_HOT";
        } else if (hot.pairWarn || hot.aloneWarn) {
            reason = "TEMP_DELTA_HIGH";
        } else if (hot.axleWarn) {
            reason = "AXLE_TEMP_HIGH";
        } else if (hot.evenWarn) {
            reason = "ALL_WHEELS_HOT";
        } else if (mlBearingImpulse) {
            reason = "ML_BEARING_IMPULSE";
        } else if (baselineDriftWarn || baselineDriftCrit) {
            reason = "BASELINE_ZSCORE_DRIFT";
        } else if (yellowCond) {
            reason = "VIB_SPIKE";
        } else if (axleRoughSuppressed) {
            reason = "COBBLESTONE_FILTERED";
        } else if (transientPothole) {
            reason = "POTHOLE_GUARD";
        } else if (leftSilent || rightSilent) {
            reason = "SENSOR_WEAK_SIGNAL";
        }
        if (reason != nullptr) {
            std::snprintf(n.lastReason, sizeof(n.lastReason), "%s", reason);
        }

        // A sensor whose level barely follows the road is reported once as a silent (shadow) event:
        // it is a fault of the system, not a hazard at the wheel, so the driver is not alarmed.
        // "Weak", not "dead": on the recorded drives such a sensor still showed single pothole hits
        // as peaks, but its continuous vibration was ~14x below its partner's (loose mounting).
        WheelBaseline* newlySilent = nullptr;
        bool newlySilentIsRight = false;
        if (leftSilent && !n.baseLeft.silentReported) {
            newlySilent = &n.baseLeft;
        } else if (rightSilent && !baseRight.silentReported) {
            newlySilent = &baseRight;
            newlySilentIsRight = true;
        }

        // In a pair the event names the module that sits at the stressed wheel
        const uint32_t hotNodeId = (partner != nullptr && n.rightIsHotSide)
                                       ? partner->telemetry.nodeId
                                       : t.nodeId;

        // Edge-triggered Black Box uploads when entering RED, YELLOW, or SHADOW
        if (n.redAccumMs >= cfg_.redConfirmMs && !n.redLatched) {
            n.redLatched    = true;
            n.yellowLatched = true;
            n.redLatchOrder = ++nextRedOrder_;
            n.mayAcknowledge = false;
            noteCause();
            if (!evt.triggered || evt.severity < SEV_RED) {
                evt.triggered     = true;
                evt.severity      = SEV_RED;
                evt.triggerNodeId = hotNodeId;
                formatWheelCode(n.slot, n.rightIsHotSide, evt.wheelCode);
                std::snprintf(evt.reason, sizeof(evt.reason), "%s", n.lastReason);
            }
        } else if (n.yellowAccumMs >= cfg_.yellowConfirmMs && !n.yellowLatched) {
            n.yellowLatched = true;
            noteCause();
            if (!evt.triggered || evt.severity < SEV_YELLOW) {
                evt.triggered     = true;
                evt.severity      = SEV_YELLOW;
                evt.triggerNodeId = hotNodeId;
                formatWheelCode(n.slot, n.rightIsHotSide, evt.wheelCode);
                std::snprintf(evt.reason, sizeof(evt.reason), "%s", n.lastReason);
            }
        } else if (shadowCond && !n.shadowTriggered) {
            n.shadowTriggered = true;
            if (!evt.triggered) {
                evt.triggered     = true;
                evt.severity      = SEV_SHADOW;
                evt.triggerNodeId = hotNodeId;
                formatWheelCode(n.slot, n.rightIsHotSide, evt.wheelCode);
                std::snprintf(evt.reason, sizeof(evt.reason), "SHADOW_EARLY_DRIFT");
            }
        } else if (!shadowCond && n.yellowAccumMs == 0U) {
            n.shadowTriggered = false;
        }

        if (newlySilent != nullptr && !evt.triggered) {
            newlySilent->silentReported = true;
            evt.triggered     = true;
            evt.severity      = SEV_SHADOW;
            evt.triggerNodeId = (partner != nullptr && newlySilentIsRight) ? partner->telemetry.nodeId
                                                                           : n.telemetry.nodeId;
            formatWheelCode(n.slot, newlySilentIsRight, evt.wheelCode);
            std::snprintf(evt.reason, sizeof(evt.reason), "SENSOR_WEAK_SIGNAL");
        }

        if (n.redLatched) {
            if (highestDriverSev < SEV_RED || n.redLatchOrder >= bestRedOrder) {
                highestDriverSev = SEV_RED;
                bestRedOrder     = n.redLatchOrder;
                formatWheelCode(n.slot, n.rightIsHotSide, highestWheelCode);
            }
        } else if (n.yellowLatched && highestDriverSev < SEV_YELLOW) {
            highestDriverSev = SEV_YELLOW;
            formatWheelCode(n.slot, n.rightIsHotSide, highestWheelCode);
        }

        // The right-hand module of a pair shows the axle's state too (display, status, logs)
        if (partner != nullptr) {
            partner->yellowAccumMs       = n.yellowAccumMs;
            partner->redAccumMs          = n.redAccumMs;
            partner->yellowLatched       = n.yellowLatched;
            partner->redLatched          = n.redLatched;
            partner->thermalAlarmLatched = n.thermalAlarmLatched;
            partner->thermalDeltaLatched = n.thermalDeltaLatched;
            partner->thermalOddLatched   = n.thermalOddLatched;
            partner->thermalAxleLatched  = n.thermalAxleLatched;
            partner->thermalAllLatched   = n.thermalAllLatched;
            partner->vibAlarmLatched     = n.vibAlarmLatched;
            partner->mayAcknowledge      = n.mayAcknowledge;
            partner->redCalmMs           = n.redCalmMs;
            partner->yellowCalmMs        = n.yellowCalmMs;
            partner->evenHotMs           = n.evenHotMs;
            partner->redLatchOrder       = n.redLatchOrder;
            partner->shadowTriggered     = n.shadowTriggered;
            partner->rightIsHotSide      = n.rightIsHotSide;
            std::snprintf(partner->lastReason, sizeof(partner->lastReason), "%s", n.lastReason);
        }
    }

    // 2b. Retain latched alarms on nodes that went offline (e.g. burning harness / silent C3 node)
    // until driver acknowledges via acknowledgeHeldAlarms() or the node comes back healthy.
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const TrackedAxleNode& n = nodes_[i];
        if (!n.used || n.online) continue;
        if (n.side != SIDE_BOTH && ((n.side == SIDE_RIGHT) != n.rightIsHotSide)) continue;
        if (n.redLatched) {
            if (highestDriverSev < SEV_RED || n.redLatchOrder >= bestRedOrder) {
                highestDriverSev = SEV_RED;
                bestRedOrder     = n.redLatchOrder;
                formatWheelCode(n.slot, n.rightIsHotSide, highestWheelCode);
            }
        } else if (n.yellowLatched && highestDriverSev < SEV_YELLOW) {
            highestDriverSev = SEV_YELLOW;
            formatWheelCode(n.slot, n.rightIsHotSide, highestWheelCode);
        }
    }

    indicator_.detectedSeverity = highestDriverSev;
    std::snprintf(indicator_.detectedWheelCode, sizeof(indicator_.detectedWheelCode), "%s", highestWheelCode);
    if (cfg_.silentPilotMode) {
        // Roadmap Days 1-30 "тільки запис" mode: keep cab display & buzzer strictly calm GREEN
        // while all DSP/rule states, SD CSV rows, and Black Box anomaly bursts record normally.
        indicator_.driverSeverity = SEV_GREEN;
        indicator_.buzzerOn       = false;
        std::snprintf(indicator_.wheelCode, sizeof(indicator_.wheelCode), "OK");
    } else {
        indicator_.driverSeverity = highestDriverSev;
        indicator_.buzzerOn       = (highestDriverSev == SEV_RED);
        std::snprintf(indicator_.wheelCode, sizeof(indicator_.wheelCode), "%s", highestWheelCode);
    }
    indicator_.activeNodeCount  = onlineCount;
    indicator_.offlineNodeCount = offlineCount;

    return evt;
}

bool RuleEngine::acknowledgeHeldAlarms() {
    bool clearedAny = false;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        TrackedAxleNode& n = nodes_[i];
        if (!n.used || (!n.yellowLatched && !n.redLatched)) continue;

        if (!n.online) {
            clearAlarmState(n);
            clearedAny = true;
            continue;
        }

        // Skip the right-side partner of a live L+R pair; it is handled together with its left primary
        if (n.pairedNow && n.side == SIDE_RIGHT) continue;

        const int partnerIdx = n.pairedNow ? findAxlePartner(i) : -1;
        const can2::AxleTelemetry t = axleView(i, partnerIdx);
        const bool rightMeasured = (partnerIdx >= 0) ||
                                   (n.side == SIDE_BOTH && !rightChannelIsCopy(t.statusFlags));
        const bool leftOpen      = tempChannelOpen(t.statusFlags, false);
        const bool rightRealOpen = rightMeasured && tempChannelOpen(t.statusFlags, true);
        const bool hotTempOpen   = n.rightIsHotSide ? rightRealOpen : leftOpen;
        const bool pairTempOpen  = leftOpen || rightRealOpen;
        const bool allTcOpen     = leftOpen && (!rightMeasured || rightRealOpen);
        const bool heldByOpenTc  = cfg_.tempRulesEnabled &&
                                   ((n.thermalOddLatched && (hotTempOpen || (n.thermalDeltaLatched && pairTempOpen))) ||
                                    (n.thermalAllLatched && allTcOpen));

        // Do NOT clear an online node whose remaining working thermocouple is still actively hot
        const bool liveTempStillHot = cfg_.tempRulesEnabled &&
                                      ((!leftOpen && t.tempLeftC >= cfg_.tempWarnC) ||
                                       (rightMeasured && !rightRealOpen && t.tempRightC >= cfg_.tempWarnC));
        if (n.mayAcknowledge || (heldByOpenTc && !liveTempStillHot)) {
            clearAlarmState(n);
            if (partnerIdx >= 0) {
                clearAlarmState(nodes_[partnerIdx]);
            }
            clearedAny = true;
        }
    }
    if (!clearedAny) return false;

    // Refresh indicator immediately from any remaining live latched alarms
    AlertSeverity highestDriverSev = SEV_GREEN;
    uint32_t bestRedOrder = 0U;
    char highestWheelCode[8] = "OK";
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const TrackedAxleNode& n = nodes_[i];
        if (!n.used || !n.online) continue;
        if (n.pairedNow && n.side == SIDE_RIGHT) continue;
        if (n.redLatched) {
            if (highestDriverSev < SEV_RED || n.redLatchOrder >= bestRedOrder) {
                highestDriverSev = SEV_RED;
                bestRedOrder     = n.redLatchOrder;
                formatWheelCode(n.slot, n.rightIsHotSide, highestWheelCode);
            }
        } else if (n.yellowLatched && highestDriverSev < SEV_YELLOW) {
            highestDriverSev = SEV_YELLOW;
            formatWheelCode(n.slot, n.rightIsHotSide, highestWheelCode);
        }
    }
    indicator_.detectedSeverity = highestDriverSev;
    std::snprintf(indicator_.detectedWheelCode, sizeof(indicator_.detectedWheelCode), "%s", highestWheelCode);
    if (cfg_.silentPilotMode) {
        indicator_.driverSeverity = SEV_GREEN;
        indicator_.buzzerOn       = false;
        std::snprintf(indicator_.wheelCode, sizeof(indicator_.wheelCode), "OK");
    } else {
        indicator_.driverSeverity = highestDriverSev;
        indicator_.buzzerOn       = (highestDriverSev == SEV_RED);
        std::snprintf(indicator_.wheelCode, sizeof(indicator_.wheelCode), "%s", highestWheelCode);
    }
    return true;
}

} // namespace rules
} // namespace techbit
