#pragma once

#include <cstddef>
#include <cstdint>
#include "CabState.h"

namespace techbit {
namespace cabhw {

struct UplinkConfig {
    char ingestUrl[128];
    char deviceKey[64];
    char apn[48];
};

enum OtaDownloadResult : uint8_t {
    OTA_OK          = 0,
    OTA_ERR_NET     = 1,
    OTA_ERR_URL     = 2,
    OTA_ERR_HTTP    = 3,
    OTA_ERR_SIZE    = 4,
    OTA_ERR_MAGIC   = 5,
    OTA_ERR_FLASH   = 6,
    OTA_ERR_SHA256  = 7,
    OTA_ERR_ABORTED = 8,
    OTA_ERR_SIGNATURE = 9
};

const char* otaResultName(OtaDownloadResult r);

// Abstract uplink interface (Spec 9.1) so migrating from SIMCom AT-HTTPS to PPP
// requires zero changes in the rest of the firmware.
class IUplink {
public:
    virtual ~IUplink() = default;

    virtual void configure(const UplinkConfig& cfg) = 0;
    virtual bool begin() = 0;
    virtual void powerDown() = 0;
    virtual bool loadRootCaCert(const char* pemData, size_t pemLen) = 0;

    // Periodic service call from dedicated `modem` FreeRTOS task (may block inside modem task only)
    virtual void step(uint32_t nowMs, bool allowPower) = 0;

    // Posts a JSON ingest batch and returns true ONLY on HTTP 200 with confirmed response body
    virtual bool postIngestJson(const char* jsonBody, size_t bodyLen,
                                char* respOut, size_t respCap) = 0;

    // Streams an OTA firmware binary over HTTPS directly into the inactive ESP32 OTA slot,
    // verifying ESP32 0xE9 magic, exact byte length, and constant-time SHA-256 before finalizing.
    virtual OtaDownloadResult downloadAndFlashOta(const char* devId,
                                                  const cab::OtaOffer& offer,
                                                  bool (*abortCheckFn)() = nullptr) = 0;

    virtual cab::GnssTelemetry latestGnss() const = 0;
    virtual cab::ModemStatusInfo status() const = 0;
};

// Concrete SIMCom A7670E-FASE driver owning UART1 exclusively (GPIO17 RX, GPIO18 TX, 115200 baud).
// Enforces LTE-only mode (`AT+CNMP=38`) to prevent 2G 2A current spikes on USB-C driver chargers.
class SimcomA7670Uplink final : public IUplink {
public:
    SimcomA7670Uplink();

    void configure(const UplinkConfig& cfg) override;
    bool begin() override;
    void powerDown() override;
    bool loadRootCaCert(const char* pemData, size_t pemLen) override;
    void step(uint32_t nowMs, bool allowPower) override;
    bool postIngestJson(const char* jsonBody, size_t bodyLen,
                        char* respOut, size_t respCap) override;
    OtaDownloadResult downloadAndFlashOta(const char* devId,
                                          const cab::OtaOffer& offer,
                                          bool (*abortCheckFn)() = nullptr) override;

    cab::GnssTelemetry latestGnss() const override { return gnss_; }
    cab::ModemStatusInfo status() const override { return status_; }

private:
    enum ModemPhase : uint8_t {
        PHASE_OFF = 0,
        PHASE_POWER_DISCHARGE,
        PHASE_BOOTING,
        PHASE_INIT_AT,
        PHASE_RUNNING,
        PHASE_BACKOFF
    };

    bool sendAt(const char* cmd, const char* expect, uint32_t timeoutMs,
                char* respBuf = nullptr, size_t respCap = 0U);
    bool readHttpBodyChunk(size_t offset, size_t len, uint8_t* outBuf, size_t& outRead);
    void pulsePwrKey(uint32_t ms);
    void pulseReset(uint32_t ms);
    bool isStatusPinActive() const;
    void pollGnss(uint32_t nowMs);
    void pollNetworkStatus(uint32_t nowMs);
    void pollNetworkClock(uint32_t nowMs);
    bool parseCgnssInfo(const char* line, uint32_t nowMs);
    bool parseCclk(const char* line, uint32_t nowMs);
    void triggerRecovery(uint32_t nowMs);

    UplinkConfig         cfg_;
    ModemPhase           phase_;
    uint32_t             phaseStartMs_;
    uint32_t             lastAtOkMs_;
    uint32_t             lastGnssPollMs_;
    uint32_t             lastNetPollMs_;
    uint32_t             backoffMs_;
    uint8_t              resetAttempts_;
    bool                 certLoaded_;

    cab::GnssTelemetry   gnss_;
    cab::ModemStatusInfo status_;
};

} // namespace cabhw
} // namespace techbit
