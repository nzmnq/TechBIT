#pragma once

#include <cstddef>
#include <cstdint>

// ============================================================================
// TechBIT AES-128-CCM (RFC 3610) Authenticated Encryption
//   - On ESP32 (ARDUINO / ESP_PLATFORM): backed by hardware-accelerated mbedtls_ccm
//   - On Native Host (PC unit tests & simulator): standalone FIPS-197 + RFC 3610 C++17
// Zero heap allocation, constant-time tag verification, RFC 3610 self-test vectors.
// ============================================================================

namespace techbit {
namespace crypto {

static constexpr size_t kKeyLen   = 16U; // 128-bit fleet key
static constexpr size_t kNonceLen = 13U; // RFC 3610 L=2 -> 13-byte nonce
static constexpr size_t kMicLen   = 8U;  // 64-bit authentication tag

// Encrypts `plain` (length `len`) with associated data `aad` (`aadLen`),
// writing `len` ciphertext bytes to `cipher` and `tagLen` MIC bytes to `tag`.
// Supports in-place (`cipher == plain`). `tagLen` must be in {4,6,8,10,12,14,16},
// `nonceLen` must be in {7..13}.
bool aes128CcmEncrypt(const uint8_t key[kKeyLen],
                      const uint8_t* nonce,
                      size_t nonceLen,
                      const uint8_t* aad,
                      size_t aadLen,
                      const uint8_t* plain,
                      size_t len,
                      uint8_t* cipher,
                      uint8_t* tag,
                      size_t tagLen);

// Decrypts and verifies `cipher` (`len`) with `aad` (`aadLen`) and `tag` (`tagLen`).
// Returns true ONLY if authentication tag matches; on failure, `plain` is zeroed.
bool aes128CcmDecrypt(const uint8_t key[kKeyLen],
                      const uint8_t* nonce,
                      size_t nonceLen,
                      const uint8_t* aad,
                      size_t aadLen,
                      const uint8_t* cipher,
                      size_t len,
                      const uint8_t* tag,
                      size_t tagLen,
                      uint8_t* plain);

// Runs official RFC 3610 Section 8 Packet Vectors #1, #2, #3 + tamper rejection checks.
// Used both by unit tests (`native_test`) and on-device CLI (`selftest crypto`).
bool runRfc3610SelfTest();

// Parses exactly 32 hexadecimal characters into a 16-byte fleet key.
bool parseHexKey16(const char* hexStr, uint8_t outKey[kKeyLen]);

// Computes a non-reversible 4-character uppercase hex fingerprint of a 16-byte key
// (safe to display in `status` without leaking raw key material).
void keyFingerprint4(const uint8_t key[kKeyLen], char outHex[5]);

// Constant-time memory comparison (true if equal).
bool constantTimeEqual(const uint8_t* a, const uint8_t* b, size_t len);

} // namespace crypto
} // namespace techbit
