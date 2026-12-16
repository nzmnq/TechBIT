#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>

#include "RuleEngine.h"
#include "can_protocol_v2.h"

// ============================================================================
// TechBIT v2 Bluetooth 5.0 Long Range (Coded PHY, Connectionless) Protocol
// Matches `origin/scheme:docs/comm-node-v2-spec.md` (Section 17.5 & 19)
// and `origin/scheme:docs/cab-unit-v2-spec.md` (Section 8).
//
// Each main_module_v2 (tractor OR trailer) broadcasts a single Manufacturer
// Specific Extended Advertising PDU over BLE Coded PHY (125 kbps):
//   - Normal GREEN driving : every 5 s
//   - YELLOW / RED alarm   : immediately + every 1 s
// Payload fits cleanly into 72 bytes (BLE 5 Ext Adv supports up to 251 bytes).
// Zero heap allocation, CRC-16/CCITT-FALSE integrity verified on receive.
// ============================================================================

namespace techbit {
namespace blelr2 {

static constexpr uint8_t  kMagic0          = 'T';
static constexpr uint8_t  kMagic1          = 'B';
static constexpr uint8_t  kProtocolVer     = 2;
static constexpr uint16_t kCompanyIdLe     = 0x5442U; // "TB" (custom dev manufacturer ID)
static constexpr uint8_t  kMaxWheelsPerMod = 4;       // 0=1L, 1=1R, 2=2L, 3=2R

enum ModuleRole : uint8_t {
    ROLE_TRACTOR = 0,
    ROLE_TRAILER = 1
};

// Module-level status bitmask
static constexpr uint8_t MOD_FLAG_SD_MOUNTED  = 0x01;
static constexpr uint8_t MOD_FLAG_PFAIL       = 0x02;
static constexpr uint8_t MOD_FLAG_USB_ONLY    = 0x04;
static constexpr uint8_t MOD_FLAG_KL15_ON     = 0x08;
static constexpr uint8_t MOD_FLAG_TRUCK_CLASS = 0x10;
static constexpr uint8_t MOD_FLAG_DIAG_ACTIVE = 0x20;

// Per-wheel status bitmask
static constexpr uint8_t WHL_FLAG_TEMP_OK     = 0x01;
static constexpr uint8_t WHL_FLAG_TEMP_OPEN   = 0x02;
static constexpr uint8_t WHL_FLAG_VIB_CLIP    = 0x04;
static constexpr uint8_t WHL_FLAG_MOVING      = 0x08;
static constexpr uint8_t WHL_FLAG_SILENT      = 0x10;
static constexpr uint8_t WHL_FLAG_BASE_READY  = 0x20;
static constexpr uint8_t WHL_FLAG_ALARM_HOT   = 0x40;

enum ReasonCode : uint8_t {
    REASON_NORMAL               = 0,
    REASON_TEMP_CRITICAL_BRAKE  = 1,
    REASON_TEMP_DELTA_HIGH      = 2,
    REASON_ML_BEARING_IMPULSE   = 3,
    REASON_BASELINE_ZSCORE      = 4,
    REASON_VIB_SPIKE            = 5,
    REASON_COBBLESTONE_FILTERED = 6,
    REASON_POTHOLE_GUARD        = 7,
    REASON_SENSOR_WEAK_SIGNAL   = 8
};

inline ReasonCode encodeReasonCode(const char* reason) {
    if (!reason || reason[0] == '\0') return REASON_NORMAL;
    if (std::strcmp(reason, "TEMP_CRITICAL_BRAKE") == 0)  return REASON_TEMP_CRITICAL_BRAKE;
    if (std::strcmp(reason, "TEMP_DELTA_HIGH") == 0)      return REASON_TEMP_DELTA_HIGH;
    if (std::strcmp(reason, "ML_BEARING_IMPULSE") == 0)   return REASON_ML_BEARING_IMPULSE;
    if (std::strcmp(reason, "BASELINE_ZSCORE_DRIFT") == 0)return REASON_BASELINE_ZSCORE;
    if (std::strcmp(reason, "VIB_SPIKE") == 0)            return REASON_VIB_SPIKE;
    if (std::strcmp(reason, "COBBLESTONE_FILTERED") == 0) return REASON_COBBLESTONE_FILTERED;
    if (std::strcmp(reason, "POTHOLE_GUARD") == 0)        return REASON_POTHOLE_GUARD;
    if (std::strcmp(reason, "SENSOR_WEAK_SIGNAL") == 0)   return REASON_SENSOR_WEAK_SIGNAL;
    return REASON_NORMAL;
}

inline const char* decodeReasonCode(uint8_t code) {
    switch (static_cast<ReasonCode>(code)) {
        case REASON_TEMP_CRITICAL_BRAKE:  return "TEMP_CRITICAL_BRAKE";
        case REASON_TEMP_DELTA_HIGH:      return "TEMP_DELTA_HIGH";
        case REASON_ML_BEARING_IMPULSE:   return "ML_BEARING_IMPULSE";
        case REASON_BASELINE_ZSCORE:      return "BASELINE_ZSCORE_DRIFT";
        case REASON_VIB_SPIKE:            return "VIB_SPIKE";
        case REASON_COBBLESTONE_FILTERED: return "COBBLESTONE_FILTERED";
        case REASON_POTHOLE_GUARD:        return "POTHOLE_GUARD";
        case REASON_SENSOR_WEAK_SIGNAL:   return "SENSOR_WEAK_SIGNAL";
        default:                          return "NORMAL";
    }
}

#pragma pack(push, 1)
struct WheelCompactV2 {
    int16_t  tempDeciC;    // Signed 0.1 C (-55.0..+650.0 C)
    uint16_t vibRmsX100;   // 0.01 mm/s
    uint8_t  kurtX10;      // 0.1 (0..25.5)
    uint8_t  hfPct;        // 0..100 %
    uint16_t domFreqHz;    // Dominant frequency (Hz)
    uint8_t  wheelFlags;   // WHL_FLAG_*
};

struct TelemetryPacketV2 {
    uint8_t        magic0;         // 'T'
    uint8_t        magic1;         // 'B'
    uint8_t        version;        // kProtocolVer (2)
    uint8_t        role;           // ROLE_TRACTOR or ROLE_TRAILER
    uint32_t       moduleId24;     // Lower 24 bits of ESP32-S3 MAC
    char           assetId[8];     // Null-padded e.g. "TR_001" or "TL_042"
    uint16_t       seq;            // Monotonic packet sequence counter
    uint8_t        driverSeverity; // rules::AlertSeverity (0=GREEN, 2=YELLOW, 3=RED)
    uint8_t        reasonCode;     // ReasonCode
    char           wheelCode[6];   // e.g. "T1-R", "P2-L", "OK"
    uint8_t        vinDeciV;       // Supply voltage * 10 (e.g. 242 = 24.2 V)
    uint8_t        moduleFlags;    // MOD_FLAG_*
    uint32_t       uptimeSec;      // Module uptime (s)
    WheelCompactV2 wheels[kMaxWheelsPerMod]; // [0]=1L, [1]=1R, [2]=2L, [3]=2R
    uint16_t       crc16;          // CRC-16/CCITT-FALSE over all preceding bytes
};
#pragma pack(pop)

static_assert(sizeof(TelemetryPacketV2) <= 240, "Packet must fit in single BLE 5 Ext Adv PDU");

inline uint16_t computeCrc16(const uint8_t* data, size_t len) {
    uint16_t crc = 0xFFFFU;
    for (size_t i = 0; i < len; ++i) {
        crc ^= static_cast<uint16_t>(data[i]) << 8;
        for (uint8_t b = 0; b < 8; ++b) {
            crc = (crc & 0x8000U) ? static_cast<uint16_t>((crc << 1) ^ 0x1021U)
                                  : static_cast<uint16_t>(crc << 1);
        }
    }
    return crc;
}

inline void finalizePacket(TelemetryPacketV2& pkt) {
    pkt.magic0  = kMagic0;
    pkt.magic1  = kMagic1;
    pkt.version = kProtocolVer;
    pkt.crc16   = computeCrc16(reinterpret_cast<const uint8_t*>(&pkt),
                               sizeof(TelemetryPacketV2) - sizeof(pkt.crc16));
}

inline bool validatePacket(const uint8_t* buf, size_t len, TelemetryPacketV2& out) {
    if (!buf || len < sizeof(TelemetryPacketV2)) return false;
    std::memcpy(&out, buf, sizeof(TelemetryPacketV2));
    if (out.magic0 != kMagic0 || out.magic1 != kMagic1 || out.version != kProtocolVer) {
        return false;
    }
    const uint16_t expected = computeCrc16(reinterpret_cast<const uint8_t*>(&out),
                                           sizeof(TelemetryPacketV2) - sizeof(out.crc16));
    return out.crc16 == expected;
}

// Wraps TelemetryPacketV2 into raw BLE Extended Advertising Manufacturer Specific Data (AD type 0xFF).
// Returns total AD length in bytes (4 + sizeof(TelemetryPacketV2)), or 0 on overflow.
inline size_t buildExtAdvPayload(const TelemetryPacketV2& pkt, uint8_t* outBuf, size_t outCap) {
    const size_t adBodyLen = 1U + 2U + sizeof(TelemetryPacketV2); // type(0xFF) + companyId(2) + pkt
    const size_t totalLen  = 1U + adBodyLen;                      // len byte + body
    if (!outBuf || outCap < totalLen || adBodyLen > 250U) return 0;

    outBuf[0] = static_cast<uint8_t>(adBodyLen);
    outBuf[1] = 0xFFU; // Manufacturer Specific Data
    outBuf[2] = static_cast<uint8_t>(kCompanyIdLe & 0xFFU);
    outBuf[3] = static_cast<uint8_t>((kCompanyIdLe >> 8) & 0xFFU);
    std::memcpy(outBuf + 4, &pkt, sizeof(TelemetryPacketV2));
    return totalLen;
}

// Extracts and validates TelemetryPacketV2 from raw BLE Extended Advertising report bytes.
inline bool parseExtAdvPayload(const uint8_t* advData, size_t advLen, TelemetryPacketV2& out) {
    if (!advData || advLen < 4U + sizeof(TelemetryPacketV2)) return false;
    size_t pos = 0;
    while (pos < advLen) {
        const uint8_t fieldLen = advData[pos];
        if (fieldLen == 0U || (pos + 1U + fieldLen) > advLen) break;
        const uint8_t adType = advData[pos + 1U];
        if (adType == 0xFFU && fieldLen >= (1U + 2U + sizeof(TelemetryPacketV2))) {
            const uint16_t cid = static_cast<uint16_t>(advData[pos + 2U]) |
                                 (static_cast<uint16_t>(advData[pos + 3U]) << 8);
            if (cid == kCompanyIdLe) {
                return validatePacket(advData + pos + 4U, fieldLen - 3U, out);
            }
        }
        pos += 1U + fieldLen;
    }
    return false;
}

// Helper: populate two TrackedAxleNode slots (Axle 1 + Axle 2) on cab_unit_v2 from a BLE LR packet
// so RoundDisplayGc9a01 can render all 4 wheels (or 8 wheels across tractor + trailer) directly!
inline void populateTrackedAxlesFromBle(const TelemetryPacketV2& pkt,
                                        uint32_t nowMs,
                                        rules::TrackedAxleNode& axle1Out,
                                        rules::TrackedAxleNode& axle2Out) {
    const bool isTrailer = (pkt.role == ROLE_TRAILER);
    const rules::WheelSlot slot1 = isTrailer ? rules::SLOT_TRAILER_A1 : rules::SLOT_TRACTOR_A1;
    const rules::WheelSlot slot2 = isTrailer ? rules::SLOT_TRAILER_A2 : rules::SLOT_TRACTOR_A2;

    auto fillOne = [&](rules::TrackedAxleNode& nd, rules::WheelSlot slot,
                       const WheelCompactV2& wl, const WheelCompactV2& wr, uint32_t subOffset) {
        nd.used        = true;
        nd.online      = true;
        nd.fromTrailer = isTrailer;
        nd.lastRxMs    = nowMs;
        nd.uptimeSec   = pkt.uptimeSec;
        nd.slot        = slot;
        nd.side        = rules::SIDE_BOTH;
        nd.pairedNow   = false;

        can2::AxleTelemetry& t = nd.telemetry;
        t.nodeId         = (pkt.moduleId24 & 0xFFFFFEU) | (subOffset & 1U);
        t.tempLeftC      = static_cast<float>(wl.tempDeciC) * 0.1f;
        t.tempRightC     = static_cast<float>(wr.tempDeciC) * 0.1f;
        t.vibRmsLeft     = static_cast<float>(wl.vibRmsX100) * 0.01f;
        t.vibRmsRight    = static_cast<float>(wr.vibRmsX100) * 0.01f;
        t.kurtosisLeft   = static_cast<float>(wl.kurtX10) * 0.1f;
        t.kurtosisRight  = static_cast<float>(wr.kurtX10) * 0.1f;
        t.hfEnergyLeft   = static_cast<float>(wl.hfPct) * 0.01f;
        t.hfEnergyRight  = static_cast<float>(wr.hfPct) * 0.01f;
        t.domFreqLeftHz  = wl.domFreqHz;
        t.domFreqRightHz = wr.domFreqHz;
        t.seq            = static_cast<uint8_t>(pkt.seq & 0xFFU);

        uint8_t flags = 0;
        if (wl.wheelFlags & WHL_FLAG_TEMP_OK)   flags |= can2::FLAG_LEFT_OK;
        if (wl.wheelFlags & WHL_FLAG_TEMP_OPEN) flags |= can2::FLAG_LEFT_OPEN;
        if (wl.wheelFlags & WHL_FLAG_VIB_CLIP)  flags |= can2::FLAG_LEFT_CLIP;
        if (wr.wheelFlags & WHL_FLAG_TEMP_OK)   flags |= can2::FLAG_RIGHT_OK;
        if (wr.wheelFlags & WHL_FLAG_TEMP_OPEN) flags |= can2::FLAG_RIGHT_OPEN;
        if (wr.wheelFlags & WHL_FLAG_VIB_CLIP)  flags |= can2::FLAG_RIGHT_CLIP;
        t.statusFlags = flags;

        nd.baseLeft.moving  = (wl.wheelFlags & WHL_FLAG_MOVING) != 0U;
        nd.baseRight.moving = (wr.wheelFlags & WHL_FLAG_MOVING) != 0U;
        nd.baseLeft.silent  = (wl.wheelFlags & WHL_FLAG_SILENT) != 0U;
        nd.baseRight.silent = (wr.wheelFlags & WHL_FLAG_SILENT) != 0U;
        nd.baseLeft.ready   = (wl.wheelFlags & WHL_FLAG_BASE_READY) != 0U;
        nd.baseRight.ready  = (wr.wheelFlags & WHL_FLAG_BASE_READY) != 0U;

        const bool thisAxleHot = ((wl.wheelFlags | wr.wheelFlags) & WHL_FLAG_ALARM_HOT) != 0U;
        nd.redLatched     = thisAxleHot && (pkt.driverSeverity == rules::SEV_RED);
        nd.yellowLatched  = thisAxleHot && (pkt.driverSeverity >= rules::SEV_YELLOW);
        nd.rightIsHotSide = (wr.wheelFlags & WHL_FLAG_ALARM_HOT) != 0U;
        std::snprintf(nd.lastReason, sizeof(nd.lastReason), "%s", decodeReasonCode(pkt.reasonCode));
    };

    fillOne(axle1Out, slot1, pkt.wheels[0], pkt.wheels[1], 0U);
    fillOne(axle2Out, slot2, pkt.wheels[2], pkt.wheels[3], 1U);
}

} // namespace blelr2
} // namespace techbit
