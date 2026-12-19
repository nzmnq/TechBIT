#include "QueueCodec.h"

#include <cstdio>
#include <cstring>

#include "BlackBoxBuffer.h"
#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace cab {

void formatSlotMetaCode(uint8_t slotMeta, char out[8]) {
    if (!out) return;
    if (slotMeta == 0xFFU) {
        out[0] = '\0';
        return;
    }
    const char prefix = (slotMeta & 0x80U) ? 'P' : 'T';
    const unsigned axle = static_cast<unsigned>((slotMeta >> 4) & 0x07U);
    const char side = (slotMeta & 0x01U) ? 'R' : 'L';
    std::snprintf(out, 8, "%c%u-%c", prefix, axle, side);
}

const char* recordTypeName(uint8_t type) {
    switch (static_cast<IngestRecType>(type)) {
        case REC_ALARM:           return "alarm";
        case REC_MODULE_LOST:     return "module_lost";
        case REC_TRAILER_CHANGED: return "trailer_changed";
        case REC_MOVING_WITH_RED: return "moving_with_red";
        case REC_BOOT:            return "boot";
        default:                  return "state";
    }
}

void formatRecordId(uint32_t bootCount, uint32_t recSeq, char out[24]) {
    if (!out) return;
    std::snprintf(out, 24, "%lu-%lu",
                  static_cast<unsigned long>(bootCount),
                  static_cast<unsigned long>(recSeq));
}

void finalizeIngestRecord(IngestRecordBin& rec) {
    rec.magic0  = kIngestMagic0;
    rec.magic1  = kIngestMagic1;
    rec.version = kIngestVer;
    rec.crc16   = blelr2::computeCrc16(
        reinterpret_cast<const uint8_t*>(&rec),
        sizeof(IngestRecordBin) - sizeof(rec.crc16));
}

bool decodeIngestRecord(const uint8_t* raw, size_t len, IngestRecordBin& out) {
    if (!raw || len < sizeof(IngestRecordBin)) return false;
    std::memcpy(&out, raw, sizeof(IngestRecordBin));
    if (out.magic0 != kIngestMagic0 || out.magic1 != kIngestMagic1 || out.version != kIngestVer) {
        return false;
    }
    const uint16_t expected = blelr2::computeCrc16(
        reinterpret_cast<const uint8_t*>(&out),
        sizeof(IngestRecordBin) - sizeof(out.crc16));
    return out.crc16 == expected;
}

size_t formatIngestBatchJson(const char* devId,
                             const char* fwVer,
                             const IngestRecordBin* recs,
                             size_t count,
                             char* outBuf,
                             size_t outCap) {
    if (!devId || !fwVer || !recs || count == 0U || !outBuf || outCap < 128U) return 0U;

    size_t pos = 0U;
    auto append = [&](const char* str) -> bool {
        const size_t n = std::strlen(str);
        if (pos + n + 1U > outCap) return false;
        std::memcpy(outBuf + pos, str, n);
        pos += n;
        outBuf[pos] = '\0';
        return true;
    };

    char head[128];
    std::snprintf(head, sizeof(head), "{\"v\":1,\"dev\":\"%.15s\",\"fw\":\"%.15s\",\"recs\":[", devId, fwVer);
    if (!append(head)) return 0U;

    for (size_t i = 0; i < count; ++i) {
        const IngestRecordBin& r = recs[i];
        char recId[24];
        char isoUtc[24];
        formatRecordId(r.bootCount, r.recSeq, recId);
        rules::BlackBoxBuffer::formatIsoUtc(r.utcSec, isoUtc);

        char trBuf[9] = {};
        char tlBuf[9] = {};
        char wcBuf[7] = {};
        std::memcpy(trBuf, r.tractorAsset, 8);
        std::memcpy(tlBuf, r.trailerAsset, 8);
        std::memcpy(wcBuf, r.alarmWheelCode, 6);

        const int kmh = (r.speedKmhX10 == blelr2::kSpeedUnknown)
                            ? -1
                            : static_cast<int>((r.speedKmhX10 + 5U) / 10U);
        const double lat = static_cast<double>(r.latE6) * 1e-6;
        const double lon = static_cast<double>(r.lonE6) * 1e-6;

        char item[360];
        std::snprintf(
            item, sizeof(item),
            "%s{\"id\":\"%s\",\"t\":\"%s\",\"type\":\"%s\",\"lat\":%.5f,\"lon\":%.5f,\"kmh\":%d,"
            "\"vbus\":%.2f,\"tractor\":\"%s\",\"trailer\":\"%s\",\"unbound\":%s,"
            "\"alarmId\":%u,\"wheel\":\"%s\",\"reason\":\"%s\",\"wheels\":[",
            (i == 0U) ? "" : ",",
            recId,
            isoUtc,
            recordTypeName(r.type),
            lat,
            lon,
            kmh,
            static_cast<double>(r.vbusMv) * 0.001,
            trBuf,
            tlBuf,
            (r.flags & REC_FLAG_UNBOUND) ? "true" : "false",
            static_cast<unsigned>(r.alarmId),
            wcBuf,
            blelr2::decodeReasonCode(r.reasonCode));
        if (!append(item)) return 0U;

        bool firstW = true;
        for (size_t w = 0; w < 8U; ++w) {
            if (r.wheels[w].slotMeta == 0xFFU) continue;
            char code[8];
            formatSlotMetaCode(r.wheels[w].slotMeta, code);
            char wJson[96];
            std::snprintf(
                wJson, sizeof(wJson),
                "%s{\"w\":\"%s\",\"c\":%.1f,\"vib\":%u,\"sev\":%u}",
                firstW ? "" : ",",
                code,
                static_cast<double>(r.wheels[w].tempDeciC) * 0.1,
                static_cast<unsigned>(r.wheels[w].vibLevel),
                static_cast<unsigned>(r.wheels[w].sev));
            if (!append(wJson)) return 0U;
            firstW = false;
        }
        if (!append("]}")) return 0U;
    }

    if (!append("]}")) return 0U;
    return pos;
}

bool parseIngestAckContainsId(const char* respJson, const char* recId) {
    if (!respJson || !recId || recId[0] == '\0') return false;
    const char* ackKey = std::strstr(respJson, "\"ack\"");
    if (!ackKey) return false;
    const char* openBracket = std::strchr(ackKey, '[');
    if (!openBracket) return false;
    const char* closeBracket = std::strchr(openBracket, ']');
    if (!closeBracket) return false;

    char quoted[32];
    std::snprintf(quoted, sizeof(quoted), "\"%s\"", recId);
    const size_t qLen = std::strlen(quoted);

    const char* p = openBracket;
    while (p < closeBracket) {
        const char* found = std::strstr(p, quoted);
        if (!found || found >= closeBracket) return false;
        if (found + qLen <= closeBracket) return true;
        p = found + 1;
    }
    return false;
}

} // namespace cab
} // namespace techbit
