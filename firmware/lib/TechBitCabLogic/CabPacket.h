#pragma once

#include <cstdint>
#include "AesCcm128.h"
#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace cab {

// Builds signed & encrypted 46-byte `CAB` broadcast packets (spec Section 5.3)
// guaranteeing strictly monotonic nonces across reboots (`bootCount` from NVS + `seq`).
class CabPacketBuilder {
public:
    CabPacketBuilder();

    // Must be called once after incrementing & persisting `bootCount` in NVS!
    void init(uint32_t cabId24, uint32_t bootCount);

    // Builds and seals a 46-byte CabPacketV3. Refuses if bootCount == 0 or key is null.
    bool buildAndSeal(const blelr2::CabPayloadV3& payload,
                      const uint8_t fleetKey[crypto::kKeyLen],
                      uint8_t outWire[blelr2::kCabWireSizeV3],
                      blelr2::PacketHeaderV3* outHeader = nullptr);

    uint32_t cabId24() const { return cabId24_; }
    uint32_t bootCount() const { return bootCount_; }
    uint32_t lastSeq() const { return seq_; }

private:
    uint32_t cabId24_;
    uint32_t bootCount_;
    uint32_t seq_;
};

} // namespace cab
} // namespace techbit
