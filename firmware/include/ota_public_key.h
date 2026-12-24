#pragma once

#include <cstdint>

// Public half of the release key (ECDSA P-256, x || y). `scripts/ota_sign.py keygen` rewrites this file.
// All zeros mean that no key exists yet: the cab screen then refuses every update over the air.
static constexpr uint8_t kOtaPublicKey[64] = {};
