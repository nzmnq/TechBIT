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
    uint8_t        reserved;       // 0
    uint32_t       uptimeSec;      // Module uptime (s)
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
        nd.uptimeSec   = pkt.uptimeSec;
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
class ReplayGuardV3 {
public:
    static constexpr size_t kCapacity = 16U;

    ReplayGuardV3() { reset(); }

    void reset() {
        std::memset(entries_, 0, sizeof(entries_));
        nextEvict_ = 0U;
    }

    // Returns true if (bootCount, seq) is strictly newer than the last accepted packet
    // from (type, senderId24), and records it.
    bool accept(uint8_t type, uint32_t senderId24, uint32_t bootCount, uint32_t seq) {
        for (size_t i = 0; i < kCapacity; ++i) {
            if (entries_[i].used && entries_[i].type == type && entries_[i].senderId24 == senderId24) {
                const bool newer = (bootCount > entries_[i].lastBoot) ||
                                   (bootCount == entries_[i].lastBoot && seq > entries_[i].lastSeq);
                if (!newer) return false;
                entries_[i].lastBoot = bootCount;
                entries_[i].lastSeq  = seq;
                return true;
            }
        }
        // First time seeing this authenticated sender: insert into free slot or round-robin evict
        size_t slot = kCapacity;
        for (size_t i = 0; i < kCapacity; ++i) {
            if (!entries_[i].used) {
                slot = i;
                break;
            }
        }
        if (slot == kCapacity) {
            slot = nextEvict_;
            nextEvict_ = (nextEvict_ + 1U) % kCapacity;
        }
        entries_[slot].used       = true;
        entries_[slot].type       = type;
        entries_[slot].senderId24 = senderId24;
        entries_[slot].lastBoot   = bootCount;
        entries_[slot].lastSeq    = seq;
        return true;
    }

private:
    struct Entry {
        bool     used;
        uint8_t  type;
        uint32_t senderId24;
        uint32_t lastBoot;
        uint32_t lastSeq;
    };
    Entry  entries_[kCapacity];
    size_t nextEvict_;
};

} // namespace blelr2
} // namespace techbit
