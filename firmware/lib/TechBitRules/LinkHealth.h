#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdio>

#include "can_protocol_v2.h"
#include "techbit_config.h"

namespace techbit {
namespace health {

// Per-node CAN link & uptime accounting (Spec Section 4.1 Stage 2).
// Kept header-only and heap-free so both s3_master and native host tests share exact logic.
struct NodeLinkDiag {
    uint32_t nodeId;
    uint32_t rxFrames;       // All CAN frames accepted from this node
    uint32_t lostTelemetry;  // Telemetry sets missing by the node's own sequence number
    uint32_t resyncs;        // Node reboots (seq jump > elapsed or heartbeat uptime went backwards)
    uint32_t offlineSec;     // Cumulative seconds offline after the node was seen at least once
    uint32_t lastSeqRxMs;
    uint32_t lastUptimeSec;
    uint32_t lastResyncMs;
    uint8_t  lastSeq;
    bool     haveSeq;
    bool     haveUptime;
    bool     seqResyncPending;
    bool     uptimeResyncPending;
};

struct BusHealthSnapshot {
    uint32_t canRx;
    uint32_t canDropped;
    uint32_t canBusOff;
    uint32_t canRxMissed;
    uint32_t canRxOverrun;
    uint32_t maxLoopMs;
    uint32_t freeHeap;
    bool     sdMounted;
};

static constexpr uint32_t kResyncDedupWindowMs = 6000U;

inline void resetNodeDiag(NodeLinkDiag& d, uint32_t nodeId = 0U) {
    d        = {};
    d.nodeId = nodeId;
}

inline void noteTelemetrySeq(NodeLinkDiag& d, uint8_t seq, uint32_t nowMs) {
    if (d.haveSeq) {
        if (d.uptimeResyncPending) {
            d.uptimeResyncPending = false;
            if (static_cast<uint32_t>(nowMs - d.lastResyncMs) <= kResyncDedupWindowMs) {
                // Heartbeat already counted this reboot: re-anchor seq without counting false loss or a 2nd resync
                d.lastSeq     = seq;
                d.lastSeqRxMs = nowMs;
                return;
            }
        }
        const uint8_t gap = static_cast<uint8_t>(seq - d.lastSeq - 1U);
        if (gap != 0U) {
            // A node sends one telemetry set per second. More missing numbers than seconds elapsed
            // means its counter restarted (reboot), not that this many frames were lost.
            const uint32_t elapsedS = (nowMs - d.lastSeqRxMs + 500U) / 1000U;
            if (gap <= elapsedS + 1U) {
                d.lostTelemetry += gap;
            } else {
                ++d.resyncs;
                d.lastResyncMs     = nowMs;
                d.seqResyncPending = d.haveUptime;
            }
        }
    }
    d.lastSeq     = seq;
    d.lastSeqRxMs = nowMs;
    d.haveSeq     = true;
}

inline void noteHeartbeatUptime(NodeLinkDiag& d, uint32_t uptimeSec, uint32_t nowMs) {
    if (d.haveUptime) {
        if (uptimeSec < d.lastUptimeSec) {
            const bool recentlyCounted =
                d.seqResyncPending &&
                (static_cast<uint32_t>(nowMs - d.lastResyncMs) <= kResyncDedupWindowMs);
            if (recentlyCounted) {
                d.seqResyncPending = false;
            } else {
                ++d.resyncs;
                d.lastResyncMs        = nowMs;
                d.seqResyncPending    = false;
                d.uptimeResyncPending = d.haveSeq;
            }
        } else {
            d.seqResyncPending = false;
        }
    }
    d.lastUptimeSec = uptimeSec;
    d.haveUptime    = true;
}

inline void tickNodeOffline(NodeLinkDiag& d, bool online, uint32_t elapsedSec = 1U) {
    if (d.nodeId != 0U && !online) {
        d.offlineSec += elapsedSec;
    }
}

// Appends ,"health":{...} into dst[pos..dstCap-1]. Guarantees NUL termination and valid
// JSON structure (omits the health block altogether if fewer than 220 bytes remain, and
// stops appending per-node entries while enough space remains for the closing "}}").
inline size_t appendHealthJson(char* dst,
                               size_t dstCap,
                               size_t pos,
                               const BusHealthSnapshot& bus,
                               const NodeLinkDiag* diags,
                               size_t diagCount) {
    if (!dst || dstCap == 0U || pos >= dstCap) return pos;
    if (dstCap - pos < 220U) return pos;

    auto appendChecked = [&](int n) {
        if (pos >= dstCap - 1U) return;
        if (n < 0) {
            dst[pos] = '\0';
            return;
        }
        const size_t avail = (dstCap - 1U) - pos;
        const size_t wrote = (static_cast<size_t>(n) < avail) ? static_cast<size_t>(n) : avail;
        pos += wrote;
    };

    appendChecked(std::snprintf(
        dst + pos, dstCap - pos,
        ",\"health\":{\"can\":{\"rx\":%lu,\"dropped\":%lu,\"busOff\":%lu,\"rxMissed\":%lu,\"rxOverrun\":%lu},"
        "\"maxLoopMs\":%lu,\"freeHeap\":%lu,\"sd\":\"%s\",\"nodes\":{",
        static_cast<unsigned long>(bus.canRx),
        static_cast<unsigned long>(bus.canDropped),
        static_cast<unsigned long>(bus.canBusOff),
        static_cast<unsigned long>(bus.canRxMissed),
        static_cast<unsigned long>(bus.canRxOverrun),
        static_cast<unsigned long>(bus.maxLoopMs),
        static_cast<unsigned long>(bus.freeHeap),
        bus.sdMounted ? "OK" : "ABSENT"));

    bool first = true;
    for (size_t i = 0U; i < diagCount; ++i) {
        if (!diags || diags[i].nodeId == 0U) continue;
        // Max single node entry is ~95 chars; reserve >= 115 bytes so closing "}}" + "}" + NUL always fit.
        if (dstCap - pos <= 115U) break;
        char nid[12];
        can2::formatNodeIdString(diags[i].nodeId, nid);
        appendChecked(std::snprintf(
            dst + pos, dstCap - pos,
            "%s\"%s\":{\"rx\":%lu,\"lost\":%lu,\"resync\":%lu,\"offlineSec\":%lu}",
            first ? "" : ",",
            nid,
            static_cast<unsigned long>(diags[i].rxFrames),
            static_cast<unsigned long>(diags[i].lostTelemetry),
            static_cast<unsigned long>(diags[i].resyncs),
            static_cast<unsigned long>(diags[i].offlineSec)));
        first = false;
    }

    appendChecked(std::snprintf(dst + pos, dstCap - pos, "}}"));
    return pos;
}

} // namespace health
} // namespace techbit
