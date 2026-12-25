// The cab screen firmware, unmodified, plus a read-only window into its state.
#include "../../../firmware/src/cab_screen_v2/main_cab_screen_v2.cpp"

size_t simProbe(char* out, size_t cap) {
    cab::CabSnapshot s = g_state.snapshot();
    // snapshot() measures GNSS age from the last screen update; between updates the age comes out negative, so ask again here
    if (s.gnss.quality >= 1U && millis() - s.gnss.lastUpdateMs <= 10000U) s.effectiveSpeedKmhX10 = s.gnss.speedKmhX10;
    auto unit = [](const cab::UnitTelemetryState& u, char* b, size_t n) {
        std::snprintf(b, n, "{\"id\":\"%06X\",\"asset\":\"%s\",\"link\":%d,\"rssi\":%d,\"seq\":%u,\"ageMs\":%u,\"alarm\":%u}",
                      static_cast<unsigned>(u.moduleId24), u.assetId, static_cast<int>(u.link), u.rssi, static_cast<unsigned>(u.lastSeq),
                      u.everHeard ? millis() - u.lastRxMs : 0U, static_cast<unsigned>(u.alarmId));
    };
    char tr[200], tl[200];
    unit(s.tractor, tr, sizeof(tr));
    unit(s.trailer, tl, sizeof(tl));
    const int n = std::snprintf(
        out, cap,
        "{\"dev\":\"%s\",\"fw\":\"%s\",\"screen\":%d,\"off\":%d,\"day\":%d,\"sev\":%d,\"wheel\":\"%s\",\"reason\":\"%s\",\"acked\":%d,\"held\":%d,"
        "\"sel\":%d,\"pin\":%d,\"cur\":%d,\"sub\":%d,\"banner\":%d,"
        "\"alarmT\":%.1f,\"alarmD\":%.1f,\"buz\":%d,\"vbus\":%.2f,\"lowVbus\":%d,\"kmh\":%.1f,\"gnss\":%d,\"sv\":%d,\"lat\":%.5f,"
        "\"lon\":%.5f,\"utc\":%u,\"lte\":%d,\"mdmOn\":%d,\"dbm\":%d,\"ok\":%u,\"fail\":%u,\"qA\":%u,\"qS\":%u,\"tx\":%u,\"rx\":%u,"
        "\"prompt\":%d,\"tractor\":%s,\"trailer\":%s}",
        s.devId, s.fwVersion, static_cast<int>(s.screen), s.parkedScreenOff, s.isDayTheme, s.highestSeverity, s.alarmWheelCode,
        blelr2::decodeReasonCode(s.alarmReasonCode), s.redAcked, s.alarmHeld,
        s.selectedWheelIdx, s.selectionPinned, s.menuCursor, s.subMenuCursor, s.redBannerMode, s.alarmTempC, s.alarmDeltaC, static_cast<int>(s.buzzerPattern),
        s.vbusVolts, s.lowVbusWarn, s.effectiveSpeedKmhX10 == blelr2::kSpeedUnknown ? -1.0 : s.effectiveSpeedKmhX10 * 0.1,
        s.gnss.quality, s.gnss.satellites, s.gnss.latDeg, s.gnss.lonDeg, static_cast<unsigned>(s.gnss.utcSec), s.modem.registered,
        s.modem.poweredOn, s.modem.lteRssiDbm, static_cast<unsigned>(s.modem.txSuccessCount), static_cast<unsigned>(s.modem.txFailCount),
        static_cast<unsigned>(s.modem.queueAlarmCount), static_cast<unsigned>(s.modem.queueStateCount),
        static_cast<unsigned>(g_ble.txCount()), static_cast<unsigned>(g_ble.rxCount()), static_cast<int>(s.rehookPrompt.active), tr, tl);
    return n > 0 ? std::min(cap - 1, static_cast<size_t>(n)) : 0;
}
