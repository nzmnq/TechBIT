#include "Pairing.h"

#include <cstdio>
#include <cstring>

namespace techbit {
namespace cab {

void formatPlaceholderAssetId(bool isTrailer, uint32_t moduleId24, char out[8]) {
    std::snprintf(out, 8, "%s_%03X", isTrailer ? "TL" : "TR", static_cast<unsigned>(moduleId24 & 0xFFFU));
}

bool isPlaceholderAssetId(bool isTrailer, uint32_t moduleId24, const char* assetId) {
    char placeholder[8];
    formatPlaceholderAssetId(isTrailer, moduleId24, placeholder);
    return assetId && std::strcmp(assetId, placeholder) == 0;
}

PairingManager::PairingManager() {
    reset();
}

void PairingManager::reset() {
    std::memset(heard_, 0, sizeof(heard_));
    pairedTractorId_ = 0U;
    pairedTrailerId_ = 0U;
    pairedTractorAsset_[0] = '\0';
    pairedTrailerAsset_[0] = '\0';
    rehook_ = RehookPromptState{};
    dismissedCandidateId_ = 0U;
}

void PairingManager::setPairedTractor(uint32_t moduleId24, const char* assetId) {
    pairedTractorId_ = moduleId24 & 0xFFFFFFU;
    if (assetId && assetId[0] != '\0') {
        if (assetId != pairedTractorAsset_) {
            std::snprintf(pairedTractorAsset_, sizeof(pairedTractorAsset_), "%.7s", assetId);
        }
    } else if (pairedTractorId_ == 0U) {
        pairedTractorAsset_[0] = '\0';
    } else {
        // Fill from heard table if available
        for (size_t i = 0; i < kMaxHeardModules; ++i) {
            if (heard_[i].used && heard_[i].moduleId24 == pairedTractorId_) {
                std::snprintf(pairedTractorAsset_, sizeof(pairedTractorAsset_), "%.7s", heard_[i].assetId);
                return;
            }
        }
        pairedTractorAsset_[0] = '\0';
    }
}

void PairingManager::setPairedTrailer(uint32_t moduleId24, const char* assetId) {
    pairedTrailerId_ = moduleId24 & 0xFFFFFFU;
    rehook_ = RehookPromptState{};
    dismissedCandidateId_ = 0U;
    if (pairedTrailerId_ == 0U) {
        pairedTrailerAsset_[0] = '\0';
        return;
    }
    if (assetId && assetId[0] != '\0') {
        if (assetId != pairedTrailerAsset_) {
            std::snprintf(pairedTrailerAsset_, sizeof(pairedTrailerAsset_), "%.7s", assetId);
        }
    } else {
        for (size_t i = 0; i < kMaxHeardModules; ++i) {
            if (heard_[i].used && heard_[i].moduleId24 == pairedTrailerId_) {
                std::snprintf(pairedTrailerAsset_, sizeof(pairedTrailerAsset_), "%.7s", heard_[i].assetId);
                return;
            }
        }
        pairedTrailerAsset_[0] = '\0';
    }
}

void PairingManager::clearPairedTrailer() {
    setPairedTrailer(0U, nullptr);
}

void PairingManager::onModuleHeard(uint32_t moduleId24,
                                   const blelr2::ModulePayloadV3& body,
                                   int8_t rssi,
                                   uint32_t nowMs) {
    const uint32_t id = moduleId24 & 0xFFFFFFU;
    if (id == 0U) return;

    // Update cached asset ID if this is our paired module
    if (id == pairedTractorId_ && body.assetId[0] != '\0') {
        std::snprintf(pairedTractorAsset_, sizeof(pairedTractorAsset_), "%.7s", body.assetId);
    }
    if (id == pairedTrailerId_ && body.assetId[0] != '\0') {
        std::snprintf(pairedTrailerAsset_, sizeof(pairedTrailerAsset_), "%.7s", body.assetId);
    }

    int slot = -1;
    int oldestSlot = 0;
    uint32_t oldestAge = 0U;
    bool haveOldest = false;
    for (size_t i = 0; i < kMaxHeardModules; ++i) {
        if (heard_[i].used && heard_[i].moduleId24 == id) {
            slot = static_cast<int>(i);
            break;
        }
        if (!heard_[i].used && slot < 0) {
            slot = static_cast<int>(i);
        }
        if (heard_[i].used) {
            const uint32_t age = nowMs - heard_[i].lastRxMs; // unsigned wraparound-safe across 49.7-day rollover
            if (!haveOldest || age > oldestAge) {
                oldestAge  = age;
                oldestSlot = static_cast<int>(i);
                haveOldest = true;
            }
        }
    }
    if (slot < 0) slot = oldestSlot;

    HeardModuleInfo& h = heard_[slot];
    const bool existing = (h.used && h.moduleId24 == id);
    const bool gapTooLong = !existing || (nowMs - h.lastRxMs > kRehookGapResetMs);
    if (gapTooLong) {
        h.continuousStartMs = nowMs;
    }

    h.used           = true;
    h.moduleId24     = id;
    h.role           = body.role;
    std::snprintf(h.assetId, sizeof(h.assetId), "%.7s", body.assetId);
    h.rssi           = rssi;
    h.lastRxMs       = nowMs;
    h.axleTotalCount = body.axleTotalCount;
    h.axle1Num       = body.axle1Num;
    h.axle2Num       = body.axle2Num;
}

void PairingManager::update(uint32_t nowMs, bool ownTrailerSilentOver2Min, uint16_t speedKmhX10) {
    // Expire stale heard entries
    for (size_t i = 0; i < kMaxHeardModules; ++i) {
        if (heard_[i].used && (nowMs - heard_[i].lastRxMs > kHeardExpireMs)) {
            if (rehook_.active && rehook_.candidateId24 == heard_[i].moduleId24) {
                rehook_ = RehookPromptState{};
            }
            heard_[i].used = false;
        }
    }

    // Spec 5.2 Re-hitch prompt:
    // Own trailer silent > 2 min, speed > 10 km/h, another trailer heard continuously >= 60 s
    const bool speedOk = (speedKmhX10 != blelr2::kSpeedUnknown) && (speedKmhX10 > kRehookMinSpeedX10);
    if (!ownTrailerSilentOver2Min || !speedOk) {
        rehook_ = RehookPromptState{};
        return;
    }

    int bestIdx = -1;
    for (size_t i = 0; i < kMaxHeardModules; ++i) {
        const HeardModuleInfo& h = heard_[i];
        if (!h.used || h.role != blelr2::ROLE_TRAILER) continue;
        if (h.moduleId24 == pairedTrailerId_) continue;
        if (h.moduleId24 == dismissedCandidateId_) continue;
        if (nowMs - h.lastRxMs > kRehookGapResetMs) continue;
        if (nowMs - h.continuousStartMs < kRehookContinuousMs) continue;
        if (bestIdx < 0 || h.rssi > heard_[bestIdx].rssi) {
            bestIdx = static_cast<int>(i);
        }
    }

    if (bestIdx >= 0) {
        rehook_.active        = true;
        rehook_.candidateId24 = heard_[bestIdx].moduleId24;
        std::snprintf(rehook_.candidateAsset, sizeof(rehook_.candidateAsset),
                      "%.7s", heard_[bestIdx].assetId);
    } else {
        rehook_ = RehookPromptState{};
    }
}

size_t PairingManager::listHeardByRole(uint8_t role,
                                       HeardModuleInfo* out,
                                       size_t maxCount,
                                       uint32_t nowMs) const {
    if (!out || maxCount == 0U) return 0U;
    size_t n = 0U;
    for (size_t i = 0; i < kMaxHeardModules; ++i) {
        if (!heard_[i].used || heard_[i].role != role) continue;
        if (nowMs - heard_[i].lastRxMs > kHeardExpireMs) continue;
        if (n < maxCount) {
            out[n++] = heard_[i];
        }
    }
    // Simple insertion sort by strongest RSSI descending (N <= 16)
    for (size_t i = 1; i < n; ++i) {
        const HeardModuleInfo key = out[i];
        size_t j = i;
        while (j > 0U && out[j - 1U].rssi < key.rssi) {
            out[j] = out[j - 1U];
            --j;
        }
        out[j] = key;
    }
    return n;
}

bool PairingManager::acceptRehookPrompt() {
    if (!rehook_.active || rehook_.candidateId24 == 0U) return false;
    const uint32_t newId = rehook_.candidateId24;
    char newAsset[8];
    std::snprintf(newAsset, sizeof(newAsset), "%.7s", rehook_.candidateAsset);
    setPairedTrailer(newId, newAsset);
    return true;
}

void PairingManager::dismissRehookPrompt() {
    if (!rehook_.active) return;
    dismissedCandidateId_ = rehook_.candidateId24;
    rehook_ = RehookPromptState{};
}

} // namespace cab
} // namespace techbit
