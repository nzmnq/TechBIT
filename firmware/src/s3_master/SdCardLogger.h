#pragma once

#include <FS.h>
#include <cstdint>
#include "RuleEngine.h"

class SPIClass;

namespace techbit {

// Dedicated HSPI (SPI3) microSD card logger. Every power-up gets its own boot id (a counter kept
// in NVS by the master), and the id is part of each file name, so a new ignition cycle can never
// overwrite or interleave with an older one even though the unit has no real-time clock:
//   /techbit/log_<boot/100>/telemetry_b<boot>.csv   continuous 1 Hz CSV telemetry of this boot
//                                             (100 boots per folder keeps FAT directory scans short)
//   /techbit/events/evt_b<boot>_<seq>_<wheel>.json   immediate JSON anomaly bursts
//   /techbit/system.log                       one line per boot / remount (proves the card works)
class SdCardLogger {
public:
    SdCardLogger();
    ~SdCardLogger();

    bool begin(uint32_t bootId);
    bool remount();

    // Appends "<boot>,<uptime_ms>,<message>" to /techbit/system.log
    void logSystemEvent(uint32_t uptimeMs, const char* message);

    void logTelemetrySnapshot(const char* utcIso,
                              uint32_t uptimeMs,
                              const rules::CabinIndicatorState& ind,
                              const rules::TrackedAxleNode* nodes,
                              uint8_t maxNodes);

    bool saveAnomalyBurst(uint32_t seq,
                          const char* wheelCode,
                          const char* severity,
                          const char* jsonPayload);

    void flushTelemetry();
    void refreshUsageStats();

    bool     isMounted() const { return mounted_; }
    uint32_t totalMb() const { return totalMb_; }
    uint32_t usedMb() const { return usedMb_; }
    uint32_t loggedRows() const { return loggedRows_; }
    uint32_t savedEvents() const { return savedEvents_; }

private:
    bool mountInternal();
    bool ensureDirectories();
    void closeTelemetryFile();

    SPIClass* spi_;
    File      telemetryFile_;
    bool      spiStarted_;
    bool      mounted_;
    bool      telemetryPrepared_; // Folder + CSV header of this boot's file already checked on this mount
    uint32_t  bootId_;
    uint32_t  lastFlushMs_;
    uint32_t  totalMb_;
    uint32_t  usedMb_;
    uint32_t  loggedRows_;
    uint32_t  savedEvents_;
};

} // namespace techbit
