#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

// ============================================================================
// PIN for the USB console. Without a PIN every command works, as on the bench. Once a PIN is set,
// commands that change something need `unlock <pin>` first. It stops a person with a cable and a
// terminal; it does not stop reflashing the chip, that needs secure boot and flash encryption.
// ============================================================================

namespace techbit {

class CliLock {
public:
    static constexpr size_t   kMinPin       = 6U;
    static constexpr size_t   kMaxPin       = 16U;
    static constexpr uint32_t kOpenMs       = 600000U; // Unlocked for ten minutes
    static constexpr uint32_t kFirstDelayMs = 2000U;   // After a wrong PIN; doubles every time
    static constexpr uint32_t kMaxDelayMs   = 300000U;

    enum Result : uint8_t { OK = 0, WRONG = 1, WAIT = 2 };

    // "" removes the PIN. Letters and digits only.
    bool setPin(const char* pin, uint32_t nowMs) {
        const size_t n = pin ? std::strlen(pin) : 0U;
        if (n != 0U && (n < kMinPin || n > kMaxPin)) return false;
        for (size_t i = 0U; i < n; ++i) {
            const char c = pin[i];
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))) return false;
        }
        std::memset(pin_, 0, sizeof(pin_));
        if (n != 0U) std::memcpy(pin_, pin, n);
        open_     = (n != 0U); // Whoever sets a PIN goes on working
        openedMs_ = nowMs;
        return true;
    }

    // After a restart the console starts closed
    void lock() { open_ = false; }

    bool        hasPin() const { return pin_[0] != '\0'; }
    const char* pin() const { return pin_; }

    bool allowed(uint32_t nowMs) {
        if (!hasPin()) return true;
        if (open_ && nowMs - openedMs_ >= kOpenMs) open_ = false;
        return open_;
    }

    Result unlock(const char* pin, uint32_t nowMs) {
        if (!hasPin()) return OK;
        if (delayMs_ != 0U && nowMs - failedMs_ < delayMs_) return WAIT;
        char given[kMaxPin + 1U] = {};
        const size_t n = pin ? std::strlen(pin) : 0U;
        if (n <= kMaxPin && n != 0U) std::memcpy(given, pin, n);
        uint8_t diff = 0U;
        for (size_t i = 0U; i < sizeof(given); ++i) diff |= static_cast<uint8_t>(given[i] ^ pin_[i]);
        if (diff != 0U) {
            failedMs_ = nowMs;
            delayMs_  = (delayMs_ == 0U) ? kFirstDelayMs : (delayMs_ >= kMaxDelayMs / 2U ? kMaxDelayMs : delayMs_ * 2U);
            return WRONG;
        }
        delayMs_  = 0U;
        open_     = true;
        openedMs_ = nowMs;
        return OK;
    }

private:
    char     pin_[kMaxPin + 1U] = {};
    bool     open_     = false;
    uint32_t openedMs_ = 0U;
    uint32_t failedMs_ = 0U;
    uint32_t delayMs_  = 0U;
};

} // namespace techbit
