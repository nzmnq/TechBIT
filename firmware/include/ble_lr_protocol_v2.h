#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>

#include "AesCcm128.h"
#include "RuleEngine.h"
#include "can_protocol_v2.h"

// ============================================================================
// TechBIT v2 / v3 Bluetooth 5.0 Long Range (Coded PHY, Connectionless) Protocol
// Matches `hardware/v2/docs/comm-node-v2-spec.md` (Section 17.5 & 19)
// and `firmware/.plans/cab-screen-firmware-spec.md` (Section 5.3 & 14).
//
// Legacy v2 (`TelemetryPacketV2`, CRC-16, 72 B) is preserved for `cab_unit_v2`.
// Production v3 uses AES-128-CCM (RFC 3610, 13-byte nonce, 8-byte MIC) with
// the 16-byte fleet key for BOTH directions:
//   - Type 0x01 (`ModulePacketV3`, 90 B): main_module_v2 -> cab_screen_v2
//       Adds `alarmId`, axle geometry (`axleTotalCount`, `axle1Num`, `axle2Num`),
//       wide `uint16_t vinDeciV`, and full AES-CCM authenticity + encryption.
//   - Type 0x10 (`CabPacketV3`, 46 B): cab_screen_v2 -> main_module_v2
//       Carries GNSS UTC time, vehicle speed, paired tractor/trailer IDs, and
//       `ackTractorAlarmId` / `ackTrailerAlarmId`.
// ============================================================================

namespace techbit {
namespace blelr2 {

static constexpr uint8_t  kMagic0          = 'T';
static constexpr uint8_t  kMagic1          = 'B';
static constexpr uint8_t  kProtocolVer     = 2;
static constexpr uint8_t  kProtocolVerV3   = 3;
static constexpr uint8_t  kPktTypeModule   = 0x01U;
static constexpr uint8_t  kPktTypeCab      = 0x10U;
static constexpr uint16_t kCompanyIdLe     = 0x5442U; // "TB" (custom dev manufacturer ID)
static constexpr uint8_t  kMaxWheelsPerMod = 4;       // 0=ax1L, 1=ax1R, 2=ax2L, 3=ax2R

enum ModuleRole : uint8_t {
    ROLE_TRACTOR = 0,
    ROLE_TRAILER = 1
};

// Module-level status bitmask
static constexpr uint8_t MOD_FLAG_SD_MOUNTED     = 0x01;
static constexpr uint8_t MOD_FLAG_PFAIL          = 0x02;
static constexpr uint8_t MOD_FLAG_USB_ONLY       = 0x04;
static constexpr uint8_t MOD_FLAG_KL15_ON        = 0x08;
static constexpr uint8_t MOD_FLAG_TRUCK_CLASS    = 0x10;
static constexpr uint8_t MOD_FLAG_DIAG_ACTIVE    = 0x20;
static constexpr uint8_t MOD_FLAG_CAB_CLOCK_SYNC = 0x40;
static constexpr uint8_t MOD_FLAG_CAB_SPEED_OK   = 0x80;

// Extended module flags, in the byte that older firmware sends as 0
static constexpr uint8_t MOD_EXT_ALARMS_MUTED    = 0x01; // Pilot mode: alarms are recorded, the driver is not warned

// CAB packet flags (spec Section 5.3)
static constexpr uint8_t  CAB_FLAG_MOVING    = 0x01;
static constexpr uint8_t  CAB_FLAG_OTA_AVAIL = 0x02;
static constexpr uint16_t kSpeedUnknown      = 0xFFFFU;

// Per-wheel status bitmask
static constexpr uint8_t WHL_FLAG_TEMP_OK     = 0x01;
static constexpr uint8_t WHL_FLAG_TEMP_OPEN   = 0x02;
static constexpr uint8_t WHL_FLAG_VIB_CLIP    = 0x04;
static constexpr uint8_t WHL_FLAG_MOVING      = 0x08;
static constexpr uint8_t WHL_FLAG_SILENT      = 0x10;
static constexpr uint8_t WHL_FLAG_BASE_READY  = 0x20;
static constexpr uint8_t WHL_FLAG_ALARM_HOT   = 0x40;
static constexpr uint8_t WHL_FLAG_ALARM_RED   = 0x80; // Wheel specifically latched in SEV_RED

enum ReasonCode : uint8_t {
    REASON_NORMAL               = 0,
    REASON_TEMP_CRITICAL_BRAKE  = 1,
    REASON_TEMP_DELTA_HIGH      = 2,
    REASON_ML_BEARING_IMPULSE   = 3,
    REASON_BASELINE_ZSCORE      = 4,
    REASON_VIB_SPIKE            = 5,
    REASON_COBBLESTONE_FILTERED = 6,
    REASON_POTHOLE_GUARD        = 7,
    REASON_SENSOR_WEAK_SIGNAL   = 8,
    REASON_AXLE_TEMP_HIGH       = 9,  // Both wheels of an axle much hotter than the other axle
    REASON_ALL_WHEELS_HOT       = 10  // Every wheel evenly hot (long descent)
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
    if (std::strcmp(reason, "AXLE_TEMP_HIGH") == 0)       return REASON_AXLE_TEMP_HIGH;
    if (std::strcmp(reason, "ALL_WHEELS_HOT") == 0)       return REASON_ALL_WHEELS_HOT;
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
        case REASON_AXLE_TEMP_HIGH:       return "AXLE_TEMP_HIGH";
        case REASON_ALL_WHEELS_HOT:       return "ALL_WHEELS_HOT";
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

// ============================================================================
// Protocol v3 (AES-128-CCM Authenticated + Encrypted Bidirectional Coded PHY)
// ============================================================================

#pragma pack(push, 1)
struct PacketHeaderV3 {
    uint8_t  magic0;     // 'T'
    uint8_t  magic1;     // 'B'
    uint8_t  version;    // kProtocolVerV3 (3)
    uint8_t  type;       // kPktTypeModule (0x01) or kPktTypeCab (0x10)
    uint32_t senderId24; // Lower 24 bits of sender MAC (moduleId24 or cabId24)
    uint32_t bootCount;  // Monotonic NVS boot counter (incremented BEFORE first TX)
    uint32_t seq;        // Monotonic packet sequence since boot (starts at 1)
};

// Cab -> Module broadcast body (22 B encrypted; total packet = 16 + 22 + 8 = 46 B)
struct CabPayloadV3 {
    uint32_t utcSec;            // UTC epoch seconds, 0 = unknown
    uint16_t utcMs;             // Milliseconds at packet build (0..999)
    uint16_t speedKmhX10;       // Speed * 10; kSpeedUnknown (0xFFFF) = unknown
    uint8_t  gnssQuality;       // 0 = none, 1 = 2D, 2 = 3D
    uint8_t  flags;             // CAB_FLAG_*
    uint32_t tractorId24;       // Paired tractor moduleId24, 0 = none
    uint32_t trailerId24;       // Paired trailer moduleId24, 0 = none
    uint16_t ackTractorAlarmId; // Last seen tractor alarmId
    uint16_t ackTrailerAlarmId; // Last seen trailer alarmId
};

// Module -> Cab broadcast body (66 B encrypted; total packet = 16 + 66 + 8 = 90 B)
struct ModulePayloadV3 {
    uint8_t        role;           // ROLE_TRACTOR or ROLE_TRAILER
    char           assetId[8];     // Null-padded e.g. "TR_001" or "TL_042"
    uint8_t        driverSeverity; // rules::AlertSeverity (0=GREEN, 2=YELLOW, 3=RED)
    uint16_t       alarmId;        // Monotonic alarm ID (0 when GREEN; increments on escalation)
    uint8_t        reasonCode;     // ReasonCode
    char           wheelCode[6];   // e.g. "T1-R", "P3-L", "OK"
    uint8_t        axleTotalCount; // Total physical axles on vehicle (e.g. 2 tractor, 3 trailer)
    uint8_t        axle1Num;       // 1-based physical axle wired to channel 1 (1L/1R), e.g. 1 (trailer: 2, axle 1 lifts)
    uint8_t        axle2Num;       // 1-based physical axle wired to channel 2 (2L/2R), e.g. 2 or 3 (0=unused)
    uint16_t       vinDeciV;       // Supply voltage * 10 (0..6553.5 V, supports 24V/28.8V truck rail)
    uint8_t        moduleFlags;    // MOD_FLAG_*
    uint8_t        extFlags;       // Bit 0: MOD_EXT_*, the rest: packModuleClock(). 0 from firmware before 2.5.0
    uint32_t       uptimeSec;      // Uptime (s) and, above bit 23, a part of the time: see packModuleClock()
    WheelCompactV2 wheels[kMaxWheelsPerMod]; // [0]=ax1L, [1]=ax1R, [2]=ax2L, [3]=ax2R
};
#pragma pack(pop)

static constexpr size_t kCabWireSizeV3    = sizeof(PacketHeaderV3) + sizeof(CabPayloadV3) + crypto::kMicLen;
static constexpr size_t kModuleWireSizeV3 = sizeof(PacketHeaderV3) + sizeof(ModulePayloadV3) + crypto::kMicLen;
static constexpr size_t kMaxWireSizeV3    = kModuleWireSizeV3;

static_assert(sizeof(PacketHeaderV3) == 16U, "V3 header must be 16 bytes");
static_assert(sizeof(CabPayloadV3) == 22U, "CabPayloadV3 must be 22 bytes");
static_assert(kCabWireSizeV3 == 46U, "CabPacketV3 wire size must be 46 bytes (spec 5.3)");
static_assert(sizeof(ModulePayloadV3) == 66U, "ModulePayloadV3 must be 66 bytes");
static_assert(kModuleWireSizeV3 == 90U, "ModulePacketV3 wire size must be 90 bytes");
static_assert(kModuleWireSizeV3 <= 240U, "ModulePacketV3 must fit in single BLE 5 Ext Adv PDU");

inline void writeLe32(uint8_t* dst, uint32_t v) {
    dst[0] = static_cast<uint8_t>(v & 0xFFU);
    dst[1] = static_cast<uint8_t>((v >> 8) & 0xFFU);
    dst[2] = static_cast<uint8_t>((v >> 16) & 0xFFU);
    dst[3] = static_cast<uint8_t>((v >> 24) & 0xFFU);
}

// Builds the 13-byte AES-CCM nonce: type(1) || senderId24(4) || bootCount(4) || seq(4)
inline void buildNonceV3(const PacketHeaderV3& hdr, uint8_t nonceOut[crypto::kNonceLen]) {
    nonceOut[0] = hdr.type;
    writeLe32(nonceOut + 1, hdr.senderId24);
    writeLe32(nonceOut + 5, hdr.bootCount);
    writeLe32(nonceOut + 9, hdr.seq);
}

inline bool sealCabPacketV3(PacketHeaderV3 hdr,
                            const CabPayloadV3& body,
                            const uint8_t fleetKey[crypto::kKeyLen],
                            uint8_t outWire[kCabWireSizeV3]) {
    if (!fleetKey || !outWire) return false;
    hdr.magic0  = kMagic0;
    hdr.magic1  = kMagic1;
    hdr.version = kProtocolVerV3;
    hdr.type    = kPktTypeCab;

    uint8_t nonce[crypto::kNonceLen];
    buildNonceV3(hdr, nonce);

    std::memcpy(outWire, &hdr, sizeof(PacketHeaderV3));
    return crypto::aes128CcmEncrypt(
        fleetKey, nonce, sizeof(nonce),
        outWire, sizeof(PacketHeaderV3),
        reinterpret_cast<const uint8_t*>(&body), sizeof(CabPayloadV3),
        outWire + sizeof(PacketHeaderV3),
        outWire + sizeof(PacketHeaderV3) + sizeof(CabPayloadV3),
        crypto::kMicLen);
}

inline bool openCabPacketV3(const uint8_t* wire,
                            size_t wireLen,
                            const uint8_t fleetKey[crypto::kKeyLen],
                            PacketHeaderV3& hdrOut,
                            CabPayloadV3& bodyOut) {
    if (!wire || !fleetKey || wireLen < kCabWireSizeV3) return false;
    std::memcpy(&hdrOut, wire, sizeof(PacketHeaderV3));
    if (hdrOut.magic0 != kMagic0 || hdrOut.magic1 != kMagic1 ||
        hdrOut.version != kProtocolVerV3 || hdrOut.type != kPktTypeCab) {
        return false;
    }
    uint8_t nonce[crypto::kNonceLen];
    buildNonceV3(hdrOut, nonce);
    return crypto::aes128CcmDecrypt(
        fleetKey, nonce, sizeof(nonce),
        wire, sizeof(PacketHeaderV3),
        wire + sizeof(PacketHeaderV3), sizeof(CabPayloadV3),
        wire + sizeof(PacketHeaderV3) + sizeof(CabPayloadV3), crypto::kMicLen,
        reinterpret_cast<uint8_t*>(&bodyOut));
}

inline bool sealModulePacketV3(PacketHeaderV3 hdr,
                               const ModulePayloadV3& body,
                               const uint8_t fleetKey[crypto::kKeyLen],
                               uint8_t outWire[kModuleWireSizeV3]) {
    if (!fleetKey || !outWire) return false;
    hdr.magic0  = kMagic0;
    hdr.magic1  = kMagic1;
    hdr.version = kProtocolVerV3;
    hdr.type    = kPktTypeModule;

    uint8_t nonce[crypto::kNonceLen];
    buildNonceV3(hdr, nonce);

    std::memcpy(outWire, &hdr, sizeof(PacketHeaderV3));
    return crypto::aes128CcmEncrypt(
        fleetKey, nonce, sizeof(nonce),
        outWire, sizeof(PacketHeaderV3),
        reinterpret_cast<const uint8_t*>(&body), sizeof(ModulePayloadV3),
        outWire + sizeof(PacketHeaderV3),
        outWire + sizeof(PacketHeaderV3) + sizeof(ModulePayloadV3),
        crypto::kMicLen);
}

inline bool openModulePacketV3(const uint8_t* wire,
                               size_t wireLen,
                               const uint8_t fleetKey[crypto::kKeyLen],
                               PacketHeaderV3& hdrOut,
                               ModulePayloadV3& bodyOut) {
    if (!wire || !fleetKey || wireLen < kModuleWireSizeV3) return false;
    std::memcpy(&hdrOut, wire, sizeof(PacketHeaderV3));
    if (hdrOut.magic0 != kMagic0 || hdrOut.magic1 != kMagic1 ||
        hdrOut.version != kProtocolVerV3 || hdrOut.type != kPktTypeModule) {
        return false;
    }
    uint8_t nonce[crypto::kNonceLen];
    buildNonceV3(hdrOut, nonce);
    return crypto::aes128CcmDecrypt(
        fleetKey, nonce, sizeof(nonce),
        wire, sizeof(PacketHeaderV3),
        wire + sizeof(PacketHeaderV3), sizeof(ModulePayloadV3),
        wire + sizeof(PacketHeaderV3) + sizeof(ModulePayloadV3), crypto::kMicLen,
        reinterpret_cast<uint8_t*>(&bodyOut));
}

// Helper for cab_unit_v2 (round GC9A01 TFT): populates two TrackedAxleNode structs
// directly from an authenticated Protocol v3 ModulePayloadV3 (zero local alarm recomputation).
inline uint32_t moduleUptimeSec(const ModulePayloadV3& b);
inline void populateTrackedAxlesFromBleV3(uint32_t moduleId24,
                                          uint32_t seq,
                                          const ModulePayloadV3& pkt,
                                          uint32_t nowMs,
                                          rules::TrackedAxleNode& axle1Out,
                                          rules::TrackedAxleNode& axle2Out) {
    const bool isTrailer = (pkt.role == ROLE_TRAILER);
    auto axleNumToSlot = [isTrailer](uint8_t axNum) -> rules::WheelSlot {
        if (!isTrailer) {
            return (axNum == 2U) ? rules::SLOT_TRACTOR_A2 : rules::SLOT_TRACTOR_A1;
        }
        if (axNum == 2U) return rules::SLOT_TRAILER_A2;
        if (axNum == 3U) return rules::SLOT_TRAILER_A3;
        return rules::SLOT_TRAILER_A1;
    };

    const bool anyExplicitRed =
        ((pkt.wheels[0].wheelFlags | pkt.wheels[1].wheelFlags |
          pkt.wheels[2].wheelFlags | pkt.wheels[3].wheelFlags) & WHL_FLAG_ALARM_RED) != 0U;

    auto fillOne = [&](rules::TrackedAxleNode& nd,
                       rules::WheelSlot slot,
                       const WheelCompactV2& wl,
                       const WheelCompactV2& wr,
                       uint32_t idOffset) {
        nd = rules::TrackedAxleNode{};
        nd.used        = true;
        nd.online      = true;
        nd.fromTrailer = isTrailer;
        nd.lastRxMs    = nowMs;
        nd.uptimeSec   = moduleUptimeSec(pkt);
        nd.slot        = slot;
        nd.side        = rules::SIDE_BOTH;

        can2::AxleTelemetry& t = nd.telemetry;
        t.nodeId         = ((moduleId24 & 0xFFFFFFU) ^ idOffset);
        t.tempLeftC      = static_cast<float>(wl.tempDeciC) * 0.1f;
        t.tempRightC     = static_cast<float>(wr.tempDeciC) * 0.1f;
        t.vibRmsLeft     = static_cast<float>(wl.vibRmsX100) * 0.01f;
        t.vibRmsRight    = static_cast<float>(wr.vibRmsX100) * 0.01f;
        t.domFreqLeftHz  = wl.domFreqHz;
        t.domFreqRightHz = wr.domFreqHz;
        t.kurtosisLeft   = static_cast<float>(wl.kurtX10) * 0.1f;
        t.kurtosisRight  = static_cast<float>(wr.kurtX10) * 0.1f;
        t.hfEnergyLeft   = static_cast<float>(wl.hfPct) * 0.01f;
        t.hfEnergyRight  = static_cast<float>(wr.hfPct) * 0.01f;
        t.seq            = static_cast<uint8_t>(seq & 0xFFU);

        uint8_t flags = 0U;
        if (wl.wheelFlags & WHL_FLAG_TEMP_OK)   flags |= can2::FLAG_LEFT_OK;
        if (wr.wheelFlags & WHL_FLAG_TEMP_OK)   flags |= can2::FLAG_RIGHT_OK;
        if (wl.wheelFlags & WHL_FLAG_TEMP_OPEN) flags |= can2::FLAG_LEFT_OPEN;
        if (wr.wheelFlags & WHL_FLAG_TEMP_OPEN) flags |= can2::FLAG_RIGHT_OPEN;
        if (wl.wheelFlags & WHL_FLAG_VIB_CLIP)  flags |= can2::FLAG_LEFT_CLIP;
        if (wr.wheelFlags & WHL_FLAG_VIB_CLIP)  flags |= can2::FLAG_RIGHT_CLIP;
        t.statusFlags = flags;

        nd.baseLeft.moving  = (wl.wheelFlags & WHL_FLAG_MOVING) != 0U;
        nd.baseRight.moving = (wr.wheelFlags & WHL_FLAG_MOVING) != 0U;
        nd.baseLeft.silent  = (wl.wheelFlags & WHL_FLAG_SILENT) != 0U;
        nd.baseRight.silent = (wr.wheelFlags & WHL_FLAG_SILENT) != 0U;
        nd.baseLeft.ready   = (wl.wheelFlags & WHL_FLAG_BASE_READY) != 0U;
        nd.baseRight.ready  = (wr.wheelFlags & WHL_FLAG_BASE_READY) != 0U;

        const bool lHot = (wl.wheelFlags & WHL_FLAG_ALARM_HOT) != 0U;
        const bool rHot = (wr.wheelFlags & WHL_FLAG_ALARM_HOT) != 0U;
        const bool lRed = (wl.wheelFlags & WHL_FLAG_ALARM_RED) != 0U;
        const bool rRed = (wr.wheelFlags & WHL_FLAG_ALARM_RED) != 0U;
        const bool axleRed = (pkt.driverSeverity == rules::SEV_RED) &&
                             (anyExplicitRed ? (lRed || rRed) : (lHot || rHot));
        nd.redLatched     = axleRed;
        nd.yellowLatched  = (lHot || rHot || lRed || rRed) && (pkt.driverSeverity >= rules::SEV_YELLOW);
        nd.rightIsHotSide = axleRed ? (anyExplicitRed ? rRed : rHot) : rHot;
        std::snprintf(nd.lastReason, sizeof(nd.lastReason), "%s", decodeReasonCode(pkt.reasonCode));
    };

    const uint8_t ax1Num = (pkt.axle1Num >= 1U && pkt.axle1Num <= 4U) ? pkt.axle1Num : 1U;
    fillOne(axle1Out, axleNumToSlot(ax1Num), pkt.wheels[0], pkt.wheels[1], 0U);
    if (pkt.axle2Num >= 1U && pkt.axle2Num <= 4U) {
        fillOne(axle2Out, axleNumToSlot(pkt.axle2Num), pkt.wheels[2], pkt.wheels[3], 1U);
    } else {
        axle2Out = rules::TrackedAxleNode{};
    }
}

// Wraps any wire payload (v2 or v3) into BLE Extended Advertising Manufacturer Specific Data (AD 0xFF).
inline size_t buildExtAdvRaw(const uint8_t* wire, size_t wireLen, uint8_t* outBuf, size_t outCap) {
    if (!wire || !outBuf || wireLen == 0U) return 0U;
    const size_t adBodyLen = 1U + 2U + wireLen;
    const size_t totalLen  = 1U + adBodyLen;
    if (outCap < totalLen || adBodyLen > 250U) return 0U;

    outBuf[0] = static_cast<uint8_t>(adBodyLen);
    outBuf[1] = 0xFFU;
    outBuf[2] = static_cast<uint8_t>(kCompanyIdLe & 0xFFU);
    outBuf[3] = static_cast<uint8_t>((kCompanyIdLe >> 8) & 0xFFU);
    std::memcpy(outBuf + 4, wire, wireLen);
    return totalLen;
}

// Extracts TechBIT manufacturer payload (starting with 'T','B') from raw BLE Extended Advertising data.
inline bool extractExtAdvMfgPayload(const uint8_t* advData,
                                    size_t advLen,
                                    const uint8_t*& outPayload,
                                    size_t& outLen) {
    outPayload = nullptr;
    outLen     = 0U;
    if (!advData || advLen < 7U) return false;
    size_t pos = 0;
    while (pos < advLen) {
        const uint8_t fieldLen = advData[pos];
        if (fieldLen == 0U || (pos + 1U + fieldLen) > advLen) break;
        const uint8_t adType = advData[pos + 1U];
        if (adType == 0xFFU && fieldLen >= 6U) {
            const uint16_t cid = static_cast<uint16_t>(advData[pos + 2U]) |
                                 (static_cast<uint16_t>(advData[pos + 3U]) << 8);
            const uint8_t* body = advData + pos + 4U;
            const size_t bodyLen = static_cast<size_t>(fieldLen) - 3U;
            if (cid == kCompanyIdLe && bodyLen >= 4U && body[0] == kMagic0 && body[1] == kMagic1) {
                outPayload = body;
                outLen     = bodyLen;
                return true;
            }
        }
        pos += 1U + fieldLen;
    }
    return false;
}

// Per-sender monotonic (bootCount, seq) anti-replay table.
// Call `accept()` ONLY after AES-128-CCM authentication succeeds!
//
// The senders that matter (our own tractor and trailer) get their own slots. Other fleet modules, or
// recordings of them, cannot push these out, and the caller keeps their counters in NVS so that a
// restart does not make old recordings acceptable again.
class ReplayGuardV3 {
public:
    static constexpr size_t   kCapacity   = 16U;
    static constexpr size_t   kOwnSlots   = 2U;
    static constexpr uint32_t kMaxDelayMs = 60000U; // A packet of our own module held back longer is refused

    ReplayGuardV3() { reset(); }

    void reset() {
        std::memset(entries_, 0, sizeof(entries_));
        std::memset(own_, 0, sizeof(own_));
        nextEvict_ = 0U;
    }

    // Reserves an own slot for a sender; id 0 frees it. What is already known about the sender is kept.
    void setOwn(size_t slot, uint8_t type, uint32_t senderId24) {
        if (slot >= kOwnSlots) return;
        Entry& own = own_[slot];
        if (own.used ? (own.type == type && own.senderId24 == senderId24) : (senderId24 == 0U)) return;
        const Entry old = own;
        own = Entry{};
        if (senderId24 != 0U) {
            own.used       = true;
            own.type       = type;
            own.senderId24 = senderId24;
            for (Entry& e : entries_) {
                if (e.used && e.type == type && e.senderId24 == senderId24) {
                    own = e;
                    e   = Entry{};
                }
            }
        }
        if (old.used && old.heard) *freeEntry() = old;
    }

    // Counters read back from NVS. They only ever move the limit up.
    void restore(uint8_t type, uint32_t senderId24, uint32_t bootCount, uint32_t seq) {
        Entry* e = find(type, senderId24);
        if (!e) {
            e  = freeEntry();
            *e = Entry{};
            e->used       = true;
            e->type       = type;
            e->senderId24 = senderId24;
        }
        if (!isNewer(*e, bootCount, seq)) return;
        e->heard    = true;
        e->anchored = false;
        e->lastBoot = bootCount;
        e->lastSeq  = seq;
    }

    // Returns true if (bootCount, seq) is strictly newer than the last accepted packet
    // from (type, senderId24), and records it.
    bool accept(uint8_t type, uint32_t senderId24, uint32_t bootCount, uint32_t seq) {
        Entry* e = find(type, senderId24);
        if (!e) {
            e  = freeEntry();
            *e = Entry{};
            e->used       = true;
            e->type       = type;
            e->senderId24 = senderId24;
        } else if (!isNewer(*e, bootCount, seq)) {
            return false;
        }
        if (bootCount != e->lastBoot) e->anchored = false;
        e->heard    = true;
        e->lastBoot = bootCount;
        e->lastSeq  = seq;
        return true;
    }

    // The same for a packet that carries the sender's uptime. A jammed module whose packets are recorded
    // and played back later has fresh counters, but its clock falls behind ours.
    bool accept(uint8_t type, uint32_t senderId24, uint32_t bootCount, uint32_t seq,
                uint32_t uptimeSec, uint32_t nowMs) {
        const uint32_t offset = uptimeSec * 1000U - nowMs; // Both wrap at 2^32 ms, so does the difference
        Entry* e = find(type, senderId24);
        const bool sameRun = e && e->anchored && e->lastBoot == bootCount;
        int32_t ahead = 0;
        if (sameRun) {
            // Two crystals drift apart by up to 100 ppm: let the reference follow slowly
            const uint32_t drift = (nowMs - e->anchorMs) / 5000U;
            ahead = static_cast<int32_t>(offset - (e->bestOffset - drift));
            if (ahead < -static_cast<int32_t>(kMaxDelayMs)) return false;
        }
        if (!accept(type, senderId24, bootCount, seq)) return false;
        e = find(type, senderId24);
        if (!sameRun || ahead >= 0) {
            e->anchored   = true;
            e->bestOffset = offset;
            e->anchorMs   = nowMs;
        }
        return true;
    }

private:
    struct Entry {
        bool     used;
        bool     heard;      // Counters are real; a freshly reserved own slot has none yet
        bool     anchored;   // bestOffset belongs to lastBoot
        uint8_t  type;
        uint32_t senderId24;
        uint32_t lastBoot;
        uint32_t lastSeq;
        uint32_t bestOffset; // Sender uptime minus our time for the least delayed packet
        uint32_t anchorMs;   // When that packet came
    };

    static bool isNewer(const Entry& e, uint32_t bootCount, uint32_t seq) {
        return !e.heard || bootCount > e.lastBoot || (bootCount == e.lastBoot && seq > e.lastSeq);
    }

    Entry* find(uint8_t type, uint32_t senderId24) {
        for (Entry& e : own_) {
            if (e.used && e.type == type && e.senderId24 == senderId24) return &e;
        }
        for (Entry& e : entries_) {
            if (e.used && e.type == type && e.senderId24 == senderId24) return &e;
        }
        return nullptr;
    }

    // A free place in the common table, or the next one round-robin
    Entry* freeEntry() {
        for (Entry& e : entries_) {
            if (!e.used) return &e;
        }
        Entry* e   = &entries_[nextEvict_];
        nextEvict_ = (nextEvict_ + 1U) % kCapacity;
        return e;
    }

    Entry  entries_[kCapacity];
    Entry  own_[kOwnSlots];
    size_t nextEvict_;
};

// The counters of our own modules as they lie in NVS, the latest one first. Eight places: a trailer that
// was swapped away and comes back next week must not bring its old recordings with it.
struct ReplayCounters {
    static constexpr size_t   kPlaces  = 8U;
    static constexpr uint32_t kSaveSeq = 60U; // Write every 60 packets, about 5 min

    struct Place { uint32_t id, boot, seq; } place[kPlaces];

    // Before accept(): tells the guard what was known about this sender before the restart
    void restoreTo(ReplayGuardV3& guard, uint8_t type, uint32_t senderId24) const {
        for (const Place& p : place) {
            if (p.id != 0U && p.id == senderId24) guard.restore(type, p.id, p.boot, p.seq);
        }
    }

    bool isOlderBoot(uint32_t senderId24, uint32_t bootCount) const {
        for (const Place& p : place) {
            if (p.id != 0U && p.id == senderId24) return bootCount < p.boot;
        }
        return false;
    }

    // After accept(). True when the table changed and has to be written.
    bool update(uint32_t senderId24, uint32_t bootCount, uint32_t seq) {
        if (senderId24 == 0U) return false;
        size_t at = 0U;
        while (at + 1U < kPlaces && place[at].id != senderId24) ++at;
        if (place[at].id == senderId24 && place[at].boot == bootCount && seq - place[at].seq < kSaveSeq) return false;
        for (; at > 0U; --at) place[at] = place[at - 1U];
        place[0] = Place{senderId24, bootCount, seq};
        return true;
    }
};

// ModulePacketV3 carries the module's time in bits that older firmware leaves at zero: UTC minutes,
// 15 bits (23 days), 0 = unknown. The uptime needs only 23 of its 32 bits, millis() wraps before that.
// Without it a recording made while our cab was off would look like a module that has just restarted.
static constexpr uint32_t kModuleMinuteWrap = 32767U;

inline void packModuleClock(ModulePayloadV3& b, uint32_t uptimeSec, uint32_t utcSec) {
    const uint32_t code = utcSec != 0U ? (utcSec / 60U) % kModuleMinuteWrap + 1U : 0U;
    b.uptimeSec = (uptimeSec & 0xFFFFFFU) | ((code & 0xFFU) << 24);
    b.extFlags  = static_cast<uint8_t>((b.extFlags & 0x01U) | ((code >> 8) << 1));
}

inline uint32_t moduleUptimeSec(const ModulePayloadV3& b) { return b.uptimeSec & 0xFFFFFFU; }

// False when both sides know the time and differ by more than two minutes
inline bool moduleTimeFits(const ModulePayloadV3& b, uint32_t utcSec) {
    const uint32_t code = (b.uptimeSec >> 24) | (static_cast<uint32_t>(b.extFlags >> 1) << 8);
    if (code == 0U || utcSec == 0U) return true;
    const uint32_t ahead = (code - 1U + kModuleMinuteWrap - (utcSec / 60U) % kModuleMinuteWrap) % kModuleMinuteWrap;
    return ahead <= 2U || ahead >= kModuleMinuteWrap - 2U;
}

// Module clock taken from CAB packets, and the check that a packet is not an old recording.
// A recorded packet of a former cab would bring back its old time and its "0 km/h".
class CabClockGuard {
public:
    static constexpr uint32_t kToleranceSec = 60U;     // Honest cabs agree far better than this
    static constexpr uint32_t kRecoverMs    = 600000U; // Our own cab disagrees this long -> our clock was wrong
    static constexpr uint32_t kRecoverGapMs = 30000U;  // ...without longer pauses
    static constexpr uint32_t kMinEpoch     = 1700000000UL;

    CabClockGuard() : known_(false), fromOwnCab_(false), baseEpoch_(0U), baseMs_(0U), floor_(0U), doubted_(false),
                      doubtStartMs_(0U), doubtLastMs_(0U), doubtEpoch_(0U) {}

    // Latest time from before the power cut (NVS): nothing real is older than that
    void setFloor(uint32_t utcSec) { floor_ = utcSec; }

    // Time set by hand over USB: believed as it is, and the floor goes with it
    void set(uint32_t utcSec, uint32_t nowMs) {
        known_      = true;
        fromOwnCab_ = false;
        baseEpoch_  = utcSec;
        baseMs_     = nowMs;
        floor_      = utcSec;
        doubted_    = false;
    }

    bool     known() const { return known_; }
    uint32_t now(uint32_t nowMs) const {
        if (!known_) return 0U;
        const uint32_t passed = nowMs - baseMs_;
        return passed > 0xFFFF0000U ? baseEpoch_ : baseEpoch_ + passed / 1000U; // nowMs may be read just before the packet came
    }

    // Returns true when the packet may be used. `namesUs`: the cab lists this module as its own.
    // A packet without time passes: it carries no speed either. `setsClock` is false for a time that
    // the cab did not get from satellites: it is compared, but not taken over.
    bool check(uint32_t utcSec, bool namesUs, uint32_t nowMs, bool setsClock = true) {
        if (utcSec < kMinEpoch) return true;
        const int64_t utc = utcSec;
        bool ok = false;
        if (!known_ || (namesUs && !fromOwnCab_)) {
            // What a neighbour told us must not outweigh our own cab
            ok = utc + kToleranceSec >= floor_;
        } else {
            const int64_t diff = utc - static_cast<int64_t>(now(nowMs));
            // Only our own cab may move the clock forward: a neighbour with faked GPS would lock ours out
            ok = diff >= -static_cast<int64_t>(kToleranceSec) &&
                 (diff <= static_cast<int64_t>(kToleranceSec) || namesUs);
        }
        if (!ok && namesUs) ok = recovered(utcSec, nowMs);
        if (!ok) return false;
        if (namesUs) doubted_ = false;
        if (setsClock) {
            known_      = true;
            fromOwnCab_ = fromOwnCab_ || namesUs;
            baseEpoch_  = utcSec;
            baseMs_     = nowMs;
        }
        return true;
    }

private:
    // Our clock may be the wrong one, for example after GPS spoofing threw it into the future. Then our
    // cab keeps telling one and the same other time.
    bool recovered(uint32_t utcSec, uint32_t nowMs) {
        const int64_t expected = static_cast<int64_t>(doubtEpoch_) + (nowMs - doubtStartMs_) / 1000U;
        const int64_t diff     = static_cast<int64_t>(utcSec) - expected;
        if (!doubted_ || nowMs - doubtLastMs_ > kRecoverGapMs ||
            diff > static_cast<int64_t>(kToleranceSec) || diff < -static_cast<int64_t>(kToleranceSec)) {
            doubted_      = true;
            doubtStartMs_ = nowMs;
            doubtEpoch_   = utcSec;
        }
        doubtLastMs_ = nowMs;
        return nowMs - doubtStartMs_ >= kRecoverMs;
    }

    bool     known_;
    bool     fromOwnCab_;
    uint32_t baseEpoch_;
    uint32_t baseMs_;
    uint32_t floor_;
    bool     doubted_;
    uint32_t doubtStartMs_;
    uint32_t doubtLastMs_;
    uint32_t doubtEpoch_;
};

} // namespace blelr2
} // namespace techbit
