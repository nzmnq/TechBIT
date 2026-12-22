#include "DemoScript.h"

#include <cstdio>
#include <cstring>

namespace techbit {
namespace cab {

namespace {

static constexpr uint32_t kDemoTractorId = 0x100001U;
static constexpr uint32_t kDemoTrailerId = 0x200042U;
static constexpr uint32_t kDemoNewTrailerId = 0x200050U;
static constexpr uint32_t kDemoUtcNoon   = 1797674400UL; // 2026-12-19 10:00:00 UTC (~12:00 Lviv)

blelr2::ModulePayloadV3 makeTractorPayload(uint32_t uptimeSec, bool moving) {
    blelr2::ModulePayloadV3 p{};
    p.role           = blelr2::ROLE_TRACTOR;
    std::snprintf(p.assetId, sizeof(p.assetId), "TR_001");
    p.driverSeverity = rules::SEV_GREEN;
    p.alarmId        = 0U;
    p.reasonCode     = blelr2::REASON_NORMAL;
    std::snprintf(p.wheelCode, sizeof(p.wheelCode), "OK");
    p.axleTotalCount = 2U;
    p.axle1Num       = 1U;
    p.axle2Num       = 2U;
    p.vinDeciV       = 278U; // 27.8 V
    p.moduleFlags    = blelr2::MOD_FLAG_SD_MOUNTED | blelr2::MOD_FLAG_TRUCK_CLASS;
    p.uptimeSec      = uptimeSec;

    const int16_t temps[4] = {412, 425, 448, 439}; // 41.2 .. 44.8 C
    const uint16_t vibs[4] = {85, 92, 110, 105};
    for (int i = 0; i < 4; ++i) {
        p.wheels[i].tempDeciC  = temps[i];
        p.wheels[i].vibRmsX100 = vibs[i];
        p.wheels[i].kurtX10    = 31U;
        p.wheels[i].hfPct      = 18U;
        p.wheels[i].domFreqHz  = 180U;
        p.wheels[i].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_BASE_READY |
                                 (moving ? blelr2::WHL_FLAG_MOVING : 0U);
    }
    return p;
}

blelr2::ModulePayloadV3 makeTrailerPayload(uint32_t uptimeSec,
                                           int16_t p3LeftDeciC,
                                           uint16_t p3LeftVibX100,
                                           uint8_t severity,
                                           uint16_t alarmId,
                                           uint8_t reasonCode,
                                           bool moving) {
    blelr2::ModulePayloadV3 p{};
    p.role           = blelr2::ROLE_TRAILER;
    std::snprintf(p.assetId, sizeof(p.assetId), "TL_042");
    p.driverSeverity = severity;
    p.alarmId        = alarmId;
    p.reasonCode     = reasonCode;
    std::snprintf(p.wheelCode, sizeof(p.wheelCode), (severity >= rules::SEV_YELLOW) ? "P3-L" : "OK");
    p.axleTotalCount = 3U;
    p.axle1Num       = 1U;
    p.axle2Num       = 3U; // Middle axle 2 has no sensor -> outline only
    p.vinDeciV       = 274U;
    p.moduleFlags    = blelr2::MOD_FLAG_SD_MOUNTED | blelr2::MOD_FLAG_TRUCK_CLASS;
    p.uptimeSec      = uptimeSec;

    const int16_t temps[4] = {435, 441, p3LeftDeciC, 452};
    const uint16_t vibs[4] = {95, 102, p3LeftVibX100, 108};
    for (int i = 0; i < 4; ++i) {
        p.wheels[i].tempDeciC  = temps[i];
        p.wheels[i].vibRmsX100 = vibs[i];
        p.wheels[i].kurtX10    = (i == 2 && severity >= rules::SEV_YELLOW) ? 62U : 30U;
        p.wheels[i].hfPct      = (i == 2 && severity >= rules::SEV_YELLOW) ? 54U : 16U;
        p.wheels[i].domFreqHz  = 210U;
        uint8_t wf = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_BASE_READY |
                     (moving ? blelr2::WHL_FLAG_MOVING : 0U);
        if (i == 2 && severity >= rules::SEV_YELLOW) {
            wf |= blelr2::WHL_FLAG_ALARM_HOT;
        }
        p.wheels[i].wheelFlags = wf;
    }
    return p;
}

} // namespace

DemoScript::DemoScript() : startMs_(0U), lastInjectMs_(0U), seq_(0U), ackedThisCycle_(false) {}

void DemoScript::resetLoop(CabState& state, uint32_t startMs) {
    startMs_        = startMs;
    lastInjectMs_   = 0U;
    seq_            = 0U;
    ackedThisCycle_ = false;

    state.setDemoMode(true);
    state.setFleetKeyStatus(true, "DE01");
    state.setPairedTractor(kDemoTractorId, "TR_001");
    state.setPairedTrailer(kDemoTrailerId, "TL_042");

    GnssTelemetry g{};
    g.quality     = 2U;
    g.satellites  = 11U;
    g.latDeg      = 49.8397;
    g.lonDeg      = 24.0297;
    g.speedKmhX10 = 780U; // 78.0 km/h
    g.utcSec      = kDemoUtcNoon;
    state.onGnssUpdate(g, startMs);

    ModemStatusInfo m{};
    m.poweredOn  = true;
    m.registered = true;
    m.simPresent = true;
    m.tlsReady   = true;
    m.lteRssiDbm = -72;
    state.onModemStatus(m);
    state.onVbusSample(5.05f, true, startMs);
}

void DemoScript::stepLoop(CabState& state, uint32_t nowMs) {
    if (lastInjectMs_ != 0U && (nowMs - lastInjectMs_ < 1000U)) {
        state.update(nowMs);
        return;
    }
    lastInjectMs_ = nowMs;

    // 60-second looping storyboard (Spec Section 11):
    //  0..11 s : Calm green (~45 C)
    // 12..19 s : Heating up -> Yellow warning on P3-L (74 C, dT +29 C)
    // 20..31 s : Critical Red brake lock on P3-L (104 C)
    // 32..43 s : Auto "почув" + schematic with red top banner
    // 44..59 s : Cooling down back to green
    const uint32_t sec = ((nowMs - startMs_) / 1000U) % 60U;
    if (sec < 12U) {
        ackedThisCycle_ = false;
    }

    int16_t p3Temp = 458;
    uint16_t p3Vib = 115;
    uint8_t sev    = rules::SEV_GREEN;
    uint16_t almId = 0U;
    uint8_t reason = blelr2::REASON_NORMAL;

    if (sec >= 12U && sec < 20U) {
        p3Temp = static_cast<int16_t>(680 + (sec - 12U) * 15); // 68.0 -> 78.5 C
        p3Vib  = 390;
        sev    = rules::SEV_YELLOW;
        almId  = 101U;
        reason = blelr2::REASON_TEMP_DELTA_HIGH;
    } else if (sec >= 20U && sec < 44U) {
        p3Temp = 1045; // 104.5 C
        p3Vib  = 710;
        sev    = rules::SEV_RED;
        almId  = 102U;
        reason = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    } else if (sec >= 44U) {
        p3Temp = static_cast<int16_t>(600 - (sec - 44U) * 10); // Cooling 60 -> 45 C
        p3Vib  = 130;
        sev    = rules::SEV_GREEN;
        almId  = 0U;
        reason = blelr2::REASON_NORMAL;
    }

    ++seq_;
    blelr2::PacketHeaderV3 hdrTr{};
    hdrTr.senderId24 = kDemoTractorId;
    hdrTr.bootCount  = 1U;
    hdrTr.seq        = seq_;
    state.onModulePacket(hdrTr, makeTractorPayload(nowMs / 1000U, true), -62, nowMs);

    blelr2::PacketHeaderV3 hdrTl{};
    hdrTl.senderId24 = kDemoTrailerId;
    hdrTl.bootCount  = 1U;
    hdrTl.seq        = seq_;
    state.onModulePacket(hdrTl, makeTrailerPayload(nowMs / 1000U, p3Temp, p3Vib, sev, almId, reason, true), -71, nowMs);

    if (sec >= 32U && sec < 44U && !ackedThisCycle_) {
        ackedThisCycle_ = true;
        state.onKnobPress(nowMs);
        state.onKnobRotate(1, nowMs); // Show schematic with red banner
    }

    GnssTelemetry g = state.snapshot().gnss;
    g.utcSec       = kDemoUtcNoon + (nowMs - startMs_) / 1000U;
    g.lastUpdateMs = nowMs;
    state.onGnssUpdate(g, nowMs);
    state.update(nowMs);
}

void DemoScript::applyScenario(DemoScenarioId id, CabState& state, uint32_t nowMs) {
    const CabSettings preservedSettings = state.settings();
    state.init(0xA1B2C3U, 17U, "3.0.0");
    state.setSettings(preservedSettings);
    state.setDemoMode(false);
    state.setFleetKeyStatus(true, "A7F2");

    GnssTelemetry g{};
    g.quality     = 2U;
    g.satellites  = 10U;
    g.latDeg      = 49.8397;
    g.lonDeg      = 24.0297;
    g.speedKmhX10 = 780U;
    g.utcSec      = kDemoUtcNoon;

    ModemStatusInfo m{};
    m.poweredOn  = true;
    m.registered = true;
    m.simPresent = true;
    m.tlsReady   = true;
    m.lteRssiDbm = -74;

    if (id == DEMO_UNCONFIGURED) {
        state.onGnssUpdate(g, nowMs);
        state.onModemStatus(m);
        state.onVbusSample(5.05f, true, nowMs);
        state.update(nowMs);
        return;
    }

    state.setPairedTractor(kDemoTractorId, "TR_001");
    state.setPairedTrailer(kDemoTrailerId, "TL_042");
    state.onModemStatus(m);
    state.onVbusSample(5.05f, true, nowMs);

    if (id == DEMO_NO_GNSS) {
        g.quality     = 0U;
        g.satellites  = 0U;
        g.speedKmhX10 = blelr2::kSpeedUnknown;
        g.utcSec      = 0U;
    } else if (id == DEMO_PARKED) {
        g.speedKmhX10 = 0U;
    }
    state.onGnssUpdate(g, nowMs);

    blelr2::PacketHeaderV3 hdrTr{};
    hdrTr.senderId24 = kDemoTractorId;
    hdrTr.bootCount  = 1U;
    hdrTr.seq        = 10U;

    blelr2::PacketHeaderV3 hdrTl{};
    hdrTl.senderId24 = kDemoTrailerId;
    hdrTl.bootCount  = 1U;
    hdrTl.seq        = 10U;

    const bool moving = (id != DEMO_PARKED);
    state.onModulePacket(hdrTr, makeTractorPayload(3600U, moving), -61, nowMs);

    switch (id) {
        case DEMO_NORMAL:
        case DEMO_NO_GNSS:
            state.onModulePacket(hdrTl, makeTrailerPayload(3600U, 462, 118, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true), -70, nowMs);
            state.update(nowMs);
            break;

        case DEMO_YELLOW:
            state.onModulePacket(hdrTl, makeTrailerPayload(3600U, 745, 410, rules::SEV_YELLOW, 21U, blelr2::REASON_TEMP_DELTA_HIGH, true), -70, nowMs);
            state.update(nowMs);
            break;

        case DEMO_RED:
            state.onModulePacket(hdrTl, makeTrailerPayload(3600U, 1045, 720, rules::SEV_RED, 22U, blelr2::REASON_TEMP_CRITICAL_BRAKE, true), -70, nowMs);
            state.update(nowMs);
            break;

        case DEMO_TRAILER_LOST: {
            const uint32_t tOld = (nowMs > 130000U) ? (nowMs - 130000U) : 1000U;
            const uint32_t tEnd = tOld + 130000U;
            state.onGnssUpdate(g, tOld);
            state.onModulePacket(hdrTr, makeTractorPayload(3600U, true), -61, tOld);
            state.onModulePacket(hdrTl, makeTrailerPayload(3600U, 450, 100, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true), -70, tOld);
            hdrTr.seq = 30U;
            state.onGnssUpdate(g, tEnd);
            state.onModulePacket(hdrTr, makeTractorPayload(3730U, true), -62, tEnd);
            state.update(tEnd);
            break;
        }

        case DEMO_LOW_VBUS: {
            const uint32_t tStart = (nowMs > 3000U) ? (nowMs - 3000U) : 1000U;
            state.onModulePacket(hdrTl, makeTrailerPayload(3600U, 455, 110, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true), -70, nowMs);
            state.onVbusSample(4.45f, true, tStart);
            state.onVbusSample(4.45f, true, nowMs);
            state.update(nowMs);
            break;
        }

        case DEMO_PARKED: {
            const uint32_t tStart = (nowMs > kParkedTimeoutMs + 2000U) ? (nowMs - kParkedTimeoutMs - 2000U) : 1000U;
            const uint32_t tEnd   = tStart + kParkedTimeoutMs + 2000U;
            state.onGnssUpdate(g, tStart);
            state.onModulePacket(hdrTr, makeTractorPayload(3600U, false), -61, tStart);
            state.onModulePacket(hdrTl, makeTrailerPayload(3600U, 340, 20, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, false), -70, tStart);
            state.update(tStart);
            hdrTr.seq = 11U;
            hdrTl.seq = 11U;
            state.onGnssUpdate(g, tEnd);
            state.onModulePacket(hdrTr, makeTractorPayload(3902U, false), -61, tEnd);
            state.onModulePacket(hdrTl, makeTrailerPayload(3902U, 340, 20, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, false), -70, tEnd);
            state.update(tEnd);
            break;
        }

        case DEMO_REHOOK: {
            const uint32_t tStart = (nowMs > 130000U) ? (nowMs - 130000U) : 1000U;
            state.onGnssUpdate(g, tStart);
            state.onModulePacket(hdrTr, makeTractorPayload(3600U, true), -60, tStart);
            state.onModulePacket(hdrTl, makeTrailerPayload(3600U, 440, 100, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true), -70, tStart);
            blelr2::ModulePayloadV3 newTl = makeTrailerPayload(3600U, 420, 98, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true);
            std::snprintf(newTl.assetId, sizeof(newTl.assetId), "TL_050");
            // Feed new trailer every 5 s for 130 s while old trailer is silent
            for (uint32_t dt = 5000U; dt <= 130000U; dt += 5000U) {
                const uint32_t t = tStart + dt;
                state.onGnssUpdate(g, t);
                hdrTr.seq = 10U + dt / 5000U;
                state.onModulePacket(hdrTr, makeTractorPayload(3600U + dt / 1000U, true), -60, t);
                blelr2::PacketHeaderV3 hdrNew{};
                hdrNew.senderId24 = kDemoNewTrailerId;
                hdrNew.bootCount  = 1U;
                hdrNew.seq        = dt / 5000U;
                state.onModulePacket(hdrNew, newTl, -66, t);
                state.update(t);
            }
            break;
        }

        default:
            break;
    }

    lastInjectMs_ = nowMs;
    seq_          = 100U;
}

void DemoScript::keepScenarioAlive(DemoScenarioId id, CabState& state, uint32_t nowMs) {
    if (lastInjectMs_ != 0U && (nowMs - lastInjectMs_ < 1000U)) {
        state.update(nowMs);
        return;
    }
    lastInjectMs_ = nowMs;
    ++seq_;

    const uint32_t upSec = 3600U + seq_;
    const bool moving    = (id != DEMO_PARKED);

    if (id != DEMO_NO_GNSS) {
        GnssTelemetry g = state.snapshot().gnss;
        g.quality       = 2U;
        g.satellites    = 10U;
        g.latDeg        = 49.8397;
        g.lonDeg        = 24.0297;
        g.speedKmhX10   = moving ? 780U : 0U;
        g.utcSec        = kDemoUtcNoon + seq_;
        g.lastUpdateMs  = nowMs;
        state.onGnssUpdate(g, nowMs);
    }

    if (id == DEMO_UNCONFIGURED) {
        state.update(nowMs);
        return;
    }

    blelr2::PacketHeaderV3 hdrTr{};
    hdrTr.senderId24 = kDemoTractorId;
    hdrTr.bootCount  = 1U;
    hdrTr.seq        = seq_;
    state.onModulePacket(hdrTr, makeTractorPayload(upSec, moving), -61, nowMs);

    blelr2::PacketHeaderV3 hdrTl{};
    hdrTl.senderId24 = kDemoTrailerId;
    hdrTl.bootCount  = 1U;
    hdrTl.seq        = seq_;

    switch (id) {
        case DEMO_NORMAL:
        case DEMO_NO_GNSS:
            state.onModulePacket(hdrTl, makeTrailerPayload(upSec, 462, 118, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true), -70, nowMs);
            break;
        case DEMO_YELLOW:
            state.onModulePacket(hdrTl, makeTrailerPayload(upSec, 745, 410, rules::SEV_YELLOW, 21U, blelr2::REASON_TEMP_DELTA_HIGH, true), -70, nowMs);
            break;
        case DEMO_RED:
            state.onModulePacket(hdrTl, makeTrailerPayload(upSec, 1045, 720, rules::SEV_RED, 22U, blelr2::REASON_TEMP_CRITICAL_BRAKE, true), -70, nowMs);
            break;
        case DEMO_LOW_VBUS:
            state.onModulePacket(hdrTl, makeTrailerPayload(upSec, 455, 110, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true), -70, nowMs);
            state.onVbusSample(4.45f, true, nowMs);
            break;
        case DEMO_PARKED:
            state.onModulePacket(hdrTl, makeTrailerPayload(upSec, 340, 20, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, false), -70, nowMs);
            break;
        case DEMO_REHOOK: {
            blelr2::PacketHeaderV3 hdrNew{};
            hdrNew.senderId24 = kDemoNewTrailerId;
            hdrNew.bootCount  = 1U;
            hdrNew.seq        = seq_;
            blelr2::ModulePayloadV3 newTl = makeTrailerPayload(upSec, 420, 98, rules::SEV_GREEN, 0U, blelr2::REASON_NORMAL, true);
            std::snprintf(newTl.assetId, sizeof(newTl.assetId), "TL_050");
            state.onModulePacket(hdrNew, newTl, -66, nowMs);
            break;
        }
        case DEMO_TRAILER_LOST:
        default:
            break;
    }

    state.update(nowMs);
}

} // namespace cab
} // namespace techbit
