#pragma once

#include <cstddef>
#include <cstdint>
#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace blelr2 {

struct ReceivedPacketV2 {
    TelemetryPacketV2 pkt;
    int8_t            rssi;
    uint32_t          rxMs;
};

static constexpr size_t kMaxRawFrameBytes = 128U;

// Generic received TechBIT BLE 5.0 Coded PHY manufacturer payload (starts with 'T','B')
struct ReceivedRawFrameV2 {
    uint8_t  data[kMaxRawFrameBytes];
    uint8_t  len;
    int8_t   rssi;
    uint32_t rxMs;
};

// Connectionless Bluetooth 5.0 Long Range (Coded PHY, 125 kbps) radio wrapper
// built directly on ESP32-S3 Bluedroid Extended Advertising / Extended Scanning API.
// Supports legacy simplex modes (broadcaster / scanner) and v3 full-duplex mode
// (simultaneous Coded PHY scanning and Extended Advertising bursts).
class BleLrRadioV2 {
public:
    BleLrRadioV2();

    // Legacy v2 simplex broadcaster (used by bench tools / backward compat)
    bool beginBroadcaster();
    bool broadcastPacket(const TelemetryPacketV2& pkt, uint8_t repeatCount = 4U);

    // Legacy v2 simplex scanner (used by cab_unit_v2)
    bool beginScanner();
    bool pollReceived(ReceivedPacketV2& out);

    // v3 Duplex Coded PHY mode (used by main_module_v2 and cab_screen_v2):
    //   rxTypeFilter: 0 = accept all TechBIT frames, or kPktTypeCab (0x10) / kPktTypeModule (0x01)
    bool beginDuplex(uint8_t rxTypeFilter = 0U);
    bool broadcastRaw(const uint8_t* wire, size_t wireLen, uint8_t repeatCount = 4U);
    bool pollRawFrame(ReceivedRawFrameV2& out);

    // Immediately stops TX/RX (required on PFAIL_N to preserve capacitor energy for SD flush)
    void stopRadio();

    bool     isReady() const { return ready_; }
    bool     isDuplex() const { return canAdv_ && canScan_; }
    uint32_t txCount() const { return txCount_; }
    uint32_t rxCount() const { return rxCount_; }
    uint32_t rxDropped() const;

private:
    bool initStack();
    bool configureExtAdv();
    bool configureExtScan(bool duplexDuty);

    bool     ready_;
    bool     canAdv_;
    bool     canScan_;
    uint32_t txCount_;
    uint32_t rxCount_;
};

} // namespace blelr2
} // namespace techbit
