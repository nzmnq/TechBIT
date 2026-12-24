#include "OtaSignature.h"

#include "ota_public_key.h"

#if __has_include("mbedtls/ecdsa.h")
#include "mbedtls/bignum.h"
#include "mbedtls/ecdsa.h"
#include "mbedtls/ecp.h"
#include "mbedtls/sha256.h"
#include "mbedtls/version.h"
#endif

namespace techbit {
namespace cabhw {

bool verifyOtaSignature(const cab::OtaOffer& offer) {
    uint8_t any = 0U;
    for (uint8_t b : kOtaPublicKey) any |= b;
    uint8_t sig[64];
    char    text[160];
    const size_t textLen = cab::formatOtaSignedText(offer, text, sizeof(text));
    if (any == 0U || textLen == 0U || !cab::parseHexBytes(offer.sigHex, sig, sizeof(sig))) return false;

#if __has_include("mbedtls/ecdsa.h")
    uint8_t hash[32];
#if MBEDTLS_VERSION_MAJOR >= 3
    if (mbedtls_sha256(reinterpret_cast<const uint8_t*>(text), textLen, hash, 0) != 0) return false;
#else
    if (mbedtls_sha256_ret(reinterpret_cast<const uint8_t*>(text), textLen, hash, 0) != 0) return false;
#endif
    uint8_t point[65];
    point[0] = 0x04; // Uncompressed point
    for (size_t i = 0U; i < 64U; ++i) point[i + 1U] = kOtaPublicKey[i];

    mbedtls_ecp_group grp;
    mbedtls_ecp_point q;
    mbedtls_mpi r, s;
    mbedtls_ecp_group_init(&grp);
    mbedtls_ecp_point_init(&q);
    mbedtls_mpi_init(&r);
    mbedtls_mpi_init(&s);
    const bool ok = mbedtls_ecp_group_load(&grp, MBEDTLS_ECP_DP_SECP256R1) == 0 &&
                    mbedtls_ecp_point_read_binary(&grp, &q, point, sizeof(point)) == 0 &&
                    mbedtls_ecp_check_pubkey(&grp, &q) == 0 &&
                    mbedtls_mpi_read_binary(&r, sig, 32U) == 0 &&
                    mbedtls_mpi_read_binary(&s, sig + 32, 32U) == 0 &&
                    mbedtls_ecdsa_verify(&grp, hash, sizeof(hash), &q, &r, &s) == 0;
    mbedtls_mpi_free(&s);
    mbedtls_mpi_free(&r);
    mbedtls_ecp_point_free(&q);
    mbedtls_ecp_group_free(&grp);
    return ok;
#else
    return false; // The device simulator has no ECDSA: it refuses updates
#endif
}

} // namespace cabhw
} // namespace techbit
