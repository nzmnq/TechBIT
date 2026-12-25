#pragma once

#include <cstddef>
#include <cstdint>

namespace techbit {
namespace cab {

enum IngestRecType : uint8_t {
    REC_STATE           = 0,
    REC_ALARM           = 1,
    REC_MODULE_LOST     = 2,
    REC_TRAILER_CHANGED = 3,
    REC_MOVING_WITH_RED = 4,
    REC_BOOT            = 5
};

static constexpr uint8_t REC_FLAG_UNBOUND        = 0x01;
static constexpr uint8_t REC_FLAG_GNSS_VALID     = 0x02;
static constexpr uint8_t REC_FLAG_TRACTOR_ONLINE = 0x04;
static constexpr uint8_t REC_FLAG_TRAILER_ONLINE = 0x08;
static constexpr uint8_t REC_FLAG_LOW_VBUS       = 0x10;
static constexpr uint8_t REC_FLAG_ALARMS_MUTED   = 0x20; // A module of this truck records alarms but does not warn the driver

static constexpr uint8_t kIngestMagic0 = 'T';
static constexpr uint8_t kIngestMagic1 = 'R';
static constexpr uint8_t kIngestVer    = 1U;

#pragma pack(push, 1)
struct IngestWheelBin {
    int16_t  tempDeciC;    // Signed 0.1 C
    uint16_t vibRmsX100;   // 0.01 mm/s
    uint8_t  vibLevel;     // 0=normal, 1=elevated, 2=high
    uint8_t  sev;          // Canonical Spec 9.3: 0=green, 1=stale/shadow, 2=yellow, 3=red
    uint8_t  slotMeta;     // bit7: 0=T/1=P, bits4..6: axleNum(1..4), bit0: 0=L/1=R, 0xFF=unused
    uint8_t  flags;        // WHL_FLAG_*
};

// Fixed 128-byte binary record for LittleFS ring files (`state.bin` & `alarm.bin`, spec 9.2)
struct IngestRecordBin {
    uint8_t        magic0;            // 'T'
    uint8_t        magic1;            // 'R'
    uint8_t        version;           // 1
    uint8_t        type;              // IngestRecType
    uint32_t       bootCount;         // NVS boot counter
    uint32_t       recSeq;            // Monotonic sequence since boot
    uint32_t       utcSec;            // UTC epoch seconds (0 if unknown)
    int32_t        latE6;             // Latitude * 1e6
    int32_t        lonE6;             // Longitude * 1e6
    uint16_t       speedKmhX10;       // Speed * 10 (0xFFFF = unknown)
    uint16_t       vbusMv;            // USB input voltage (mV)
    int8_t         tractorRssi;       // dBm
    int8_t         trailerRssi;       // dBm
    uint8_t        flags;             // REC_FLAG_*
    uint8_t        reasonCode;        // blelr2::ReasonCode
    char           tractorAsset[8];   // e.g. "TR_001"
    char           trailerAsset[8];   // e.g. "TL_042"
    IngestWheelBin wheels[8];         // Up to 8 sensed wheels (4 tractor + 4 trailer)
    char           alarmWheelCode[6]; // e.g. "P3-L"
    uint16_t       alarmId;           // Active alarmId
    uint8_t        fwMajor;
    uint8_t        fwMinor;
    uint8_t        fwPatch;
    uint8_t        alarmSev;          // Of the alarm named above: 2=yellow, 3=red; 0=none, or from older firmware
    uint8_t        reserved[2];
    uint16_t       crc16;             // CRC-16/CCITT-FALSE over preceding 126 bytes
};
#pragma pack(pop)

static_assert(sizeof(IngestWheelBin) == 8U, "IngestWheelBin must be 8 bytes");
static_assert(sizeof(IngestRecordBin) == 128U, "IngestRecordBin must be exactly 128 bytes (spec 9.2)");

inline uint8_t packSlotMeta(bool isTrailer, uint8_t axleNum, bool isRight) {
    return static_cast<uint8_t>((isTrailer ? 0x80U : 0x00U) |
                                ((axleNum & 0x07U) << 4) |
                                (isRight ? 0x01U : 0x00U));
}

void formatSlotMetaCode(uint8_t slotMeta, char out[8]);
const char* recordTypeName(uint8_t type);
void formatRecordId(uint32_t bootCount, uint32_t recSeq, char out[24]);

// Seals header + CRC-16 in place.
void finalizeIngestRecord(IngestRecordBin& rec);

// Validates magic, version, and CRC-16. Returns false on corrupt/erased slot.
bool decodeIngestRecord(const uint8_t* raw, size_t len, IngestRecordBin& out);

// Upload batch (spec 9.1) and the JSON buffer it needs: a record with eight wheels takes up to 873 bytes.
static constexpr size_t   kIngestBatchMaxRecords = 5U;
static constexpr size_t   kIngestBatchJsonCap    = 4608U;
static constexpr uint32_t kUploadPauseMs         = 5000U;  // Between two tries
static constexpr uint32_t kStateUploadWaitMs     = 60000U; // A state waits this long for others to share the upload

// Is it time to upload? Alarms and an urgent state only keep the pause between two tries.
bool isUploadDue(uint32_t alarmCount, uint32_t stateCount, bool stateUrgent, uint32_t sinceLastTryMs);

// Serializes 1..N records into exact spec 9.3 JSON envelope:
// {"v":1,"dev":"CAB_A1B2C3","fw":"3.0.0","recs":[...]}
// Returns written length (excluding null terminator), or 0 on buffer overflow.
size_t formatIngestBatchJson(const char* devId,
                             const char* fwVer,
                             const IngestRecordBin* recs,
                             size_t count,
                             char* outBuf,
                             size_t outCap);

// Returns true iff server response JSON contains `"ack":[... "<recId>" ...]` (spec 9.1).
bool parseIngestAckContainsId(const char* respJson, const char* recId);

// Dual 3 MB OTA slots (`app0`/`app1` = 0x300000 in `partitions_cab_screen_8mb.csv`).
static constexpr uint32_t kOtaMinImageBytes = 65536U;
static constexpr uint32_t kOtaMaxImageBytes = 3145728U;

// Parsed `"fw": {"ver":..., "url":..., "sha256":..., "size":...}` offer from `/api/ingest`.
struct OtaOffer {
    bool     valid;
    char     ver[16];
    char     url[192];
    char     sha256Hex[65];
    uint32_t sizeBytes;
    char     sigHex[129];   // ECDSA P-256 signature r||s; empty when the server sent none
};

// Parses optional `"fw":{...}` OTA offer from `/api/ingest` response JSON (zero heap).
// Returns false on `"fw":null`, missing/invalid fields, bad SHA-256 hex, or out-of-range size.
bool parseIngestOtaOffer(const char* respJson, OtaOffer& out);

// The text a release signature covers. It names the board and the version as well as the image, so the
// server cannot pass an old signed image off as a new one. Returns the length, or 0 if it does not fit.
size_t formatOtaSignedText(const OtaOffer& offer, char* out, size_t outCap);

// Decodes exactly 2 * outLen hex characters.
bool parseHexBytes(const char* hex, uint8_t* out, size_t outLen);

// Strictly compares semantic versions `major.minor.patch` (returns true iff offerVer > currentVer).
bool isNewerSemver(const char* currentVer, const char* offerVer);

// Resolves absolute or relative (`/api/ota/download/...`) OTA URL against `ingestUrl`.
// The result is always HTTPS on the ingest host; plain HTTP and control characters are rejected.
bool resolveOtaUrl(const char* ingestUrl, const char* offerUrl, char* outUrl, size_t outCap);

// Decodes an exact 64-character hex SHA-256 digest into 32 raw bytes.
bool parseHexSha256(const char* hex64, uint8_t out[32]);

// Case-insensitive check for "https://" URL scheme.
bool isHttpsUrl(const char* url);

// Returns false when an HTTPS ingest endpoint is configured before a Root CA cert is loaded
// into the modem TLS context (prevents unverified cellular MITM uploads).
bool canSendIngestWithTls(const char* url, bool tlsReady);

// Validates civil UTC date/time (2020..2069) and converts to Unix epoch seconds, or 0 on invalid input.
uint32_t utcDateTimeToEpoch(int year, int month, int day, int hour, int min, int sec);

// Parses 3GPP TS 27.007 `+CCLK: "yy/MM/dd,hh:mm:ss[+/-zz]"` into UTC Unix epoch seconds,
// subtracting the quarter-hour timezone offset (`zz * 15 min`) and rejecting unset RTC dates (70/80).
bool parseModemCclkUtc(const char* resp, uint32_t& outUtcSec);

} // namespace cab
} // namespace techbit
