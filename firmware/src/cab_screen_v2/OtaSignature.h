#pragma once

#include "QueueCodec.h"

namespace techbit {
namespace cabhw {

// True only when the offer carries a signature made with the private release key. The server does not
// have that key, so a person who takes over the server still cannot install their own firmware.
bool verifyOtaSignature(const cab::OtaOffer& offer);

} // namespace cabhw
} // namespace techbit
