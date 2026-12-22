#pragma once

#include <cstdint>
#include "RuleEngine.h"

namespace techbit {

// SDMMC 1-bit microSD logger with Q101 MOSFET power switch (SD_PWR_N = GPIO47)
// for TechBIT main_module_v2 rev A.
//
// Strictly follows hardware power rules in `origin/scheme:docs/comm-node-v2-spec.md` (Section 19):
//  - On boot/recovery: hold CLK/CMD/D0 LOW and SD_PWR_N HIGH (OFF) for 1000 ms so C68 discharges via R150.
//  - Power ON: SD_PWR_N = LOW, wait 10 ms (Q101 opens in 2..6 ms), then mount SD_MMC 1-bit @ 10 MHz.
//  - Before power OFF: unmount SD_MMC, force CLK/CMD/D0 LOW (prevents phantom back-powering), then SD_PWR_N = HIGH.
class SdMmcLoggerV2 {
public:
    SdMmcLoggerV2();
    ~SdMmcLoggerV2();

    // Runs mandatory 1 s cold-power-cycle discharge before mounting card.
    bool begin(uint32_t bootId);
    bool remount();

    // Fast shutdown on PFAIL_N (unmounts cleanly and cuts MOSFET power).
    void powerOffCard();

    void logSystemEvent(uint32_t uptimeMs, const char* message);

    void logTelemetrySnapshot(const char* utcIso,
                              uint32_t uptimeMs,
                              float vinV,
                              float cjcLeftC,
                              float cjcRightC,
                              const rules::CabinIndicatorState& ind,
                              const rules::TrackedAxleNode* nodes,
                              uint8_t maxNodes);

    bool saveAnomalyBurst(uint32_t seq,
                          const char* wheelCode,
                          const char* severity,
                          const char* jsonPayload);

    void refreshUsageStats();

    bool     isMounted() const { return mounted_; }
    uint32_t totalMb() const { return totalMb_; }
    uint32_t usedMb() const { return usedMb_; }
    uint32_t loggedRows() const { return loggedRows_; }
    uint32_t savedEvents() const { return savedEvents_; }

private:
    bool mountInternal(bool coldDischarge1s);
    bool ensureDirectories();
    void groundSignalPins();
    void handleIoError();

    bool     mounted_;
    bool     driverBegun_;
    bool     telemetryPrepared_;
    uint32_t bootId_;
    uint32_t totalMb_;
    uint32_t usedMb_;
    uint32_t loggedRows_;
    uint32_t savedEvents_;
};

} // namespace techbit
