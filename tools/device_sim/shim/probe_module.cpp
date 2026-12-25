// The tractor/trailer module firmware, unmodified, plus a read-only window into its variables.
#include "../../../firmware/src/main_module_v2/main_module_v2.cpp"

namespace {
struct Json {
    char* p;
    size_t cap, n = 0;
    void add(const char* fmt, ...) __attribute__((format(printf, 2, 3))) {
        if (n >= cap) return;
        va_list ap;
        va_start(ap, fmt);
        const int k = std::vsnprintf(p + n, cap - n, fmt, ap);
        va_end(ap);
        if (k > 0) n = std::min(cap - 1, n + static_cast<size_t>(k));
    }
};
} // namespace

size_t simProbe(char* out, size_t cap) {
    Json j{out, cap};
    const auto& ind = g_rules.indicator();
    const auto& c = g_rules.config();
    j.add("{\"id\":\"%06X\",\"asset\":\"%s\",\"trailer\":%d,\"boot\":%u,\"key\":%d,\"truck\":%d,\"vin\":%.2f,\"usb\":%d,\"pfail\":%d,"
          "\"kl15\":%d,\"cjc\":[%.2f,%.2f],\"sd\":%d,\"rows\":%u,\"tx\":%u,\"rx\":%u,\"rej\":%u,\"cabKmh\":%.1f,\"alarm\":%u,\"ack\":%u,"
          "\"sev\":%d,\"wheel\":\"%s\",\"det\":%d,\"wins\":%u,\"silent\":%d,",
          static_cast<unsigned>(g_moduleId24), g_assetId, g_role == blelr2::ROLE_TRAILER, static_cast<unsigned>(g_bootId), g_fleetKeySet,
          c.vehicleClass == rules::VEHICLE_TRUCK, g_vinV, g_usbOnly, g_pfailLatched, g_kl15On, g_temps.cjcLeftC, g_temps.cjcRightC,
          g_sd.isMounted(), static_cast<unsigned>(g_sd.loggedRows()), static_cast<unsigned>(g_ble.txCount()),
          static_cast<unsigned>(g_cabRxAccepted), static_cast<unsigned>(g_cabRxRejected), g_cabSpeedValid ? g_cabSpeedKmh : -1.0f,
          static_cast<unsigned>(g_activeAlarmId), static_cast<unsigned>(g_cabAckAlarmId), static_cast<int>(ind.driverSeverity),
          ind.wheelCode, static_cast<int>(ind.detectedSeverity), static_cast<unsigned>(g_winCount), c.silentPilotMode);
    j.add("\"cfg\":{\"dtWarn\":%.1f,\"dtCrit\":%.1f,\"tWarn\":%.1f,\"tCrit\":%.1f,\"vWarn\":%.2f,\"vCrit\":%.2f,\"ratio\":%.2f,"
          "\"kurt\":%.2f,\"hf\":%.2f,\"zWarn\":%.1f,\"zCrit\":%.1f,\"brgRatio\":%.2f,\"yMs\":%u,\"blMin\":%u,"
          "\"axWarn\":%.1f,\"axCrit\":%.1f,\"evWarn\":%.1f,\"evCrit\":%.1f,\"gapK\":%.2f,\"gapFrom\":%.1f,\"calmMs\":%u},\"axles\":[",
          c.axleTempDeltaWarnC, c.axleTempDeltaCritC, c.tempWarnC, c.tempCritC, c.vibWarnRmsMmS, c.vibCritRmsMmS, c.vibDeltaRatioWarn,
          c.kurtosisWarn, c.hfEnergyWarn, c.zScoreWarn, c.zScoreCrit, kVibRatioBearingMin, static_cast<unsigned>(c.yellowConfirmMs),
          static_cast<unsigned>(c.baselineMinSamples), c.crossAxleDeltaWarnC, c.crossAxleDeltaCritC, c.evenHeatWarnC, c.evenHeatCritC,
          kTempGapGrowth, kTempGapGrowthStartC, static_cast<unsigned>(kAlarmClearMs));
    bool first = true;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const auto& n = g_rules.nodes()[i];
        if (!n.used) continue;
        const auto& t = n.telemetry;
        j.add("%s{\"slot\":%d,\"yMs\":%u,\"rMs\":%u,\"yCalm\":%u,\"rCalm\":%u,\"y\":%d,\"r\":%d,\"hotR\":%d,\"flags\":%u,\"reason\":\"%s\",\"w\":[", first ? "" : ",",
              static_cast<int>(n.slot), static_cast<unsigned>(n.yellowAccumMs), static_cast<unsigned>(n.redAccumMs),
              static_cast<unsigned>(n.yellowCalmMs), static_cast<unsigned>(n.redCalmMs), n.yellowLatched,
              n.redLatched, n.rightIsHotSide, static_cast<unsigned>(t.statusFlags), n.lastReason[0] ? n.lastReason : "NORMAL");
        for (int r = 0; r < 2; ++r) {
            const auto& b = r ? n.baseRight : n.baseLeft;
            j.add("%s{\"t\":%.2f,\"rms\":%.3f,\"peak\":%.2f,\"crest\":%.2f,\"kurt\":%.2f,\"hf\":%.3f,\"dom\":%u,\"z\":%.2f,\"mean\":%.3f,"
                  "\"std\":%.3f,\"n\":%u,\"ready\":%d,\"moving\":%d,\"mute\":%d}",
                  r ? "," : "", r ? t.tempRightC : t.tempLeftC, r ? t.vibRmsRight : t.vibRmsLeft, r ? t.vibPeakRight : t.vibPeakLeft,
                  r ? t.crestRight : t.crestLeft, r ? t.kurtosisRight : t.kurtosisLeft, r ? t.hfEnergyRight : t.hfEnergyLeft,
                  static_cast<unsigned>(r ? t.domFreqRightHz : t.domFreqLeftHz), b.lastZScore, b.meanRms, b.stdRms,
                  static_cast<unsigned>(b.samples), b.ready, b.moving, b.silent);
        }
        j.add("]}");
        first = false;
    }
    j.add("]}");
    return j.n;
}
