#include "AesCcm128.h"

#include <cstdio>
#include <cstring>

#if defined(ARDUINO) || defined(ESP_PLATFORM)
#include "mbedtls/aes.h"
#include "mbedtls/ccm.h"
#endif

namespace techbit {
namespace crypto {

bool constantTimeEqual(const uint8_t* a, const uint8_t* b, size_t len) {
    if (!a || !b) return false;
    uint8_t diff = 0U;
    for (size_t i = 0; i < len; ++i) {
        diff |= static_cast<uint8_t>(a[i] ^ b[i]);
    }
    return diff == 0U;
}

namespace {

inline bool isValidTagLen(size_t tagLen) {
    return (tagLen >= 4U) && (tagLen <= 16U) && ((tagLen & 1U) == 0U);
}

inline bool isValidNonceLen(size_t nonceLen) {
    return (nonceLen >= 7U) && (nonceLen <= 13U);
}

inline bool lengthFitsInL(size_t len, size_t L) {
    if (L >= sizeof(size_t)) return true;
    const size_t maxLen = (static_cast<size_t>(1U) << (8U * L)) - 1U;
    return len <= maxLen;
}

inline int hexNibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
    return -1;
}

#if !defined(ARDUINO) && !defined(ESP_PLATFORM)

// ============================================================================
// Standalone FIPS-197 AES-128 (Encrypt-Only) + RFC 3610 CCM for Host/Simulator
// ============================================================================

static constexpr uint8_t kSbox[256] = {
    0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
    0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
    0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
    0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
    0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
    0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
    0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
    0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
    0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
    0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
    0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
    0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
    0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
    0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
    0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
    0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16
};

static constexpr uint8_t kRcon[10] = {
    0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36
};

inline uint8_t xtime(uint8_t x) {
    return static_cast<uint8_t>((x << 1) ^ ((x & 0x80U) ? 0x1BU : 0x00U));
}

void aes128ExpandKey(const uint8_t key[16], uint8_t rk[176]) {
    std::memcpy(rk, key, 16);
    for (size_t i = 4; i < 44; ++i) {
        uint8_t t[4];
        std::memcpy(t, rk + (i - 1U) * 4U, 4);
        if ((i % 4U) == 0U) {
            const uint8_t tmp = t[0];
            t[0] = kSbox[t[1]] ^ kRcon[(i / 4U) - 1U];
            t[1] = kSbox[t[2]];
            t[2] = kSbox[t[3]];
            t[3] = kSbox[tmp];
        }
        for (size_t j = 0; j < 4; ++j) {
            rk[i * 4U + j] = static_cast<uint8_t>(rk[(i - 4U) * 4U + j] ^ t[j]);
        }
    }
}

void aes128EncryptBlock(const uint8_t rk[176], const uint8_t in[16], uint8_t out[16]) {
    uint8_t s[16];
    for (size_t i = 0; i < 16; ++i) {
        s[i] = static_cast<uint8_t>(in[i] ^ rk[i]);
    }

    for (size_t round = 1; round <= 10; ++round) {
        // SubBytes
        for (size_t i = 0; i < 16; ++i) {
            s[i] = kSbox[s[i]];
        }
        // ShiftRows (column-major state)
        uint8_t t;
        t = s[1];  s[1] = s[5];  s[5] = s[9];  s[9] = s[13]; s[13] = t;
        t = s[2];  s[2] = s[10]; s[10] = t;
        t = s[6];  s[6] = s[14]; s[14] = t;
        t = s[15]; s[15] = s[11]; s[11] = s[7]; s[7] = s[3]; s[3] = t;

        // MixColumns (rounds 1..9)
        if (round < 10U) {
            for (size_t col = 0; col < 4; ++col) {
                uint8_t* c = s + col * 4U;
                const uint8_t a0 = c[0], a1 = c[1], a2 = c[2], a3 = c[3];
                const uint8_t x = static_cast<uint8_t>(a0 ^ a1 ^ a2 ^ a3);
                c[0] = static_cast<uint8_t>(a0 ^ x ^ xtime(static_cast<uint8_t>(a0 ^ a1)));
                c[1] = static_cast<uint8_t>(a1 ^ x ^ xtime(static_cast<uint8_t>(a1 ^ a2)));
                c[2] = static_cast<uint8_t>(a2 ^ x ^ xtime(static_cast<uint8_t>(a2 ^ a3)));
                c[3] = static_cast<uint8_t>(a3 ^ x ^ xtime(static_cast<uint8_t>(a3 ^ a0)));
            }
        }

        // AddRoundKey
        const uint8_t* rkp = rk + round * 16U;
        for (size_t i = 0; i < 16; ++i) {
            s[i] ^= rkp[i];
        }
    }
    std::memcpy(out, s, 16);
}

void writeBeCounter(uint8_t* dst, size_t L, size_t val) {
    for (size_t i = 0; i < L; ++i) {
        dst[L - 1U - i] = static_cast<uint8_t>((val >> (8U * i)) & 0xFFU);
    }
}

void cbcMacUpdate(const uint8_t rk[176], uint8_t x[16], const uint8_t block[16]) {
    uint8_t tmp[16];
    for (size_t i = 0; i < 16; ++i) {
        tmp[i] = static_cast<uint8_t>(x[i] ^ block[i]);
    }
    aes128EncryptBlock(rk, tmp, x);
}

void computeCcmMac(const uint8_t rk[176],
                   const uint8_t* nonce,
                   size_t nonceLen,
                   const uint8_t* aad,
                   size_t aadLen,
                   const uint8_t* plain,
                   size_t len,
                   size_t tagLen,
                   uint8_t outMac[16]) {
    const size_t L = 15U - nonceLen;

    // B_0
    uint8_t b0[16] = {};
    b0[0] = static_cast<uint8_t>((aadLen > 0U ? 0x40U : 0x00U) |
                                 (((tagLen - 2U) / 2U) << 3) |
                                 (L - 1U));
    std::memcpy(b0 + 1, nonce, nonceLen);
    writeBeCounter(b0 + 1U + nonceLen, L, len);
    aes128EncryptBlock(rk, b0, outMac);

    // AAD
    if (aadLen > 0U && aad != nullptr) {
        uint8_t blk[16] = {};
        size_t pos = 0;
        if (aadLen < 0xFF00U) {
            blk[0] = static_cast<uint8_t>((aadLen >> 8) & 0xFFU);
            blk[1] = static_cast<uint8_t>(aadLen & 0xFFU);
            pos = 2U;
        } else {
            blk[0] = 0xFFU;
            blk[1] = 0xFEU;
            blk[2] = static_cast<uint8_t>((aadLen >> 24) & 0xFFU);
            blk[3] = static_cast<uint8_t>((aadLen >> 16) & 0xFFU);
            blk[4] = static_cast<uint8_t>((aadLen >> 8) & 0xFFU);
            blk[5] = static_cast<uint8_t>(aadLen & 0xFFU);
            pos = 6U;
        }
        size_t offset = 0;
        while (offset < aadLen) {
            const size_t take = (16U - pos < aadLen - offset) ? (16U - pos) : (aadLen - offset);
            std::memcpy(blk + pos, aad + offset, take);
            pos += take;
            offset += take;
            if (pos == 16U) {
                cbcMacUpdate(rk, outMac, blk);
                std::memset(blk, 0, sizeof(blk));
                pos = 0;
            }
        }
        if (pos > 0U) {
            cbcMacUpdate(rk, outMac, blk);
        }
    }

    // Plaintext blocks
    size_t offset = 0;
    while (offset < len) {
        uint8_t blk[16] = {};
        const size_t take = (len - offset < 16U) ? (len - offset) : 16U;
        std::memcpy(blk, plain + offset, take);
        cbcMacUpdate(rk, outMac, blk);
        offset += take;
    }
}

void applyCcmCtr(const uint8_t rk[176],
                 const uint8_t* nonce,
                 size_t nonceLen,
                 const uint8_t* src,
                 uint8_t* dst,
                 size_t len,
                 uint8_t s0Out[16]) {
    const size_t L = 15U - nonceLen;
    uint8_t ctr[16] = {};
    ctr[0] = static_cast<uint8_t>(L - 1U);
    std::memcpy(ctr + 1, nonce, nonceLen);

    // S_0 for tag blinding
    writeBeCounter(ctr + 1U + nonceLen, L, 0U);
    aes128EncryptBlock(rk, ctr, s0Out);

    // S_1 .. S_m for payload
    size_t offset = 0;
    size_t blockIdx = 1U;
    while (offset < len) {
        writeBeCounter(ctr + 1U + nonceLen, L, blockIdx++);
        uint8_t ks[16];
        aes128EncryptBlock(rk, ctr, ks);
        const size_t take = (len - offset < 16U) ? (len - offset) : 16U;
        for (size_t i = 0; i < take; ++i) {
            dst[offset + i] = static_cast<uint8_t>(src[offset + i] ^ ks[i]);
        }
        offset += take;
    }
}

#endif // !ARDUINO && !ESP_PLATFORM

} // namespace

bool aes128CcmEncrypt(const uint8_t key[kKeyLen],
                      const uint8_t* nonce,
                      size_t nonceLen,
                      const uint8_t* aad,
                      size_t aadLen,
                      const uint8_t* plain,
                      size_t len,
                      uint8_t* cipher,
                      uint8_t* tag,
                      size_t tagLen) {
    if (!key || !nonce || !tag) return false;
    if (len > 0U && (!plain || !cipher)) return false;
    if (aadLen > 0U && !aad) return false;
    if (!isValidNonceLen(nonceLen) || !isValidTagLen(tagLen)) return false;
    const size_t L = 15U - nonceLen;
    if (!lengthFitsInL(len, L)) return false;

#if defined(ARDUINO) || defined(ESP_PLATFORM)
    mbedtls_ccm_context ctx;
    mbedtls_ccm_init(&ctx);
    int rc = mbedtls_ccm_setkey(&ctx, MBEDTLS_CIPHER_ID_AES, key, 128U);
    if (rc == 0) {
        rc = mbedtls_ccm_encrypt_and_tag(&ctx, len, nonce, nonceLen,
                                         aad, aadLen, plain, cipher, tag, tagLen);
    }
    mbedtls_ccm_free(&ctx);
    return rc == 0;
#else
    uint8_t rk[176];
    aes128ExpandKey(key, rk);

    uint8_t mac[16];
    computeCcmMac(rk, nonce, nonceLen, aad, aadLen, plain, len, tagLen, mac);

    uint8_t s0[16];
    applyCcmCtr(rk, nonce, nonceLen, plain, cipher, len, s0);

    for (size_t i = 0; i < tagLen; ++i) {
        tag[i] = static_cast<uint8_t>(mac[i] ^ s0[i]);
    }
    return true;
#endif
}

bool aes128CcmDecrypt(const uint8_t key[kKeyLen],
                      const uint8_t* nonce,
                      size_t nonceLen,
                      const uint8_t* aad,
                      size_t aadLen,
                      const uint8_t* cipher,
                      size_t len,
                      const uint8_t* tag,
                      size_t tagLen,
                      uint8_t* plain) {
    if (!key || !nonce || !tag) return false;
    if (len > 0U && (!cipher || !plain)) return false;
    if (aadLen > 0U && !aad) return false;
    if (!isValidNonceLen(nonceLen) || !isValidTagLen(tagLen)) return false;
    const size_t L = 15U - nonceLen;
    if (!lengthFitsInL(len, L)) return false;

#if defined(ARDUINO) || defined(ESP_PLATFORM)
    mbedtls_ccm_context ctx;
    mbedtls_ccm_init(&ctx);
    int rc = mbedtls_ccm_setkey(&ctx, MBEDTLS_CIPHER_ID_AES, key, 128U);
    if (rc == 0) {
        rc = mbedtls_ccm_auth_decrypt(&ctx, len, nonce, nonceLen,
                                      aad, aadLen, cipher, plain, tag, tagLen);
    }
    mbedtls_ccm_free(&ctx);
    if (rc != 0 && plain && len > 0U) {
        std::memset(plain, 0, len);
    }
    return rc == 0;
#else
    uint8_t rk[176];
    aes128ExpandKey(key, rk);

    uint8_t s0[16];
    applyCcmCtr(rk, nonce, nonceLen, cipher, plain, len, s0);

    uint8_t mac[16];
    computeCcmMac(rk, nonce, nonceLen, aad, aadLen, plain, len, tagLen, mac);

    uint8_t expectedTag[16];
    for (size_t i = 0; i < tagLen; ++i) {
        expectedTag[i] = static_cast<uint8_t>(mac[i] ^ s0[i]);
    }
    if (!constantTimeEqual(expectedTag, tag, tagLen)) {
        if (plain && len > 0U) {
            std::memset(plain, 0, len);
        }
        return false;
    }
    return true;
#endif
}

bool parseHexKey16(const char* hexStr, uint8_t outKey[kKeyLen]) {
    if (!hexStr || !outKey) return false;
    if (std::strlen(hexStr) != 32U) return false;
    for (size_t i = 0; i < kKeyLen; ++i) {
        const int hi = hexNibble(hexStr[i * 2U]);
        const int lo = hexNibble(hexStr[i * 2U + 1U]);
        if (hi < 0 || lo < 0) return false;
        outKey[i] = static_cast<uint8_t>((hi << 4) | lo);
    }
    return true;
}

void keyFingerprint4(const uint8_t key[kKeyLen], char outHex[5]) {
    if (!key || !outHex) return;
    // Domain-separated constant block encrypted under key -> non-reversible 16-bit fingerprint
    static constexpr uint8_t kFpBlock[16] = {
        'T','e','c','h','B','I','T','_','F','P','_','2','0','2','6','!'
    };
    uint8_t out[16] = {};
#if defined(ARDUINO) || defined(ESP_PLATFORM)
    mbedtls_aes_context ctx;
    mbedtls_aes_init(&ctx);
    if (mbedtls_aes_setkey_enc(&ctx, key, 128U) == 0) {
        mbedtls_aes_crypt_ecb(&ctx, MBEDTLS_AES_ENCRYPT, kFpBlock, out);
    }
    mbedtls_aes_free(&ctx);
#else
    uint8_t rk[176];
    aes128ExpandKey(key, rk);
    aes128EncryptBlock(rk, kFpBlock, out);
#endif
    std::snprintf(outHex, 5, "%02X%02X", static_cast<unsigned>(out[0]), static_cast<unsigned>(out[1]));
}

bool runRfc3610SelfTest() {
    // RFC 3610 Section 8 — Packet Vector #1 (M=8, L=2, nonce=13B, AAD=8B, PT=23B)
    static constexpr uint8_t kKey1[16] = {
        0xC0,0xC1,0xC2,0xC3,0xC4,0xC5,0xC6,0xC7,0xC8,0xC9,0xCA,0xCB,0xCC,0xCD,0xCE,0xCF
    };
    static constexpr uint8_t kNonce1[13] = {
        0x00,0x00,0x00,0x03,0x02,0x01,0x00,0xA0,0xA1,0xA2,0xA3,0xA4,0xA5
    };
    static constexpr uint8_t kAad1[8] = {
        0x00,0x01,0x02,0x03,0x04,0x05,0x06,0x07
    };
    static constexpr uint8_t kPt1[23] = {
        0x08,0x09,0x0A,0x0B,0x0C,0x0D,0x0E,0x0F,0x10,0x11,0x12,0x13,0x14,0x15,0x16,0x17,
        0x18,0x19,0x1A,0x1B,0x1C,0x1D,0x1E
    };
    static constexpr uint8_t kCt1[23] = {
        0x58,0x8C,0x97,0x9A,0x61,0xC6,0x63,0xD2,0xF0,0x66,0xD0,0xC2,0xC0,0xF9,0x89,0x80,
        0x6D,0x5F,0x6B,0x61,0xDA,0xC3,0x84
    };
    static constexpr uint8_t kTag1[8] = {
        0x17,0xE8,0xD1,0x2C,0xFD,0xF9,0x26,0xE0
    };

    // RFC 3610 Section 8 — Packet Vector #2 (M=8, L=2, nonce=13B, AAD=8B, PT=24B)
    static constexpr uint8_t kNonce2[13] = {
        0x00,0x00,0x00,0x04,0x03,0x02,0x01,0xA0,0xA1,0xA2,0xA3,0xA4,0xA5
    };
    static constexpr uint8_t kPt2[24] = {
        0x08,0x09,0x0A,0x0B,0x0C,0x0D,0x0E,0x0F,0x10,0x11,0x12,0x13,0x14,0x15,0x16,0x17,
        0x18,0x19,0x1A,0x1B,0x1C,0x1D,0x1E,0x1F
    };
    static constexpr uint8_t kCt2[24] = {
        0x72,0xC9,0x1A,0x36,0xE1,0x35,0xF8,0xCF,0x29,0x1C,0xA8,0x94,0x08,0x5C,0x87,0xE3,
        0xCC,0x15,0xC4,0x39,0xC9,0xE4,0x3A,0x3B
    };
    static constexpr uint8_t kTag2[8] = {
        0xA0,0x91,0xD5,0x6E,0x10,0x40,0x09,0x16
    };

    // RFC 3610 Section 8 — Packet Vector #3 (M=8, L=2, nonce=13B, AAD=8B, PT=25B)
    static constexpr uint8_t kNonce3[13] = {
        0x00,0x00,0x00,0x05,0x04,0x03,0x02,0xA0,0xA1,0xA2,0xA3,0xA4,0xA5
    };
    static constexpr uint8_t kPt3[25] = {
        0x08,0x09,0x0A,0x0B,0x0C,0x0D,0x0E,0x0F,0x10,0x11,0x12,0x13,0x14,0x15,0x16,0x17,
        0x18,0x19,0x1A,0x1B,0x1C,0x1D,0x1E,0x1F,0x20
    };
    static constexpr uint8_t kCt3[25] = {
        0x51,0xB1,0xE5,0xF4,0x4A,0x19,0x7D,0x1D,0xA4,0x6B,0x0F,0x8E,0x2D,0x28,0x2A,0xE8,
        0x71,0xE8,0x38,0xBB,0x64,0xDA,0x85,0x96,0x57
    };
    static constexpr uint8_t kTag3[8] = {
        0x4A,0xDA,0xA7,0x6F,0xBD,0x9F,0xB0,0xC5
    };

    auto checkVec = [](const uint8_t* nonce, const uint8_t* pt, const uint8_t* ctExp,
                       const uint8_t* tagExp, size_t len) -> bool {
        uint8_t ct[32] = {};
        uint8_t tag[8] = {};
        uint8_t ptOut[32] = {};

        if (!aes128CcmEncrypt(kKey1, nonce, 13U, kAad1, sizeof(kAad1), pt, len, ct, tag, 8U)) {
            return false;
        }
        if (!constantTimeEqual(ct, ctExp, len) || !constantTimeEqual(tag, tagExp, 8U)) {
            return false;
        }
        if (!aes128CcmDecrypt(kKey1, nonce, 13U, kAad1, sizeof(kAad1), ct, len, tag, 8U, ptOut)) {
            return false;
        }
        if (!constantTimeEqual(ptOut, pt, len)) {
            return false;
        }

        // Flip 1 bit in tag -> must fail and zero output
        uint8_t badTag[8];
        std::memcpy(badTag, tag, 8U);
        badTag[7] ^= 0x01U;
        if (aes128CcmDecrypt(kKey1, nonce, 13U, kAad1, sizeof(kAad1), ct, len, badTag, 8U, ptOut)) {
            return false;
        }

        // Flip 1 bit in AAD -> must fail
        uint8_t badAad[8];
        std::memcpy(badAad, kAad1, 8U);
        badAad[0] ^= 0x80U;
        if (aes128CcmDecrypt(kKey1, nonce, 13U, badAad, sizeof(badAad), ct, len, tag, 8U, ptOut)) {
            return false;
        }
        return true;
    };

    if (!checkVec(kNonce1, kPt1, kCt1, kTag1, sizeof(kPt1))) return false;
    if (!checkVec(kNonce2, kPt2, kCt2, kTag2, sizeof(kPt2))) return false;
    if (!checkVec(kNonce3, kPt3, kCt3, kTag3, sizeof(kPt3))) return false;
    return true;
}

} // namespace crypto
} // namespace techbit
