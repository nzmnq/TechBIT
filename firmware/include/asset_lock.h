#pragma once

#include <cstdint>
#include <cstdio>
#include <cstring>

// ============================================================================
// Which tractor (or trailer) of the fleet is ours, by asset ID. With an ID set by hand only that one
// counts. Without it the first one heard is ours, but not forever: at a depot that may be the
// neighbour, and then our own alarms would never come through.
// ============================================================================

namespace techbit {

class AssetLock {
public:
    static constexpr uint32_t kReleaseMs = 120000U; // Silent this long: another one may take the place

    void configure(const char* id) {
        std::snprintf(set_, sizeof(set_), "%.7s", id ? id : "");
        heard_[0] = '\0';
        locked_   = false;
    }

    // True when a packet with this asset ID is for us. `holdsAlarm`: an alarm that the driver has not
    // confirmed yet is on the screen; it must not disappear because another truck drives by.
    bool accept(const char* id, uint32_t rxMs, bool holdsAlarm) {
        if (set_[0] != '\0') return std::strncmp(id, set_, 7) == 0;
        if (locked_ && std::strncmp(id, heard_, 7) != 0 && (holdsAlarm || rxMs - lastMs_ < kReleaseMs)) return false;
        std::snprintf(heard_, sizeof(heard_), "%.7s", id);
        locked_ = true;
        lastMs_ = rxMs;
        return true;
    }

    bool        isSet() const { return set_[0] != '\0'; }
    const char* configured() const { return set_; }
    const char* current() const { return isSet() ? set_ : heard_; } // "" until something is heard

private:
    char     set_[8]   = {};
    char     heard_[8] = {};
    bool     locked_   = false;
    uint32_t lastMs_   = 0U;
};

} // namespace techbit
