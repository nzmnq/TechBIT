#pragma once

#include <cstdint>
#include "CabState.h"

namespace techbit {
namespace cab {

// Spec Section 12 discrete showcase scenarios (keys '1'..'9' in PC simulator)
enum DemoScenarioId : uint8_t {
    DEMO_NORMAL       = 1, // Everything healthy, 78 km/h, 3-axle trailer
    DEMO_YELLOW       = 2, // Trailer P3-L overheating yellow warning (74 C, dT +29 C)
    DEMO_RED          = 3, // Trailer P3-L critical red brake lock (104 C)
    DEMO_TRAILER_LOST = 4, // Trailer silent > 2 min (outline + "—")
    DEMO_LOW_VBUS     = 5, // Weak USB charger (4.45 V)
    DEMO_NO_GNSS      = 6, // No GNSS fix (status icon visible, fallback speed)
    DEMO_PARKED       = 7, // Parked > 5 min (screen sleeping)
    DEMO_REHOOK       = 8, // Re-hitch prompt ("Новий причіп TL_050?")
    DEMO_UNCONFIGURED = 9  // Fresh unit before tractor binding
};

// Shared Demo Script driving BOTH on-device Demo Mode (spec Section 11: ~60 s loop)
// and PC Simulator scenario presets 1..9 (spec Section 12).
class DemoScript {
public:
    DemoScript();

    void resetLoop(CabState& state, uint32_t startMs);
    void stepLoop(CabState& state, uint32_t nowMs);

    // Loads one of the 9 discrete verification scenarios cleanly into `state`
    void applyScenario(DemoScenarioId id, CabState& state, uint32_t nowMs);

    // Keeps a static interactive scenario alive with 1 Hz heartbeats without resetting UI state
    void keepScenarioAlive(DemoScenarioId id, CabState& state, uint32_t nowMs);

private:
    uint32_t startMs_;
    uint32_t lastInjectMs_;
    uint32_t seq_;
    bool     ackedThisCycle_;
};

} // namespace cab
} // namespace techbit
