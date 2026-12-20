#pragma once

#include <cstdint>

namespace techbit {
namespace cab {

struct SunTimesUtc {
    bool   valid;
    double sunriseMinUtc; // Minutes since 00:00 UTC (can be slightly < 0 or > 1440 across midnight)
    double sunsetMinUtc;  // Minutes since 00:00 UTC
};

// Breaks a Unix UTC epoch (seconds since 1970-01-01) into calendar date + minute of day.
void utcEpochToDate(uint32_t utcSec, int& year, int& month, int& day, int& minuteOfDay);

// Computes NOAA approximate sunrise & sunset times in UTC minutes for given date and coordinates.
bool computeSunTimesUtc(int year, int month, int day, double latDeg, double lonDeg, SunTimesUtc& out);

// Spec 8.3: Day theme activates 30 min AFTER sunrise and Night activates 30 min BEFORE sunset.
// Without valid UTC/coordinates, returns `fallbackDay`.
bool isDaytimeTheme(uint32_t utcSec, double latDeg, double lonDeg, bool fallbackDay);

} // namespace cab
} // namespace techbit
