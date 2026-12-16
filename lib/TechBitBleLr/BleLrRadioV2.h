#pragma once

#include <cstdint>
#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace blelr2 {

struct ReceivedPacketV2 {
    TelemetryPacketV2 pkt;
    int8_t            rssi;
    uint32_t          rxMs;
};

// Connectionless Bluetooth 5.0 Long Range (Coded PHY, 125 kbps) radio wrapper
// built directly on ESP32-S3 Bluedroid Extended Advertising / Extended Scanning API.
class BleLrRadioV2 {
public:
    BleLrRadioV2();

    // Broadcaster role (used by main_module_v2 on tractor & trailer frame)
    bool beginBroadcaster();
    bool broadcastPacket(const TelemetryPacketV2& pkt, uint8_t repeatCount = 4U);

    // Scanner role (used by cab_unit_v2 in cigarette lighter)
    bool beginScanner();
    bool pollReceived(ReceivedPacketV2& out);

    // Immediately stops TX/RX (required on PFAIL_N to preserve capacitor energy for SD flush)
    void stopRadio();

    bool     isReady() const { return ready_; }
    uint32_t txCount() const { return txCount_; }
    uint32_t rxCount() const { return rxCount_; }

private:
    bool     initStack();
    bool     ready_;
    bool     isScanner_;
    uint32_t txCount_;
    uint32_t rxCount_;
};

} // namespace blelr2
} // namespace techbit
