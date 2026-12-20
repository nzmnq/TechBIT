#include "SunClock.h"

#include <cmath>

namespace techbit {
namespace cab {

namespace {

static constexpr double kPi     = 3.14159265358979323846;
static constexpr double kDeg2Rad = kPi / 180.0;
static constexpr double kRad2Deg = 180.0 / kPi;

// Howard Hinnant's civil-from-days algorithm (exact, no timezone / mktime dependency)
void civilFromDays(int64_t z, int& y, int& m, int& d) {
    z += 719468;
    const int64_t era = (z >= 0 ? z : z - 146096) / 146097;
    const uint64_t doe = static_cast<uint64_t>(z - era * 146097);
    const uint64_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    y = static_cast<int>(yoe) + static_cast<int>(era) * 400;
    const uint64_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    const uint64_t mp = (5 * doy + 2) / 153;
    d = static_cast<int>(doy - (153 * mp + 2) / 5 + 1);
    m = static_cast<int>(mp + (mp < 10 ? 3 : -9));
    y += (m <= 2) ? 1 : 0;
}

bool isLeapYear(int y) {
    return ((y % 4 == 0) && (y % 100 != 0)) || (y % 400 == 0);
}

int dayOfYear(int y, int m, int d) {
    static constexpr int kCumDays[12] = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    if (m < 1 || m > 12) return 1;
    int doy = kCumDays[m - 1] + d;
    if (m > 2 && isLeapYear(y)) doy += 1;
    return doy;
}

} // namespace

void utcEpochToDate(uint32_t utcSec, int& year, int& month, int& day, int& minuteOfDay) {
    const int64_t days = static_cast<int64_t>(utcSec / 86400UL);
    civilFromDays(days, year, month, day);
    minuteOfDay = static_cast<int>((utcSec % 86400UL) / 60UL);
}

bool computeSunTimesUtc(int year, int month, int day, double latDeg, double lonDeg, SunTimesUtc& out) {
    out = SunTimesUtc{};
    if (latDeg < -89.0 || latDeg > 89.0 || lonDeg < -180.0 || lonDeg > 180.0) {
        return false;
    }

    // NOAA Solar Calculations (General Solar Position Equations, accuracy ~1-2 min at mid-latitudes)
    const int doy = dayOfYear(year, month, day);
    const double daysInYear = isLeapYear(year) ? 366.0 : 365.0;
    const double gamma = (2.0 * kPi / daysInYear) * (static_cast<double>(doy - 1));

    const double eqTime = 229.18 * (0.000075
                                    + 0.001868 * std::cos(gamma)
                                    - 0.032077 * std::sin(gamma)
                                    - 0.014615 * std::cos(2.0 * gamma)
                                    - 0.040849 * std::sin(2.0 * gamma));

    const double decl = 0.006918
                        - 0.399912 * std::cos(gamma)
                        + 0.070257 * std::sin(gamma)
                        - 0.006758 * std::cos(2.0 * gamma)
                        + 0.000907 * std::sin(2.0 * gamma)
                        - 0.002697 * std::cos(3.0 * gamma)
                        + 0.00148  * std::sin(3.0 * gamma);

    const double latRad = latDeg * kDeg2Rad;
    // Standard sunrise/sunset zenith = 90.833 degrees (refraction + solar radius)
    const double cosHa = (std::cos(90.833 * kDeg2Rad) / (std::cos(latRad) * std::cos(decl)))
                         - std::tan(latRad) * std::tan(decl);

    if (cosHa < -1.0 || cosHa > 1.0) {
        // Polar day or polar night
        return false;
    }

    const double haDeg = std::acos(cosHa) * kRad2Deg;
    const double solarNoonUtc = 720.0 - 4.0 * lonDeg - eqTime;

    out.sunriseMinUtc = solarNoonUtc - 4.0 * haDeg;
    out.sunsetMinUtc  = solarNoonUtc + 4.0 * haDeg;
    out.valid         = true;
    return true;
}

bool isDaytimeTheme(uint32_t utcSec, double latDeg, double lonDeg, bool fallbackDay) {
    if (utcSec < 1700000000UL) return fallbackDay;
    if (std::fabs(latDeg) < 1e-4 && std::fabs(lonDeg) < 1e-4) return fallbackDay;

    int y = 0, m = 0, d = 0, minOfDay = 0;
    utcEpochToDate(utcSec, y, m, d, minOfDay);

    SunTimesUtc sun{};
    if (!computeSunTimesUtc(y, m, d, latDeg, lonDeg, sun) || !sun.valid) {
        return fallbackDay;
    }

    // Spec 8.3: Day starts 30 min AFTER sunrise, Night starts 30 min BEFORE sunset
    const double dayStart = sun.sunriseMinUtc + 30.0;
    const double dayEnd   = sun.sunsetMinUtc - 30.0;
    if (dayEnd <= dayStart) {
        return false; // Very short winter day -> stay night
    }
    const double cur = static_cast<double>(minOfDay);
    return (cur >= dayStart) && (cur < dayEnd);
}

} // namespace cab
} // namespace techbit
