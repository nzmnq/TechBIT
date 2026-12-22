#pragma once
#include <cstddef>
#include <cstdint>
struct mbedtls_sha256_context {
    uint32_t h[8];
    uint64_t bytes;
    uint8_t buf[64];
};
void mbedtls_sha256_init(mbedtls_sha256_context* c);
void mbedtls_sha256_free(mbedtls_sha256_context* c);
int mbedtls_sha256_starts_ret(mbedtls_sha256_context* c, int is224);
int mbedtls_sha256_update_ret(mbedtls_sha256_context* c, const unsigned char* data, size_t len);
int mbedtls_sha256_finish_ret(mbedtls_sha256_context* c, unsigned char* out);
