#pragma once

#include <cstddef>
#include <cstdint>
#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace cab {

static constexpr size_t   kMaxHeardModules       = 16U;
static constexpr uint32_t kHeardExpireMs         = 180000U; // Forget unheard modules after 3 min
static constexpr uint32_t kRehookGapResetMs      = 15000U;  // Gap > 15 s resets continuous timer
static constexpr uint32_t kRehookContinuousMs    = 60000U;  // Spec 5.2: 60 s continuous before prompt
static constexpr uint32_t kTrailerSilentForRehookMs = 120000U; // Spec 5.2: own trailer silent > 2 min
static constexpr uint16_t kRehookMinSpeedX10     = 100U;    // Spec 5.2: speed > 10.0 km/h

// What the driver sees until a module tells its own name, e.g. "TL_100" for 0xB20100. Such a name is only for the
// screen. Older firmware saved it as if it were real, so one from the flash has to be checked.
void formatPlaceholderAssetId(bool isTrailer, uint32_t moduleId24, char out[8]);
bool isPlaceholderAssetId(bool isTrailer, uint32_t moduleId24, const char* assetId);

struct HeardModuleInfo {
    bool     used;
    uint32_t moduleId24;
    uint8_t  role; // blelr2::ROLE_TRACTOR or ROLE_TRAILER
    char     assetId[8];
    int8_t   rssi;
    uint32_t lastRxMs;
    uint32_t continuousStartMs;
    uint8_t  axleTotalCount;
    uint8_t  axle1Num;
    uint8_t  axle2Num;
};

struct RehookPromptState {
    bool     active;
    uint32_t candidateId24;
    char     candidateAsset[8];
};

// Manages tractor binding (installer service menu), trailer selection (driver menu),
// RSSI-sorted discovery list, and automatic re-hitch prompt (spec Section 5.2).
class PairingManager {
public:
    PairingManager();

    void reset();
    void setPairedTractor(uint32_t moduleId24, const char* assetId = nullptr);
    void setPairedTrailer(uint32_t moduleId24, const char* assetId = nullptr);
    void clearPairedTrailer();

    uint32_t pairedTractorId() const { return pairedTractorId_; }
    uint32_t pairedTrailerId() const { return pairedTrailerId_; }
    // Names that the modules told themselves, "" while unknown
    const char* pairedTractorAsset() const { return pairedTractorAsset_; }
    const char* pairedTrailerAsset() const { return pairedTrailerAsset_; }
    bool isTractorBound() const { return pairedTractorId_ != 0U; }

    // Record an authenticated ModulePacketV3 reception
    void onModuleHeard(uint32_t moduleId24,
                       const blelr2::ModulePayloadV3& body,
                       int8_t rssi,
                       uint32_t nowMs);

    // Periodic housekeeping + re-hitch prompt evaluation (spec 5.2)
    void update(uint32_t nowMs, bool ownTrailerSilentOver2Min, uint16_t speedKmhX10);

    // Collects heard modules matching `role` sorted by strongest RSSI descending
    size_t listHeardByRole(uint8_t role, HeardModuleInfo* out, size_t maxCount, uint32_t nowMs) const;

    const RehookPromptState& rehookPrompt() const { return rehook_; }
    // Driver pressed "Так" -> switches paired trailer and returns true
    bool acceptRehookPrompt();
    // Driver pressed "Ні" -> hides prompt for this candidate
    void dismissRehookPrompt();

private:
    HeardModuleInfo   heard_[kMaxHeardModules];
    uint32_t          pairedTractorId_;
    uint32_t          pairedTrailerId_;
    char              pairedTractorAsset_[8];
    char              pairedTrailerAsset_[8];
    RehookPromptState rehook_;
    uint32_t          dismissedCandidateId_;
};

} // namespace cab
} // namespace techbit
