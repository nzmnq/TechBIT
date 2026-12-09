#include <cmath>
#include <cstdint>
#include <cstring>
#include <unity.h>

#include "BlackBoxBuffer.h"
#include "RuleConfig.h"
#include "RuleEngine.h"
#include "VibrationDSP.h"
#include "can_protocol_v2.h"
#include "esp_now_protocol.h"
#include "techbit_config.h"

using namespace techbit;

static constexpr float kPi = 3.14159265358979323846f;

void setUp(void) {}
void tearDown(void) {}

void test_c3_edge_dsp_256pt_fft_1000hz_sine(void) {
    dsp::VibrationDSP dsp;
    const float mvPerCount = kAdcFullScaleMv / static_cast<float>(kAdcMaxCounts);
    dsp.begin(static_cast<float>(kAdcPerChannelVibHz), mvPerCount);

    uint16_t raw[kDspFftSize];
    for (uint16_t n = 0; n < kDspFftSize; ++n) {
        const float t  = static_cast<float>(n) / static_cast<float>(kAdcPerChannelVibHz);
        const float mv = 1650.0f + 300.0f * std::sin(2.0f * kPi * 1000.0f * t);
        raw[n]         = static_cast<uint16_t>(mv / mvPerCount + 0.5f);
    }

    const dsp::VibrationFeatures f = dsp.processRawFrame(raw);
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 1650.0f, f.dcOffsetMv);
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 212.1f, f.rmsMv);
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 1000.0f, f.dominantFreqHz);
    TEST_ASSERT_FALSE(f.surgeClipping);
}

void test_can_v2_extended_29bit_node_roundtrip(void) {
    const uint32_t nodeId = 0x998877U;
    const uint32_t extId  = can2::makeExtId(can2::MSG_AXLE_TEMP_META, nodeId);
    TEST_ASSERT_EQUAL_UINT8(can2::MSG_AXLE_TEMP_META, can2::extractMsgType(extId));
    TEST_ASSERT_EQUAL_UINT32(nodeId, can2::extractNodeId(extId));

    can2::AxleTelemetry tx{};
    tx.nodeId         = nodeId;
    tx.tempLeftC      = 78.4f;
    tx.tempRightC     = 34.1f;
    tx.vibRmsLeft     = 4.12f;
    tx.vibRmsRight    = 1.05f;
    tx.vibPeakLeft    = 12.5f;
    tx.vibPeakRight   = 3.1f;
    tx.crestLeft      = 3.0f;
    tx.crestRight     = 2.9f;
    tx.domFreqLeftHz  = 1480;
    tx.domFreqRightHz = 320;
    tx.statusFlags    = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;
    tx.seq            = 42;

    uint8_t fVib[8], fTemp[8];
    can2::packAxleVibFrame(tx, fVib);
    can2::packAxleTempFrame(tx, fTemp);

    can2::AxleTelemetry rx{};
    rx.nodeId = nodeId;
    can2::unpackAxleVibFrame(fVib, rx);
    can2::unpackAxleTempFrame(fTemp, rx);

    TEST_ASSERT_FLOAT_WITHIN(0.2f, tx.tempLeftC, rx.tempLeftC);
    TEST_ASSERT_FLOAT_WITHIN(0.2f, tx.tempRightC, rx.tempRightC);
    TEST_ASSERT_FLOAT_WITHIN(0.05f, tx.vibRmsLeft, rx.vibRmsLeft);
    TEST_ASSERT_FLOAT_WITHIN(0.05f, tx.vibRmsRight, rx.vibRmsRight);
    TEST_ASSERT_EQUAL_UINT8(tx.statusFlags, rx.statusFlags);
    TEST_ASSERT_EQUAL_UINT8(tx.seq, rx.seq);
}

void test_esp_now_trailer_bridge_crc_packet_roundtrip(void) {
    espnow2::TrailerTelemetryPacket tx{};
    std::snprintf(tx.trailerId, sizeof(tx.trailerId), "TL_042");
    tx.sequence  = 77;
    tx.nodeCount = 2;

    can2::AxleTelemetry ax1{};
    ax1.nodeId      = 0x998876U;
    ax1.tempLeftC   = 33.4f;
    ax1.tempRightC  = 34.1f;
    ax1.vibRmsLeft  = 1.15f;
    ax1.vibRmsRight = 1.18f;

    can2::AxleTelemetry ax2{};
    ax2.nodeId      = 0x998877U;
    ax2.tempLeftC   = 78.4f;
    ax2.tempRightC  = 34.1f;
    ax2.vibRmsLeft  = 4.12f;
    ax2.vibRmsRight = 1.05f;

    tx.nodes[0] = espnow2::toCompactRecord(ax1);
    tx.nodes[1] = espnow2::toCompactRecord(ax2);
    espnow2::finalizeTelemetryCrc(tx);

    espnow2::TrailerTelemetryPacket rx{};
    TEST_ASSERT_TRUE(espnow2::validateTelemetryPacket(
        reinterpret_cast<const uint8_t*>(&tx), sizeof(tx), rx));
    TEST_ASSERT_EQUAL_STRING("TL_042", rx.trailerId);
    TEST_ASSERT_EQUAL_UINT8(2, rx.nodeCount);

    can2::AxleTelemetry decodedAx2 = espnow2::fromCompactRecord(rx.nodes[1]);
    TEST_ASSERT_FLOAT_WITHIN(0.2f, 78.4f, decodedAx2.tempLeftC);
    TEST_ASSERT_FLOAT_WITHIN(0.05f, 4.12f, decodedAx2.vibRmsLeft);

    // Corrupt 1 byte -> CRC must reject
    uint8_t corrupted[sizeof(tx)];
    std::memcpy(corrupted, &tx, sizeof(tx));
    corrupted[20] ^= 0xFF;
    TEST_ASSERT_FALSE(espnow2::validateTelemetryPacket(corrupted, sizeof(corrupted), rx));
}

void test_rule_engine_pothole_and_cobblestone_suppressed(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0x110011U, rules::SLOT_TRACTOR_A1);
    engine.assignNodeSlot(0x110012U, rules::SLOT_TRACTOR_A2);

    uint32_t t = 1000;
    // Both axles vibrate symmetrically on cobblestone for 70 seconds, normal temp
    for (int i = 0; i < 70; ++i) {
        t += 1000;
        can2::AxleTelemetry f{0x110011U, 34.0f, 34.5f, 4.2f, 4.4f, 12.0f, 12.5f, 2.9f, 2.9f, 280, 290, 3, 0};
        can2::AxleTelemetry r{0x110012U, 35.0f, 34.8f, 4.1f, 4.3f, 11.8f, 12.1f, 2.8f, 2.9f, 270, 280, 3, 0};
        engine.onAxleTelemetry(f, false, t);
        engine.onAxleTelemetry(r, false, t);
        auto trig = engine.update(t);
        TEST_ASSERT_FALSE(trig.triggered);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }

    // Sharp single-wheel pothole strike (high crest = 9.5 >= 8.5, normal temp) -> no YELLOW
    for (int i = 0; i < 3; ++i) {
        t += 1000;
        can2::AxleTelemetry f{0x110011U, 34.0f, 34.5f, 5.8f, 1.1f, 22.0f, 3.0f, 9.5f, 2.5f, 310, 240, 3, 0};
        can2::AxleTelemetry r{0x110012U, 35.0f, 34.8f, 1.1f, 1.1f, 3.2f, 3.1f, 2.6f, 2.5f, 240, 245, 3, 0};
        engine.onAxleTelemetry(f, false, t);
        engine.onAxleTelemetry(r, false, t);
        engine.update(t);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }
}

void test_rule_engine_sustained_delta_temp_yellow_after_60s_with_wheel_code(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.setAssetIds("TR_001", "TL_042");
    engine.assignNodeSlot(0x110011U, rules::SLOT_TRACTOR_A1);
    engine.assignNodeSlot(0x998877U, rules::SLOT_TRAILER_A2); // P2-L / P2-R

    uint32_t t = 5000;
    bool triggeredYellow = false;

    // Simulate P2-L moderate overheating to 58.0°C while P2-R is 34.0°C (ΔT = 24.0°C -> YELLOW band 18..35°C)
    // Wait 55 s -> still GREEN (must wait > 60s hysteresis)
    for (int i = 0; i < 55; ++i) {
        t += 1000;
        can2::AxleTelemetry tr{0x110011U, 33.0f, 33.5f, 1.1f, 1.1f, 3.0f, 3.0f, 2.6f, 2.6f, 250, 250, 3, 0};
        can2::AxleTelemetry p2{0x998877U, 58.0f, 34.0f, 3.2f, 1.0f, 9.5f, 3.1f, 2.9f, 2.7f, 1200, 250, 3, 0};
        engine.onAxleTelemetry(tr, false, t);
        engine.onAxleTelemetry(p2, true, t);
        engine.update(t);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }

    // Continue past 60 s -> triggers SEV_YELLOW & wheel code "P2-L"!
    for (int i = 0; i < 8; ++i) {
        t += 1000;
        can2::AxleTelemetry tr{0x110011U, 33.0f, 33.5f, 1.1f, 1.1f, 3.0f, 3.0f, 2.6f, 2.6f, 250, 250, 3, 0};
        can2::AxleTelemetry p2{0x998877U, 58.0f, 34.0f, 3.2f, 1.0f, 9.5f, 3.1f, 2.9f, 2.7f, 1200, 250, 3, 0};
        engine.onAxleTelemetry(tr, false, t);
        engine.onAxleTelemetry(p2, true, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            triggeredYellow = true;
            TEST_ASSERT_EQUAL_STRING("P2-L", evt.wheelCode);
            TEST_ASSERT_EQUAL_UINT32(0x998877U, evt.triggerNodeId);
        }
    }

    TEST_ASSERT_TRUE(triggeredYellow);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, engine.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("P2-L", engine.indicator().wheelCode);
    TEST_ASSERT_FALSE(engine.indicator().buzzerOn);

    // Now simulate critical overheat (104°C) -> triggers SEV_RED & cabin buzzer within ~5s!
    bool triggeredRed = false;
    for (int i = 0; i < 6; ++i) {
        t += 1000;
        can2::AxleTelemetry p2{0x998877U, 104.0f, 34.0f, 6.8f, 1.0f, 18.0f, 3.1f, 3.0f, 2.7f, 1200, 250, 3, 0};
        engine.onAxleTelemetry(p2, true, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            triggeredRed = true;
        }
    }
    TEST_ASSERT_TRUE(triggeredRed);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, engine.indicator().driverSeverity);
    TEST_ASSERT_TRUE(engine.indicator().buzzerOn);
}

void test_rule_engine_shadow_mode_and_remote_json_config(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0x220022U, rules::SLOT_TRACTOR_A2);

    const char* cloudCfg =
        "{\"temp_warn_c\":68.0,\"axle_temp_delta_warn_c\":16.0,\"yellow_confirm_sec\":45,\"shadow_mode_enabled\":true}";
    TEST_ASSERT_TRUE(rules::applyJsonConfigUpdate(cloudCfg, engine.config()));
    TEST_ASSERT_FLOAT_WITHIN(0.1f, 68.0f, engine.config().tempWarnC);
    TEST_ASSERT_EQUAL_UINT32(45000U, engine.config().yellowConfirmMs);

    // Subtle right-side thermal rise (ΔT = 12°C, below 16°C YELLOW) -> triggers SHADOW cloud burst silently!
    uint32_t t = 2000;
    can2::AxleTelemetry ax{0x220022U, 34.0f, 46.0f, 1.1f, 2.1f, 3.0f, 6.0f, 2.7f, 2.8f, 250, 950, 3, 0};
    engine.onAxleTelemetry(ax, false, t);
    auto evt = engine.update(t);

    TEST_ASSERT_TRUE(evt.triggered);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_SHADOW, evt.severity);
    // Driver cab LED must remain calm GREEN!
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
}

void test_black_box_ring_buffer_and_ingest_json_contract(void) {
    rules::BlackBoxBuffer bb;
    bb.reset();

    can2::AxleTelemetry ax{0x998877U, 78.4f, 34.1f, 4.12f, 1.05f, 12.5f, 3.1f, 3.0f, 2.8f, 1200, 250, 1, 1};
    bb.pushSample(1795455900UL, ax);
    bb.pushSample(1795455901UL, ax);
    TEST_ASSERT_EQUAL_UINT16(2, bb.size());

    char ts[24];
    rules::BlackBoxBuffer::formatIsoUtc(1795455900UL, ts);
    TEST_ASSERT_NOT_NULL(std::strchr(ts, 'T'));
    TEST_ASSERT_NOT_NULL(std::strchr(ts, 'Z'));

    char json[1500];
    bb.buildAnomalyBurstJson(
        json, sizeof(json),
        "S3_A1B2C3",
        "TR_001",
        "TL_042",
        ts,
        "550e8400-e29b-41d4-a716-446655440000",
        "YELLOW",
        0x998877U,
        "TEMP_DELTA_HIGH",
        &ax,
        1);

    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"protocol_version\":1"));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"packet_type\":\"ANOMALY_BURST\""));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"tractor_id\":\"TR_001\""));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"trailer_id\":\"TL_042\""));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"trigger_node_id\":\"C3_998877\""));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"burst_samples_base64\":"));
}

void test_can_v2_ml_features_roundtrip(void) {
    can2::AxleTelemetry tx{};
    tx.nodeId        = 0xAABBCCU;
    tx.kurtosisLeft  = 7.4f;
    tx.kurtosisRight = 3.1f;
    tx.hfEnergyLeft  = 0.68f;
    tx.hfEnergyRight = 0.24f;
    tx.tonalityLeft  = 6.2f;
    tx.tonalityRight = 1.4f;
    tx.bandLowLeft   = 0.22f;
    tx.bandLowRight  = 0.64f;

    uint8_t fMl[8];
    can2::packAxleMlFeaturesFrame(tx, fMl);

    can2::AxleTelemetry rx{};
    can2::unpackAxleMlFeaturesFrame(fMl, rx);

    TEST_ASSERT_FLOAT_WITHIN(0.15f, tx.kurtosisLeft, rx.kurtosisLeft);
    TEST_ASSERT_FLOAT_WITHIN(0.15f, tx.kurtosisRight, rx.kurtosisRight);
    TEST_ASSERT_FLOAT_WITHIN(0.02f, tx.hfEnergyLeft, rx.hfEnergyLeft);
    TEST_ASSERT_FLOAT_WITHIN(0.02f, tx.hfEnergyRight, rx.hfEnergyRight);
    TEST_ASSERT_FLOAT_WITHIN(0.15f, tx.tonalityLeft, rx.tonalityLeft);
    TEST_ASSERT_FLOAT_WITHIN(0.02f, tx.bandLowLeft, rx.bandLowLeft);
}

void test_crossover_auto_baseline_zscore_and_kurtosis_detects_low_rms_bearing_fault(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().vehicleClass       = rules::VEHICLE_CROSSOVER; // Hyundai Santa Fe MVP
    engine.config().yellowConfirmMs    = 10000U;                   // 10s confirm for unit test
    engine.config().baselineMinSamples = 20U;
    engine.assignNodeSlot(0x110011U, rules::SLOT_TRACTOR_A1);

    uint32_t t = 1000;
    // Phase 1: 25 seconds of healthy quiet Santa Fe driving (~0.45 mm/s, kurtosis ~3.0, HF ~0.24)
    for (int i = 0; i < 25; ++i) {
        t += 1000;
        const float jitter = (i % 2 == 0) ? 0.03f : -0.03f;
        can2::AxleTelemetry ax{};
        ax.nodeId        = 0x110011U;
        ax.tempLeftC     = 31.0f;
        ax.tempRightC    = 31.2f;
        ax.vibRmsLeft    = 0.45f + jitter;
        ax.vibRmsRight   = 0.46f - jitter;
        ax.vibPeakLeft   = 1.2f;
        ax.vibPeakRight  = 1.2f;
        ax.crestLeft     = 2.6f;
        ax.crestRight    = 2.6f;
        ax.kurtosisLeft  = 3.0f;
        ax.kurtosisRight = 3.1f;
        ax.hfEnergyLeft  = 0.24f;
        ax.hfEnergyRight = 0.25f;
        engine.onAxleTelemetry(ax, false, t);
        auto trig = engine.update(t);
        TEST_ASSERT_FALSE(trig.triggered);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }

    // Auto-Baseline must now be ready on both front wheels!
    TEST_ASSERT_TRUE(engine.nodes()[0].baseLeft.ready);
    TEST_ASSERT_TRUE(engine.nodes()[0].baseRight.ready);

    // Phase 2: Early bearing wear on T1-R -> only 1.15 mm/s (3x BELOW truck 3.5 mm/s threshold!),
    // with kurtosis=6.2, hfEnergy=0.62, Z-score ~4.9 -> MUST trigger YELLOW on T1-R!
    bool detectedYellow = false;
    for (int i = 0; i < 12; ++i) {
        t += 1000;
        can2::AxleTelemetry ax{};
        ax.nodeId        = 0x110011U;
        ax.tempLeftC     = 32.0f;
        ax.tempRightC    = 36.0f; // Only +4°C delta (not a thermal alert yet)
        ax.vibRmsLeft    = 0.46f;
        ax.vibRmsRight   = 1.15f; // 3x below truck 3.5 mm/s!
        ax.vibPeakLeft   = 1.2f;
        ax.vibPeakRight  = 3.8f;
        ax.crestLeft     = 2.6f;
        ax.crestRight    = 3.3f;
        ax.kurtosisLeft  = 3.0f;
        ax.kurtosisRight = 6.2f;
        ax.hfEnergyLeft  = 0.62f;
        ax.hfEnergyRight = 0.81f;
        engine.onAxleTelemetry(ax, false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            detectedYellow = true;
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
        }
    }

    TEST_ASSERT_TRUE(detectedYellow);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, engine.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-R", engine.indicator().wheelCode);

    // Phase 3: Severe spall progression (1.85 mm/s -> Z-score ~9.9, still below truck 3.5 mm/s!) -> RED + buzzer!
    bool detectedRed = false;
    for (int i = 0; i < 7; ++i) {
        t += 1000;
        can2::AxleTelemetry ax{};
        ax.nodeId        = 0x110011U;
        ax.tempLeftC     = 32.0f;
        ax.tempRightC    = 40.0f;
        ax.vibRmsLeft    = 0.46f;
        ax.vibRmsRight   = 1.85f;
        ax.vibPeakLeft   = 1.2f;
        ax.vibPeakRight  = 6.4f;
        ax.crestLeft     = 2.6f;
        ax.crestRight    = 3.45f;
        ax.kurtosisLeft  = 3.0f;
        ax.kurtosisRight = 7.5f;
        ax.hfEnergyLeft  = 0.62f;
        ax.hfEnergyRight = 0.84f;
        engine.onAxleTelemetry(ax, false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            detectedRed = true;
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
        }
    }
    TEST_ASSERT_TRUE(detectedRed);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, engine.indicator().driverSeverity);
    TEST_ASSERT_TRUE(engine.indicator().buzzerOn);
}

void test_real_santa_fe_idle_adc_noise_and_dead_sensor_never_false_alarm_on_idle_wheel(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().vehicleClass       = rules::VEHICLE_CROSSOVER;
    engine.config().yellowConfirmMs    = 10000U;
    engine.config().baselineMinSamples = 20U;
    engine.assignNodeSlot(0x9FA080U, rules::SLOT_TRACTOR_A1);

    uint32_t t = 1000;
    // Phase 1: 30s parked idle matching exact 2026-12-06 Santa Fe ADC noise floor (0.24..0.32 mm/s,
    // high idle kurtosis 7.5, idle HF 0.83..0.94, idle crest 6.8..8.8).
    // Auto-Baseline MUST NOT learn idle noise, and severity MUST remain GREEN / NORMAL!
    for (int i = 0; i < 30; ++i) {
        t += 1000;
        can2::AxleTelemetry ax{};
        ax.nodeId        = 0x9FA080U;
        ax.tempLeftC     = 25.0f;
        ax.tempRightC    = 25.0f;
        ax.vibRmsLeft    = 0.24f;
        ax.vibRmsRight   = 0.31f;
        ax.vibPeakLeft   = 1.7f;
        ax.vibPeakRight  = 2.6f;
        ax.crestLeft     = 6.8f;
        ax.crestRight    = 8.8f;
        ax.kurtosisLeft  = 4.8f;
        ax.kurtosisRight = 7.5f;
        ax.hfEnergyLeft  = 0.94f;
        ax.hfEnergyRight = 0.83f;
        engine.onAxleTelemetry(ax, false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }
    TEST_ASSERT_FALSE(engine.nodes()[0].baseLeft.ready);
    TEST_ASSERT_FALSE(engine.nodes()[0].baseRight.ready);
    TEST_ASSERT_EQUAL_STRING("NORMAL", engine.nodes()[0].lastReason);

    // Phase 2: Real driving where T1-L is unattached/dead (0.28 mm/s, ADC kurt=7.0, hf=0.90)
    // and T1-R is healthy moving wheel (1.07 mm/s, kurt=2.7, hf=0.64, crest=5.8).
    // Dead T1-L MUST NEVER steal hot side or trigger ML_BEARING_IMPULSE!
    for (int i = 0; i < 15; ++i) {
        t += 1000;
        can2::AxleTelemetry ax{};
        ax.nodeId        = 0x9FA080U;
        ax.tempLeftC     = 25.0f;
        ax.tempRightC    = 25.0f;
        ax.vibRmsLeft    = 0.28f;
        ax.vibRmsRight   = 1.07f;
        ax.vibPeakLeft   = 1.8f;
        ax.vibPeakRight  = 5.7f;
        ax.crestLeft     = 6.7f;
        ax.crestRight    = 5.8f;
        ax.kurtosisLeft  = 7.0f;
        ax.kurtosisRight = 2.7f;
        ax.hfEnergyLeft  = 0.90f;
        ax.hfEnergyRight = 0.64f;
        engine.onAxleTelemetry(ax, false, t);
        engine.update(t);
        TEST_ASSERT_TRUE(engine.nodes()[0].rightIsHotSide);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }
}

int main(int argc, char** argv) {
    UNITY_BEGIN();
    RUN_TEST(test_c3_edge_dsp_256pt_fft_1000hz_sine);
    RUN_TEST(test_can_v2_extended_29bit_node_roundtrip);
    RUN_TEST(test_esp_now_trailer_bridge_crc_packet_roundtrip);
    RUN_TEST(test_rule_engine_pothole_and_cobblestone_suppressed);
    RUN_TEST(test_rule_engine_sustained_delta_temp_yellow_after_60s_with_wheel_code);
    RUN_TEST(test_rule_engine_shadow_mode_and_remote_json_config);
    RUN_TEST(test_black_box_ring_buffer_and_ingest_json_contract);
    RUN_TEST(test_can_v2_ml_features_roundtrip);
    RUN_TEST(test_crossover_auto_baseline_zscore_and_kurtosis_detects_low_rms_bearing_fault);
    RUN_TEST(test_real_santa_fe_idle_adc_noise_and_dead_sensor_never_false_alarm_on_idle_wheel);
    return UNITY_END();
}
