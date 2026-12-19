#include "CabPacket.h"

namespace techbit {
namespace cab {

CabPacketBuilder::CabPacketBuilder()
    : cabId24_(0U),
      bootCount_(0U),
      seq_(0U) {}

void CabPacketBuilder::init(uint32_t cabId24, uint32_t bootCount) {
    cabId24_   = cabId24 & 0xFFFFFFU;
    bootCount_ = bootCount;
    seq_       = 0U;
}

bool CabPacketBuilder::buildAndSeal(const blelr2::CabPayloadV3& payload,
                                    const uint8_t fleetKey[crypto::kKeyLen],
                                    uint8_t outWire[blelr2::kCabWireSizeV3],
                                    blelr2::PacketHeaderV3* outHeader) {
    if (bootCount_ == 0U || !fleetKey || !outWire) {
        return false;
    }
    blelr2::PacketHeaderV3 hdr{};
    hdr.magic0     = blelr2::kMagic0;
    hdr.magic1     = blelr2::kMagic1;
    hdr.version    = blelr2::kProtocolVerV3;
    hdr.type       = blelr2::kPktTypeCab;
    hdr.senderId24 = cabId24_;
    hdr.bootCount  = bootCount_;
    hdr.seq        = ++seq_;

    if (!blelr2::sealCabPacketV3(hdr, payload, fleetKey, outWire)) {
        return false;
    }
    if (outHeader) {
        *outHeader = hdr;
    }
    return true;
}

} // namespace cab
} // namespace techbit
