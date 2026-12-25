#include "QueueCodec.h"

#include <cctype>
#include <cstdio>
#include <cstdlib>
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

bool isUploadDue(uint32_t alarmCount, uint32_t stateCount, bool stateUrgent, uint32_t sinceLastTryMs) {
    if (sinceLastTryMs < kUploadPauseMs) return false;
    if (alarmCount > 0U || stateCount >= kIngestBatchMaxRecords) return true;
    return stateCount > 0U && (stateUrgent || sinceLastTryMs >= kStateUploadWaitMs);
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

        const int kmh = (r.speedKmhX10 > 2200U) // unknown, or an impossible value stored by older firmware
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
            const bool isOpen   = (r.wheels[w].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U;
            const bool isSilent = (r.wheels[w].flags & blelr2::WHL_FLAG_SILENT) != 0U;
            char wJson[112];
            std::snprintf(
                wJson, sizeof(wJson),
                "%s{\"w\":\"%s\",\"c\":%.1f,\"vib\":%u,\"sev\":%u%s%s}",
                firstW ? "" : ",",
                code,
                static_cast<double>(r.wheels[w].tempDeciC) * 0.1,
                static_cast<unsigned>(r.wheels[w].vibLevel),
                static_cast<unsigned>(r.wheels[w].sev),
                isOpen ? ",\"open\":true" : "",
                isSilent ? ",\"silent\":true" : "");
            if (!append(wJson)) return 0U;
            firstW = false;
        }
        if (!append((r.flags & REC_FLAG_ALARMS_MUTED) != 0U ? "],\"muted\":true" : "]")) return 0U;
        if (r.alarmSev != 0U) {
            char sevJson[20];
            std::snprintf(sevJson, sizeof(sevJson), ",\"alarmSev\":%u", static_cast<unsigned>(r.alarmSev));
            if (!append(sevJson)) return 0U;
        }
        if (!append("}")) return 0U;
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

namespace {

int hexVal(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
    return -1;
}

bool extractJsonStringInRange(const char* start,
                              const char* end,
                              const char* keyToken,
                              char* outBuf,
                              size_t outCap) {
    if (!start || !end || start >= end || !keyToken || !outBuf || outCap < 2U) return false;
    outBuf[0] = '\0';
    const size_t kLen = std::strlen(keyToken);
    const char* p = start;
    while (p < end) {
        const char* hit = std::strstr(p, keyToken);
        if (!hit || hit >= end) return false;
        const char* q = hit + kLen;
        while (q < end && (*q == ' ' || *q == '\t' || *q == '\r' || *q == '\n')) ++q;
        if (q >= end || *q != ':') {
            p = hit + 1;
            continue;
        }
        ++q;
        while (q < end && (*q == ' ' || *q == '\t' || *q == '\r' || *q == '\n')) ++q;
        if (q >= end || *q != '"') return false;
        ++q;
        size_t w = 0U;
        while (q < end && *q != '"') {
            unsigned char ch = static_cast<unsigned char>(*q);
            if (ch == '\\') {
                ++q;
                if (q >= end) return false;
                // Only accept simple JSON string escapes used in URLs (`\/`)
                if (*q == '/' || *q == '\\' || *q == '"') {
                    ch = static_cast<unsigned char>(*q);
                } else {
                    return false;
                }
            }
            if (ch < 0x20U || ch == 0x7FU) return false; // Reject control chars / CRLF injection
            if (w + 1U >= outCap) return false;          // Reject silent truncation!
            outBuf[w++] = static_cast<char>(ch);
            ++q;
        }
        if (q >= end || *q != '"') return false;
        outBuf[w] = '\0';
        return w > 0U;
    }
    return false;
}

bool extractJsonU32InRange(const char* start,
                           const char* end,
                           const char* keyToken,
                           uint32_t& outVal) {
    if (!start || !end || start >= end || !keyToken) return false;
    const size_t kLen = std::strlen(keyToken);
    const char* p = start;
    while (p < end) {
        const char* hit = std::strstr(p, keyToken);
        if (!hit || hit >= end) return false;
        const char* q = hit + kLen;
        while (q < end && (*q == ' ' || *q == '\t' || *q == '\r' || *q == '\n')) ++q;
        if (q >= end || *q != ':') {
            p = hit + 1;
            continue;
        }
        ++q;
        while (q < end && (*q == ' ' || *q == '\t' || *q == '\r' || *q == '\n')) ++q;
        if (q >= end || !std::isdigit(static_cast<unsigned char>(*q))) return false;
        unsigned long long acc = 0ULL;
        while (q < end && std::isdigit(static_cast<unsigned char>(*q))) {
            acc = acc * 10ULL + static_cast<unsigned long long>(*q - '0');
            if (acc > 0xFFFFFFFFULL) return false;
            ++q;
        }
        // Require a valid JSON value terminator after the integer digits (reject e.g. `918432abc`)
        if (q < end && *q != ',' && *q != '}' && *q != ']' &&
            *q != ' ' && *q != '\t' && *q != '\r' && *q != '\n') {
            return false;
        }
        outVal = static_cast<uint32_t>(acc);
        return true;
    }
    return false;
}

bool parseSemverParts(const char* ver, unsigned& maj, unsigned& min, unsigned& pat) {
    if (!ver || ver[0] == '\0') return false;
    if (*ver == 'v' || *ver == 'V') ++ver;
    unsigned a = 0U, b = 0U, c = 0U;
    int consumed = 0;
    if (std::sscanf(ver, "%u.%u.%u%n", &a, &b, &c, &consumed) < 3) return false;
    if (consumed <= 0 || ver[consumed] != '\0') return false;
    if (a > 999U || b > 999U || c > 999U) return false;
    maj = a;
    min = b;
    pat = c;
    return true;
}

} // namespace

bool parseHexBytes(const char* hex, uint8_t* out, size_t outLen) {
    if (!hex || !out) return false;
    if (std::strlen(hex) != outLen * 2U) return false;
    for (size_t i = 0U; i < outLen; ++i) {
        const int hi = hexVal(hex[i * 2U]);
        const int lo = hexVal(hex[i * 2U + 1U]);
        if (hi < 0 || lo < 0) return false;
        out[i] = static_cast<uint8_t>((hi << 4) | lo);
    }
    return true;
}

bool parseHexSha256(const char* hex64, uint8_t out[32]) {
    return parseHexBytes(hex64, out, 32U);
}

size_t formatOtaSignedText(const OtaOffer& offer, char* out, size_t outCap) {
    if (!out || outCap == 0U) return 0U;
    const int n = std::snprintf(out, outCap, "TechBIT-OTA|1|cab_screen_v2|%s|%s|%lu",
                                offer.ver, offer.sha256Hex, static_cast<unsigned long>(offer.sizeBytes));
    return (n > 0 && static_cast<size_t>(n) < outCap) ? static_cast<size_t>(n) : 0U;
}

bool isNewerSemver(const char* currentVer, const char* offerVer) {
    unsigned cMaj = 0U, cMin = 0U, cPat = 0U;
    unsigned oMaj = 0U, oMin = 0U, oPat = 0U;
    if (!parseSemverParts(currentVer, cMaj, cMin, cPat)) return false;
    if (!parseSemverParts(offerVer, oMaj, oMin, oPat)) return false;
    if (oMaj != cMaj) return oMaj > cMaj;
    if (oMin != cMin) return oMin > cMin;
    return oPat > cPat;
}

bool parseIngestOtaOffer(const char* respJson, OtaOffer& out) {
    std::memset(&out, 0, sizeof(out));
    if (!respJson) return false;

    const char* fwKey = std::strstr(respJson, "\"fw\"");
    if (!fwKey) return false;
    const char* p = fwKey + 4;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
    if (*p != ':') return false;
    ++p;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
    if (*p != '{') return false; // `"fw":null` or non-object -> no offer

    // Locate matching closing brace (flat JSON object, tracking escaped quotes accurately)
    const char* objStart = p + 1;
    const char* cur = objStart;
    bool inStr = false;
    bool escaped = false;
    int depth = 1;
    while (*cur != '\0' && depth > 0) {
        if (inStr) {
            if (escaped) {
                escaped = false;
            } else if (*cur == '\\') {
                escaped = true;
            } else if (*cur == '"') {
                inStr = false;
            }
        } else {
            if (*cur == '"') inStr = true;
            else if (*cur == '{') ++depth;
            else if (*cur == '}') --depth;
        }
        if (depth > 0) ++cur;
    }
    if (depth != 0) return false;
    const char* objEnd = cur;

    OtaOffer parsed{};
    if (!extractJsonStringInRange(objStart, objEnd, "\"ver\"", parsed.ver, sizeof(parsed.ver))) return false;
    if (!extractJsonStringInRange(objStart, objEnd, "\"url\"", parsed.url, sizeof(parsed.url))) return false;
    if (!extractJsonStringInRange(objStart, objEnd, "\"sha256\"", parsed.sha256Hex, sizeof(parsed.sha256Hex))) return false;
    if (!extractJsonU32InRange(objStart, objEnd, "\"size\"", parsed.sizeBytes)) return false;

    // A missing or malformed signature leaves sigHex empty: the offer is shown, but never installed
    uint8_t sig[64];
    if (!extractJsonStringInRange(objStart, objEnd, "\"sig\"", parsed.sigHex, sizeof(parsed.sigHex)) ||
        !parseHexBytes(parsed.sigHex, sig, sizeof(sig))) {
        parsed.sigHex[0] = '\0';
    }

    unsigned maj = 0U, min = 0U, pat = 0U;
    if (!parseSemverParts(parsed.ver, maj, min, pat)) return false;
    uint8_t digest[32];
    if (!parseHexSha256(parsed.sha256Hex, digest)) return false;
    if (parsed.sizeBytes < kOtaMinImageBytes || parsed.sizeBytes > kOtaMaxImageBytes) return false;

    // Normalize sha256Hex to lowercase and reject spaces/quotes in URL
    for (size_t i = 0U; i < 64U; ++i) {
        parsed.sha256Hex[i] = static_cast<char>(std::tolower(static_cast<unsigned char>(parsed.sha256Hex[i])));
    }
    for (const char* u = parsed.url; *u != '\0'; ++u) {
        const unsigned char c = static_cast<unsigned char>(*u);
        if (c <= 0x20U || c == '"' || c == '\'' || c == 0x7FU) return false;
    }

    parsed.valid = true;
    out = parsed;
    return true;
}

bool resolveOtaUrl(const char* ingestUrl, const char* offerUrl, char* outUrl, size_t outCap) {
    if (!offerUrl || offerUrl[0] == '\0' || !outUrl || outCap < 16U) return false;
    outUrl[0] = '\0';

    // Always validate URL characters directly (never rely solely on parseIngestOtaOffer)
    for (const char* u = offerUrl; *u != '\0'; ++u) {
        const unsigned char c = static_cast<unsigned char>(*u);
        if (c <= 0x20U || c == '"' || c == '\'' || c == '\\' || c == 0x7FU) return false;
    }

    auto extractOriginLen = [](const char* url) -> size_t {
        if (!url) return 0U;
        const char* schemeEnd = std::strstr(url, "://");
        if (!schemeEnd) return 0U;
        const char* hostStart = schemeEnd + 3;
        if (*hostStart == '\0' || *hostStart == '/') return 0U;
        const char* pathStart = std::strchr(hostStart, '/');
        return pathStart ? static_cast<size_t>(pathStart - url) : std::strlen(url);
    };

    const size_t ingestOriginLen = extractOriginLen(ingestUrl);
    if (!isHttpsUrl(ingestUrl)) return false; // Firmware never travels over plain HTTP

    auto startsWithHttp = [](const char* s) -> bool {
        if (!s) return false;
        static constexpr const char kHttp[] = "http://";
        for (size_t i = 0U; i < 7U; ++i) {
            if (std::tolower(static_cast<unsigned char>(s[i])) != static_cast<unsigned char>(kHttp[i])) {
                return false;
            }
        }
        return true;
    };

    const bool offerIsHttps = isHttpsUrl(offerUrl);
    if (offerIsHttps || startsWithHttp(offerUrl)) {
        if (!offerIsHttps) return false;
        const size_t offerOriginLen = extractOriginLen(offerUrl);
        if (offerOriginLen == 0U) return false;
        // Security: enforce same-origin with ingestUrl so X-Device-Key is never sent to third-party hosts!
        if (ingestOriginLen > 0U) {
            if (offerOriginLen != ingestOriginLen) return false;
            for (size_t i = 0U; i < ingestOriginLen; ++i) {
                if (std::tolower(static_cast<unsigned char>(offerUrl[i])) !=
                    std::tolower(static_cast<unsigned char>(ingestUrl[i]))) {
                    return false;
                }
            }
        }
        if (std::strlen(offerUrl) + 1U > outCap) return false;
        std::snprintf(outUrl, outCap, "%s", offerUrl);
        return true;
    }
    if (offerUrl[0] == '/' && offerUrl[1] != '/') {
        if (ingestOriginLen == 0U) return false;
        const size_t offerLen = std::strlen(offerUrl);
        if (ingestOriginLen + offerLen + 1U > outCap) return false;
        std::memcpy(outUrl, ingestUrl, ingestOriginLen);
        std::memcpy(outUrl + ingestOriginLen, offerUrl, offerLen);
        outUrl[ingestOriginLen + offerLen] = '\0';
        return true;
    }
    return false;
}

bool isHttpsUrl(const char* url) {
    if (!url) return false;
    static constexpr const char kHttps[] = "https://";
    for (size_t i = 0U; i < 8U; ++i) {
        const unsigned char c = static_cast<unsigned char>(url[i]);
        if (c == '\0' || std::tolower(c) != static_cast<unsigned char>(kHttps[i])) {
            return false;
        }
    }
    return true;
}

bool canSendIngestWithTls(const char* url, bool tlsReady) {
    if (!url || url[0] == '\0') return false;
    if (isHttpsUrl(url)) {
        return tlsReady;
    }
    return true;
}

uint32_t utcDateTimeToEpoch(int y, int m, int d, int hh, int mm, int ss) {
    if (y < 2020 || y > 2069 || m < 1 || m > 12 || d < 1 ||
        hh < 0 || hh > 23 || mm < 0 || mm > 59 || ss < 0 || ss > 59) {
        return 0U;
    }
    static constexpr int kDaysInMonth[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    const bool leap = ((y % 4 == 0) && (y % 100 != 0)) || (y % 400 == 0);
    const int maxD = kDaysInMonth[m - 1] + ((m == 2 && leap) ? 1 : 0);
    if (d > maxD) return 0U;

    // Howard Hinnant civil-from-days inverse algorithm
    y -= (m <= 2) ? 1 : 0;
    const int64_t era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = (153U * static_cast<unsigned>(m + (m > 2 ? -3 : 9)) + 2U) / 5U +
                         static_cast<unsigned>(d) - 1U;
    const unsigned doe = yoe * 365U + yoe / 4U - yoe / 100U + doy;
    const int64_t days = era * 146097LL + static_cast<int64_t>(doe) - 719468LL;
    if (days < 0) return 0U;
    const int64_t sec = days * 86400LL + hh * 3600LL + mm * 60LL + ss;
    if (sec < 0 || sec > 0xFFFFFFFFLL) return 0U;
    return static_cast<uint32_t>(sec);
}

bool parseModemCclkUtc(const char* resp, uint32_t& outUtcSec) {
    outUtcSec = 0U;
    if (!resp) return false;
    const char* p = std::strstr(resp, "+CCLK:");
    if (!p) return false;
    p += 6;
    while (*p == ' ' || *p == '\t') ++p;
    if (*p != '"') return false;
    ++p;

    auto parseTwoDigits = [](const char* s, int& out) -> bool {
        if (!std::isdigit(static_cast<unsigned char>(s[0])) ||
            !std::isdigit(static_cast<unsigned char>(s[1]))) {
            return false;
        }
        out = (s[0] - '0') * 10 + (s[1] - '0');
        return true;
    };

    // Strict "yy/MM/dd,hh:mm:ss" (17 chars) followed by optional "+zz"/"-zz" and closing '"'
    int yy = 0, mo = 0, dd = 0, hh = 0, mm = 0, ss = 0;
    if (!parseTwoDigits(p, yy) || p[2] != '/' ||
        !parseTwoDigits(p + 3, mo) || p[5] != '/' ||
        !parseTwoDigits(p + 6, dd) || p[8] != ',' ||
        !parseTwoDigits(p + 9, hh) || p[11] != ':' ||
        !parseTwoDigits(p + 12, mm) || p[14] != ':' ||
        !parseTwoDigits(p + 15, ss)) {
        return false;
    }

    // Reject unset modem RTC years (e.g. 70/01/01 = 1970 or 80/01/06 = 1980, NOT 2070/2080)
    if (yy < 24 || yy > 69) return false;

    int64_t tzOffsetSec = 0;
    const char* tz = p + 17;
    if (*tz == '+' || *tz == '-') {
        const int64_t sign = (*tz == '+') ? 1LL : -1LL;
        int quarters = 0;
        if (!parseTwoDigits(tz + 1, quarters) || quarters > 56) {
            return false;
        }
        if (tz[3] != '"') return false;
        tzOffsetSec = sign * static_cast<int64_t>(quarters) * 900LL; // 1 quarter-hour = 15 min = 900 s
    } else if (*tz != '"') {
        return false;
    }

    const uint32_t localEp = utcDateTimeToEpoch(2000 + yy, mo, dd, hh, mm, ss);
    if (localEp == 0U) return false;

    // 3GPP TS 27.007: +CCLK reports local time = UTC + tzOffset -> UTC = local - tzOffset
    const int64_t utcEp = static_cast<int64_t>(localEp) - tzOffsetSec;
    if (utcEp < 1700000000LL || utcEp > 0xFFFFFFFFLL) return false;

    outUtcSec = static_cast<uint32_t>(utcEp);
    return true;
}

} // namespace cab
} // namespace techbit
