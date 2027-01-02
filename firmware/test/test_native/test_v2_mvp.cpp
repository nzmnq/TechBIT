#include <cmath>
#include <cstdint>
#include <cstring>
#include <unity.h>

#include "BlackBoxBuffer.h"
#include "LinkHealth.h"
#include "RuleConfig.h"
#include "RuleEngine.h"
#include "TypeKThermocouple.h"
#include "VibrationDSP.h"
#include "BuzzerRhythm.h"
#include "CabPacket.h"
#include "CabState.h"
#include "DemoScript.h"
#include "Pairing.h"
#include "QueueCodec.h"
#include "SunClock.h"
#include "asset_lock.h"
#include "ble_lr_protocol_v2.h"
#include "cli_lock.h"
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

    // Sharp single-wheel pothole strike (high crest = 6.5, normal temp) -> no YELLOW
    for (int i = 0; i < 3; ++i) {
        t += 1000;
        can2::AxleTelemetry f{0x110011U, 34.0f, 34.5f, 5.8f, 1.1f, 22.0f, 3.0f, 6.5f, 2.5f, 310, 240, 3, 0};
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

// A single-sensor module (one piezo + one SHT40) reports its sensor on the left channel and mirrors
// it to the right one, exactly as the c3_node firmware does with TECHBIT_NODE_HAS_RIGHT_VIB=0.
static can2::AxleTelemetry singleSensorFrame(uint32_t nodeId, float tempC, float vibRms) {
    can2::AxleTelemetry t{};
    t.nodeId      = nodeId;
    t.tempLeftC   = tempC;
    t.tempRightC  = tempC;
    t.vibRmsLeft  = vibRms;
    t.vibRmsRight = vibRms;
    t.vibPeakLeft = t.vibPeakRight = vibRms * 2.6f;
    t.crestLeft   = t.crestRight   = 2.6f;
    t.statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OPEN | can2::FLAG_RIGHT_MIRROR;
    return t;
}

void test_single_sensor_left_right_pair_delta_temp_names_the_hot_wheel(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0xAA0001U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0002U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    // Left wheel 34 C, right wheel 58 C: delta 24 C (YELLOW band 18..35 C), same quiet vibration.
    uint32_t t = 5000;
    bool triggeredYellow = false;
    for (int i = 0; i < 70; ++i) {
        t += 1000;
        engine.onAxleTelemetry(singleSensorFrame(0xAA0001U, 34.0f, 1.0f), false, t);
        engine.onAxleTelemetry(singleSensorFrame(0xAA0002U, 58.0f, 1.0f), false, t);
        auto evt = engine.update(t);
        if (i < 55) {
            TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
        }
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            triggeredYellow = true;
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
            TEST_ASSERT_EQUAL_UINT32(0xAA0002U, evt.triggerNodeId); // The module at the hot wheel
            TEST_ASSERT_EQUAL_STRING("TEMP_DELTA_HIGH", evt.reason);
        }
    }
    TEST_ASSERT_TRUE(triggeredYellow);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, engine.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-R", engine.indicator().wheelCode);
    TEST_ASSERT_EQUAL_UINT8(2, engine.indicator().activeNodeCount); // Still two modules on the bus

    // Both modules carry the axle state, so the display can colour either card
    const rules::TrackedAxleNode* nodes = engine.nodes();
    int pairedSeen = 0;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (!nodes[i].used) continue;
        TEST_ASSERT_TRUE(nodes[i].pairedNow);
        TEST_ASSERT_TRUE(nodes[i].yellowLatched);
        ++pairedSeen;
    }
    TEST_ASSERT_EQUAL_INT(2, pairedSeen);

    // Critical delta (>= 35 C) across the two modules -> RED + buzzer within the 5 s confirmation
    bool triggeredRed = false;
    for (int i = 0; i < 8; ++i) {
        t += 1000;
        engine.onAxleTelemetry(singleSensorFrame(0xAA0001U, 34.0f, 1.0f), false, t);
        engine.onAxleTelemetry(singleSensorFrame(0xAA0002U, 74.0f, 1.0f), false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            triggeredRed = true;
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
        }
    }
    TEST_ASSERT_TRUE(triggeredRed);
    TEST_ASSERT_TRUE(engine.indicator().buzzerOn);
}

void test_single_sensor_nodes_without_pairing_never_see_delta_temp(void) {
    // Same data as above, but the modules are mapped as two separate axles: no L/R comparison exists,
    // and 58 C is below the 70 C absolute warning, so nothing may alarm.
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0xAA0001U, rules::SLOT_TRACTOR_A1);
    engine.assignNodeSlot(0xAA0002U, rules::SLOT_TRACTOR_A2);

    uint32_t t = 5000;
    for (int i = 0; i < 70; ++i) {
        t += 1000;
        engine.onAxleTelemetry(singleSensorFrame(0xAA0001U, 34.0f, 1.0f), false, t);
        engine.onAxleTelemetry(singleSensorFrame(0xAA0002U, 58.0f, 1.0f), false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
}

void test_single_sensor_pair_falls_back_to_lone_wheel_when_partner_is_offline(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0xAA0001U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0002U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    // Only the right module is alive, and it is hot in absolute terms (>= 70 C warning)
    uint32_t t = 5000;
    bool triggeredYellow = false;
    for (int i = 0; i < 70; ++i) {
        t += 1000;
        engine.onAxleTelemetry(singleSensorFrame(0xAA0002U, 82.0f, 1.0f), false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            triggeredYellow = true;
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode); // Its own side, not the default "L"
            TEST_ASSERT_EQUAL_UINT32(0xAA0002U, evt.triggerNodeId);
        }
    }
    TEST_ASSERT_TRUE(triggeredYellow);
    TEST_ASSERT_EQUAL_STRING("T1-R", engine.indicator().wheelCode);
}

// ---- Rules after the first recorded drives (2026-12-06, healthy car, off-road + potholed road) ----

// Road input shared by both wheels of an axle, in the units the nodes report (0.3 .. ~2.6)
static float roadLevel(int i) {
    const float wave = 0.45f + 0.35f * static_cast<float>((i * 37) % 11) / 10.0f;
    return wave + ((i % 9 == 0) ? 1.6f : 0.0f) + ((i % 23 == 0) ? 0.9f : 0.0f);
}

static can2::AxleTelemetry wheelFrame(uint32_t nodeId, float vib, float kurtosis, float hf) {
    can2::AxleTelemetry t = singleSensorFrame(nodeId, 30.0f, vib);
    t.crestLeft = t.crestRight = 7.0f;
    t.kurtosisLeft = t.kurtosisRight = kurtosis;
    t.hfEnergyLeft = t.hfEnergyRight = hf;
    return t;
}

void test_norm_is_not_learned_while_parked_and_a_healthy_drive_stays_green(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0xAA0001U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0002U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    // 5 minutes parked with the engine idling: quiet sensors, noisy kurtosis / HF as measured
    uint32_t t = 5000;
    for (int i = 0; i < 300; ++i) {
        t += 1000;
        const float idle = 0.27f + 0.02f * static_cast<float>(i % 3);
        engine.onAxleTelemetry(wheelFrame(0xAA0001U, idle, 9.5f, 0.88f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0002U, idle + 0.01f, 8.0f, 0.82f), false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered);
    }
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (!engine.nodes()[i].used) continue;
        TEST_ASSERT_FALSE(engine.nodes()[i].baseLeft.ready);     // Nothing learned at standstill
        TEST_ASSERT_FALSE(engine.nodes()[i].baseLeft.moving);
    }

    // 10 minutes on a rough road: both wheels shake together, far above the parked level
    for (int i = 0; i < 600; ++i) {
        t += 1000;
        const float road = roadLevel(i);
        engine.onAxleTelemetry(wheelFrame(0xAA0001U, road * 1.05f, 4.5f, 0.75f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0002U, road * 0.95f, 4.8f, 0.72f), false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }
    bool anyReady = false;
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        if (engine.nodes()[i].used && engine.nodes()[i].baseLeft.ready) anyReady = true;
        if (engine.nodes()[i].used) TEST_ASSERT_FALSE(engine.nodes()[i].baseLeft.silent);
    }
    TEST_ASSERT_TRUE(anyReady);                                  // The norm was learned on the move
}

void test_uncoupled_sensor_is_reported_once_and_never_raises_a_wheel_alarm(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0xAA0001U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0002U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    uint32_t t = 5000;
    int sensorEvents = 0;
    for (int i = 0; i < 900; ++i) {
        t += 1000;
        const bool driving = (i >= 120);
        const float left  = driving ? roadLevel(i) : 0.28f;                           // Working sensor
        const float right = 0.23f + 0.02f * static_cast<float>(i % 2);                // Never reacts
        engine.onAxleTelemetry(wheelFrame(0xAA0001U, left, driving ? 4.5f : 8.0f, 0.75f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0002U, right, 6.0f, 0.90f), false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
        if (evt.triggered) {
            TEST_ASSERT_EQUAL_UINT8(rules::SEV_SHADOW, evt.severity);
            if (std::strcmp(evt.reason, "SENSOR_WEAK_SIGNAL") == 0) {
                ++sensorEvents;
                TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
                TEST_ASSERT_EQUAL_UINT32(0xAA0002U, evt.triggerNodeId);
            }
        }
    }
    TEST_ASSERT_EQUAL_INT(1, sensorEvents);
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const auto& nd = engine.nodes()[i];
        if (!nd.used) continue;
        TEST_ASSERT_EQUAL(nd.telemetry.nodeId == 0xAA0002U, nd.baseLeft.silent);
    }
}

// One axle of a two-axle module: both wheels have a sensor of their own
static can2::AxleTelemetry axleFrame(uint32_t nodeId, float left, float right) {
    can2::AxleTelemetry t = wheelFrame(nodeId, left, 4.5f, 0.70f);
    t.vibRmsRight = right;
    t.statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;
    return t;
}

static constexpr float kCutWireNoise = 0.23f; // What an input without a sensor shows, wherever the wheel goes

struct TwoAxles {
    rules::RuleEngine engine;
    uint32_t          t = 5000U;
    int               second = 0;
    char              told[64] = "";   // Wheels reported as SENSOR_WEAK_SIGNAL, in order
    uint8_t           worst = rules::SEV_GREEN;

    TwoAxles() {
        engine.init();
        engine.assignNodeSlot(0xAA0051U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
        engine.assignNodeSlot(0xAA0052U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);
    }
    // "Cut" wheels: bit 0 = T1-L, 1 = T1-R, 2 = T2-L, 3 = T2-R. "axles": bit 0 = the first one is on the air, 1 = the second
    void drive(int seconds, uint8_t cut, uint8_t axles = 3U, float road = 0.0f, float leftShare = 1.05f) {
        for (int i = 0; i < seconds; ++i, ++second) {
            t += 1000U;
            const float r = (road > 0.0f) ? road : roadLevel(second);
            auto wheel = [&](int bit, float share) { return ((cut >> bit) & 1U) ? kCutWireNoise : r * share; };
            if (axles & 1U) engine.onAxleTelemetry(axleFrame(0xAA0051U, wheel(0, leftShare), wheel(1, 2.0f - leftShare)), false, t);
            if (axles & 2U) engine.onAxleTelemetry(axleFrame(0xAA0052U, wheel(2, 1.02f), wheel(3, 0.98f)), false, t);
            const auto evt = engine.update(t);
            worst = std::max<uint8_t>(worst, engine.indicator().driverSeverity);
            if (evt.triggered && std::strcmp(evt.reason, "SENSOR_WEAK_SIGNAL") == 0) {
                TEST_ASSERT_EQUAL_UINT8(rules::SEV_SHADOW, evt.severity);
                std::strncat(told, evt.wheelCode, sizeof(told) - std::strlen(told) - 1U);
                std::strncat(told, " ", sizeof(told) - std::strlen(told) - 1U);
            }
        }
    }
    uint8_t silent() const {
        uint8_t bits = 0U;
        for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
            const auto& n = engine.nodes()[i];
            if (!n.used) continue;
            const int shift = (n.slot == rules::SLOT_TRACTOR_A1) ? 0 : 2;
            bits |= static_cast<uint8_t>((n.baseLeft.silent ? 1U : 0U) | (n.baseRight.silent ? 2U : 0U)) << shift;
        }
        return bits;
    }
};

void test_both_cut_sensors_of_an_axle_are_found_with_the_help_of_the_other_axle(void) {
    TwoAxles m;
    m.drive(200, 0x0U);
    TEST_ASSERT_EQUAL_HEX8(0x0U, m.silent());
    m.drive(400, 0xCU);                                          // Both wires of the second axle are torn off
    TEST_ASSERT_EQUAL_HEX8(0xCU, m.silent());
    TEST_ASSERT_EQUAL_STRING("T2-L T2-R ", m.told);              // Each wheel once
    m.drive(130, 0x0U);                                          // Repaired: the marks go out by themselves
    TEST_ASSERT_EQUAL_HEX8(0x0U, m.silent());
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, m.worst);          // A broken sensor is no danger at the wheel
}

// The modules of the first version wake up one by one, so their two-minute windows never end together
void test_both_cut_sensors_are_found_when_the_axles_did_not_start_together(void) {
    for (const uint8_t first : {1U, 2U}) {
        for (const int apart : {3, 40, 60, 80, 117}) {
            TwoAxles m;
            m.drive(apart, 0xCU, first);
            m.drive(500, 0xCU);
            TEST_ASSERT_EQUAL_HEX8_MESSAGE(0xCU, m.silent(), first == 1U ? "cut axle woke up later" : "cut axle woke up first");
        }
    }
}

void test_three_cut_sensors_of_two_axles_are_all_found(void) {
    TwoAxles m;
    m.drive(1000, 0x7U);
    TEST_ASSERT_EQUAL_HEX8(0x7U, m.silent());
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, m.worst);
}

void test_quiet_sensors_are_not_blamed_without_a_witness(void) {
    TwoAxles parked;
    parked.drive(1200, 0x0U, 3U, 0.28f);                         // Everything is quiet: the truck stands still
    TEST_ASSERT_EQUAL_HEX8(0x0U, parked.silent());

    // One loud wheel of the other axle is no proof: it can be a fault of its own
    TwoAxles knock;
    for (int i = 0; i < 230; ++i) {
        knock.t += 1000U;
        knock.engine.onAxleTelemetry(axleFrame(0xAA0051U, (i % 9 == 0) ? 1.8f : 0.4f, 0.30f), false, knock.t);
        knock.engine.onAxleTelemetry(axleFrame(0xAA0052U, 0.28f, 0.29f), false, knock.t);
        knock.engine.update(knock.t);
    }
    TEST_ASSERT_EQUAL_HEX8(0x0U, knock.silent());
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        const auto& n = knock.engine.nodes()[i];
        if (n.used && n.slot == rules::SLOT_TRACTOR_A2) TEST_ASSERT_EQUAL_UINT8(0U, n.baseLeft.silentWindows);
    }
}

// A silent axle used to pull the average down, so the healthy one looked twice as loud as "the others"
void test_a_silent_axle_does_not_make_the_healthy_one_look_bad(void) {
    TwoAxles m;
    m.drive(600, 0xCU);
    TEST_ASSERT_EQUAL_HEX8(0xCU, m.silent());
    m.drive(300, 0xCU, 3U, 7.0f, 1.15f);                         // Cobbles, the left side a little harder
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, m.worst);
}

void test_fault_on_one_wheel_of_a_pair_is_still_caught_after_the_norm_is_learned_on_the_move(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().yellowConfirmMs = 20000U;
    engine.assignNodeSlot(0xAA0001U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0002U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    uint32_t t = 5000;
    for (int i = 0; i < 60; ++i) {                       // Parked
        t += 1000;
        engine.onAxleTelemetry(wheelFrame(0xAA0001U, 0.27f, 8.0f, 0.85f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0002U, 0.28f, 8.0f, 0.85f), false, t);
        TEST_ASSERT_FALSE(engine.update(t).triggered);
    }
    for (int i = 0; i < 360; ++i) {                      // Healthy driving: the norm is learned
        t += 1000;
        const float road = roadLevel(i);
        engine.onAxleTelemetry(wheelFrame(0xAA0001U, road, 4.2f, 0.70f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0002U, road * 1.04f, 4.4f, 0.70f), false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
    }

    // Right wheel bearing starts to fail: 4x its partner on the same road, impulsive, sustained
    bool yellow = false;
    bool red = false;
    for (int i = 0; i < 120; ++i) {
        t += 1000;
        const float road = roadLevel(i);
        engine.onAxleTelemetry(wheelFrame(0xAA0001U, road, 4.2f, 0.70f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0002U, road * 4.0f + 2.0f, 8.5f, 0.80f), false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            yellow = true;
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
        }
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            red = true;
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
            TEST_ASSERT_EQUAL_UINT32(0xAA0002U, evt.triggerNodeId);
        }
    }
    TEST_ASSERT_TRUE(yellow || red);
    TEST_ASSERT_TRUE(engine.indicator().driverSeverity >= rules::SEV_YELLOW);
    TEST_ASSERT_EQUAL_STRING("T1-R", engine.indicator().wheelCode);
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
    // Phase 0: 8 seconds parked. The engine learns each sensor's idle level here; the norm itself is
    // learned only from seconds in which the wheel rolls, so nothing may be "ready" yet.
    for (int i = 0; i < 8; ++i) {
        t += 1000;
        can2::AxleTelemetry ax{};
        ax.nodeId      = 0x110011U;
        ax.tempLeftC   = 30.0f;
        ax.tempRightC  = 30.0f;
        ax.vibRmsLeft  = 0.15f;
        ax.vibRmsRight = 0.16f;
        ax.crestLeft   = 2.6f;
        ax.crestRight  = 2.6f;
        engine.onAxleTelemetry(ax, false, t);
        TEST_ASSERT_FALSE(engine.update(t).triggered);
    }
    TEST_ASSERT_FALSE(engine.nodes()[0].baseLeft.ready);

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
        ax.hfEnergyLeft  = 0.24f;
        ax.hfEnergyRight = 0.62f;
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
        ax.hfEnergyLeft  = 0.24f;
        ax.hfEnergyRight = 0.72f;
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

void test_knock_sensor_calibrated_pothole_guard_and_baseline_learning(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().baselineMinSamples = 20U;
    engine.assignNodeSlot(0xAA0011U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0012U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    uint32_t t = 5000;
    // Parked idle floor (~0.28 mm/s)
    for (int i = 0; i < 8; ++i) {
        t += 1000;
        engine.onAxleTelemetry(wheelFrame(0xAA0011U, 0.28f, 7.0f, 0.85f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0012U, 0.28f, 7.0f, 0.85f), false, t);
        engine.update(t);
    }

    // Normal Santa Fe moving stats (rms ~1.0, crest = 6.2, kurt = 2.8, hf = 0.64):
    // must NOT falsely trigger POTHOLE_GUARD and MUST learn Auto-Baseline.
    for (int i = 0; i < 25; ++i) {
        t += 1000;
        can2::AxleTelemetry l = singleSensorFrame(0xAA0011U, 32.0f, 0.98f + (i % 2) * 0.04f);
        can2::AxleTelemetry r = singleSensorFrame(0xAA0012U, 32.0f, 1.00f - (i % 2) * 0.04f);
        l.crestLeft = l.crestRight = 6.2f;
        r.crestLeft = r.crestRight = 6.2f;
        l.kurtosisLeft = l.kurtosisRight = 2.8f;
        r.kurtosisLeft = r.kurtosisRight = 2.8f;
        l.hfEnergyLeft = l.hfEnergyRight = 0.64f;
        r.hfEnergyLeft = r.hfEnergyRight = 0.64f;
        engine.onAxleTelemetry(l, false, t);
        engine.onAxleTelemetry(r, false, t);
        engine.update(t);
    }
    TEST_ASSERT_TRUE(engine.nodes()[0].baseLeft.ready);
    TEST_ASSERT_TRUE(std::strcmp(engine.nodes()[0].lastReason, "POTHOLE_GUARD") != 0);

    // Sharp pothole strike on right wheel with real knock-sensor HF=0.64 and crest=9.0 -> POTHOLE_GUARD active!
    t += 1000;
    can2::AxleTelemetry l = singleSensorFrame(0xAA0011U, 32.0f, 1.0f);
    can2::AxleTelemetry r = singleSensorFrame(0xAA0012U, 32.0f, 4.5f);
    l.crestLeft = l.crestRight = 6.0f;
    r.crestLeft = r.crestRight = 9.0f;
    l.kurtosisLeft = l.kurtosisRight = 2.8f;
    r.kurtosisLeft = r.kurtosisRight = 7.0f;
    l.hfEnergyLeft = l.hfEnergyRight = 0.64f;
    r.hfEnergyLeft = r.hfEnergyRight = 0.64f;
    engine.onAxleTelemetry(l, false, t);
    engine.onAxleTelemetry(r, false, t);
    engine.update(t);
    TEST_ASSERT_EQUAL_STRING("POTHOLE_GUARD", engine.nodes()[0].lastReason);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
}

void test_symmetric_rough_asphalt_never_triggers_ml_bearing_impulse(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().baselineMinSamples = 20U;
    engine.config().yellowConfirmMs    = 15000U;
    engine.assignNodeSlot(0xAA0021U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0022U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    uint32_t t = 5000;
    for (int i = 0; i < 6; ++i) {
        t += 1000;
        engine.onAxleTelemetry(wheelFrame(0xAA0021U, 0.25f, 6.0f, 0.85f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0022U, 0.25f, 6.0f, 0.85f), false, t);
        engine.update(t);
    }
    // Learn smooth highway norm (~0.60 mm/s)
    for (int i = 0; i < 25; ++i) {
        t += 1000;
        engine.onAxleTelemetry(wheelFrame(0xAA0021U, 0.60f, 2.8f, 0.62f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0022U, 0.61f, 2.9f, 0.63f), false, t);
        engine.update(t);
    }
    TEST_ASSERT_TRUE(engine.nodes()[0].baseLeft.ready);

    // Drive 45s on coarse rough asphalt: BOTH wheels jump together (Z > 5, kurt = 6.5, hf = 0.84, ratio ~1.05).
    // Even though RMS < 2.4 (so cobblestone gate doesn't engage), symmetric axle must NEVER alarm YELLOW!
    for (int i = 0; i < 45; ++i) {
        t += 1000;
        engine.onAxleTelemetry(wheelFrame(0xAA0021U, 1.50f, 6.5f, 0.84f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0022U, 1.58f, 6.6f, 0.84f), false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }
    TEST_ASSERT_EQUAL_UINT32(0U, engine.nodes()[0].yellowAccumMs);
}

void test_disconnected_temp_sensor_never_triggers_false_delta_temp_on_pair(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().yellowConfirmMs = 15000U;
    engine.assignNodeSlot(0xAA0031U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0032U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    uint32_t t = 5000;
    // Left wheel SHT40 working at 48 C (normal warm summer brake); Right wheel SHT40 disconnected -> 25 C dummy.
    // Raw difference is 23 C (>= 18 C warn!), but right is FLAG_LEFT_OPEN -> must stay GREEN!
    for (int i = 0; i < 30; ++i) {
        t += 1000;
        can2::AxleTelemetry l = singleSensorFrame(0xAA0031U, 48.0f, 1.0f);
        can2::AxleTelemetry r = singleSensorFrame(0xAA0032U, 25.0f, 1.0f);
        r.statusFlags = can2::FLAG_LEFT_OPEN | can2::FLAG_RIGHT_OPEN | can2::FLAG_RIGHT_MIRROR; // SHT40 unplugged on right module
        engine.onAxleTelemetry(l, false, t);
        engine.onAxleTelemetry(r, false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }

    // Left wheel actually overheats to 76 C (>= 70 C absolute warn) -> MUST still trigger YELLOW on T1-L!
    bool detectedYellow = false;
    for (int i = 0; i < 20; ++i) {
        t += 1000;
        can2::AxleTelemetry l = singleSensorFrame(0xAA0031U, 76.0f, 1.0f);
        can2::AxleTelemetry r = singleSensorFrame(0xAA0032U, 25.0f, 1.0f);
        r.statusFlags = can2::FLAG_LEFT_OPEN | can2::FLAG_RIGHT_OPEN | can2::FLAG_RIGHT_MIRROR;
        engine.onAxleTelemetry(l, false, t);
        engine.onAxleTelemetry(r, false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            detectedYellow = true;
            TEST_ASSERT_EQUAL_STRING("T1-L", evt.wheelCode);
            TEST_ASSERT_EQUAL_UINT32(0xAA0031U, evt.triggerNodeId);
        }
    }
    TEST_ASSERT_TRUE(detectedYellow);
    TEST_ASSERT_EQUAL_STRING("T1-L", engine.indicator().wheelCode);
}

void test_reset_baselines_clears_activity_window_and_silent_state(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.assignNodeSlot(0xAA0041U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xAA0042U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    uint32_t t = 5000;
    for (int i = 0; i < 40; ++i) {
        t += 1000;
        engine.onAxleTelemetry(wheelFrame(0xAA0041U, 1.0f, 3.0f, 0.6f), false, t);
        engine.onAxleTelemetry(wheelFrame(0xAA0042U, 1.0f, 3.0f, 0.6f), false, t);
        engine.update(t);
    }
    TEST_ASSERT_TRUE(engine.nodes()[0].activityWindowMs > 0U);

    engine.resetBaselines();
    TEST_ASSERT_EQUAL_UINT32(0U, engine.nodes()[0].activityWindowMs);
    TEST_ASSERT_FALSE(engine.nodes()[0].baseLeft.ready);
    TEST_ASSERT_FALSE(engine.nodes()[0].baseLeft.silent);
    TEST_ASSERT_EQUAL_UINT32(0U, engine.nodes()[0].yellowAccumMs);
}

// ---- Hardware v2 (`scheme` rev A): ADS1118 Type-K thermocouples + BLE 5.0 LR + 4-wheel module ----

void test_ads1118_internal_cjc_temp_positive_and_negative(void) {
    // ADS1118 datasheet SBAS457F Table 4 examples (14-bit left-justified, 0.03125 C/LSB):
    // +125 C -> 0x3E80 (4000 << 2), +25 C -> 0x0C80 (800 << 2), -25 C -> 0xF380 (-800 << 2)
    TEST_ASSERT_FLOAT_WITHIN(0.05f, 125.0f, sensors::ads1118InternalTempC(0x3E80U));
    TEST_ASSERT_FLOAT_WITHIN(0.05f,  25.0f, sensors::ads1118InternalTempC(0x0C80U));
    TEST_ASSERT_FLOAT_WITHIN(0.05f,   0.0f, sensors::ads1118InternalTempC(0x0000U));
    TEST_ASSERT_FLOAT_WITHIN(0.05f, -25.0f, sensors::ads1118InternalTempC(0xF380U));
}

void test_type_k_its90_linearization_cjc_and_open_circuit_detection(void) {
    // NIST ITS-90 Type-K reference voltages:
    //   0 C -> 0.0 uV, 25 C -> 1000.3 uV, 100 C -> 4096.2 uV, 250 C -> 10153.0 uV, -20 C -> -778 uV
    TEST_ASSERT_FLOAT_WITHIN(2.0f,     0.0f, sensors::typeKTempCToMicrovolts(0.0f));
    TEST_ASSERT_FLOAT_WITHIN(3.0f,  1000.3f, sensors::typeKTempCToMicrovolts(25.0f));
    TEST_ASSERT_FLOAT_WITHIN(5.0f,  4096.2f, sensors::typeKTempCToMicrovolts(100.0f));
    TEST_ASSERT_FLOAT_WITHIN(8.0f, 10153.0f, sensors::typeKTempCToMicrovolts(250.0f));

    // Roundtrip inverse polynomial accuracy (< 0.15 C across -30..+350 C)
    const float testTemps[] = {-30.0f, 0.0f, 25.0f, 70.0f, 95.0f, 180.0f, 350.0f};
    for (float expectedC : testTemps) {
        const float uv = sensors::typeKTempCToMicrovolts(expectedC);
        const float backC = sensors::typeKMicrovoltsToTempC(uv);
        TEST_ASSERT_FLOAT_WITHIN(0.15f, expectedC, backC);
    }

    // End-to-end ADS1118 conversion: hub = 95 C, board CJC = 25 C -> differential EMF = 3917 - 1000 = 2917 uV
    const float diffUv = sensors::typeKTempCToMicrovolts(95.0f) - sensors::typeKTempCToMicrovolts(25.0f);
    // Simulate -0.28% attenuation from 2x 1 kOhm input filter
    const int16_t raw = static_cast<int16_t>(
        (diffUv / (sensors::kAds1118UvPerLsbFs0256 * sensors::kAds1118SeriesRScaleFactor)) + 0.5f);
    bool openCircuit = true;
    const float measuredC = sensors::computeTypeKTemperatureC(raw, 25.0f, openCircuit);
    TEST_ASSERT_FALSE(openCircuit);
    TEST_ASSERT_FLOAT_WITHIN(0.4f, 95.0f, measuredC);

    // Open thermocouple wire saturates ADS1118 (~+0.46 V > +0.256 V FSR -> raw = 32767)
    bool isOpen = false;
    (void)sensors::computeTypeKTemperatureC(32767, 25.0f, isOpen);
    TEST_ASSERT_TRUE(isOpen);
}

void test_ble_lr_v2_ext_adv_pack_parse_and_crc_rejection(void) {
    blelr2::TelemetryPacketV2 tx{};
    tx.role           = blelr2::ROLE_TRAILER;
    tx.moduleId24     = 0xAB12CDU;
    std::snprintf(tx.assetId, sizeof(tx.assetId), "TL_042");
    tx.seq            = 1234;
    tx.driverSeverity = rules::SEV_YELLOW;
    tx.reasonCode     = blelr2::REASON_TEMP_DELTA_HIGH;
    std::snprintf(tx.wheelCode, sizeof(tx.wheelCode), "P2-R");
    tx.vinDeciV       = 244; // 24.4 V
    tx.moduleFlags    = blelr2::MOD_FLAG_SD_MOUNTED | blelr2::MOD_FLAG_KL15_ON | blelr2::MOD_FLAG_TRUCK_CLASS;
    tx.uptimeSec      = 3600;
    tx.wheels[0]      = {340, 110, 30, 58, 220, blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING};
    tx.wheels[1]      = {350, 115, 31, 59, 230, blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING};
    tx.wheels[2]      = {360, 105, 29, 56, 210, blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING};
    tx.wheels[3]      = {625, 240, 62, 81, 1450,
                         blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING | blelr2::WHL_FLAG_ALARM_HOT};
    blelr2::finalizePacket(tx);

    uint8_t advBuf[128];
    const size_t advLen = blelr2::buildExtAdvPayload(tx, advBuf, sizeof(advBuf));
    TEST_ASSERT_TRUE(advLen > sizeof(blelr2::TelemetryPacketV2));
    TEST_ASSERT_TRUE(advLen <= 250U);

    blelr2::TelemetryPacketV2 rx{};
    TEST_ASSERT_TRUE(blelr2::parseExtAdvPayload(advBuf, advLen, rx));
    TEST_ASSERT_EQUAL_UINT8(blelr2::ROLE_TRAILER, rx.role);
    TEST_ASSERT_EQUAL_UINT32(0xAB12CDU, rx.moduleId24);
    TEST_ASSERT_EQUAL_STRING("TL_042", rx.assetId);
    TEST_ASSERT_EQUAL_UINT16(1234, rx.seq);
    TEST_ASSERT_EQUAL_STRING("P2-R", rx.wheelCode);
    TEST_ASSERT_EQUAL_INT16(625, rx.wheels[3].tempDeciC);

    // Populate cab_unit_v2 TrackedAxleNodes from decoded packet
    rules::TrackedAxleNode ax1{}, ax2{};
    blelr2::populateTrackedAxlesFromBle(rx, 50000U, ax1, ax2);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRAILER_A1, ax1.slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRAILER_A2, ax2.slot);
    TEST_ASSERT_FLOAT_WITHIN(0.2f, 62.5f, ax2.telemetry.tempRightC);
    TEST_ASSERT_TRUE(ax2.yellowLatched);
    TEST_ASSERT_TRUE(ax2.rightIsHotSide);
    TEST_ASSERT_FALSE(ax1.yellowLatched);

    // Flip 1 bit -> CRC-16 must reject
    advBuf[advLen - 5] ^= 0x01U;
    TEST_ASSERT_FALSE(blelr2::parseExtAdvPayload(advBuf, advLen, rx));
}

void test_v2_four_wheel_module_thermocouple_alarm_on_axle2_with_open_tc_on_axle1(void) {
    // Simulates main_module_v2 rev A running 2 axles (4 wheels) in one RuleEngine:
    //   Axle 1: 1L thermocouple broken (FLAG_LEFT_OPEN), 1R healthy at 46 C -> NO false ΔT alarm on Axle 1!
    //   Axle 2: 2L healthy at 35 C, 2R sticking brake at 60 C (ΔT = 25 C) -> MUST alarm YELLOW on T2-R!
    rules::RuleEngine engine;
    engine.init();
    engine.config().yellowConfirmMs = 10000U;
    engine.assignNodeSlot(0x550000U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    engine.assignNodeSlot(0x550001U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);

    uint32_t t = 5000;
    bool caughtT2R = false;
    for (int i = 0; i < 15; ++i) {
        t += 1000;
        can2::AxleTelemetry ax1{};
        ax1.nodeId      = 0x550000U;
        ax1.tempLeftC   = 25.0f; // Open thermocouple dummy
        ax1.tempRightC  = 46.0f; // Healthy warm hub (delta would be 21 C if unguarded!)
        ax1.vibRmsLeft  = 1.0f;
        ax1.vibRmsRight = 1.0f;
        ax1.crestLeft   = ax1.crestRight = 2.6f;
        ax1.statusFlags = can2::FLAG_LEFT_OPEN | can2::FLAG_RIGHT_OK;

        can2::AxleTelemetry ax2{};
        ax2.nodeId      = 0x550001U;
        ax2.tempLeftC   = 35.0f;
        ax2.tempRightC  = 60.0f; // Real ΔT = 25 C on Axle 2 Right!
        ax2.vibRmsLeft  = 1.0f;
        ax2.vibRmsRight = 1.1f;
        ax2.crestLeft   = ax2.crestRight = 2.6f;
        ax2.statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;

        engine.onAxleTelemetry(ax1, false, t);
        engine.onAxleTelemetry(ax2, false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            caughtT2R = true;
            TEST_ASSERT_EQUAL_STRING("T2-R", evt.wheelCode);
            TEST_ASSERT_EQUAL_UINT32(0x550001U, evt.triggerNodeId);
        }
    }
    TEST_ASSERT_TRUE(caughtT2R);
    TEST_ASSERT_EQUAL_STRING("T2-R", engine.indicator().wheelCode);
}

void test_aes128_ccm_rfc3610_vectors_and_key_helpers(void) {
    TEST_ASSERT_TRUE(crypto::runRfc3610SelfTest());

    uint8_t key[crypto::kKeyLen] = {};
    TEST_ASSERT_FALSE(crypto::parseHexKey16("deadbeef", key));
    TEST_ASSERT_FALSE(crypto::parseHexKey16("zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz", key));
    TEST_ASSERT_TRUE(crypto::parseHexKey16("00112233445566778899AABBCCDDEEFF", key));
    TEST_ASSERT_EQUAL_UINT8(0x00U, key[0]);
    TEST_ASSERT_EQUAL_UINT8(0xFFU, key[15]);

    char fp1[5] = {}, fp2[5] = {};
    crypto::keyFingerprint4(key, fp1);
    TEST_ASSERT_EQUAL_UINT(4U, std::strlen(fp1));
    key[15] ^= 0x01U;
    crypto::keyFingerprint4(key, fp2);
    TEST_ASSERT_TRUE(std::strcmp(fp1, fp2) != 0);
}

void test_ble_lr_v3_module_and_cab_packets_aes_ccm_roundtrip_and_tamper(void) {
    uint8_t fleetKey[crypto::kKeyLen] = {};
    uint8_t wrongKey[crypto::kKeyLen] = {};
    TEST_ASSERT_TRUE(crypto::parseHexKey16("A1B2C3D4E5F60718293A4B5C6D7E8F90", fleetKey));
    TEST_ASSERT_TRUE(crypto::parseHexKey16("A1B2C3D4E5F60718293A4B5C6D7E8F91", wrongKey));

    // 1. ModulePacketV3 (90 B, trailer with 3 axles, sensors on 1 & 3, alarmId=42, 28.4 V)
    blelr2::PacketHeaderV3 modHdr{};
    modHdr.senderId24 = 0xAB12CDU;
    modHdr.bootCount  = 17U;
    modHdr.seq        = 105U;

    blelr2::ModulePayloadV3 modBody{};
    modBody.role           = blelr2::ROLE_TRAILER;
    std::snprintf(modBody.assetId, sizeof(modBody.assetId), "TL_042");
    modBody.driverSeverity = rules::SEV_RED;
    modBody.alarmId        = 42U;
    modBody.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(modBody.wheelCode, sizeof(modBody.wheelCode), "P3-L");
    modBody.axleTotalCount = 3U;
    modBody.axle1Num       = 2U;
    modBody.axle2Num       = 3U;
    modBody.vinDeciV       = 284U; // 28.4 V alternator rail (> 25.5 V!)
    modBody.moduleFlags    = blelr2::MOD_FLAG_SD_MOUNTED | blelr2::MOD_FLAG_TRUCK_CLASS;
    modBody.uptimeSec      = 9876U;
    modBody.wheels[2].tempDeciC  = 1045; // 104.5 C
    modBody.wheels[2].vibRmsX100 = 420;
    modBody.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT;

    uint8_t modWire[blelr2::kModuleWireSizeV3] = {};
    TEST_ASSERT_TRUE(blelr2::sealModulePacketV3(modHdr, modBody, fleetKey, modWire));

    // Wrap into BLE Ext Adv and extract back
    uint8_t advBuf[128] = {};
    const size_t advLen = blelr2::buildExtAdvRaw(modWire, sizeof(modWire), advBuf, sizeof(advBuf));
    TEST_ASSERT_EQUAL_UINT(4U + blelr2::kModuleWireSizeV3, advLen);

    const uint8_t* rawPayload = nullptr;
    size_t rawLen = 0U;
    TEST_ASSERT_TRUE(blelr2::extractExtAdvMfgPayload(advBuf, advLen, rawPayload, rawLen));
    TEST_ASSERT_EQUAL_UINT(blelr2::kModuleWireSizeV3, rawLen);

    blelr2::PacketHeaderV3 rxHdr{};
    blelr2::ModulePayloadV3 rxBody{};
    TEST_ASSERT_TRUE(blelr2::openModulePacketV3(rawPayload, rawLen, fleetKey, rxHdr, rxBody));
    TEST_ASSERT_EQUAL_UINT32(0xAB12CDU, rxHdr.senderId24);
    TEST_ASSERT_EQUAL_UINT32(17U, rxHdr.bootCount);
    TEST_ASSERT_EQUAL_UINT32(105U, rxHdr.seq);
    TEST_ASSERT_EQUAL_STRING("TL_042", rxBody.assetId);
    TEST_ASSERT_EQUAL_UINT16(42U, rxBody.alarmId);
    TEST_ASSERT_EQUAL_UINT8(3U, rxBody.axleTotalCount);
    TEST_ASSERT_EQUAL_UINT8(2U, rxBody.axle1Num);
    TEST_ASSERT_EQUAL_UINT8(3U, rxBody.axle2Num);
    TEST_ASSERT_EQUAL_UINT16(284U, rxBody.vinDeciV);
    TEST_ASSERT_EQUAL_STRING("P3-L", rxBody.wheelCode);
    TEST_ASSERT_EQUAL_INT16(1045, rxBody.wheels[2].tempDeciC);

    // Wrong key must reject & zero output
    TEST_ASSERT_FALSE(blelr2::openModulePacketV3(rawPayload, rawLen, wrongKey, rxHdr, rxBody));
    TEST_ASSERT_EQUAL_UINT16(0U, rxBody.alarmId);

    // Tampered cleartext AAD (bootCount byte) must reject
    modWire[9] ^= 0x01U;
    TEST_ASSERT_FALSE(blelr2::openModulePacketV3(modWire, sizeof(modWire), fleetKey, rxHdr, rxBody));

    // 2. CabPacketV3 (46 B exact match to cab-screen-firmware-spec 5.3)
    blelr2::PacketHeaderV3 cabHdr{};
    cabHdr.senderId24 = 0x112233U;
    cabHdr.bootCount  = 5U;
    cabHdr.seq        = 12U;

    blelr2::CabPayloadV3 cabBody{};
    cabBody.utcSec            = 1797600000UL;
    cabBody.utcMs             = 450U;
    cabBody.speedKmhX10       = 785U; // 78.5 km/h
    cabBody.gnssQuality       = 2U;   // 3D fix
    cabBody.flags             = blelr2::CAB_FLAG_MOVING;
    cabBody.tractorId24       = 0x001001U;
    cabBody.trailerId24       = 0xAB12CDU;
    cabBody.ackTractorAlarmId = 0U;
    cabBody.ackTrailerAlarmId = 42U;

    uint8_t cabWire[blelr2::kCabWireSizeV3] = {};
    TEST_ASSERT_TRUE(blelr2::sealCabPacketV3(cabHdr, cabBody, fleetKey, cabWire));

    blelr2::PacketHeaderV3 rxCabHdr{};
    blelr2::CabPayloadV3 rxCabBody{};
    TEST_ASSERT_TRUE(blelr2::openCabPacketV3(cabWire, sizeof(cabWire), fleetKey, rxCabHdr, rxCabBody));
    TEST_ASSERT_EQUAL_UINT32(1797600000UL, rxCabBody.utcSec);
    TEST_ASSERT_EQUAL_UINT16(785U, rxCabBody.speedKmhX10);
    TEST_ASSERT_EQUAL_UINT16(42U, rxCabBody.ackTrailerAlarmId);
    TEST_ASSERT_EQUAL_UINT32(0xAB12CDU, rxCabBody.trailerId24);

    // Cross-type confusion: CAB bytes must fail openModulePacketV3
    TEST_ASSERT_FALSE(blelr2::openModulePacketV3(cabWire, sizeof(cabWire), fleetKey, rxHdr, rxBody));
}

void test_ble_lr_v3_replay_guard_rejects_duplicates_and_old_boots(void) {
    blelr2::ReplayGuardV3 guard;
    TEST_ASSERT_TRUE(guard.accept(blelr2::kPktTypeCab, 0x112233U, 1U, 1U));
    TEST_ASSERT_FALSE(guard.accept(blelr2::kPktTypeCab, 0x112233U, 1U, 1U)); // Duplicate
    TEST_ASSERT_FALSE(guard.accept(blelr2::kPktTypeCab, 0x112233U, 1U, 0U)); // Older seq
    TEST_ASSERT_TRUE(guard.accept(blelr2::kPktTypeCab, 0x112233U, 1U, 5U));  // Newer seq
    TEST_ASSERT_FALSE(guard.accept(blelr2::kPktTypeCab, 0x112233U, 0U, 99U));// Older boot
    TEST_ASSERT_TRUE(guard.accept(blelr2::kPktTypeCab, 0x112233U, 2U, 1U));  // Reboot -> accepted!
    // Different sender ID tracked independently
    TEST_ASSERT_TRUE(guard.accept(blelr2::kPktTypeCab, 0x445566U, 1U, 1U));
}

void test_cab_wheel_states_and_silence_thresholds(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.0.0");
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_UNCONFIGURED, st.snapshot().screen);

    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, st.snapshot().screen);

    cab::GnssTelemetry g{};
    g.quality = 2U; g.speedKmhX10 = 750U; g.utcSec = 1797674400UL; g.latDeg = 49.84; g.lonDeg = 24.03;
    st.onGnssUpdate(g, 1000U);

    blelr2::PacketHeaderV3 hdrTl{};
    hdrTl.senderId24 = 0x200042U; hdrTl.bootCount = 1U; hdrTl.seq = 1U;
    blelr2::ModulePayloadV3 bodyTl{};
    bodyTl.role = blelr2::ROLE_TRAILER;
    std::snprintf(bodyTl.assetId, sizeof(bodyTl.assetId), "TL_042");
    bodyTl.axleTotalCount = 3U; bodyTl.axle1Num = 2U; bodyTl.axle2Num = 3U;
    bodyTl.wheels[0].tempDeciC = 420; bodyTl.wheels[0].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;
    bodyTl.wheels[1].tempDeciC = 430; bodyTl.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN; // Open sensor!
    bodyTl.wheels[2].tempDeciC = 440; bodyTl.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;
    bodyTl.wheels[3].tempDeciC = 450; bodyTl.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;

    st.onModulePacket(hdrTl, bodyTl, -68, 1000U);
    st.update(2000U);
    auto snap = st.snapshot();
    // Lift axle 1 = NO_SENSOR (idx 8,9), axle 2 L = OK (idx 10), axle 2 R = SENSOR_OPEN (idx 11), axle 3 = OK (idx 12,13)
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_NO_SENSOR, snap.wheels[8].visual);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_NO_SENSOR, snap.wheels[9].visual);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_OK, snap.wheels[10].visual);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_SENSOR_OPEN, snap.wheels[11].visual);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_OK, snap.wheels[12].visual);

    // 16 s silence -> STALE (no buzzer)
    const uint32_t buzBefore = snap.buzzerTriggerSeq;
    st.onGnssUpdate(g, 17000U);
    st.update(17000U);
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_STALE, snap.trailer.link);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_STALE, snap.wheels[10].visual);
    TEST_ASSERT_EQUAL_UINT32(buzBefore, snap.buzzerTriggerSeq);

    // 125 s silence -> LOST + NO_DATA + double-beep + REC_MODULE_LOST
    st.onGnssUpdate(g, 126000U);
    st.update(126000U);
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, snap.trailer.link);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_NO_DATA, snap.wheels[10].visual);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_MODULE_LOST, snap.buzzerPattern);
    TEST_ASSERT_GREATER_THAN_UINT32(buzBefore, snap.buzzerTriggerSeq);

    bool sawModuleLost = false;
    cab::IngestRecordBin rec{};
    while (st.popPendingRecord(rec)) {
        if (rec.type == cab::REC_MODULE_LOST) sawModuleLost = true;
    }
    TEST_ASSERT_TRUE(sawModuleLost);
}

void test_cab_red_alarm_ack_stop_and_moving_with_red_rules(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 2U, "3.0.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");

    cab::GnssTelemetry g{};
    g.quality = 2U; g.speedKmhX10 = 700U; g.utcSec = 1797674400UL; g.latDeg = 49.84; g.lonDeg = 24.03;
    st.onGnssUpdate(g, 1000U);

    blelr2::PacketHeaderV3 hdr{};
    hdr.senderId24 = 0x200042U; hdr.bootCount = 1U; hdr.seq = 1U;
    blelr2::ModulePayloadV3 body{};
    body.role = blelr2::ROLE_TRAILER;
    std::snprintf(body.assetId, sizeof(body.assetId), "TL_042");
    body.axleTotalCount = 3U; body.axle1Num = 2U; body.axle2Num = 3U;
    body.driverSeverity = rules::SEV_RED;
    body.alarmId        = 7U;
    body.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(body.wheelCode, sizeof(body.wheelCode), "P3-L");
    body.wheels[2].tempDeciC  = 1040;
    body.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_MOVING;
    body.wheels[3].tempDeciC  = 450;
    body.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;

    st.onModulePacket(hdr, body, -70, 1000U);
    TEST_ASSERT_TRUE(st.consumeImmediateCabTxRequest());
    auto snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, snap.screen);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, snap.buzzerPattern);
    TEST_ASSERT_FALSE(snap.redAcked);

    // Before ack, rotating knob does nothing
    st.onKnobRotate(1, 1500U);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, st.snapshot().screen);

    // Press knob -> "почув": silences continuous buzzer, stays on SCR_RED_FULL
    st.onKnobPress(2000U);
    snap = st.snapshot();
    TEST_ASSERT_TRUE(snap.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, snap.buzzerPattern);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, snap.screen);

    // After ack, rotating knob views schematic with red top banner, returns to full red after 10 s
    st.onKnobRotate(1, 3000U);
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, snap.screen);
    TEST_ASSERT_TRUE(snap.redBannerMode);

    hdr.seq = 2U;
    st.onModulePacket(hdr, body, -70, 13500U);
    st.onGnssUpdate(g, 13500U);
    st.update(13500U);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, st.snapshot().screen);

    // Stop (< 3 km/h) for 35 s -> stoppedDuringRed latched
    g.speedKmhX10 = 0U;
    for (auto& w : body.wheels) w.wheelFlags &= static_cast<uint8_t>(~blelr2::WHL_FLAG_MOVING); // the wheels stand too
    for (uint32_t t = 20000U; t <= 60000U; t += 5000U) {
        hdr.seq++;
        st.onGnssUpdate(g, t);
        st.onModulePacket(hdr, body, -70, t);
        st.update(t);
    }
    TEST_ASSERT_TRUE(st.snapshot().redAcked);

    // Drive off again (> 10 km/h) while still RED -> sounds as NEW alarm + moving_with_red event!
    g.speedKmhX10 = 140U; // 14.0 km/h
    hdr.seq++;
    st.onGnssUpdate(g, 65000U);
    st.onModulePacket(hdr, body, -70, 65000U);
    st.update(65000U);
    snap = st.snapshot();
    TEST_ASSERT_FALSE(snap.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, snap.buzzerPattern);

    bool sawMovingWithRed = false;
    cab::IngestRecordBin rec{};
    while (st.popPendingRecord(rec)) {
        if (rec.type == cab::REC_MOVING_WITH_RED) sawMovingWithRed = true;
    }
    TEST_ASSERT_TRUE(sawMovingWithRed);
}

void test_cab_parking_and_first_input_wakeup(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 3U, "3.0.0");
    st.setPairedTractor(0x100001U, "TR_001");

    cab::GnssTelemetry g{};
    g.quality = 2U; g.speedKmhX10 = 0U; g.utcSec = 1797674400UL;
    st.onGnssUpdate(g, 1000U);
    st.update(1000U);
    TEST_ASSERT_FALSE(st.snapshot().parkedScreenOff);

    // Stay < 3 km/h for > 5 min -> screen goes dark
    st.onGnssUpdate(g, 305000U);
    st.update(305000U);
    auto snap = st.snapshot();
    TEST_ASSERT_TRUE(snap.parkedScreenOff);
    TEST_ASSERT_EQUAL_UINT8(0U, snap.targetBacklightPct);

    // First button press ONLY wakes screen and does NOT open menu!
    st.onButtonShort(306000U);
    snap = st.snapshot();
    TEST_ASSERT_FALSE(snap.parkedScreenOff);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, snap.screen);

    // Second button press now opens menu
    st.onButtonShort(307000U);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MENU, st.snapshot().screen);
}

void test_cab_packet_builder_monotonic_nonce_across_reboot(void) {
    uint8_t key[crypto::kKeyLen] = {};
    TEST_ASSERT_TRUE(crypto::parseHexKey16("0123456789ABCDEF0123456789ABCDEF", key));

    cab::CabPacketBuilder b1;
    b1.init(0xA1B2C3U, 10U); // Boot 10

    blelr2::CabPayloadV3 payload{};
    payload.utcSec      = 1797674400UL;
    payload.speedKmhX10 = 800U;
    payload.gnssQuality = 2U;
    payload.tractorId24 = 0x100001U;

    uint8_t wire1[blelr2::kCabWireSizeV3] = {};
    uint8_t wire2[blelr2::kCabWireSizeV3] = {};
    blelr2::PacketHeaderV3 h1{}, h2{};
    TEST_ASSERT_TRUE(b1.buildAndSeal(payload, key, wire1, &h1));
    TEST_ASSERT_TRUE(b1.buildAndSeal(payload, key, wire2, &h2));
    TEST_ASSERT_EQUAL_UINT32(1U, h1.seq);
    TEST_ASSERT_EQUAL_UINT32(2U, h2.seq);

    // Reboot: bootCount incremented to 11 -> seq resets to 1, nonce is strictly distinct!
    cab::CabPacketBuilder b2;
    b2.init(0xA1B2C3U, 11U);
    uint8_t wire3[blelr2::kCabWireSizeV3] = {};
    blelr2::PacketHeaderV3 h3{};
    TEST_ASSERT_TRUE(b2.buildAndSeal(payload, key, wire3, &h3));
    TEST_ASSERT_EQUAL_UINT32(11U, h3.bootCount);
    TEST_ASSERT_EQUAL_UINT32(1U, h3.seq);

    uint8_t n1[crypto::kNonceLen], n3[crypto::kNonceLen];
    blelr2::buildNonceV3(h1, n1);
    blelr2::buildNonceV3(h3, n3);
    TEST_ASSERT_FALSE(crypto::constantTimeEqual(n1, n3, crypto::kNonceLen));
}

void test_cab_sun_clock_lviv_and_kyiv_solstices_and_equinoxes(void) {
    cab::SunTimesUtc sun{};

    // Lviv (49.84 N, 24.03 E) Summer Solstice 2026-06-21:
    // Sunrise ~02:15 UTC (135 min), Sunset ~18:30 UTC (1110 min)
    TEST_ASSERT_TRUE(cab::computeSunTimesUtc(2026, 6, 21, 49.8397, 24.0297, sun));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 136.0f, static_cast<float>(sun.sunriseMinUtc));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 1110.0f, static_cast<float>(sun.sunsetMinUtc));

    // Lviv Winter Solstice 2026-12-21:
    // Sunrise ~06:22 UTC (382 min), Sunset ~14:26 UTC (866 min)
    TEST_ASSERT_TRUE(cab::computeSunTimesUtc(2026, 12, 21, 49.8397, 24.0297, sun));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 382.0f, static_cast<float>(sun.sunriseMinUtc));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 866.0f, static_cast<float>(sun.sunsetMinUtc));

    // Kyiv (50.45 N, 30.52 E) Vernal Equinox 2026-03-20:
    // Sunrise ~04:01 UTC (241 min), Sunset ~16:12 UTC (972 min)
    TEST_ASSERT_TRUE(cab::computeSunTimesUtc(2026, 3, 20, 50.4501, 30.5234, sun));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 241.0f, static_cast<float>(sun.sunriseMinUtc));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 972.0f, static_cast<float>(sun.sunsetMinUtc));

    // Kyiv Autumnal Equinox 2026-09-22:
    // Sunrise ~03:44 UTC (224 min), Sunset ~15:57 UTC (957 min)
    TEST_ASSERT_TRUE(cab::computeSunTimesUtc(2026, 9, 22, 50.4501, 30.5234, sun));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 224.0f, static_cast<float>(sun.sunriseMinUtc));
    TEST_ASSERT_FLOAT_WITHIN(15.0f, 957.0f, static_cast<float>(sun.sunsetMinUtc));

    // Verify +30/-30 min theme rule on 2026-12-21 in Lviv (UTC 10:00 = day, UTC 14:10 = night)
    const uint32_t dec21NoonUtc  = 1797847200UL; // 2026-12-21 10:00 UTC
    const uint32_t dec21DuskUtc  = 1797862200UL; // 2026-12-21 14:10 UTC (within 30 min of 14:26 sunset!)
    TEST_ASSERT_TRUE(cab::isDaytimeTheme(dec21NoonUtc, 49.8397, 24.0297, false));
    TEST_ASSERT_FALSE(cab::isDaytimeTheme(dec21DuskUtc, 49.8397, 24.0297, true));
}

void test_cab_queue_codec_binary_json_and_corrupt_rejection(void) {
    cab::IngestRecordBin r{};
    r.type        = cab::REC_STATE;
    r.bootCount   = 17U;
    r.recSeq      = 4211U;
    r.utcSec      = 1797585240UL;
    r.latE6       = 49839700;
    r.lonE6       = 24029700;
    r.speedKmhX10 = 780U;
    r.vbusMv      = 5040U;
    r.flags       = cab::REC_FLAG_GNSS_VALID | cab::REC_FLAG_TRACTOR_ONLINE;
    std::snprintf(r.tractorAsset, sizeof(r.tractorAsset), "TR_001");
    std::snprintf(r.trailerAsset, sizeof(r.trailerAsset), "TL_042");
    for (int i = 0; i < 8; ++i) r.wheels[i].slotMeta = 0xFFU;
    r.wheels[0].slotMeta   = cab::packSlotMeta(false, 1U, false);
    r.wheels[0].tempDeciC  = 415;
    r.wheels[0].vibLevel   = 1U;
    r.wheels[0].sev        = 0U;
    cab::finalizeIngestRecord(r);

    // Binary encode/decode roundtrip
    uint8_t raw[sizeof(cab::IngestRecordBin)];
    std::memcpy(raw, &r, sizeof(raw));
    cab::IngestRecordBin dec{};
    TEST_ASSERT_TRUE(cab::decodeIngestRecord(raw, sizeof(raw), dec));
    TEST_ASSERT_EQUAL_UINT32(17U, dec.bootCount);
    TEST_ASSERT_EQUAL_UINT32(4211U, dec.recSeq);
    TEST_ASSERT_EQUAL_INT16(415, dec.wheels[0].tempDeciC);

    // Corrupt byte -> rejected!
    raw[20] ^= 0x40U;
    TEST_ASSERT_FALSE(cab::decodeIngestRecord(raw, sizeof(raw), dec));

    // JSON formatting & ack parsing
    char json[1024] = {};
    const size_t n = cab::formatIngestBatchJson("CAB_A1B2C3", "3.0.0", &dec, 1U, json, sizeof(json));
    TEST_ASSERT_GREATER_THAN_UINT(80U, n);
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"id\":\"17-4211\""));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"w\":\"T1-L\""));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"c\":41.5"));

    TEST_ASSERT_TRUE(cab::parseIngestAckContainsId("{\"ack\":[\"17-4210\",\"17-4211\"],\"cfg\":3}", "17-4211"));
    TEST_ASSERT_FALSE(cab::parseIngestAckContainsId("{\"ack\":[\"17-4210\"],\"cfg\":3}", "17-4211"));
}

// Regression: five full records did not fit the 2048-byte buffer, so state uploads stopped for good after an LTE gap
void test_cab_full_upload_batch_fits_the_json_buffer(void) {
    cab::IngestRecordBin recs[cab::kIngestBatchMaxRecords]{};
    for (size_t i = 0; i < cab::kIngestBatchMaxRecords; ++i) {
        cab::IngestRecordBin& r = recs[i];
        r.type        = cab::REC_STATE;
        r.bootCount   = 99999U;
        r.recSeq      = 9999990U + static_cast<uint32_t>(i);
        r.utcSec      = 1797585240UL;
        r.latE6       = -49839700;
        r.lonE6       = -124029700;
        r.speedKmhX10 = 1200U;
        r.vbusMv      = 12040U;
        r.alarmId     = 65535U;
        r.reasonCode  = blelr2::REASON_COBBLESTONE_FILTERED;
        std::memcpy(r.tractorAsset, "TR_00001", 8);
        std::memcpy(r.trailerAsset, "TL_00001", 8);
        std::memcpy(r.alarmWheelCode, "P3-R", 4);
        for (uint8_t w = 0; w < 8U; ++w) {
            r.wheels[w].slotMeta  = cab::packSlotMeta(w >= 4U, static_cast<uint8_t>(1U + (w % 4U) / 2U), (w & 1U) != 0U);
            r.wheels[w].tempDeciC = 6500;
            r.wheels[w].vibLevel  = 2U;
            r.wheels[w].sev       = 3U;
            r.wheels[w].flags     = blelr2::WHL_FLAG_TEMP_OPEN;
        }
        cab::finalizeIngestRecord(r);
    }
    static char json[cab::kIngestBatchJsonCap];
    const size_t n = cab::formatIngestBatchJson("CAB_A1B2C3D4E5F", "3.10.10-beta.10", recs,
                                                cab::kIngestBatchMaxRecords, json, sizeof(json));
    TEST_ASSERT_GREATER_THAN_UINT(2048U, n);
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"id\":\"99999-9999994\""));
    TEST_ASSERT_EQUAL_STRING("]}]}", json + n - 4U);
}

// The longest batch that the fields of a record can make at all. If it does not fit, state uploads stop for good.
void test_cab_longest_possible_upload_batch_fits_the_json_buffer(void) {
    cab::IngestRecordBin r{};
    for (unsigned i = 0U; i < 256U; ++i) { // The longest names of all that exist
        const uint8_t code = static_cast<uint8_t>(i);
        if (std::strlen(cab::recordTypeName(code)) > std::strlen(cab::recordTypeName(r.type))) r.type = code;
        if (std::strlen(blelr2::decodeReasonCode(code)) > std::strlen(blelr2::decodeReasonCode(r.reasonCode))) {
            r.reasonCode = code;
        }
    }
    r.bootCount   = UINT32_MAX;
    r.recSeq      = UINT32_MAX;
    r.utcSec      = UINT32_MAX;
    r.latE6       = INT32_MIN;
    r.lonE6       = INT32_MIN;
    r.speedKmhX10 = 2200U;
    r.vbusMv      = UINT16_MAX;
    r.alarmId     = UINT16_MAX;
    r.flags       = cab::REC_FLAG_ALARMS_MUTED;
    r.alarmSev    = UINT8_MAX;
    std::memset(r.tractorAsset, 'W', sizeof(r.tractorAsset));
    std::memset(r.trailerAsset, 'W', sizeof(r.trailerAsset));
    std::memset(r.alarmWheelCode, 'W', sizeof(r.alarmWheelCode));
    for (auto& w : r.wheels) {
        w.slotMeta  = cab::packSlotMeta(true, 4U, true);
        w.tempDeciC = INT16_MIN;
        w.vibLevel  = UINT8_MAX;
        w.sev       = UINT8_MAX;
        w.flags     = blelr2::WHL_FLAG_TEMP_OPEN | blelr2::WHL_FLAG_SILENT;
    }
    cab::IngestRecordBin recs[cab::kIngestBatchMaxRecords];
    for (auto& copy : recs) copy = r;

    static char json[cab::kIngestBatchJsonCap];
    const size_t n = cab::formatIngestBatchJson("CAB_A1B2C3D4E5F", "255.255.255-rc1", recs,
                                                cab::kIngestBatchMaxRecords, json, sizeof(json));
    TEST_ASSERT_GREATER_THAN_UINT(0U, n);
    // Nothing was cut short on the way: every record and every wheel is there up to its last character
    const auto count = [](const char* part) {
        size_t found = 0U;
        for (const char* p = json; (p = std::strstr(p, part)) != nullptr; ++p) ++found;
        return found;
    };
    char head[96];
    std::snprintf(head, sizeof(head), "\"wheel\":\"WWWWWW\",\"reason\":\"%s\",\"wheels\":[{",
                  blelr2::decodeReasonCode(r.reasonCode));
    TEST_ASSERT_EQUAL_UINT(cab::kIngestBatchMaxRecords, count(head));
    TEST_ASSERT_EQUAL_UINT(cab::kIngestBatchMaxRecords, count("],\"muted\":true,\"alarmSev\":255}"));
    TEST_ASSERT_EQUAL_UINT(cab::kIngestBatchMaxRecords * 8U,
                           count("{\"w\":\"P4-R\",\"c\":-3276.8,\"vib\":255,\"sev\":255,\"open\":true,\"silent\":true}"));
    TEST_ASSERT_EQUAL_STRING("}],\"muted\":true,\"alarmSev\":255}]}", json + n - 33U);
}

void test_cab_json_says_how_bad_the_alarm_is(void) {
    cab::IngestRecordBin r{};
    r.alarmId    = 7U;
    r.reasonCode = blelr2::REASON_ML_BEARING_IMPULSE;
    std::snprintf(r.alarmWheelCode, sizeof(r.alarmWheelCode), "T1-R");
    for (auto& w : r.wheels) w.slotMeta = 0xFFU;
    const struct { uint8_t sev, flags; const char* end; } kCases[] = {
        {3U, 0U,                         "\"wheels\":[],\"alarmSev\":3}]}"},
        {2U, cab::REC_FLAG_ALARMS_MUTED, "\"wheels\":[],\"muted\":true,\"alarmSev\":2}]}"},
        {0U, 0U,                         "\"wheels\":[]}]}"}, // Older firmware left a zero here, also with an alarm
        {0U, cab::REC_FLAG_ALARMS_MUTED, "\"wheels\":[],\"muted\":true}]}"},
    };
    for (const auto& c : kCases) {
        r.alarmSev = c.sev;
        r.flags    = c.flags;
        cab::finalizeIngestRecord(r);
        uint8_t raw[sizeof(cab::IngestRecordBin)]; // As it lies in flash
        std::memcpy(raw, &r, sizeof(raw));
        TEST_ASSERT_EQUAL_UINT8(c.sev, raw[123]);
        cab::IngestRecordBin stored{};
        TEST_ASSERT_TRUE(cab::decodeIngestRecord(raw, sizeof(raw), stored));
        char json[512];
        const size_t n = cab::formatIngestBatchJson("CAB_A1B2C3", "3.2.0", &stored, 1U, json, sizeof(json));
        TEST_ASSERT_GREATER_THAN_UINT(std::strlen(c.end), n);
        TEST_ASSERT_EQUAL_STRING(c.end, json + n - std::strlen(c.end));
    }
}

// Regression: the modem task stamps GNSS a few ms after the BLE/UI task took its own nowMs, so the age is negative
void test_cab_gnss_stamped_slightly_later_than_now_is_fresh(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.0.0");
    cab::GnssTelemetry g{};
    g.quality = 2U; g.speedKmhX10 = 750U; g.utcSec = 1797674400UL; g.utcMs = 250U; g.latDeg = 49.84; g.lonDeg = 24.03;
    st.onGnssUpdate(g, 1003U);

    const blelr2::CabPayloadV3 early = st.buildCabPayload(1000U);
    TEST_ASSERT_EQUAL_UINT16(750U, early.speedKmhX10);
    TEST_ASSERT_EQUAL_UINT32(1797674400UL, early.utcSec);
    TEST_ASSERT_EQUAL_UINT16(250U, early.utcMs);

    // Still fresh at 10 s, stale right after
    TEST_ASSERT_EQUAL_UINT16(750U, st.buildCabPayload(11003U).speedKmhX10);
    TEST_ASSERT_EQUAL_UINT16(blelr2::kSpeedUnknown, st.buildCabPayload(11004U).speedKmhX10);
}

void test_cab_quick_knob_turn_moves_the_menu_by_every_click(void) {
    cab::CabState st;
    cab::DemoScript demo;
    demo.applyScenario(cab::DEMO_NORMAL, st, 10000U);
    st.onButtonShort(11000U);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MENU, st.snapshot().screen);
    TEST_ASSERT_EQUAL_UINT8(0U, st.snapshot().menuCursor);

    st.onKnobRotate(3, 11100U);
    TEST_ASSERT_EQUAL_UINT8(3U, st.snapshot().menuCursor);
    st.onKnobRotate(-4, 11200U); // over the top to the last row
    const uint8_t last = st.snapshot().menuCursor;
    TEST_ASSERT_TRUE(last > 3U);
    st.onKnobRotate(1, 11300U);
    TEST_ASSERT_EQUAL_UINT8(0U, st.snapshot().menuCursor);
    st.onKnobRotate(static_cast<int8_t>(-3 * (last + 1)), 11400U); // three full circles back
    TEST_ASSERT_EQUAL_UINT8(0U, st.snapshot().menuCursor);
}

void test_cab_knob_wheel_traversal_skips_the_lift_axle(void) {
    cab::CabState st;
    cab::DemoScript demo;
    demo.applyScenario(cab::DEMO_NORMAL, st, 10000U);

    // Expected traversal order: T1-L, T1-R, T2-L, T2-R, P2-L, P2-R, P3-L, P3-R, then wraps to T1-L
    static constexpr const char* kExpected[9] = {
        "T1-L", "T1-R", "T2-L", "T2-R", "P2-L", "P2-R", "P3-L", "P3-R", "T1-L"
    };
    for (int i = 0; i < 9; ++i) {
        st.onKnobRotate(1, 10000U + static_cast<uint32_t>(i) * 200U);
        const auto snap = st.snapshot();
        TEST_ASSERT_GREATER_OR_EQUAL_INT8(0, snap.selectedWheelIdx);
        TEST_ASSERT_EQUAL_STRING(kExpected[i], snap.wheels[snap.selectedWheelIdx].code);
    }

    // Re-hitch scenario test
    demo.applyScenario(cab::DEMO_REHOOK, st, 200000U);
    auto rehookSnap = st.snapshot();
    TEST_ASSERT_TRUE(rehookSnap.rehookPrompt.active);
    TEST_ASSERT_EQUAL_STRING("TL_050", rehookSnap.rehookPrompt.candidateAsset);
    // Confirm "Так" with knob press -> switches paired trailer to TL_050
    st.onKnobPress(201000U);
    TEST_ASSERT_EQUAL_STRING("TL_050", st.pairing().pairedTrailerAsset());
}

void test_cab_trailer_layout_starts_with_the_lift_axle_and_cycles_in_the_menu(void) {
    // Trailer axle 1 (next to the tractor) lifts and has no sensors: axles 2 and 3 are the default
    cab::CabState st;
    st.init(0xA1B2C3U, 9U, "3.1.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");
    auto snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(3U, snap.trailer.axleTotalCount);
    TEST_ASSERT_EQUAL_UINT8(2U, snap.trailer.axle1Num);
    TEST_ASSERT_EQUAL_UINT8(3U, snap.trailer.axle2Num);
    TEST_ASSERT_EQUAL_UINT8(1U, snap.tractor.axle1Num);
    TEST_ASSERT_EQUAL_UINT8(2U, snap.tractor.axle2Num);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_NO_SENSOR, snap.wheels[8].visual);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_NO_SENSOR, snap.wheels[9].visual);

    // Menu -> service (last row, 3 s hold) -> trailer axles (second row): every press gives the next layout
    st.onButtonShort(1000U);
    st.onKnobRotate(-1, 1100U);
    st.onKnobLongPress3s(4200U);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_SERVICE_MENU, st.snapshot().screen);
    st.onKnobRotate(1, 4300U);
    st.onKnobPress(4400U);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_SVC_AXLES, st.snapshot().screen);
    static constexpr uint8_t kNext[4][3] = {{3U, 1U, 3U}, {3U, 1U, 2U}, {2U, 1U, 2U}, {3U, 2U, 3U}};
    for (int i = 0; i < 4; ++i) {
        st.onKnobPress(5000U + static_cast<uint32_t>(i) * 500U);
        snap = st.snapshot();
        TEST_ASSERT_EQUAL_UINT8(kNext[i][0], snap.trailer.axleTotalCount);
        TEST_ASSERT_EQUAL_UINT8(kNext[i][1], snap.trailer.axle1Num);
        TEST_ASSERT_EQUAL_UINT8(kNext[i][2], snap.trailer.axle2Num);
    }
}

void test_v1_vibration_only_mode_ignores_temperature_and_detects_bearing_fault(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().tempRulesEnabled   = false; // v1 MVP vibration-only mode
    engine.config().baselineMinSamples = 20U;
    engine.config().yellowConfirmMs    = 10000U;
    engine.assignNodeSlot(0xBB0011U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    engine.assignNodeSlot(0xBB0012U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    uint32_t t = 5000;
    // Parked idle floor
    for (int i = 0; i < 6; ++i) {
        t += 1000;
        can2::AxleTelemetry l = singleSensorFrame(0xBB0011U, 130.0f, 0.25f); // Bogus extreme temp!
        can2::AxleTelemetry r = singleSensorFrame(0xBB0012U, 20.0f, 0.25f);  // 110 C delta!
        engine.onAxleTelemetry(l, false, t);
        engine.onAxleTelemetry(r, false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }

    // Driving normally for 25 s with extreme bogus temperature difference -> MUST stay GREEN and learn baseline!
    for (int i = 0; i < 25; ++i) {
        t += 1000;
        can2::AxleTelemetry l = singleSensorFrame(0xBB0011U, 130.0f, 0.65f);
        can2::AxleTelemetry r = singleSensorFrame(0xBB0012U, 20.0f, 0.66f);
        engine.onAxleTelemetry(l, false, t);
        engine.onAxleTelemetry(r, false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
    }
    TEST_ASSERT_TRUE(engine.nodes()[0].baseLeft.ready);

    // Real bearing vibration impulse on RIGHT wheel (while LEFT still has bogus 130 C!)
    // -> MUST detect T1-R purely from vibration/kurtosis/HF!
    bool caughtRight = false;
    for (int i = 0; i < 15; ++i) {
        t += 1000;
        can2::AxleTelemetry l = singleSensorFrame(0xBB0011U, 130.0f, 0.65f);
        can2::AxleTelemetry r = singleSensorFrame(0xBB0012U, 20.0f, 1.35f);
        r.kurtosisLeft = r.kurtosisRight = 7.0f;
        r.hfEnergyLeft = r.hfEnergyRight = 0.86f;
        engine.onAxleTelemetry(l, false, t);
        engine.onAxleTelemetry(r, false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
            TEST_ASSERT_EQUAL_STRING("ML_BEARING_IMPULSE", evt.reason);
            caughtRight = true;
            break;
        }
    }
    TEST_ASSERT_TRUE(caughtRight);
}

void test_e2e_encrypted_v3_pipeline_main_module_to_cab_screen_and_ingest_json(void) {
    uint8_t fleetKey[crypto::kKeyLen] = {};
    uint8_t wrongKey[crypto::kKeyLen] = {};
    TEST_ASSERT_TRUE(crypto::parseHexKey16("4A7C19E2B03F58D16E249A8C7B10F3D5", fleetKey));
    TEST_ASSERT_TRUE(crypto::parseHexKey16("4A7C19E2B03F58D16E249A8C7B10F3D6", wrongKey));

    // 1. Trailer main_module_v2 runs RuleEngine on 3-axle trailer (sensors on axles 1 and 3)
    const uint32_t kTractorId = 0x100001U;
    const uint32_t kTrailerId = 0x200042U;
    rules::RuleEngine trailerRules;
    trailerRules.init();
    trailerRules.setAssetIds("", "TL_042");
    trailerRules.config().vehicleClass    = rules::VEHICLE_TRUCK;
    trailerRules.config().yellowConfirmMs = 10000U;
    trailerRules.config().redConfirmMs    = 5000U;
    const uint32_t ax1Id = (kTrailerId & 0xFFFFFEU) | 0U;
    const uint32_t ax2Id = (kTrailerId & 0xFFFFFEU) | 1U;
    trailerRules.assignNodeSlot(ax1Id, rules::SLOT_TRAILER_A2, rules::SIDE_BOTH);
    trailerRules.assignNodeSlot(ax2Id, rules::SLOT_TRAILER_A3, rules::SIDE_BOTH);

    // 2. Cab screen paired with tractor + trailer, moving at 78.5 km/h with valid 3D GNSS
    cab::CabState cabState;
    cabState.init(0xA1B2C3U, 12U, "3.1.0");
    cabState.setFleetKeyStatus(true, "C0DE");
    cabState.setPairedTractor(kTractorId, "TR_001");
    cabState.setPairedTrailer(kTrailerId, "TL_042");
    cabState.onVbusSample(5.04f, true, 1000U);

    cab::GnssTelemetry gnss{};
    gnss.quality     = 2U;
    gnss.satellites  = 11U;
    gnss.latDeg      = 49.8397;
    gnss.lonDeg      = 24.0297;
    gnss.speedKmhX10 = 785U; // 78.5 km/h
    gnss.utcSec      = 1797674400UL;
    cabState.onGnssUpdate(gnss, 1000U);

    blelr2::ReplayGuardV3 cabRxGuard;
    blelr2::ReplayGuardV3 modRxGuard;
    cab::CabPacketBuilder cabTxBuilder;
    cabTxBuilder.init(0xA1B2C3U, 12U);

    auto buildModuleWire = [&](uint32_t seq, uint16_t alarmId, uint8_t outWire[blelr2::kModuleWireSizeV3]) {
        blelr2::PacketHeaderV3 hdr{};
        hdr.senderId24 = kTrailerId;
        hdr.bootCount  = 7U;
        hdr.seq        = seq;

        blelr2::ModulePayloadV3 body{};
        body.role           = blelr2::ROLE_TRAILER;
        std::snprintf(body.assetId, sizeof(body.assetId), "TL_042");
        body.driverSeverity = static_cast<uint8_t>(trailerRules.indicator().driverSeverity);
        body.alarmId        = alarmId;
        std::snprintf(body.wheelCode, sizeof(body.wheelCode), "%.5s", trailerRules.indicator().wheelCode);
        body.axleTotalCount = 3U;
        body.axle1Num       = 2U;
        body.axle2Num       = 3U;
        body.vinDeciV       = 276U; // 27.6 V
        body.moduleFlags    = blelr2::MOD_FLAG_SD_MOUNTED | blelr2::MOD_FLAG_TRUCK_CLASS;
        body.uptimeSec      = seq * 5U;

        const rules::TrackedAxleNode* nodes = trailerRules.nodes();
        const rules::TrackedAxleNode* a1 = nullptr;
        const rules::TrackedAxleNode* a2 = nullptr;
        for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
            if (!nodes[i].used) continue;
            if (nodes[i].telemetry.nodeId == ax1Id) a1 = &nodes[i];
            if (nodes[i].telemetry.nodeId == ax2Id) a2 = &nodes[i];
        }
        auto packW = [](const rules::TrackedAxleNode* ax, bool right, blelr2::WheelCompactV2& w) {
            if (!ax) return;
            const auto& t = ax->telemetry;
            const float tc  = right ? t.tempRightC : t.tempLeftC;
            const float rms = right ? t.vibRmsRight : t.vibRmsLeft;
            w.tempDeciC  = static_cast<int16_t>(tc * 10.0f);
            w.vibRmsX100 = static_cast<uint16_t>(rms * 100.0f);
            w.kurtX10    = 30U;
            w.hfPct      = 22U;
            w.domFreqHz  = 200U;
            uint8_t wf   = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;
            if ((ax->yellowLatched || ax->redLatched) && (ax->rightIsHotSide == right)) {
                wf |= blelr2::WHL_FLAG_ALARM_HOT;
            }
            w.wheelFlags = wf;
        };
        packW(a1, false, body.wheels[0]);
        packW(a1, true,  body.wheels[1]);
        packW(a2, false, body.wheels[2]);
        packW(a2, true,  body.wheels[3]);
        body.reasonCode = static_cast<uint8_t>(
            blelr2::encodeReasonCode(a2 ? a2->lastReason : "NORMAL"));
        TEST_ASSERT_TRUE(blelr2::sealModulePacketV3(hdr, body, fleetKey, outWire));
    };

    // Phase A: Healthy trailer driving -> sealed ModulePacketV3 -> decrypted on cab_screen_v2
    uint32_t t = 1000U;
    can2::AxleTelemetry healthy2{ax1Id, 42.0f, 43.0f, 1.1f, 1.1f, 3.0f, 3.0f, 2.7f, 2.7f, 200, 200, 3, 1};
    can2::AxleTelemetry healthy3{ax2Id, 44.0f, 45.0f, 1.2f, 1.1f, 3.1f, 3.0f, 2.7f, 2.7f, 210, 200, 3, 1};
    trailerRules.onAxleTelemetry(healthy2, true, t);
    trailerRules.onAxleTelemetry(healthy3, true, t);
    trailerRules.update(t);

    uint8_t modWire1[blelr2::kModuleWireSizeV3] = {};
    buildModuleWire(1U, 0U, modWire1);

    uint8_t advBuf[128] = {};
    const size_t advLen = blelr2::buildExtAdvRaw(modWire1, sizeof(modWire1), advBuf, sizeof(advBuf));
    const uint8_t* mfgPtr = nullptr;
    size_t mfgLen = 0U;
    TEST_ASSERT_TRUE(blelr2::extractExtAdvMfgPayload(advBuf, advLen, mfgPtr, mfgLen));

    blelr2::PacketHeaderV3 rxHdr{};
    blelr2::ModulePayloadV3 rxBody{};
    // Wrong key & bit-flip must reject
    TEST_ASSERT_FALSE(blelr2::openModulePacketV3(mfgPtr, mfgLen, wrongKey, rxHdr, rxBody));
    TEST_ASSERT_TRUE(blelr2::openModulePacketV3(mfgPtr, mfgLen, fleetKey, rxHdr, rxBody));
    TEST_ASSERT_TRUE(cabRxGuard.accept(rxHdr.type, rxHdr.senderId24, rxHdr.bootCount, rxHdr.seq));
    TEST_ASSERT_FALSE(cabRxGuard.accept(rxHdr.type, rxHdr.senderId24, rxHdr.bootCount, rxHdr.seq)); // Replay!

    cabState.onModulePacket(rxHdr, rxBody, -66, t);
    blelr2::PacketHeaderV3 tractorHdr{}; // The first record waits for the tractor module too
    tractorHdr.senderId24 = kTractorId;
    cabState.onModulePacket(tractorHdr, blelr2::ModulePayloadV3{}, -60, t);
    cabState.update(t);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, cabState.snapshot().highestSeverity);

    // Drain initial periodic state record
    cab::IngestRecordBin initRec{};
    TEST_ASSERT_TRUE(cabState.popPendingRecord(initRec));
    TEST_ASSERT_EQUAL_UINT8(cab::REC_STATE, initRec.type);
    TEST_ASSERT_EQUAL_UINT8(3U, initRec.fwMajor);
    TEST_ASSERT_EQUAL_UINT8(1U, initRec.fwMinor);
    TEST_ASSERT_EQUAL_UINT8(0U, initRec.fwPatch);

    // Phase B: Brake caliper locks on P3-L (104.5 C) -> RuleEngine reaches SEV_RED
    bool redTriggered = false;
    for (int i = 0; i < 6; ++i) {
        t += 1000U;
        can2::AxleTelemetry hot3{ax2Id, 104.5f, 45.2f, 7.2f, 1.1f, 21.0f, 3.1f, 3.1f, 2.7f, 1100, 210, 3, static_cast<uint8_t>(i + 2)};
        trailerRules.onAxleTelemetry(healthy2, true, t);
        trailerRules.onAxleTelemetry(hot3, true, t);
        auto evt = trailerRules.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            redTriggered = true;
            TEST_ASSERT_EQUAL_STRING("P3-L", evt.wheelCode);
        }
    }
    TEST_ASSERT_TRUE(redTriggered);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, trailerRules.indicator().driverSeverity);

    // Seal & transmit RED ModulePacketV3 -> open on cab_screen_v2
    uint8_t modWire2[blelr2::kModuleWireSizeV3] = {};
    buildModuleWire(2U, 42U, modWire2);
    TEST_ASSERT_TRUE(blelr2::openModulePacketV3(modWire2, sizeof(modWire2), fleetKey, rxHdr, rxBody));
    TEST_ASSERT_TRUE(cabRxGuard.accept(rxHdr.type, rxHdr.senderId24, rxHdr.bootCount, rxHdr.seq));

    cabState.onGnssUpdate(gnss, t);
    cabState.onModulePacket(rxHdr, rxBody, -68, t);
    TEST_ASSERT_TRUE(cabState.consumeImmediateCabTxRequest());
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, cabState.snapshot().screen);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, cabState.snapshot().buzzerPattern);

    // Verify REC_ALARM carries LIVE hot 104.5 C & canonical Spec 9.3 sev=3 on P3-L (NOT stale pre-alarm temp!)
    cab::IngestRecordBin alarmRec{};
    TEST_ASSERT_TRUE(cabState.popPendingRecord(alarmRec));
    TEST_ASSERT_EQUAL_UINT8(cab::REC_ALARM, alarmRec.type);
    TEST_ASSERT_EQUAL_UINT16(42U, alarmRec.alarmId);
    TEST_ASSERT_EQUAL_STRING("P3-L", alarmRec.alarmWheelCode);

    char batchJson[1536] = {};
    const size_t jLen = cab::formatIngestBatchJson("CAB_A1B2C3", "3.1.0", &alarmRec, 1U, batchJson, sizeof(batchJson));
    TEST_ASSERT_GREATER_THAN_UINT(120U, jLen);
    TEST_ASSERT_NOT_NULL(std::strstr(batchJson, "\"type\":\"alarm\""));
    TEST_ASSERT_NOT_NULL(std::strstr(batchJson, "\"alarmId\":42"));
    TEST_ASSERT_NOT_NULL(std::strstr(batchJson, "\"wheel\":\"P3-L\""));
    TEST_ASSERT_NOT_NULL(std::strstr(batchJson, "\"reason\":\"TEMP_CRITICAL_BRAKE\""));
    TEST_ASSERT_NOT_NULL(std::strstr(batchJson, "\"w\":\"P3-L\",\"c\":104.5,\"vib\":2,\"sev\":3"));
    TEST_ASSERT_NOT_NULL(std::strstr(batchJson, "\"w\":\"P3-R\",\"c\":45.2,\"vib\":0,\"sev\":0"));

    // Phase C: Cab broadcasts signed+encrypted CabPacketV3 (UTC + speed + ACK=42) back to trailer module
    const blelr2::CabPayloadV3 cabPayload = cabState.buildCabPayload(t);
    uint8_t cabWire[blelr2::kCabWireSizeV3] = {};
    TEST_ASSERT_TRUE(cabTxBuilder.buildAndSeal(cabPayload, fleetKey, cabWire));

    blelr2::PacketHeaderV3 rxCabHdr{};
    blelr2::CabPayloadV3 rxCabBody{};
    TEST_ASSERT_TRUE(blelr2::openCabPacketV3(cabWire, sizeof(cabWire), fleetKey, rxCabHdr, rxCabBody));
    TEST_ASSERT_TRUE(modRxGuard.accept(rxCabHdr.type, rxCabHdr.senderId24, rxCabHdr.bootCount, rxCabHdr.seq));
    TEST_ASSERT_EQUAL_UINT32(1797674400UL, rxCabBody.utcSec);
    TEST_ASSERT_EQUAL_UINT16(785U, rxCabBody.speedKmhX10);
    TEST_ASSERT_EQUAL_UINT32(kTrailerId, rxCabBody.trailerId24);
    TEST_ASSERT_EQUAL_UINT16(42U, rxCabBody.ackTrailerAlarmId);

    // Tampered CabPacketV3 ciphertext rejected
    cabWire[24] ^= 0x80U;
    TEST_ASSERT_FALSE(blelr2::openCabPacketV3(cabWire, sizeof(cabWire), fleetKey, rxCabHdr, rxCabBody));
}

void test_cab_unbound_foreign_alarm_isolated_and_deduped(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 4U, "3.1.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");

    // Neighboring truck's unbound trailer (0x200099) broadcasts RED alarmId=5 three times at 1 Hz
    blelr2::PacketHeaderV3 hdrForeign{};
    hdrForeign.senderId24 = 0x200099U;
    hdrForeign.bootCount  = 1U;
    blelr2::ModulePayloadV3 bodyForeign{};
    bodyForeign.role           = blelr2::ROLE_TRAILER;
    std::snprintf(bodyForeign.assetId, sizeof(bodyForeign.assetId), "TL_099");
    bodyForeign.driverSeverity = rules::SEV_RED;
    bodyForeign.alarmId        = 5U;
    bodyForeign.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(bodyForeign.wheelCode, sizeof(bodyForeign.wheelCode), "P2-L");

    // Two concurrent neighboring trucks (0x200099 and 0x200098) alternating 1 Hz alarms
    // must each be forwarded once (multi-slot dedupe prevents alternating flood!)
    blelr2::PacketHeaderV3 hdrForeign2{};
    hdrForeign2.senderId24 = 0x200098U;
    hdrForeign2.bootCount  = 1U;
    blelr2::ModulePayloadV3 bodyForeign2 = bodyForeign;
    std::snprintf(bodyForeign2.assetId, sizeof(bodyForeign2.assetId), "TL_098");
    bodyForeign2.alarmId = 9U;

    for (uint32_t i = 0; i < 3U; ++i) {
        hdrForeign.seq  = i + 1U;
        hdrForeign2.seq = i + 1U;
        st.onModulePacket(hdrForeign, bodyForeign, -75, 1000U + i * 1000U);
        st.onModulePacket(hdrForeign2, bodyForeign2, -78, 1200U + i * 1000U);
    }

    // Driver screen & buzzer must stay 100% calm!
    const auto snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, snap.screen);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, snap.highestSeverity);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, snap.buzzerPattern);

    // Exactly TWO unbound alarm records queued (1 per foreign truck, not 6!)
    int unboundCount = 0;
    cab::IngestRecordBin rec{};
    while (st.popPendingRecord(rec)) {
        if (rec.type == cab::REC_ALARM && (rec.flags & cab::REC_FLAG_UNBOUND)) {
            ++unboundCount;
            TEST_ASSERT_EQUAL_STRING("P2-L", rec.alarmWheelCode);
        }
    }
    TEST_ASSERT_EQUAL_INT(2, unboundCount);

    // New foreign alarmId=6 IS forwarded once
    hdrForeign.seq = 4U;
    bodyForeign.alarmId = 6U;
    st.onModulePacket(hdrForeign, bodyForeign, -75, 5000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(rec));
    TEST_ASSERT_EQUAL_UINT16(6U, rec.alarmId);
    TEST_ASSERT_TRUE((rec.flags & cab::REC_FLAG_UNBOUND) != 0U);
}

void test_cab_canonical_wheel_sev_and_sensor_open_encoding(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 9U, "3.1.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");

    // Tractor never heard -> WHL_NO_DATA (must be omitted from wheels[] in ingest record!)
    // Trailer heard with P2-L OK, P2-R SENSOR_OPEN, P3-L WARN (YELLOW), P3-R OK
    blelr2::PacketHeaderV3 hdrTl{};
    hdrTl.senderId24 = 0x200042U;
    hdrTl.bootCount  = 1U;
    hdrTl.seq        = 1U;
    blelr2::ModulePayloadV3 bodyTl{};
    bodyTl.role           = blelr2::ROLE_TRAILER;
    std::snprintf(bodyTl.assetId, sizeof(bodyTl.assetId), "TL_042");
    bodyTl.axleTotalCount = 3U;
    bodyTl.axle1Num       = 2U;
    bodyTl.axle2Num       = 3U;
    bodyTl.driverSeverity = rules::SEV_YELLOW;
    bodyTl.alarmId        = 11U;
    bodyTl.reasonCode     = blelr2::REASON_TEMP_DELTA_HIGH;
    std::snprintf(bodyTl.wheelCode, sizeof(bodyTl.wheelCode), "P3-L");
    bodyTl.wheels[0] = {420, 90, 30, 15, 180, blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING};
    bodyTl.wheels[1] = {250, 95, 30, 15, 180, blelr2::WHL_FLAG_TEMP_OPEN | blelr2::WHL_FLAG_MOVING};
    bodyTl.wheels[2] = {745, 380, 58, 52, 920, blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING | blelr2::WHL_FLAG_ALARM_HOT};
    bodyTl.wheels[3] = {445, 100, 30, 16, 190, blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING};

    st.onModulePacket(hdrTl, bodyTl, -70, 2000U);
    cab::IngestRecordBin rec{};
    TEST_ASSERT_TRUE(st.popPendingRecord(rec));
    TEST_ASSERT_EQUAL_UINT8(cab::REC_ALARM, rec.type);

    // Exactly 4 sensed trailer wheels present (unheard tractor wheels omitted cleanly!)
    int count = 0;
    for (int i = 0; i < 8; ++i) {
        if (rec.wheels[i].slotMeta == 0xFFU) continue;
        ++count;
        char code[8] = {};
        cab::formatSlotMetaCode(rec.wheels[i].slotMeta, code);
        if (std::strcmp(code, "P2-L") == 0) {
            TEST_ASSERT_EQUAL_UINT8(0U, rec.wheels[i].sev); // Canonical GREEN = 0
        } else if (std::strcmp(code, "P2-R") == 0) {
            TEST_ASSERT_EQUAL_UINT8(2U, rec.wheels[i].sev); // Open sensor -> canonical WARN = 2
            TEST_ASSERT_EQUAL_INT16(0, rec.wheels[i].tempDeciC); // No bogus 25.0 C dummy leaked
            TEST_ASSERT_TRUE((rec.wheels[i].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U);
        } else if (std::strcmp(code, "P3-L") == 0) {
            TEST_ASSERT_EQUAL_UINT8(2U, rec.wheels[i].sev); // Canonical YELLOW = 2
            TEST_ASSERT_EQUAL_INT16(745, rec.wheels[i].tempDeciC);
        } else if (std::strcmp(code, "P3-R") == 0) {
            TEST_ASSERT_EQUAL_UINT8(0U, rec.wheels[i].sev); // Canonical GREEN = 0
        }
    }
    TEST_ASSERT_EQUAL_INT(4, count);

    // Advance 20 s without packets -> STALE -> canonical sev = 1 on periodic state record
    st.update(65000U); // Triggers 60 s state record while still STALE (age = 63 s < 120 s LOST)
    TEST_ASSERT_TRUE(st.popPendingRecord(rec));
    TEST_ASSERT_EQUAL_UINT8(cab::REC_STATE, rec.type);
    TEST_ASSERT_EQUAL_UINT8(1U, rec.wheels[0].sev); // Canonical STALE = 1
}

void test_ota_offer_parser_semver_url_resolver_and_safety_gates(void) {
    const char* validResp =
        "{\"ack\":[\"17-4211\"],\"cfg\":2,\"fw\":{\"ver\":\"3.2.0\","
        "\"url\":\"https://api.techbit.ua/api/ota/download/3.2.0\","
        "\"sha256\":\"0123456789ABCDEF0123456789abcdef0123456789abcdef0123456789abcdef\","
        "\"size\":918432}}";
    cab::OtaOffer offer{};
    TEST_ASSERT_TRUE(cab::parseIngestOtaOffer(validResp, offer));
    TEST_ASSERT_TRUE(offer.valid);
    TEST_ASSERT_EQUAL_STRING("3.2.0", offer.ver);
    TEST_ASSERT_EQUAL_STRING("https://api.techbit.ua/api/ota/download/3.2.0", offer.url);
    TEST_ASSERT_EQUAL_UINT32(918432U, offer.sizeBytes);
    TEST_ASSERT_EQUAL_STRING("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef", offer.sha256Hex);

    // Null, undersized (< 64 KB), oversized (> 3 MB), trailing-garbage, & malformed offers rejected
    cab::OtaOffer bad{};
    TEST_ASSERT_FALSE(cab::parseIngestOtaOffer("{\"ack\":[\"1-1\"],\"cfg\":1,\"fw\":null}", bad));
    TEST_ASSERT_FALSE(cab::parseIngestOtaOffer(
        "{\"fw\":{\"ver\":\"3.2.0\",\"url\":\"/api/ota/download/3.2.0\",\"sha256\":\"short\",\"size\":900000}}", bad));
    TEST_ASSERT_FALSE(cab::parseIngestOtaOffer(
        "{\"fw\":{\"ver\":\"3.2.0\",\"url\":\"/api/ota/download/3.2.0\","
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\",\"size\":1024}}", bad));
    TEST_ASSERT_FALSE(cab::parseIngestOtaOffer(
        "{\"fw\":{\"ver\":\"3.2.0\",\"url\":\"/api/ota/download/3.2.0\","
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\",\"size\":918432abc}}", bad));
    TEST_ASSERT_FALSE(cab::parseIngestOtaOffer(
        "{\"fw\":{\"ver\":\"3.2.0\",\"url\":\"/api/ota/download/3.2.0\","
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\",\"size\":4000000}}", bad));
    TEST_ASSERT_FALSE(cab::parseIngestOtaOffer(
        "{\"fw\":{\"ver\":\"3.2.0\",\"url\":\"https://api.techbit.ua/bad url\","
        "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\",\"size\":900000}}", bad));

    // Semver checks
    TEST_ASSERT_TRUE(cab::isNewerSemver("3.1.0", "3.2.0"));
    TEST_ASSERT_TRUE(cab::isNewerSemver("3.9.0", "3.10.0"));
    TEST_ASSERT_TRUE(cab::isNewerSemver("v3.1.0", "3.1.1"));
    TEST_ASSERT_FALSE(cab::isNewerSemver("3.1.0", "3.1.0"));
    TEST_ASSERT_FALSE(cab::isNewerSemver("3.2.0", "3.1.9"));

    // URL resolution, HTTPS downgrade block, same-origin enforcement, and direct control-char rejection
    char resolved[256] = {};
    TEST_ASSERT_TRUE(cab::resolveOtaUrl(
        "https://api.techbit.ua/api/ingest", "/api/ota/download/3.2.0", resolved, sizeof(resolved)));
    TEST_ASSERT_EQUAL_STRING("https://api.techbit.ua/api/ota/download/3.2.0", resolved);
    TEST_ASSERT_TRUE(cab::resolveOtaUrl(
        "https://api.techbit.ua/api/ingest", "https://api.techbit.ua/api/ota/download/3.2.0", resolved, sizeof(resolved)));
    TEST_ASSERT_FALSE(cab::resolveOtaUrl(
        "https://api.techbit.ua/api/ingest", "https://evil.example/api/ota/download/3.2.0", resolved, sizeof(resolved)));
    TEST_ASSERT_FALSE(cab::resolveOtaUrl(
        "https://api.techbit.ua/api/ingest", "http://api.techbit.ua/api/ota/download/3.2.0", resolved, sizeof(resolved)));
    TEST_ASSERT_FALSE(cab::resolveOtaUrl(
        "https://api.techbit.ua/api/ingest", "/api/ota/download/3.2.0\r\nX-Inject: 1", resolved, sizeof(resolved)));
    TEST_ASSERT_FALSE(cab::resolveOtaUrl( // Firmware never travels over plain HTTP, not even on a test bench
        "http://127.0.0.1:8787/api/ingest", "/api/ota/download/3.2.0", resolved, sizeof(resolved)));

    // Safety gates: MUST block when GNSS has NO fix and parkedScreenOff is false (e.g. tunnel / cold boot on highway!)
    cab::CabSnapshot snap{};
    snap.demoMode             = false;
    snap.highestSeverity      = rules::SEV_GREEN;
    snap.vbusVolts            = 5.02f;
    snap.lowVbusWarn          = false;
    snap.modemOffLowVbus      = false;
    snap.gnss.quality         = 0U;
    snap.gnss.speedKmhX10     = blelr2::kSpeedUnknown;
    snap.effectiveSpeedKmhX10 = 0U;
    snap.parkedScreenOff      = false;
    TEST_ASSERT_FALSE(cab::canStartOtaNow(snap, "3.1.0", offer));

    // Indoor workshop (>5 min still -> parkedScreenOff=true, wheels not moving) -> ALLOWED even without GNSS!
    snap.parkedScreenOff = true;
    TEST_ASSERT_TRUE(cab::canStartOtaNow(snap, "3.1.0", offer));
    snap.parkedScreenOff = false;

    // Live GNSS fix + stopped (< 3 km/h) + calm + healthy VBUS -> ALLOWED
    snap.gnss.quality     = 2U;
    snap.gnss.speedKmhX10 = 0U;
    TEST_ASSERT_TRUE(cab::canStartOtaNow(snap, "3.1.0", offer));

    // Blocked when moving by GNSS
    snap.gnss.speedKmhX10 = 450U; // 45 km/h
    TEST_ASSERT_FALSE(cab::canStartOtaNow(snap, "3.1.0", offer));

    // Blocked when wheel reports moving even if GNSS speed is 0
    snap.gnss.speedKmhX10     = 0U;
    snap.wheels[0].exists     = true;
    snap.wheels[0].hasSensor  = true;
    snap.wheels[0].moving     = true;
    TEST_ASSERT_FALSE(cab::canStartOtaNow(snap, "3.1.0", offer));
    snap.wheels[0].moving     = false;

    // Blocked during YELLOW/RED alarm even while parked
    snap.highestSeverity = rules::SEV_YELLOW;
    TEST_ASSERT_FALSE(cab::canStartOtaNow(snap, "3.1.0", offer));
    snap.highestSeverity = rules::SEV_GREEN;

    // Blocked on sagging VBUS or demo mode or same version
    snap.vbusVolts = 4.55f;
    TEST_ASSERT_FALSE(cab::canStartOtaNow(snap, "3.1.0", offer));
    snap.vbusVolts = 5.02f;
    snap.demoMode  = true;
    TEST_ASSERT_FALSE(cab::canStartOtaNow(snap, "3.1.0", offer));
    snap.demoMode  = false;
    TEST_ASSERT_FALSE(cab::canStartOtaNow(snap, "3.2.0", offer));
}

void test_rule_engine_silent_pilot_mode_records_events_while_keeping_cab_green(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.setAssetIds("TR_001", "TL_042");
    engine.assignNodeSlot(0x110011U, rules::SLOT_TRACTOR_A1);
    engine.assignNodeSlot(0x998877U, rules::SLOT_TRAILER_A2);

    TEST_ASSERT_TRUE(rules::applyJsonConfigUpdate(
        "{\"silent_pilot_mode\":true,\"yellow_confirm_sec\":10}", engine.config()));
    TEST_ASSERT_TRUE(engine.config().silentPilotMode);

    uint32_t t = 5000U;
    bool recordedYellow = false;
    bool recordedRed    = false;

    // Sustained overheat -> Black Box / SD MUST receive YELLOW and RED events,
    // while driver cabin indicator stays strictly calm GREEN with buzzer OFF!
    for (int i = 0; i < 14; ++i) {
        t += 1000U;
        can2::AxleTelemetry tr{0x110011U, 34.0f, 34.0f, 1.0f, 1.0f, 3.0f, 3.0f, 2.6f, 2.6f, 240, 240, 3, 0};
        can2::AxleTelemetry p2{0x998877U, 58.0f, 34.0f, 3.1f, 1.0f, 9.0f, 3.0f, 2.9f, 2.7f, 1100, 240, 3, 0};
        engine.onAxleTelemetry(tr, false, t);
        engine.onAxleTelemetry(p2, true, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            recordedYellow = true;
            TEST_ASSERT_EQUAL_STRING("P2-L", evt.wheelCode);
        }
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
        TEST_ASSERT_FALSE(engine.indicator().buzzerOn);
        TEST_ASSERT_EQUAL_STRING("OK", engine.indicator().wheelCode);
    }
    TEST_ASSERT_TRUE(recordedYellow);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, engine.indicator().detectedSeverity);
    TEST_ASSERT_EQUAL_STRING("P2-L", engine.indicator().detectedWheelCode);

    for (int i = 0; i < 7; ++i) {
        t += 1000U;
        can2::AxleTelemetry p2{0x998877U, 105.0f, 34.0f, 6.5f, 1.0f, 18.0f, 3.0f, 3.0f, 2.7f, 1200, 240, 3, 0};
        engine.onAxleTelemetry(p2, true, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            recordedRed = true;
            TEST_ASSERT_EQUAL_STRING("P2-L", evt.wheelCode);
            TEST_ASSERT_EQUAL_STRING("TEMP_CRITICAL_BRAKE", evt.reason);
        }
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);
        TEST_ASSERT_FALSE(engine.indicator().buzzerOn);
    }
    TEST_ASSERT_TRUE(recordedRed);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, engine.indicator().detectedSeverity);
    TEST_ASSERT_EQUAL_STRING("P2-L", engine.indicator().detectedWheelCode);
}

void test_s3_link_health_seq_loss_uptime_resync_and_offline_seconds(void) {
    health::NodeLinkDiag d{};
    health::resetNodeDiag(d, 0x9FA080U);

    // Normal 1 Hz cadence + monotonic heartbeat
    health::noteHeartbeatUptime(d, 10U, 1000U);
    health::noteTelemetrySeq(d, 10U, 1000U);
    health::noteTelemetrySeq(d, 11U, 2000U);
    health::noteHeartbeatUptime(d, 12U, 3000U);
    TEST_ASSERT_EQUAL_UINT32(0U, d.lostTelemetry);
    TEST_ASSERT_EQUAL_UINT32(0U, d.resyncs);

    // Drop 2 telemetry frames across 3 seconds -> lostTelemetry += 2, no resync
    health::noteTelemetrySeq(d, 14U, 5000U);
    TEST_ASSERT_EQUAL_UINT32(2U, d.lostTelemetry);
    TEST_ASSERT_EQUAL_UINT32(0U, d.resyncs);

    // Case 1: reboot detected by telemetry seq first, then heartbeat uptime rollback 2s later -> count ONCE
    health::noteHeartbeatUptime(d, 60U, 50000U);
    health::noteTelemetrySeq(d, 50U, 50000U);
    health::noteTelemetrySeq(d, 1U, 52000U); // seq jump > elapsed -> resync #1
    TEST_ASSERT_EQUAL_UINT32(1U, d.resyncs);
    health::noteHeartbeatUptime(d, 2U, 54000U); // same reboot seen on heartbeat -> deduped
    TEST_ASSERT_EQUAL_UINT32(1U, d.resyncs);

    // Normal progression clears dedup state
    health::noteHeartbeatUptime(d, 30U, 82000U);
    health::noteTelemetrySeq(d, 30U, 82000U);

    // Case 2: reboot detected by heartbeat uptime rollback first, then telemetry seq jump 1s later -> count ONCE
    health::noteHeartbeatUptime(d, 1U, 85000U); // uptime dropped 30 -> 1 -> resync #2
    TEST_ASSERT_EQUAL_UINT32(2U, d.resyncs);
    health::noteTelemetrySeq(d, 2U, 86000U); // seq jumped 30 -> 2 -> deduped
    TEST_ASSERT_EQUAL_UINT32(2U, d.resyncs);

    // Case 2b: heartbeat-first reboot where first post-reboot seq has small gap <= elapsedS + 1 (250 -> 1 over 6s)
    // Must re-anchor cleanly with ZERO false lostTelemetry, ZERO double resync, and clear uptimeResyncPending
    health::NodeLinkDiag hbFirst{};
    health::resetNodeDiag(hbFirst, 0x778899U);
    health::noteHeartbeatUptime(hbFirst, 70U, 200000U);
    health::noteTelemetrySeq(hbFirst, 250U, 200000U);
    health::noteHeartbeatUptime(hbFirst, 1U, 205000U); // reboot detected by heartbeat first -> resync #1
    TEST_ASSERT_EQUAL_UINT32(1U, hbFirst.resyncs);
    TEST_ASSERT_TRUE(hbFirst.uptimeResyncPending);
    health::noteTelemetrySeq(hbFirst, 1U, 206000U); // uint8 gap = 6 <= elapsed(6)+1 -> must NOT add lostTelemetry!
    TEST_ASSERT_EQUAL_UINT32(0U, hbFirst.lostTelemetry);
    TEST_ASSERT_EQUAL_UINT32(1U, hbFirst.resyncs);
    TEST_ASSERT_FALSE(hbFirst.uptimeResyncPending);

    // Case 3: reboot where seq happens to continue seamlessly, only heartbeat uptime drops -> resync #3
    health::noteHeartbeatUptime(d, 40U, 125000U);
    health::noteTelemetrySeq(d, 40U, 125000U);
    health::noteTelemetrySeq(d, 41U, 126000U);
    health::noteHeartbeatUptime(d, 1U, 127000U);
    TEST_ASSERT_EQUAL_UINT32(3U, d.resyncs);

    // Case 4: uint8 seq wraparound 255 -> 0 (normal) and 254 -> 1 across 3s (2 lost)
    health::NodeLinkDiag wrap{};
    health::resetNodeDiag(wrap, 0x112233U);
    health::noteTelemetrySeq(wrap, 255U, 1000U);
    health::noteTelemetrySeq(wrap, 0U, 2000U);
    TEST_ASSERT_EQUAL_UINT32(0U, wrap.lostTelemetry);
    TEST_ASSERT_EQUAL_UINT32(0U, wrap.resyncs);

    health::NodeLinkDiag wrapLoss{};
    health::resetNodeDiag(wrapLoss, 0x112234U);
    health::noteTelemetrySeq(wrapLoss, 254U, 300000U);
    health::noteTelemetrySeq(wrapLoss, 1U, 303000U);
    TEST_ASSERT_EQUAL_UINT32(2U, wrapLoss.lostTelemetry);
    TEST_ASSERT_EQUAL_UINT32(0U, wrapLoss.resyncs);

    // Offline second accumulation
    health::tickNodeOffline(d, true, 1U);
    TEST_ASSERT_EQUAL_UINT32(0U, d.offlineSec);
    health::tickNodeOffline(d, false, 1U);
    health::tickNodeOffline(d, false, 3U);
    TEST_ASSERT_EQUAL_UINT32(4U, d.offlineSec);

    // Unused slot (nodeId == 0) never accumulates offline seconds
    health::NodeLinkDiag empty{};
    health::tickNodeOffline(empty, false, 5U);
    TEST_ASSERT_EQUAL_UINT32(0U, empty.offlineSec);
}

void test_s3_health_json_serialization_full_12_nodes_and_buffer_safety(void) {
    health::NodeLinkDiag diags[kMaxTrackedNodes] = {};
    for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
        health::resetNodeDiag(diags[i], 0xA1B200U + i);
        diags[i].rxFrames      = 0xFFFFFFFFU - i;
        diags[i].lostTelemetry = 4000000000U + i;
        diags[i].resyncs       = 1000000000U + i;
        diags[i].offlineSec    = 2000000000U + i;
    }

    health::BusHealthSnapshot bus{};
    bus.canRx        = 4294967295U;
    bus.canDropped   = 3U;
    bus.canBusOff    = 1U;
    bus.canRxMissed  = 2U;
    bus.canRxOverrun = 0U;
    bus.maxLoopMs    = 17U;
    bus.freeHeap     = 204800U;
    bus.sdMounted    = true;

    // Worst-case realistic 2900-byte prefix + 12 max-uint32 health nodes inside 4608-byte buffer
    char buf[4608] = {};
    size_t pos = static_cast<size_t>(std::snprintf(buf, sizeof(buf), "{\"type\":\"techbit_s3_master\",\"pad\":\""));
    std::memset(buf + pos, 'x', 2860U);
    pos += 2860U;
    buf[pos++] = '"';
    buf[pos]   = '\0';

    const size_t after = health::appendHealthJson(buf, sizeof(buf) - 1U, pos, bus, diags, kMaxTrackedNodes);
    std::snprintf(buf + after, sizeof(buf) - after, "}");

    TEST_ASSERT_TRUE(after > pos);
    TEST_ASSERT_TRUE(after < sizeof(buf) - 1U);
    TEST_ASSERT_NOT_NULL(std::strstr(buf, "\"health\":{\"can\":{\"rx\":4294967295,\"dropped\":3,\"busOff\":1,\"rxMissed\":2,\"rxOverrun\":0}"));
    TEST_ASSERT_NOT_NULL(std::strstr(buf, "\"maxLoopMs\":17,\"freeHeap\":204800,\"sd\":\"OK\",\"nodes\":{"));
    TEST_ASSERT_NOT_NULL(std::strstr(buf, "\"C3_A1B200\":"));
    TEST_ASSERT_NOT_NULL(std::strstr(buf, "\"C3_A1B20B\":"));
    int depth = 0;
    for (const char* p = buf; *p; ++p) {
        if (*p == '{') ++depth;
        else if (*p == '}') --depth;
    }
    TEST_ASSERT_EQUAL_INT(0, depth);

    // Mid-loop truncation: buffer fits header + ~2 nodes, stops cleanly with balanced braces
    char mid[420] = "{\"ok\":true";
    const size_t midStart = std::strlen(mid);
    const size_t midEnd   = health::appendHealthJson(mid, sizeof(mid) - 1U, midStart, bus, diags, kMaxTrackedNodes);
    std::snprintf(mid + midEnd, sizeof(mid) - midEnd, "}");
    TEST_ASSERT_TRUE(midEnd > midStart);
    TEST_ASSERT_NOT_NULL(std::strstr(mid, "\"C3_A1B200\":"));
    TEST_ASSERT_NULL(std::strstr(mid, "\"C3_A1B20B\":"));
    int midDepth = 0;
    for (const char* p = mid; *p; ++p) {
        if (*p == '{') ++midDepth;
        else if (*p == '}') --midDepth;
    }
    TEST_ASSERT_EQUAL_INT(0, midDepth);

    // Small buffer (< 220 bytes remaining): omits health cleanly rather than emitting broken JSON
    char tiny[128] = "{\"ok\":true";
    const size_t tinyStart = std::strlen(tiny);
    const size_t tinyEnd   = health::appendHealthJson(tiny, sizeof(tiny) - 1U, tinyStart, bus, diags, kMaxTrackedNodes);
    TEST_ASSERT_EQUAL_UINT32(tinyStart, tinyEnd);
    std::snprintf(tiny + tinyEnd, sizeof(tiny) - tinyEnd, "}");
    TEST_ASSERT_EQUAL_STRING("{\"ok\":true}", tiny);
}

// ---- Pre-road-test safety regressions (items 2-7) ----

// ---- Alarm rules on a two-axle module: the wheels are compared, heat alone is not a fault ----
constexpr int kCoolDownSec = static_cast<int>(kAlarmClearMs / 1000U) + 8; // An alarm goes out only after this much calm

struct RoadWheel {
    float tempC;
    float rms;
    float kurt = 3.0f;
    float hf   = 0.62f;
};

struct TwoAxleTrip {
    rules::RuleEngine e;
    uint32_t t    = 1000U;
    int      reds = 0;    // How many times STOP came on
    int      yellows = 0;
    int      prev = 0;

    TwoAxleTrip() {
        e.init();
        e.config().vehicleClass = rules::VEHICLE_TRUCK;
        e.assignNodeSlot(0x770010U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
        e.assignNodeSlot(0x770011U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);
    }
    static can2::AxleTelemetry frame(uint32_t id, const RoadWheel& l, const RoadWheel& r, uint8_t flags) {
        can2::AxleTelemetry f{};
        f.nodeId = id;
        f.tempLeftC = l.tempC;          f.tempRightC = r.tempC;
        f.vibRmsLeft = l.rms;           f.vibRmsRight = r.rms;
        f.vibPeakLeft = l.rms * 4.0f;   f.vibPeakRight = r.rms * 4.0f;
        f.crestLeft = 4.0f;             f.crestRight = 4.0f;
        f.kurtosisLeft = l.kurt;        f.kurtosisRight = r.kurt;
        f.hfEnergyLeft = l.hf;          f.hfEnergyRight = r.hf;
        f.statusFlags = flags;
        return f;
    }
    void sec(const RoadWheel& a1l, const RoadWheel& a1r, const RoadWheel& a2l, const RoadWheel& a2r,
             uint8_t flags1 = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK) {
        t += 1000U;
        e.onAxleTelemetry(frame(0x770010U, a1l, a1r, flags1), false, t);
        e.onAxleTelemetry(frame(0x770011U, a2l, a2r, can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK), false, t);
        e.update(t);
        const int sev = e.indicator().driverSeverity;
        if (sev == rules::SEV_RED && prev != rules::SEV_RED) ++reds;
        if (sev == rules::SEV_YELLOW && prev < rules::SEV_YELLOW) ++yellows;
        prev = sev;
    }
};

void test_rules_long_descent_heats_all_wheels_without_false_stop(void) {
    // All four wheels climb evenly to 112 C, with the usual spread between brakes, and cool down again
    TwoAxleTrip trip;
    for (int i = 0; i < 1500; ++i) {
        const float up = std::min(1.0f, static_cast<float>(i) / 600.0f);
        const float down = std::max(0.0f, static_cast<float>(i - 900) / 600.0f);
        const float heat = 90.0f * (up - down * 0.7f);
        trip.sec({22 + heat, 1.4f}, {20 + heat * 0.9f, 1.4f}, {20 + heat * 0.85f, 1.4f}, {21 + heat * 0.8f, 1.4f});
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, trip.e.indicator().driverSeverity);
    }

    // Too hot for a bearing is still an alarm, even when it is even
    TwoAxleTrip hot;
    for (int i = 0; i < 70; ++i) hot.sec({125, 1.4f}, {123, 1.4f}, {121, 1.4f}, {122, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, hot.e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("ALL_WHEELS_HOT", hot.e.nodes()[0].lastReason);
    // A thermocouple that opens now does not turn an even heat into STOP
    for (int i = 0; i < 30; ++i) {
        hot.sec({25, 1.4f}, {123, 1.4f}, {121, 1.4f}, {122, 1.4f}, can2::FLAG_LEFT_OPEN | can2::FLAG_RIGHT_OK);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, hot.e.indicator().driverSeverity);
    for (int i = 0; i < 8; ++i) hot.sec({145, 1.4f}, {143, 1.4f}, {141, 1.4f}, {142, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, hot.e.indicator().driverSeverity);

    // All brakes dragging a little: 100 C does not go away for half an hour -> the driver is told
    TwoAxleTrip longHeat;
    for (int i = 0; i < 1700; ++i) longHeat.sec({100, 1.4f}, {99, 1.4f}, {98, 1.4f}, {97, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, longHeat.e.indicator().driverSeverity);
    for (int i = 0; i < 200; ++i) longHeat.sec({100, 1.4f}, {99, 1.4f}, {98, 1.4f}, {97, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, longHeat.e.indicator().driverSeverity);

    // One wheel standing out on the same descent is found at once
    TwoAxleTrip one;
    for (int i = 0; i < 8; ++i) one.sec({130, 1.4f}, {88, 1.4f}, {86, 1.4f}, {85, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, one.e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-L", one.e.indicator().wheelCode);
}

void test_rules_whole_axle_dragging_is_compared_with_the_other_axle(void) {
    TwoAxleTrip trip;
    for (int i = 0; i < 70; ++i) trip.sec({25, 1.4f}, {25, 1.4f}, {65, 1.4f}, {64, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, trip.e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("AXLE_TEMP_HIGH", trip.e.nodes()[1].lastReason);
    TEST_ASSERT_EQUAL_STRING("NORMAL", trip.e.nodes()[0].lastReason);
    for (int i = 0; i < 8; ++i) trip.sec({30, 1.4f}, {30, 1.4f}, {99, 1.4f}, {97, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, trip.e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("AXLE_TEMP_HIGH", trip.e.nodes()[1].lastReason);
    TEST_ASSERT_EQUAL_STRING("AXLE_TEMP_HIGH",
                             blelr2::decodeReasonCode(blelr2::encodeReasonCode("AXLE_TEMP_HIGH")));
    TEST_ASSERT_EQUAL_STRING("ALL_WHEELS_HOT",
                             blelr2::decodeReasonCode(blelr2::encodeReasonCode("ALL_WHEELS_HOT")));

    // A trailer axle is never compared with a tractor axle
    rules::RuleEngine apart;
    apart.init();
    apart.assignNodeSlot(0x770010U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    apart.assignNodeSlot(0x770012U, rules::SLOT_TRAILER_A1, rules::SIDE_BOTH);
    uint32_t t = 1000U;
    for (int i = 0; i < 90; ++i) {
        t += 1000U;
        const uint8_t ok = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;
        apart.onAxleTelemetry(TwoAxleTrip::frame(0x770010U, {25, 1.4f}, {25, 1.4f}, ok), false, t);
        apart.onAxleTelemetry(TwoAxleTrip::frame(0x770012U, {62, 1.4f}, {61, 1.4f}, ok), true, t);
        apart.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, apart.indicator().driverSeverity);
}

void test_rules_stop_does_not_blink_on_the_edge_of_a_limit(void) {
    // A caliper that keeps the wheel around 95 C: one STOP for the whole time
    TwoAxleTrip trip;
    for (int i = 0; i < 900; ++i) {
        trip.sec({95.0f + 1.5f * std::sin(static_cast<float>(i) / 12.0f), 1.4f}, {40, 1.4f}, {38, 1.4f}, {38, 1.4f});
    }
    TEST_ASSERT_EQUAL_INT(1, trip.reds);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, trip.e.indicator().driverSeverity);
    TEST_ASSERT_FALSE(trip.e.acknowledgeHeldAlarms());

    // Vibration that comes and goes: 7 s bad, 5 s better
    TwoAxleTrip vib;
    vib.e.setVehicleSpeed(true, 80.0f);
    for (int i = 0; i < 300; ++i) {
        vib.sec({30, (i % 12 < 7) ? 9.5f : 5.5f}, {30, 1.4f}, {30, 1.4f}, {30, 1.4f});
        if (i % 12 == 11) TEST_ASSERT_FALSE(vib.e.acknowledgeHeldAlarms());
    }
    TEST_ASSERT_EQUAL_INT(1, vib.reds);

    // Real calm on the road ends the alarm by itself after a minute, not after a few seconds
    for (int i = 0; i < 50; ++i) vib.sec({30, 1.4f}, {30, 1.4f}, {30, 1.4f}, {30, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, vib.e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("VIB_SPIKE", vib.e.nodes()[0].lastReason);
    for (int i = 50; i < kCoolDownSec; ++i) vib.sec({30, 1.4f}, {30, 1.4f}, {30, 1.4f}, {30, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, vib.e.indicator().driverSeverity);

    // Parked, a broken bearing is silent: silence is no proof, but the mechanic may clear the alarm
    TwoAxleTrip parked;
    parked.e.setVehicleSpeed(true, 80.0f);
    for (int i = 0; i < 20; ++i) parked.sec({30, 9.5f}, {30, 1.4f}, {30, 1.4f}, {30, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, parked.e.indicator().driverSeverity);
    parked.e.setVehicleSpeed(true, 0.0f);
    for (int i = 0; i < 300; ++i) parked.sec({30, 0.1f}, {30, 0.1f}, {30, 0.1f}, {30, 0.1f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, parked.e.indicator().driverSeverity);
    TEST_ASSERT_TRUE(parked.e.acknowledgeHeldAlarms());
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, parked.e.indicator().driverSeverity);
}

void test_rules_saved_wheel_norm_catches_wear_over_many_trips(void) {
    // The left wheel gets a little louder on every trip. The module is switched off in between.
    auto drive = [](TwoAxleTrip& trip, float wear, int seconds) {
        trip.e.setVehicleSpeed(true, 80.0f);
        for (int i = 0; i < seconds; ++i) {
            const float road = 1.4f + 0.15f * std::sin(static_cast<float>(i) / 5.0f);
            trip.sec({30, road * wear}, {30, road}, {30, road}, {30, road});
        }
    };
    constexpr uint32_t kId = 0x770010U;
    rules::SavedAxleNorm saved{};
    bool haveNorm = false;
    int  warnedWithNorm = 0, warnedWithout = 0;
    for (int day = 0; day < 10; ++day) {
        const float wear = 1.0f + 1.2f * static_cast<float>(day) / 9.0f;
        TwoAxleTrip kept;
        if (haveNorm) TEST_ASSERT_TRUE(kept.e.importNorm(kId, saved));
        drive(kept, wear, 1200);
        haveNorm = kept.e.exportNorm(kId, saved);
        TEST_ASSERT_TRUE(haveNorm);
        warnedWithNorm += (kept.yellows > 0) ? 1 : 0;

        TwoAxleTrip fresh;
        drive(fresh, wear, 1200);
        warnedWithout += (fresh.yellows > 0) ? 1 : 0;
    }
    TEST_ASSERT_EQUAL_INT(0, warnedWithout);
    TEST_ASSERT_TRUE(warnedWithNorm >= 1);
    TEST_ASSERT_TRUE(saved.wheel[0].samples <= kBaselineMatureSamples);

    // Nonsense in flash is refused and the wheel simply learns anew
    rules::SavedAxleNorm bad = saved;
    bad.wheel[1].meanRms = NAN;
    TwoAxleTrip fresh;
    TEST_ASSERT_FALSE(fresh.e.importNorm(kId, bad));
    TEST_ASSERT_FALSE(fresh.e.importNorm(0x123456U, saved));
    TEST_ASSERT_FALSE(fresh.e.exportNorm(kId, bad));
    TEST_ASSERT_FALSE(fresh.e.nodes()[0].baseLeft.ready);
}

void test_rules_cab_speed_decides_whether_the_wheel_rolls(void) {
    // Engine idling shakes a parked tractor: with the speed known nothing is learned from it
    TwoAxleTrip idle;
    idle.e.setVehicleSpeed(true, 0.0f);
    for (int i = 0; i < 20; ++i)  idle.sec({25, 0.1f}, {25, 0.1f}, {25, 0.1f}, {25, 0.1f});
    for (int i = 0; i < 200; ++i) idle.sec({25, 0.6f}, {25, 0.6f}, {25, 0.6f}, {25, 0.6f});
    TEST_ASSERT_EQUAL_UINT32(0U, idle.e.nodes()[0].baseLeft.samples);
    // Creeping in a yard is rolling, but not a speed to learn the norm at
    idle.e.setVehicleSpeed(true, 12.0f);
    for (int i = 0; i < 50; ++i)  idle.sec({25, 0.6f}, {25, 0.6f}, {25, 0.6f}, {25, 0.6f});
    TEST_ASSERT_TRUE(idle.e.nodes()[0].baseLeft.moving);
    TEST_ASSERT_EQUAL_UINT32(0U, idle.e.nodes()[0].baseLeft.samples);

    // Switched on at 85 km/h: no idle floor was ever seen, the wheel still counts as rolling
    TwoAxleTrip onRoad;
    onRoad.e.setVehicleSpeed(true, 85.0f);
    for (int i = 0; i < 130; ++i) onRoad.sec({25, 1.4f}, {25, 1.4f}, {25, 1.4f}, {25, 1.4f});
    TEST_ASSERT_TRUE(onRoad.e.nodes()[0].baseLeft.ready);

    // Speed lost (no GPS): back to judging by vibration
    onRoad.e.setVehicleSpeed(false, 0.0f);
    onRoad.sec({25, 1.4f}, {25, 1.4f}, {25, 1.4f}, {25, 1.4f});
    onRoad.sec({25, 0.1f}, {25, 0.1f}, {25, 0.1f}, {25, 0.1f});
    TEST_ASSERT_FALSE(onRoad.e.nodes()[0].baseLeft.moving);
}

void test_rule_engine_holds_alarm_when_thermocouple_opens_or_node_goes_offline(void) {
    // 1. Active thermal RED must NOT vanish if the thermocouple melts / opens
    rules::RuleEngine engine;
    engine.init();
    engine.config().vehicleClass = rules::VEHICLE_TRUCK;
    engine.assignNodeSlot(0x550010U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);

    uint32_t t = 1000U;
    for (int i = 0; i < 7; ++i) {
        t += 1000U;
        can2::AxleTelemetry hot{0x550010U, 35.0f, 105.0f, 1.2f, 1.4f, 3.0f, 3.5f, 2.5f, 2.5f, 220, 220,
                                can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 1)};
        engine.onAxleTelemetry(hot, false, t);
        engine.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, engine.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-R", engine.indicator().wheelCode);

    // Right thermocouple opens (reports 25 C dummy + FLAG_RIGHT_OPEN) -> alarm MUST stay RED!
    for (int i = 0; i < 20; ++i) {
        t += 1000U;
        can2::AxleTelemetry openTc{0x550010U, 35.0f, 25.0f, 1.2f, 1.2f, 3.0f, 3.0f, 2.5f, 2.5f, 220, 220,
                                   can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OPEN, static_cast<uint8_t>(i + 10)};
        engine.onAxleTelemetry(openTc, false, t);
        engine.update(t);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, engine.indicator().driverSeverity);
        TEST_ASSERT_EQUAL_STRING("T1-R", engine.indicator().wheelCode);
        TEST_ASSERT_EQUAL_STRING("TEMP_CRITICAL_BRAKE", engine.nodes()[0].lastReason);
    }

    // Reconnecting a cooled thermocouple lets the alarm decay naturally
    for (int i = 0; i < kCoolDownSec; ++i) {
        t += 1000U;
        can2::AxleTelemetry cool{0x550010U, 35.0f, 36.0f, 1.2f, 1.2f, 3.0f, 3.0f, 2.5f, 2.5f, 220, 220,
                                 can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 40)};
        engine.onAxleTelemetry(cool, false, t);
        engine.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, engine.indicator().driverSeverity);

    // 2. v1 / CAN node going offline during an active alarm MUST retain the alarm until acknowledged
    rules::RuleEngine v1;
    v1.init();
    v1.assignNodeSlot(0xAA1001U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    v1.assignNodeSlot(0xAA1002U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);

    t = 1000U;
    for (int i = 0; i < 8; ++i) {
        t += 1000U;
        v1.onAxleTelemetry(singleSensorFrame(0xAA1001U, 34.0f, 1.0f), false, t);
        v1.onAxleTelemetry(singleSensorFrame(0xAA1002U, 102.0f, 1.0f), false, t);
        v1.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, v1.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-R", v1.indicator().wheelCode);

    // Burning right module stops transmitting (> 5 s offline timeout) while healthy left stays online
    // -> must retain RED on T1-R and must NOT clear live paired RED via acknowledgeHeldAlarms() beforehand
    TEST_ASSERT_FALSE(v1.acknowledgeHeldAlarms());
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, v1.indicator().driverSeverity);

    for (int i = 0; i < 12; ++i) {
        t += 1000U;
        v1.onAxleTelemetry(singleSensorFrame(0xAA1001U, 34.0f, 1.0f), false, t);
        v1.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(1U, v1.indicator().offlineNodeCount);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, v1.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-R", v1.indicator().wheelCode);

    // Driver confirmation clears the offline-held alarm cleanly
    TEST_ASSERT_TRUE(v1.acknowledgeHeldAlarms());
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, v1.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("OK", v1.indicator().wheelCode);

    // 3. Paired L+R YELLOW where hot right partner goes offline: online left must NOT falsely report T1-L!
    rules::RuleEngine v1Y;
    v1Y.init();
    v1Y.config().yellowConfirmMs = 5000U;
    v1Y.assignNodeSlot(0xAA2001U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    v1Y.assignNodeSlot(0xAA2002U, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);
    t = 1000U;
    for (int i = 0; i < 7; ++i) {
        t += 1000U;
        v1Y.onAxleTelemetry(singleSensorFrame(0xAA2001U, 34.0f, 1.0f), false, t);
        v1Y.onAxleTelemetry(singleSensorFrame(0xAA2002U, 60.0f, 1.0f), false, t);
        v1Y.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, v1Y.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-R", v1Y.indicator().wheelCode);
    for (int i = 0; i < 10; ++i) {
        t += 1000U;
        v1Y.onAxleTelemetry(singleSensorFrame(0xAA2001U, 34.0f, 1.0f), false, t);
        v1Y.update(t);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, v1Y.indicator().driverSeverity);
        TEST_ASSERT_EQUAL_STRING("T1-R", v1Y.indicator().wheelCode);
    }

    // 4. Lone unpaired single-sensor C3 node (FLAG_RIGHT_OPEN | FLAG_RIGHT_MIRROR) MUST decay when cooled!
    rules::RuleEngine loneC3;
    loneC3.init();
    loneC3.assignNodeSlot(0xAA3001U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    t = 1000U;
    for (int i = 0; i < 7; ++i) {
        t += 1000U;
        loneC3.onAxleTelemetry(singleSensorFrame(0xAA3001U, 102.0f, 1.0f), false, t);
        loneC3.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, loneC3.indicator().driverSeverity);
    for (int i = 0; i < kCoolDownSec; ++i) {
        t += 1000U;
        loneC3.onAxleTelemetry(singleSensorFrame(0xAA3001U, 35.0f, 1.0f), false, t);
        loneC3.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, loneC3.indicator().driverSeverity);

    // 5. 2-channel axle where RIGHT TC was already open before LEFT overheated: when LEFT cools, alarm decays!
    rules::RuleEngine preOpen;
    preOpen.init();
    preOpen.config().vehicleClass = rules::VEHICLE_TRUCK;
    preOpen.assignNodeSlot(0x550099U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    t = 1000U;
    for (int i = 0; i < 7; ++i) {
        t += 1000U;
        can2::AxleTelemetry hotL{0x550099U, 102.0f, 25.0f, 1.2f, 1.2f, 3.0f, 3.0f, 2.6f, 2.6f, 200, 200,
                                 can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OPEN, static_cast<uint8_t>(i + 1)};
        preOpen.onAxleTelemetry(hotL, false, t);
        preOpen.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, preOpen.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-L", preOpen.indicator().wheelCode);
    // While LEFT is still actively hot at 102 C, acknowledgeHeldAlarms() MUST NOT clear it
    TEST_ASSERT_FALSE(preOpen.acknowledgeHeldAlarms());
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, preOpen.indicator().driverSeverity);
    // Once LEFT cools down on its own live sensor, alarm decays cleanly to GREEN
    for (int i = 0; i < kCoolDownSec; ++i) {
        t += 1000U;
        can2::AxleTelemetry coolL{0x550099U, 35.0f, 25.0f, 1.2f, 1.2f, 3.0f, 3.0f, 2.6f, 2.6f, 200, 200,
                                  can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OPEN, static_cast<uint8_t>(i + 20)};
        preOpen.onAxleTelemetry(coolL, false, t);
        preOpen.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, preOpen.indicator().driverSeverity);
}

void test_cab_whole_axle_alarm_shows_axle_difference_and_one_press_confirms_it(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 10U, "3.1.0");
    st.setPairedTrailer(0x200042U, "TL_042");
    blelr2::PacketHeaderV3 hdr{};
    hdr.senderId24 = 0x200042U; hdr.bootCount = 1U; hdr.seq = 1U;
    blelr2::ModulePayloadV3 body{};
    body.role           = blelr2::ROLE_TRAILER;
    std::snprintf(body.assetId, sizeof(body.assetId), "TL_042");
    body.axleTotalCount = 3U; body.axle1Num = 2U; body.axle2Num = 3U;
    body.driverSeverity = rules::SEV_RED;
    body.alarmId        = 21U;
    body.reasonCode     = blelr2::REASON_AXLE_TEMP_HIGH;
    std::snprintf(body.wheelCode, sizeof(body.wheelCode), "P2-R");
    const int16_t deciC[4] = {980, 1000, 300, 320};
    for (int i = 0; i < 4; ++i) {
        body.wheels[i].tempDeciC  = deciC[i];
        body.wheels[i].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
        if (i < 2) body.wheels[i].wheelFlags |= blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    }
    st.onModulePacket(hdr, body, -70, 1000U);
    st.update(1100U);
    auto snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, snap.screen);
    TEST_ASSERT_TRUE(snap.alarmDeltaC > 60.0f); // against the other axle, not "2" against the partner wheel

    st.onKnobPress(2000U);
    st.update(2100U);
    snap = st.snapshot();
    TEST_ASSERT_TRUE(snap.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, snap.buzzerPattern);
}

void test_cab_holds_red_and_yellow_alarm_on_module_silence_until_driver_ack(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 10U, "3.1.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");

    // 1. Trailer RED -> trailer goes silent (> 120 s) -> RED MUST remain active until knob press!
    blelr2::PacketHeaderV3 hdrTl{};
    hdrTl.senderId24 = 0x200042U; hdrTl.bootCount = 1U; hdrTl.seq = 1U;
    blelr2::ModulePayloadV3 bodyTl{};
    bodyTl.role           = blelr2::ROLE_TRAILER;
    std::snprintf(bodyTl.assetId, sizeof(bodyTl.assetId), "TL_042");
    bodyTl.axleTotalCount = 3U; bodyTl.axle1Num = 2U; bodyTl.axle2Num = 3U;
    bodyTl.driverSeverity = rules::SEV_RED;
    bodyTl.alarmId        = 15U;
    bodyTl.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(bodyTl.wheelCode, sizeof(bodyTl.wheelCode), "P3-L");
    bodyTl.wheels[2].tempDeciC  = 1045; // 104.5 C
    bodyTl.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    bodyTl.wheels[3].tempDeciC  = 450;
    bodyTl.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;

    st.onModulePacket(hdrTl, bodyTl, -70, 1000U);
    st.update(130000U); // 129 s silence -> MOD_LINK_LOST!
    auto snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, snap.trailer.link);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, snap.highestSeverity);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, snap.screen);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, snap.buzzerPattern);
    TEST_ASSERT_EQUAL_STRING("P3-L", snap.alarmWheelCode);
    TEST_ASSERT_FLOAT_WITHIN(0.5f, 104.5f, snap.alarmTempC);
    TEST_ASSERT_FLOAT_WITHIN(0.5f, 59.5f, snap.alarmDeltaC);

    // Driver presses knob -> confirms lost-module RED -> releases to SCR_MAIN showing link lost
    st.onKnobPress(131000U);
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, snap.highestSeverity);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, snap.screen);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, snap.buzzerPattern);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, snap.trailer.link);

    // 2. Tractor YELLOW -> tractor goes silent (> 120 s) -> YELLOW held until knob press, then tractor link lost!
    blelr2::PacketHeaderV3 hdrTr{};
    hdrTr.senderId24 = 0x100001U; hdrTr.bootCount = 1U; hdrTr.seq = 1U;
    blelr2::ModulePayloadV3 bodyTr{};
    bodyTr.role           = blelr2::ROLE_TRACTOR;
    std::snprintf(bodyTr.assetId, sizeof(bodyTr.assetId), "TR_001");
    bodyTr.axleTotalCount = 2U; bodyTr.axle1Num = 1U; bodyTr.axle2Num = 2U;
    bodyTr.driverSeverity = rules::SEV_YELLOW;
    bodyTr.alarmId        = 21U;
    bodyTr.reasonCode     = blelr2::REASON_TEMP_DELTA_HIGH;
    std::snprintf(bodyTr.wheelCode, sizeof(bodyTr.wheelCode), "T2-R");
    bodyTr.wheels[2].tempDeciC  = 400;
    bodyTr.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    bodyTr.wheels[3].tempDeciC  = 660;
    bodyTr.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT;

    st.onModulePacket(hdrTr, bodyTr, -62, 200000U);
    st.update(330000U); // 130 s silence -> tractor MOD_LINK_LOST!
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, snap.tractor.link);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, snap.highestSeverity);
    TEST_ASSERT_EQUAL_STRING("T2-R", snap.alarmWheelCode);
    TEST_ASSERT_FLOAT_WITHIN(0.5f, 66.0f, snap.alarmTempC);

    // Driver presses knob on SCR_MAIN -> dismisses lost-tractor YELLOW -> tractor link lost shown
    st.onKnobPress(331000U);
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, snap.highestSeverity);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, snap.tractor.link);

    // 3. Live-acked RED -> module later goes MOD_LINK_LOST -> MUST stay SCR_RED_FULL until confirmed!
    hdrTr.seq = 2U;
    bodyTr.driverSeverity = rules::SEV_RED;
    bodyTr.alarmId        = 25U;
    bodyTr.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(bodyTr.wheelCode, sizeof(bodyTr.wheelCode), "T2-R");
    bodyTr.wheels[3].tempDeciC  = 1030;
    bodyTr.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    st.onModulePacket(hdrTr, bodyTr, -62, 400000U);
    st.onKnobPress(401000U); // Silences siren while tractor is LIVE
    TEST_ASSERT_TRUE(st.snapshot().redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, st.snapshot().screen);

    st.update(530000U); // Tractor goes MOD_LINK_LOST 129 s later -> RED MUST NOT vanish!
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, snap.tractor.link);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, snap.highestSeverity);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, snap.screen);
    TEST_ASSERT_TRUE(snap.alarmTempValid);
    TEST_ASSERT_FLOAT_WITHIN(0.5f, 103.0f, snap.alarmTempC);

    // Explicit knob press after link loss dismisses it to SCR_MAIN showing tractor link lost
    st.onKnobPress(531000U);
    snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, snap.highestSeverity);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, snap.screen);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, snap.tractor.link);
}

void test_cab_multiple_red_wheels_each_sound_and_track_ack_independently(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 11U, "3.1.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");

    blelr2::PacketHeaderV3 hdrTr{};
    hdrTr.senderId24 = 0x100001U; hdrTr.bootCount = 1U; hdrTr.seq = 1U;
    blelr2::ModulePayloadV3 bodyTr{};
    bodyTr.role           = blelr2::ROLE_TRACTOR;
    std::snprintf(bodyTr.assetId, sizeof(bodyTr.assetId), "TR_001");
    bodyTr.axleTotalCount = 2U; bodyTr.axle1Num = 1U; bodyTr.axle2Num = 2U;
    bodyTr.driverSeverity = rules::SEV_RED;
    bodyTr.alarmId        = 1U;
    bodyTr.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(bodyTr.wheelCode, sizeof(bodyTr.wheelCode), "T1-L");
    bodyTr.wheels[0].tempDeciC  = 1030;
    bodyTr.wheels[0].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    bodyTr.wheels[1].tempDeciC  = 410;
    bodyTr.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;

    // 1. First RED wheel: tractor T1-L -> siren fires!
    st.onModulePacket(hdrTr, bodyTr, -60, 1000U);
    auto snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, snap.screen);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, snap.buzzerPattern);
    TEST_ASSERT_EQUAL_STRING("T1-L", snap.alarmWheelCode);
    const uint32_t seq1 = snap.buzzerTriggerSeq;

    // Driver acks T1-L
    st.onKnobPress(2000U);
    snap = st.snapshot();
    TEST_ASSERT_TRUE(snap.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, snap.buzzerPattern);

    // 2. Second RED wheel (on trailer P3-L) while tractor T1-L is STILL RED -> MUST sound fresh!
    blelr2::PacketHeaderV3 hdrTl{};
    hdrTl.senderId24 = 0x200042U; hdrTl.bootCount = 1U; hdrTl.seq = 1U;
    blelr2::ModulePayloadV3 bodyTl{};
    bodyTl.role           = blelr2::ROLE_TRAILER;
    std::snprintf(bodyTl.assetId, sizeof(bodyTl.assetId), "TL_042");
    bodyTl.axleTotalCount = 3U; bodyTl.axle1Num = 2U; bodyTl.axle2Num = 3U;
    bodyTl.driverSeverity = rules::SEV_RED;
    bodyTl.alarmId        = 2U;
    bodyTl.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(bodyTl.wheelCode, sizeof(bodyTl.wheelCode), "P3-L");
    bodyTl.wheels[0].tempDeciC  = 430; bodyTl.wheels[0].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    bodyTl.wheels[1].tempDeciC  = 440; bodyTl.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    bodyTl.wheels[2].tempDeciC  = 1060;
    bodyTl.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    bodyTl.wheels[3].tempDeciC  = 450; bodyTl.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;

    st.onModulePacket(hdrTl, bodyTl, -68, 3000U);
    snap = st.snapshot();
    TEST_ASSERT_FALSE(snap.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, snap.screen);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, snap.buzzerPattern);
    TEST_ASSERT_EQUAL_STRING("P3-L", snap.alarmWheelCode);
    TEST_ASSERT_GREATER_THAN_UINT32(seq1, snap.buzzerTriggerSeq);
    const uint32_t seq2 = snap.buzzerTriggerSeq;

    // Driver acks P3-L
    st.onKnobPress(4000U);
    TEST_ASSERT_TRUE(st.snapshot().redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, st.snapshot().buzzerPattern);

    // 3. Third RED wheel (P2-R on the SAME trailer module as P3-L) -> MUST sound fresh!
    hdrTl.seq = 2U;
    bodyTl.alarmId = 3U;
    std::snprintf(bodyTl.wheelCode, sizeof(bodyTl.wheelCode), "P2-R");
    bodyTl.wheels[1].tempDeciC  = 1010;
    bodyTl.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    st.onModulePacket(hdrTl, bodyTl, -68, 5000U);
    snap = st.snapshot();
    TEST_ASSERT_FALSE(snap.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, snap.buzzerPattern);
    TEST_ASSERT_EQUAL_STRING("P2-R", snap.alarmWheelCode);
    TEST_ASSERT_GREATER_THAN_UINT32(seq2, snap.buzzerTriggerSeq);
    const uint32_t seq3 = snap.buzzerTriggerSeq;

    st.onKnobPress(6000U);
    TEST_ASSERT_TRUE(st.snapshot().redAcked);

    // 4. Tractor T1-L cools down to GREEN while trailer wheels remain RED -> NO spurious re-alarm!
    hdrTr.seq = 2U;
    bodyTr.driverSeverity = rules::SEV_GREEN;
    bodyTr.alarmId        = 0U;
    std::snprintf(bodyTr.wheelCode, sizeof(bodyTr.wheelCode), "OK");
    bodyTr.wheels[0].tempDeciC  = 420;
    bodyTr.wheels[0].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    st.onModulePacket(hdrTr, bodyTr, -60, 7000U);
    snap = st.snapshot();
    TEST_ASSERT_TRUE(snap.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, snap.buzzerPattern);
    TEST_ASSERT_EQUAL_UINT32(seq3, snap.buzzerTriggerSeq);

    // 5. Tractor T1-L overheats AGAIN while trailer stays RED -> MUST sound fresh!
    hdrTr.seq = 3U;
    bodyTr.driverSeverity = rules::SEV_RED;
    bodyTr.alarmId        = 4U;
    std::snprintf(bodyTr.wheelCode, sizeof(bodyTr.wheelCode), "T1-L");
    bodyTr.wheels[0].tempDeciC  = 1050;
    bodyTr.wheels[0].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    st.onModulePacket(hdrTr, bodyTr, -60, 8000U);
    snap = st.snapshot();
    TEST_ASSERT_FALSE(snap.redAcked);
    TEST_ASSERT_EQUAL_STRING("T1-L", snap.alarmWheelCode);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, snap.buzzerPattern);
    TEST_ASSERT_GREATER_THAN_UINT32(seq3, snap.buzzerTriggerSeq);

    // 6. Two simultaneous unacked RED wheels -> first ack immediately surfaces & sounds the second!
    cab::CabState sim;
    sim.init(0xA1B2C3U, 12U, "3.1.0");
    sim.setPairedTractor(0x100001U, "TR_001");
    sim.setPairedTrailer(0x200042U, "TL_042");
    hdrTr.seq = 1U;
    hdrTl.seq = 1U;
    bodyTl.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OK; // Only P3-L RED on trailer
    std::snprintf(bodyTl.wheelCode, sizeof(bodyTl.wheelCode), "P3-L");
    sim.onModulePacket(hdrTr, bodyTr, -60, 1000U);
    sim.onModulePacket(hdrTl, bodyTl, -68, 1100U);
    const uint32_t simSeq1 = sim.snapshot().buzzerTriggerSeq;
    TEST_ASSERT_EQUAL_STRING("T1-L", sim.snapshot().alarmWheelCode);
    // Press #1 acks T1-L -> immediately switches to P3-L with fresh siren trigger!
    sim.onKnobPress(2000U);
    auto simSnap = sim.snapshot();
    TEST_ASSERT_FALSE(simSnap.redAcked);
    TEST_ASSERT_EQUAL_STRING("P3-L", simSnap.alarmWheelCode);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, simSnap.buzzerPattern);
    TEST_ASSERT_GREATER_THAN_UINT32(simSeq1, simSnap.buzzerTriggerSeq);
    // Press #2 acks P3-L -> now quiet
    sim.onKnobPress(3000U);
    TEST_ASSERT_TRUE(sim.snapshot().redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, sim.snapshot().buzzerPattern);
}

void test_rule_engine_side_does_not_bounce_while_alarm_active_and_newest_red_wins(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().vehicleClass = rules::VEHICLE_TRUCK;
    engine.assignNodeSlot(0x550020U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    engine.assignNodeSlot(0x550021U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);

    uint32_t t = 1000U;
    // Latch RED on T1-L (101 C left vs 96 C right)
    for (int i = 0; i < 6; ++i) {
        t += 1000U;
        can2::AxleTelemetry ax1{0x550020U, 101.0f, 96.0f, 1.5f, 1.5f, 4.0f, 4.0f, 2.6f, 2.6f, 200, 200,
                                can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 1)};
        can2::AxleTelemetry ax2{0x550021U, 38.0f, 38.5f, 1.2f, 1.2f, 3.0f, 3.0f, 2.6f, 2.6f, 200, 200,
                                can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 1)};
        engine.onAxleTelemetry(ax1, false, t);
        engine.onAxleTelemetry(ax2, false, t);
        engine.update(t);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, engine.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-L", engine.indicator().wheelCode);

    // Oscillate right slightly hotter / louder than left while alarm stays active -> MUST stay locked on T1-L!
    for (int i = 0; i < 10; ++i) {
        t += 1000U;
        const bool tiltRight = (i % 2 == 0);
        can2::AxleTelemetry ax1{0x550020U, tiltRight ? 97.0f : 102.0f, tiltRight ? 102.0f : 97.0f,
                                tiltRight ? 1.4f : 2.1f, tiltRight ? 2.1f : 1.4f, 4.0f, 4.0f, 2.6f, 2.6f, 200, 200,
                                can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 10)};
        can2::AxleTelemetry ax2{0x550021U, 38.0f, 38.5f, 1.2f, 1.2f, 3.0f, 3.0f, 2.6f, 2.6f, 200, 200,
                                can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 10)};
        engine.onAxleTelemetry(ax1, false, t);
        engine.onAxleTelemetry(ax2, false, t);
        engine.update(t);
        TEST_ASSERT_EQUAL_STRING("T1-L", engine.indicator().wheelCode);
    }

    // Now Axle 2 (T2-R) ALSO enters RED -> newest RED wheel wins wheelCode!
    bool sawT2R = false;
    for (int i = 0; i < 6; ++i) {
        t += 1000U;
        can2::AxleTelemetry ax1{0x550020U, 100.0f, 97.0f, 1.5f, 1.5f, 4.0f, 4.0f, 2.6f, 2.6f, 200, 200,
                                can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 30)};
        can2::AxleTelemetry ax2{0x550021U, 38.0f, 104.0f, 1.2f, 1.5f, 3.0f, 4.0f, 2.6f, 2.6f, 200, 200,
                                can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK, static_cast<uint8_t>(i + 30)};
        engine.onAxleTelemetry(ax1, false, t);
        engine.onAxleTelemetry(ax2, false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            TEST_ASSERT_EQUAL_STRING("T2-R", evt.wheelCode);
            sawT2R = true;
        }
    }
    TEST_ASSERT_TRUE(sawT2R);
    TEST_ASSERT_EQUAL_STRING("T2-R", engine.indicator().wheelCode);
}

void test_open_right_thermocouple_on_two_channel_axle_keeps_bearing_monitoring_active(void) {
    rules::RuleEngine engine;
    engine.init();
    engine.config().vehicleClass       = rules::VEHICLE_TRUCK;
    engine.config().baselineMinSamples = 20U;
    engine.config().yellowConfirmMs    = 10000U;
    engine.assignNodeSlot(0x550030U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);

    // 2-channel axle (no FLAG_RIGHT_MIRROR!) with broken right thermocouple (FLAG_RIGHT_OPEN)
    const uint8_t openRightTcFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OPEN;

    uint32_t t = 1000U;
    // Parked idle floor
    for (int i = 0; i < 6; ++i) {
        t += 1000U;
        can2::AxleTelemetry ax{0x550030U, 40.0f, 25.0f, 0.20f, 0.20f, 0.6f, 0.6f, 2.6f, 2.6f, 150, 150,
                               openRightTcFlags, static_cast<uint8_t>(i + 1)};
        engine.onAxleTelemetry(ax, false, t);
        engine.update(t);
    }
    // Moving healthy norm on BOTH channels (left temp 50 C vs open right dummy 25 C -> NO false ΔT alarm!)
    for (int i = 0; i < 25; ++i) {
        t += 1000U;
        can2::AxleTelemetry ax{0x550030U, 50.0f, 25.0f, 1.00f, 1.02f, 2.8f, 2.8f, 2.6f, 2.6f, 200, 200,
                               openRightTcFlags, static_cast<uint8_t>(i + 10)};
        ax.kurtosisLeft = ax.kurtosisRight = 3.0f;
        ax.hfEnergyLeft = ax.hfEnergyRight = 0.50f;
        engine.onAxleTelemetry(ax, false, t);
        auto evt = engine.update(t);
        TEST_ASSERT_FALSE(evt.triggered && evt.severity >= rules::SEV_YELLOW);
    }
    TEST_ASSERT_TRUE(engine.nodes()[0].baseLeft.ready);
    TEST_ASSERT_TRUE(engine.nodes()[0].baseRight.ready);

    // Bearing fault on RIGHT wheel (kurtosis=7.2, HF=0.86, 2.4x left) MUST still trigger despite open right TC!
    bool caughtBearing = false;
    for (int i = 0; i < 14; ++i) {
        t += 1000U;
        can2::AxleTelemetry ax{0x550030U, 50.0f, 25.0f, 1.00f, 2.40f, 2.8f, 7.5f, 2.6f, 3.1f, 200, 1400,
                               openRightTcFlags, static_cast<uint8_t>(i + 40)};
        ax.kurtosisLeft  = 3.0f;
        ax.kurtosisRight = 7.2f;
        ax.hfEnergyLeft  = 0.50f;
        ax.hfEnergyRight = 0.86f;
        engine.onAxleTelemetry(ax, false, t);
        auto evt = engine.update(t);
        if (evt.triggered && evt.severity == rules::SEV_YELLOW) {
            TEST_ASSERT_EQUAL_STRING("T1-R", evt.wheelCode);
            TEST_ASSERT_EQUAL_STRING("ML_BEARING_IMPULSE", evt.reason);
            caughtBearing = true;
            break;
        }
    }
    TEST_ASSERT_TRUE(caughtBearing);
}

void test_buzzer_rhythm_yellow_module_lost_and_reminder_fire_strictly_once(void) {
    cab::BuzzerRhythm buz;

    // 1. Yellow warning: repeated 100 ms UI ticks with the same triggerSeq MUST beep ONLY ONCE (150 ms)
    int risingEdges = 0;
    bool prevOn = false;
    for (uint32_t t = 1000U; t <= 4000U; t += 10U) {
        if ((t % 100U) == 0U) {
            buz.applyCommand(cab::BUZ_YELLOW_ONCE, 1U, t);
        }
        const bool on = buz.update(t);
        if (on && !prevOn) ++risingEdges;
        prevOn = on;
    }
    TEST_ASSERT_EQUAL_INT(1, risingEdges);
    TEST_ASSERT_FALSE(prevOn);

    // Self-test chirp plays 2 beeps even when calm UI ticks pass BUZ_OFF immediately after triggerSelfTest!
    buz.applyCommand(cab::BUZ_OFF, 1U, 4500U);
    buz.triggerSelfTest(5000U);
    buz.applyCommand(cab::BUZ_OFF, 1U, 5000U); // Must NOT cancel self-test chirp!
    int selfTestEdges = 0;
    prevOn = false;
    for (uint32_t t = 4995U; t <= 6000U; t += 10U) { // Starts 5 ms before patStartMs_ to test underflow guard
        if ((t % 100U) == 0U) {
            buz.applyCommand(cab::BUZ_OFF, 1U, t);
        }
        const bool on = buz.update(t);
        if (on && !prevOn) ++selfTestEdges;
        prevOn = on;
    }
    TEST_ASSERT_EQUAL_INT(2, selfTestEdges);
    TEST_ASSERT_FALSE(prevOn);

    // Confirm previous yellow (seq=1) still does NOT re-trigger after self-test finished
    buz.applyCommand(cab::BUZ_YELLOW_ONCE, 1U, 6100U);
    TEST_ASSERT_FALSE(buz.update(6110U));

    // Confirm uint32_t millis() wraparound works cleanly for one-shot beep
    cab::BuzzerRhythm wrapBuz;
    wrapBuz.applyCommand(cab::BUZ_YELLOW_ONCE, 1U, 0xFFFFFFA0U);
    TEST_ASSERT_TRUE(wrapBuz.update(0xFFFFFFF0U));  // dt = 80 ms -> ON
    TEST_ASSERT_TRUE(wrapBuz.update(0x00000020U));  // dt = 128 ms -> ON
    TEST_ASSERT_FALSE(wrapBuz.update(0x00000040U)); // dt = 160 ms -> OFF

    // 2. Module lost (new seq=2): strictly 2 beeps across 2 seconds of render ticks
    int lostEdges = 0;
    prevOn = false;
    for (uint32_t t = 7000U; t <= 9000U; t += 10U) {
        if ((t % 100U) == 0U) {
            buz.applyCommand(cab::BUZ_MODULE_LOST, 2U, t);
        }
        const bool on = buz.update(t);
        if (on && !prevOn) ++lostEdges;
        prevOn = on;
    }
    TEST_ASSERT_EQUAL_INT(2, lostEdges);

    // 3. Red reminder (seq=3): strictly 3 beeps across 3 seconds of render ticks
    int remEdges = 0;
    prevOn = false;
    for (uint32_t t = 10000U; t <= 13000U; t += 10U) {
        if ((t % 100U) == 0U) {
            buz.applyCommand(cab::BUZ_RED_REMINDER, 3U, t);
        }
        const bool on = buz.update(t);
        if (on && !prevOn) ++remEdges;
        prevOn = on;
    }
    TEST_ASSERT_EQUAL_INT(3, remEdges);

    // 4. Red continuous (seq=4): pulses repeatedly until BUZ_OFF
    int redEdges = 0;
    prevOn = false;
    for (uint32_t t = 15000U; t < 16800U; t += 10U) {
        if ((t % 100U) == 0U) {
            buz.applyCommand(cab::BUZ_RED_CONTINUOUS, 4U, t);
        }
        const bool on = buz.update(t);
        if (on && !prevOn) ++redEdges;
        prevOn = on;
    }
    TEST_ASSERT_EQUAL_INT(3, redEdges);
    buz.applyCommand(cab::BUZ_OFF, 4U, 16800U);
    TEST_ASSERT_FALSE(buz.update(16810U));
}

void test_main_module_v2_defaults_to_truck_thresholds(void) {
    const rules::RuleConfig m2Cfg = rules::makeDefaultRuleConfig(true);
    const rules::RuleConfig v1Cfg = rules::makeDefaultRuleConfig(false);
    TEST_ASSERT_EQUAL_UINT8(rules::VEHICLE_TRUCK, m2Cfg.vehicleClass);
    TEST_ASSERT_EQUAL_UINT8(rules::VEHICLE_CROSSOVER, v1Cfg.vehicleClass);

    // Verify truck rough-road threshold (3.5 mm/s) vs crossover cap (2.4 mm/s):
    // symmetric 2.7 mm/s on 2 axles is cobblestone on crossover, normal driving on truck.
    rules::RuleEngine truckEng;
    truckEng.init();
    truckEng.config() = m2Cfg;
    truckEng.assignNodeSlot(0x660001U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    truckEng.assignNodeSlot(0x660002U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);

    rules::RuleEngine crossEng;
    crossEng.init();
    crossEng.config() = v1Cfg;
    crossEng.assignNodeSlot(0x660001U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    crossEng.assignNodeSlot(0x660002U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);

    can2::AxleTelemetry a1{0x660001U, 36.0f, 36.5f, 2.7f, 2.8f, 7.0f, 7.2f, 2.6f, 2.6f, 240, 240, 3, 1};
    can2::AxleTelemetry a2{0x660002U, 36.0f, 36.5f, 2.7f, 2.8f, 7.0f, 7.2f, 2.6f, 2.6f, 240, 240, 3, 1};
    truckEng.onAxleTelemetry(a1, false, 2000U);
    truckEng.onAxleTelemetry(a2, false, 2000U);
    truckEng.update(2000U);
    crossEng.onAxleTelemetry(a1, false, 2000U);
    crossEng.onAxleTelemetry(a2, false, 2000U);
    crossEng.update(2000U);

    TEST_ASSERT_EQUAL_STRING("NORMAL", truckEng.nodes()[0].lastReason);
    TEST_ASSERT_EQUAL_STRING("COBBLESTONE_FILTERED", crossEng.nodes()[0].lastReason);
}

void test_cobblestone_filter_does_not_hide_single_bad_wheel_when_other_axle_shakes(void) {
    // Case A (2 axles on truck): Axle 2 vibrates symmetrically (3.9/3.8 mm/s >= 3.5),
    // while Axle 1 has ONE bad wheel (7.5 vs 1.0 -> mean 4.25 >= 3.5).
    // Axle 1's bad wheel MUST NOT be hidden by cobblestone and MUST trigger RED on T1-L!
    rules::RuleEngine twoAxle;
    twoAxle.init();
    twoAxle.config().vehicleClass    = rules::VEHICLE_TRUCK;
    twoAxle.config().yellowConfirmMs = 10000U;
    twoAxle.config().redConfirmMs    = 5000U;
    twoAxle.assignNodeSlot(0x770001U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    twoAxle.assignNodeSlot(0x770002U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);

    uint32_t t = 1000U;
    bool caughtRedA = false;
    for (int i = 0; i < 8; ++i) {
        t += 1000U;
        can2::AxleTelemetry bad1{0x770001U, 38.0f, 37.0f, 7.5f, 1.0f, 20.0f, 2.6f, 2.7f, 2.6f, 900, 220, 3, static_cast<uint8_t>(i + 1)};
        can2::AxleTelemetry rough2{0x770002U, 38.0f, 38.0f, 3.9f, 3.8f, 10.5f, 10.2f, 2.7f, 2.7f, 250, 250, 3, static_cast<uint8_t>(i + 1)};
        twoAxle.onAxleTelemetry(bad1, false, t);
        twoAxle.onAxleTelemetry(rough2, false, t);
        auto evt = twoAxle.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            TEST_ASSERT_EQUAL_STRING("T1-L", evt.wheelCode);
            caughtRedA = true;
        }
    }
    TEST_ASSERT_TRUE(caughtRedA);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, twoAxle.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-L", twoAxle.indicator().wheelCode);

    // Case B (3 axles on real cobblestone): Axles 1 & 2 shake symmetrically (cobblestone active!),
    // while Axle 3 has ONE bad wheel (9.5 vs 3.7 -> 2.57x). Axles 1 & 2 stay suppressed,
    // while Axle 3 STILL alarms RED on P1-L!
    rules::RuleEngine threeAxle;
    threeAxle.init();
    threeAxle.config().vehicleClass    = rules::VEHICLE_TRUCK;
    threeAxle.config().yellowConfirmMs = 10000U;
    threeAxle.config().redConfirmMs    = 5000U;
    threeAxle.assignNodeSlot(0x770011U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    threeAxle.assignNodeSlot(0x770012U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);
    threeAxle.assignNodeSlot(0x770013U, rules::SLOT_TRAILER_A1, rules::SIDE_BOTH);

    t = 1000U;
    bool caughtRedB = false;
    for (int i = 0; i < 8; ++i) {
        t += 1000U;
        can2::AxleTelemetry r1{0x770011U, 38.0f, 38.0f, 3.8f, 3.9f, 10.0f, 10.2f, 2.6f, 2.6f, 250, 250, 3, static_cast<uint8_t>(i + 1)};
        can2::AxleTelemetry r2{0x770012U, 38.0f, 38.0f, 3.9f, 3.7f, 10.2f, 9.8f, 2.6f, 2.6f, 250, 250, 3, static_cast<uint8_t>(i + 1)};
        can2::AxleTelemetry bad3{0x770013U, 38.0f, 38.0f, 9.5f, 3.7f, 26.0f, 9.8f, 2.7f, 2.6f, 950, 250, 3, static_cast<uint8_t>(i + 1)};
        threeAxle.onAxleTelemetry(r1, false, t);
        threeAxle.onAxleTelemetry(r2, false, t);
        threeAxle.onAxleTelemetry(bad3, true, t);
        auto evt = threeAxle.update(t);
        if (evt.triggered && evt.severity == rules::SEV_RED) {
            TEST_ASSERT_EQUAL_STRING("P1-L", evt.wheelCode);
            caughtRedB = true;
        }
    }
    TEST_ASSERT_TRUE(caughtRedB);
    TEST_ASSERT_EQUAL_STRING("COBBLESTONE_FILTERED", threeAxle.nodes()[0].lastReason);
    TEST_ASSERT_EQUAL_STRING("COBBLESTONE_FILTERED", threeAxle.nodes()[1].lastReason);
    TEST_ASSERT_EQUAL_STRING("P1-L", threeAxle.indicator().wheelCode);

    // Case C (v1 unpaired single-sensor nodes): one failing wheel (10.0 mm/s) + one noisy axle (2.6 mm/s)
    // must NOT be hidden by cobblestone!
    rules::RuleEngine unpairedC3;
    unpairedC3.init();
    unpairedC3.config().vehicleClass = rules::VEHICLE_CROSSOVER;
    unpairedC3.config().redConfirmMs = 5000U;
    unpairedC3.assignNodeSlot(0x770021U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);
    unpairedC3.assignNodeSlot(0x770022U, rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);
    t = 1000U;
    for (int i = 0; i < 8; ++i) {
        t += 1000U;
        unpairedC3.onAxleTelemetry(singleSensorFrame(0x770021U, 34.0f, 10.0f), false, t);
        unpairedC3.onAxleTelemetry(singleSensorFrame(0x770022U, 34.0f, 2.6f), false, t);
        unpairedC3.update(t);
    }
    TEST_ASSERT_TRUE(std::strcmp(unpairedC3.nodes()[0].lastReason, "COBBLESTONE_FILTERED") != 0);
}

// ============================================================================
// Part 2 Firmware Hardening Tests (Items 9-16)
// ============================================================================

// Item 9: Stale GPS from a hung modem must NOT be treated as fresh even when
// modemTask keeps passing the cached GnssTelemetry struct every 100 ms.
void test_stale_gps_from_hung_modem_is_not_treated_as_fresh(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 9U, "3.1.0");
    st.setFleetKeyStatus(true, "A1B2");
    st.setPairedTractor(0x100001U, "TR_001");

    // Modem acquires a valid 3D fix at t = 10000 ms while stopped (0 km/h)
    cab::GnssTelemetry hungGnss{};
    hungGnss.quality      = 2U;
    hungGnss.satellites   = 11U;
    hungGnss.latDeg       = 49.84;
    hungGnss.lonDeg       = 24.03;
    hungGnss.speedKmhX10  = 0U;
    hungGnss.utcSec       = 1797674400UL;
    hungGnss.lastUpdateMs = 10000U;

    st.onGnssUpdate(hungGnss, 10000U);
    st.update(15000U);
    TEST_ASSERT_EQUAL_UINT8(2U, st.buildCabPayload(15000U).gnssQuality);
    TEST_ASSERT_EQUAL_UINT16(0U, st.buildCabPayload(15000U).speedKmhX10);

    cab::OtaOffer offer{};
    offer.valid     = true;
    offer.sizeBytes = 500000U;
    std::snprintf(offer.ver, sizeof(offer.ver), "3.2.0");
    TEST_ASSERT_TRUE(cab::canStartOtaNow(st.snapshot(), "3.1.0", offer));

    // Modem hangs: modemTask keeps polling and pushing the SAME hungGnss (lastUpdateMs=10000)
    // while real time advances past 25000 ms and the truck starts rolling!
    blelr2::PacketHeaderV3 hdr{};
    hdr.senderId24 = 0x100001U;
    hdr.bootCount  = 1U;
    hdr.seq        = 1U;
    blelr2::ModulePayloadV3 body{};
    body.role           = blelr2::ROLE_TRACTOR;
    std::snprintf(body.assetId, sizeof(body.assetId), "TR_001");
    body.driverSeverity = rules::SEV_GREEN;
    body.axleTotalCount = 2U;
    body.axle1Num       = 1U;
    body.axle2Num       = 2U;
    body.wheels[0].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;
    body.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;
    body.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;
    body.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING;

    st.onGnssUpdate(hungGnss, 25000U);
    st.onModulePacket(hdr, body, -60, 25000U);
    st.update(25000U);

    // lastUpdateMs MUST NOT have been refreshed to 25000!
    TEST_ASSERT_EQUAL_UINT32(10000U, st.snapshot().gnss.lastUpdateMs);
    const blelr2::CabPayloadV3 staleCab = st.buildCabPayload(25000U);
    TEST_ASSERT_EQUAL_UINT8(0U, staleCab.gnssQuality);
    TEST_ASSERT_EQUAL_UINT16(blelr2::kSpeedUnknown, staleCab.speedKmhX10);
    // Effective speed falls back to moving tractor proxy (15.0 km/h), NOT stale 0 km/h!
    TEST_ASSERT_EQUAL_UINT16(150U, st.snapshot().effectiveSpeedKmhX10);

    // Even if wheels aren't moving yet, stale GPS alone MUST block OTA!
    body.wheels[0].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    body.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    body.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    body.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OK;
    hdr.seq = 2U;
    st.onModulePacket(hdr, body, -60, 26000U);
    st.onGnssUpdate(hungGnss, 26000U);
    st.update(26000U);
    TEST_ASSERT_FALSE(cab::canStartOtaNow(st.snapshot(), "3.1.0", offer));

    // Past 70 s (next periodic state record): REC_FLAG_GNSS_VALID must be 0, stale coordinates
    // and frozen UTC must be zeroed so server never plots stale pins or stale timestamps!
    cab::IngestRecordBin rec{};
    while (st.popPendingRecord(rec)) {} // Drain initial state record
    st.onGnssUpdate(hungGnss, 75000U);
    st.update(75000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(rec));
    TEST_ASSERT_EQUAL_UINT8(0U, rec.flags & cab::REC_FLAG_GNSS_VALID);
    TEST_ASSERT_EQUAL_INT32(0, rec.latE6);
    TEST_ASSERT_EQUAL_INT32(0, rec.lonE6);
    TEST_ASSERT_EQUAL_UINT32(0U, rec.utcSec);
    TEST_ASSERT_EQUAL_UINT32(0U, st.buildCabPayload(75000U).utcSec);
}

// Item 10: Demo mode must never overwrite saved pairing or dirty NVS pairing flags,
// and exiting demo mode must restore the exact real tractor/trailer/axle layout.
void test_demo_mode_never_overwrites_or_dirties_saved_pairing(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 12U, "3.1.0");
    st.setFleetKeyStatus(true, "F1E2");
    st.setPairedTractor(0xA10F00U, "TR_REAL");
    st.setPairedTrailer(0xB20100U, "TL_REAL");
    st.setTrailerAxleLayout(2U, 1U, 2U);
    st.update(55000U);
    // Emit one real record before entering demo so we verify recSeq stays monotonic across demo!
    cab::IngestRecordBin preRec{};
    TEST_ASSERT_TRUE(st.popPendingRecord(preRec));
    TEST_ASSERT_EQUAL_UINT32(1U, preRec.recSeq);

    // Enter demo mode: DemoScript overwrites RAM tractor/trailer with demo IDs
    cab::DemoScript demo;
    demo.resetLoop(st, 60000U);
    TEST_ASSERT_TRUE(st.isDemoMode());
    TEST_ASSERT_EQUAL_UINT32(0x100001U, st.snapshot().tractor.moduleId24);
    TEST_ASSERT_EQUAL_UINT32(0x200042U, st.snapshot().trailer.moduleId24);
    TEST_ASSERT_FALSE(st.consumePairingDirty());

    // Step demo and interact with trailer picker menu while in demo mode
    demo.stepLoop(st, 61000U);
    st.onButtonShort(61100U); // SCR_MAIN -> SCR_MENU (cursor 0 = Причіп)
    st.onKnobPress(61200U);   // SCR_MENU -> SCR_MENU_TRAILER
    st.onKnobPress(61300U);   // Select demo trailer in menu
    TEST_ASSERT_FALSE(st.consumePairingDirty());
    TEST_ASSERT_FALSE(st.consumeImmediateCabTxRequest());

    // Exit demo mode: real pairing, axle layout, and fleet key must be restored intact
    st.setDemoMode(false);
    TEST_ASSERT_FALSE(st.isDemoMode());
    TEST_ASSERT_FALSE(st.consumePairingDirty());
    const cab::CabSnapshot snap = st.snapshot();
    TEST_ASSERT_EQUAL_UINT32(0xA10F00U, snap.tractor.moduleId24);
    TEST_ASSERT_EQUAL_STRING("TR_REAL", snap.tractor.assetId);
    TEST_ASSERT_EQUAL_UINT32(0xB20100U, snap.trailer.moduleId24);
    TEST_ASSERT_EQUAL_STRING("TL_REAL", snap.trailer.assetId);
    TEST_ASSERT_EQUAL_UINT8(2U, snap.trailer.axleTotalCount);
    TEST_ASSERT_EQUAL_UINT8(1U, snap.trailer.axle1Num);
    TEST_ASSERT_EQUAL_UINT8(2U, snap.trailer.axle2Num);
    TEST_ASSERT_TRUE(snap.fleetKeySet);
    TEST_ASSERT_EQUAL_STRING("F1E2", snap.fleetKeyFp);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, snap.highestSeverity);

    // Verify next production record keeps advancing recSeq (no duplicate IDs!)
    st.update(120000U);
    cab::IngestRecordBin postRec{};
    TEST_ASSERT_TRUE(st.popPendingRecord(postRec));
    TEST_ASSERT_EQUAL_UINT32(2U, postRec.recSeq);
}

// Items 12 & 13: HTTPS upload blocked until Root CA loaded, +CCLK timezone offset
// converted to UTC (rejecting unset RTC 70/80), and `asset` character validation.
void test_https_tls_gate_cclk_timezone_and_asset_id_validation(void) {
    // Item 12: TLS gate for ingest URLs
    TEST_ASSERT_TRUE(cab::isHttpsUrl("https://api.techbit.ua/api/ingest"));
    TEST_ASSERT_TRUE(cab::isHttpsUrl("HTTPS://API.TECHBIT.UA/api/ingest"));
    TEST_ASSERT_FALSE(cab::isHttpsUrl("http://127.0.0.1:8787/api/ingest"));
    TEST_ASSERT_FALSE(cab::canSendIngestWithTls("https://api.techbit.ua/api/ingest", false));
    TEST_ASSERT_FALSE(cab::canSendIngestWithTls("HTTPS://api.techbit.ua/api/ingest", false));
    TEST_ASSERT_TRUE(cab::canSendIngestWithTls("https://api.techbit.ua/api/ingest", true));
    TEST_ASSERT_TRUE(cab::canSendIngestWithTls("http://127.0.0.1:8787/api/ingest", false));
    TEST_ASSERT_FALSE(cab::canSendIngestWithTls("", true));
    TEST_ASSERT_FALSE(cab::canSendIngestWithTls(nullptr, true));

    // Item 13A: +CCLK timezone conversion (quarter-hours) -> UTC
    uint32_t utc = 0U;
    // Kyiv winter UTC+2 (+08 quarters -> subtract 7200 s)
    TEST_ASSERT_TRUE(cab::parseModemCclkUtc("\r\n+CCLK: \"26/12/22,18:00:00+08\"\r\nOK\r\n", utc));
    TEST_ASSERT_EQUAL_UINT32(cab::utcDateTimeToEpoch(2026, 12, 22, 16, 0, 0), utc);

    // Kyiv summer UTC+3 (+12 quarters -> crosses midnight back to previous day!)
    TEST_ASSERT_TRUE(cab::parseModemCclkUtc("+CCLK: \"26/07/15,01:30:00+12\"", utc));
    TEST_ASSERT_EQUAL_UINT32(cab::utcDateTimeToEpoch(2026, 7, 14, 22, 30, 0), utc);

    // Negative timezone UTC-5 (-20 quarters -> crosses midnight forward to next day!)
    TEST_ASSERT_TRUE(cab::parseModemCclkUtc("+CCLK: \"26/12/22,22:00:00-20\"", utc));
    TEST_ASSERT_EQUAL_UINT32(cab::utcDateTimeToEpoch(2026, 12, 23, 3, 0, 0), utc);

    // Zero offset (+00) and omitted offset
    TEST_ASSERT_TRUE(cab::parseModemCclkUtc("+CCLK: \"26/12/22,16:00:00+00\"", utc));
    TEST_ASSERT_EQUAL_UINT32(cab::utcDateTimeToEpoch(2026, 12, 22, 16, 0, 0), utc);
    TEST_ASSERT_TRUE(cab::parseModemCclkUtc("+CCLK:\"26/12/22,16:00:00\"", utc));
    TEST_ASSERT_EQUAL_UINT32(cab::utcDateTimeToEpoch(2026, 12, 22, 16, 0, 0), utc);

    // Reject unset SIMCom RTC defaults (70/01/01 = 1970, 80/01/06 = 1980), bad tz, bad dates
    TEST_ASSERT_FALSE(cab::parseModemCclkUtc("+CCLK: \"70/01/01,00:00:12+00\"", utc));
    TEST_ASSERT_FALSE(cab::parseModemCclkUtc("+CCLK: \"80/01/06,00:00:00+00\"", utc));
    TEST_ASSERT_FALSE(cab::parseModemCclkUtc("+CCLK: \"26/12/22,16:00:00+60\"", utc));
    TEST_ASSERT_FALSE(cab::parseModemCclkUtc("+CCLK: \"26/02/29,12:00:00+00\"", utc)); // 2026 is not leap
    TEST_ASSERT_FALSE(cab::parseModemCclkUtc("+CCLK: \"26/13/01,12:00:00+00\"", utc));
    TEST_ASSERT_FALSE(cab::parseModemCclkUtc("+CCLK: \"26/12/22,16:00:00+08x\"", utc));

    // Item 13B: Server-compatible asset ID validation (^[A-Za-z0-9_.-]{1,7}$)
    TEST_ASSERT_TRUE(rules::isValidAssetId("TR_001", 7U));
    TEST_ASSERT_TRUE(rules::isValidAssetId("TL-04.2", 7U));
    TEST_ASSERT_TRUE(rules::isValidAssetId("A", 7U));
    TEST_ASSERT_FALSE(rules::isValidAssetId("", 7U));
    TEST_ASSERT_FALSE(rules::isValidAssetId(nullptr, 7U));
    TEST_ASSERT_FALSE(rules::isValidAssetId("TR_00123", 7U));  // > 7 chars
    TEST_ASSERT_FALSE(rules::isValidAssetId("TR 01", 7U));     // space
    TEST_ASSERT_FALSE(rules::isValidAssetId("TR\"01", 7U));    // JSON quote
    TEST_ASSERT_FALSE(rules::isValidAssetId("TR,01", 7U));     // CSV separator
    TEST_ASSERT_FALSE(rules::isValidAssetId("TR/01", 7U));     // slash
    TEST_ASSERT_FALSE(rules::isValidAssetId("\xD0\xA4\x31", 7U)); // UTF-8 Cyrillic
}

// Item 14: v1 unmapped nodes remain SLOT_UNASSIGNED until explicitly mapped, and
// Bluetooth MAP: supports optional L/R side with exclusive slot conflict eviction.
void test_v1_unmapped_nodes_stay_unassigned_and_ble_map_parses_side(void) {
    rules::RuleEngine engine;
    engine.init();

    // Telemetry from unseen tractor & trailer nodes WITHOUT assignNodeSlot -> must stay SLOT_UNASSIGNED
    const uint32_t t0 = 2000U;
    engine.onAxleTelemetry(singleSensorFrame(0xAA1101U, 34.0f, 1.0f), false, t0);
    engine.onAxleTelemetry(singleSensorFrame(0xAA1102U, 35.0f, 1.1f), false, t0);
    engine.onAxleTelemetry(singleSensorFrame(0xBB2201U, 33.0f, 1.0f), true, t0);
    engine.update(t0);

    const rules::TrackedAxleNode* nodes = engine.nodes();
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_UNASSIGNED, nodes[0].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_UNASSIGNED, nodes[1].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_UNASSIGNED, nodes[2].slot);

    // Bluetooth MAP: parser (with optional C3_ prefix, separator, and L/R/B side)
    uint32_t nid = 0U;
    rules::WheelSlot slot = rules::SLOT_UNASSIGNED;
    rules::WheelSide side = rules::SIDE_BOTH;

    TEST_ASSERT_TRUE(rules::parseBleMapCommand("MAP:AA1101=1L", nid, slot, side));
    TEST_ASSERT_EQUAL_UINT32(0xAA1101U, nid);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRACTOR_A1, slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SIDE_LEFT, side);
    TEST_ASSERT_TRUE(engine.mapNodeSlotExclusive(nid, slot, side));

    TEST_ASSERT_TRUE(rules::parseBleMapCommand("MAP:C3_AA1102=1:r\r\n", nid, slot, side));
    TEST_ASSERT_EQUAL_UINT32(0xAA1102U, nid);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRACTOR_A1, slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SIDE_RIGHT, side);
    TEST_ASSERT_TRUE(engine.mapNodeSlotExclusive(nid, slot, side));

    TEST_ASSERT_TRUE(rules::parseBleMapCommand("MAP:BB2201=4", nid, slot, side));
    TEST_ASSERT_EQUAL_UINT32(0xBB2201U, nid);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRAILER_A2, slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SIDE_BOTH, side);
    TEST_ASSERT_TRUE(engine.mapNodeSlotExclusive(nid, slot, side));

    TEST_ASSERT_TRUE(rules::parseBleMapCommand("MAP:BB2201=3 R ", nid, slot, side));
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRAILER_A1, slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SIDE_RIGHT, side);

    // Malformed BLE MAP commands must be rejected
    TEST_ASSERT_FALSE(rules::parseBleMapCommand("MAP:000000=1", nid, slot, side));
    TEST_ASSERT_FALSE(rules::parseBleMapCommand("MAP:AA1101=6L", nid, slot, side));
    TEST_ASSERT_FALSE(rules::parseBleMapCommand("MAP:AA1101=0", nid, slot, side));
    TEST_ASSERT_FALSE(rules::parseBleMapCommand("MAP:AA1101=1X", nid, slot, side));
    TEST_ASSERT_FALSE(rules::parseBleMapCommand("MAP:ZZZZZZ=1", nid, slot, side));
    TEST_ASSERT_FALSE(rules::parseBleMapCommand("NOPE:AA1101=1", nid, slot, side));

    // L + R single-sensor nodes on SLOT_TRACTOR_A1 coexist and pair cleanly
    engine.update(3000U);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRACTOR_A1, nodes[0].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SIDE_LEFT, nodes[0].side);
    TEST_ASSERT_TRUE(nodes[0].pairedNow);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRACTOR_A1, nodes[1].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SIDE_RIGHT, nodes[1].side);
    TEST_ASSERT_TRUE(nodes[1].pairedNow);

    // Mapping a two-channel SIDE_BOTH node onto SLOT_TRACTOR_A1 evicts both L and R occupants
    TEST_ASSERT_TRUE(engine.mapNodeSlotExclusive(0xAA1103U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH));
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_UNASSIGNED, nodes[0].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_UNASSIGNED, nodes[1].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRACTOR_A1, nodes[3].slot);

    // Mapping a SIDE_LEFT node onto SLOT_TRACTOR_A1 evicts the SIDE_BOTH occupant
    TEST_ASSERT_TRUE(engine.mapNodeSlotExclusive(0xAA1101U, rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT));
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRACTOR_A1, nodes[0].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_UNASSIGNED, nodes[3].slot);

    // Table full (12 nodes): unseen node must fail WITHOUT evicting existing occupant of SLOT_TRACTOR_A1!
    for (uint32_t k = 0; k < kMaxTrackedNodes; ++k) {
        engine.onAxleTelemetry(singleSensorFrame(0xCC0001U + k, 34.0f, 1.0f), false, 4000U);
    }
    TEST_ASSERT_FALSE(engine.mapNodeSlotExclusive(0xDD9999U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH));
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRACTOR_A1, nodes[0].slot);
    TEST_ASSERT_EQUAL_UINT8(rules::SIDE_LEFT, nodes[0].side);
}

// Item 16: cab_unit_v2 Protocol v3 decryption & tracked-axle population (3-axle trailer & single-axle)
void test_cab_unit_v2_protocol_v3_axle_population(void) {
    const uint8_t key[crypto::kKeyLen] = {
        0x10, 0x21, 0x32, 0x43, 0x54, 0x65, 0x76, 0x87,
        0x98, 0xA9, 0xBA, 0xCB, 0xDC, 0xED, 0xFE, 0x0F
    };

    blelr2::PacketHeaderV3 txHdr{};
    txHdr.senderId24 = 0xB20100U;
    txHdr.bootCount  = 4U;
    txHdr.seq        = 19U;

    blelr2::ModulePayloadV3 txBody{};
    txBody.role           = blelr2::ROLE_TRAILER;
    std::snprintf(txBody.assetId, sizeof(txBody.assetId), "TL_042");
    txBody.driverSeverity = rules::SEV_RED;
    txBody.alarmId        = 7U;
    txBody.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(txBody.wheelCode, sizeof(txBody.wheelCode), "P3-R");
    txBody.axleTotalCount = 3U;
    txBody.axle1Num       = 2U;
    txBody.axle2Num       = 3U;
    txBody.vinDeciV       = 274U;
    txBody.moduleFlags    = blelr2::MOD_FLAG_TRUCK_CLASS;
    txBody.uptimeSec      = 420U;

    // Channel 1 (axle 2): P2-L has YELLOW (ALARM_HOT), P2-R normal
    txBody.wheels[0] = {720, 210, 32, 18, 190,
                        static_cast<uint8_t>(blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_ALARM_HOT)};
    txBody.wheels[1] = {410, 105, 29, 14, 180, blelr2::WHL_FLAG_TEMP_OK};
    // Channel 2 (axle 3): P3-R has RED (ALARM_HOT | ALARM_RED)
    txBody.wheels[2] = {430, 110, 30, 15, 185, blelr2::WHL_FLAG_TEMP_OK};
    txBody.wheels[3] = {1085, 680, 64, 52, 950,
                        static_cast<uint8_t>(blelr2::WHL_FLAG_TEMP_OK |
                                             blelr2::WHL_FLAG_ALARM_HOT |
                                             blelr2::WHL_FLAG_ALARM_RED)};

    uint8_t wire[blelr2::kModuleWireSizeV3] = {};
    TEST_ASSERT_TRUE(blelr2::sealModulePacketV3(txHdr, txBody, key, wire));

    blelr2::PacketHeaderV3 rxHdr{};
    blelr2::ModulePayloadV3 rxBody{};
    TEST_ASSERT_TRUE(blelr2::openModulePacketV3(wire, sizeof(wire), key, rxHdr, rxBody));

    rules::TrackedAxleNode ax1{}, ax2{};
    blelr2::populateTrackedAxlesFromBleV3(rxHdr.senderId24, rxHdr.seq, rxBody, 15000U, ax1, ax2);

    TEST_ASSERT_TRUE(ax1.used);
    TEST_ASSERT_TRUE(ax1.online);
    TEST_ASSERT_TRUE(ax1.fromTrailer);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRAILER_A2, ax1.slot);
    TEST_ASSERT_FALSE(ax1.redLatched);
    TEST_ASSERT_TRUE(ax1.yellowLatched);
    TEST_ASSERT_FLOAT_WITHIN(0.1f, 72.0f, ax1.telemetry.tempLeftC);

    TEST_ASSERT_TRUE(ax2.used);
    TEST_ASSERT_TRUE(ax2.online);
    TEST_ASSERT_EQUAL_UINT8(rules::SLOT_TRAILER_A3, ax2.slot);
    TEST_ASSERT_TRUE(ax2.redLatched);
    TEST_ASSERT_TRUE(ax2.yellowLatched);
    TEST_ASSERT_TRUE(ax2.rightIsHotSide);
    TEST_ASSERT_FLOAT_WITHIN(0.1f, 108.5f, ax2.telemetry.tempRightC);

    // Single-axle module (axle2Num == 0) must clear ax2.used
    rxBody.axle2Num = 0U;
    blelr2::populateTrackedAxlesFromBleV3(rxHdr.senderId24, rxHdr.seq, rxBody, 16000U, ax1, ax2);
    TEST_ASSERT_TRUE(ax1.used);
    TEST_ASSERT_FALSE(ax2.used);
}

// ============================================================================
// Security: what a radio, a GPS spoofer or a forgotten switch must not be able to hide
// ============================================================================

static blelr2::ModulePayloadV3 securityBody(bool trailer, uint8_t extraWheelFlags = 0U) {
    blelr2::ModulePayloadV3 b{};
    b.role = trailer ? blelr2::ROLE_TRAILER : blelr2::ROLE_TRACTOR;
    std::snprintf(b.assetId, sizeof(b.assetId), "%s", trailer ? "TL_042" : "TR_001");
    std::snprintf(b.wheelCode, sizeof(b.wheelCode), "OK");
    b.axleTotalCount = trailer ? 3U : 2U;
    b.axle1Num       = trailer ? 2U : 1U;
    b.axle2Num       = trailer ? 3U : 2U;
    for (auto& w : b.wheels) {
        w.tempDeciC  = 300;
        w.wheelFlags = blelr2::WHL_FLAG_TEMP_OK | extraWheelFlags;
    }
    return b;
}

static void securityHear(cab::CabState& st, uint32_t id, const blelr2::ModulePayloadV3& b, uint32_t nowMs) {
    blelr2::PacketHeaderV3 h{};
    h.senderId24 = id;
    h.bootCount  = 1U;
    h.seq        = nowMs / 100U + 1U;
    st.onModulePacket(h, b, -60, nowMs);
}

static cab::GnssTelemetry securityFix(uint16_t speedX10) {
    cab::GnssTelemetry g{};
    g.quality     = 2U;
    g.speedKmhX10 = speedX10;
    g.utcSec      = 1797674400UL;
    g.latDeg      = 49.84;
    g.lonDeg      = 24.03;
    return g;
}

static int securityCountRecords(cab::CabState& st, cab::IngestRecType type, bool unbound) {
    int n = 0;
    cab::IngestRecordBin r{};
    while (st.popPendingRecord(r)) {
        n += (r.type == type && ((r.flags & cab::REC_FLAG_UNBOUND) != 0U) == unbound) ? 1 : 0;
    }
    return n;
}

// A truck on the road whose first record has already gone
static void startTrip(cab::CabState& st) {
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");
    securityHear(st, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), 900U);
    securityHear(st, 0x200042U, securityBody(true, blelr2::WHL_FLAG_MOVING), 1000U);
    st.onGnssUpdate(securityFix(800U), 1000U);
    st.update(1000U);
    TEST_ASSERT_EQUAL_INT(1, securityCountRecords(st, cab::REC_STATE, false));
    TEST_ASSERT_FALSE(st.consumeImmediateUploadRequest());
}

void test_security_paired_module_silent_since_power_on_is_reported(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");
    int lostTrailer = 0;
    uint32_t beepsBefore = 0U;
    for (uint32_t t = 1000U; t <= 130000U; t += 1000U) {
        securityHear(st, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), t);
        st.onGnssUpdate(securityFix(800U), t);
        st.update(t);
        if (t == 119000U) {
            TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_NONE, st.snapshot().trailer.link);
            beepsBefore = st.snapshot().buzzerTriggerSeq;
        }
        cab::IngestRecordBin r{};
        while (st.popPendingRecord(r)) {
            if (r.type == cab::REC_MODULE_LOST) {
                TEST_ASSERT_EQUAL_STRING("P0", r.alarmWheelCode);
                ++lostTrailer;
            }
        }
    }
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, st.snapshot().trailer.link);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_OK, st.snapshot().tractor.link);
    TEST_ASSERT_EQUAL_INT(1, lostTrailer);
    TEST_ASSERT_EQUAL_UINT32(beepsBefore + 1U, st.snapshot().buzzerTriggerSeq);

    // A trailer chosen later gets its own two minutes
    st.setPairedTrailer(0x200043U, "TL_043");
    for (uint32_t t = 131000U; t <= 240000U; t += 1000U) st.update(t);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_NONE, st.snapshot().trailer.link);
    for (uint32_t t = 241000U; t <= 255000U; t += 1000U) st.update(t);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, st.snapshot().trailer.link);

    // Driving without a trailer is not a lost trailer
    st.setPairedTrailer(0U, nullptr);
    for (uint32_t t = 256000U; t <= 400000U; t += 1000U) st.update(t);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_NONE, st.snapshot().trailer.link);
}

void test_security_fake_gps_standstill_does_not_mute_bearing_rules(void) {
    // The norm was learned at 80 km/h. Then GPS says 0 km/h although the wheels keep shaking as before.
    TwoAxleTrip trip;
    trip.e.setVehicleSpeed(true, 80.0f);
    for (int i = 0; i < 200; ++i) trip.sec({30, 1.4f}, {30, 1.4f}, {30, 1.4f}, {30, 1.4f});
    TEST_ASSERT_TRUE(trip.e.nodes()[0].baseLeft.ready);
    const uint32_t learned = trip.e.nodes()[0].baseLeft.samples;
    trip.e.setVehicleSpeed(true, 0.0f);
    for (int i = 0; i < 90; ++i) trip.sec({30, 3.0f}, {30, 1.4f}, {30, 1.4f}, {30, 1.4f});
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, trip.e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("BASELINE_ZSCORE_DRIFT", trip.e.nodes()[0].lastReason);
    TEST_ASSERT_EQUAL_UINT32(learned, trip.e.nodes()[0].baseLeft.samples);

    // A real stop with the engine idling stays a stop
    TwoAxleTrip parked;
    parked.e.setVehicleSpeed(true, 80.0f);
    for (int i = 0; i < 200; ++i) parked.sec({30, 1.4f}, {30, 1.4f}, {30, 1.4f}, {30, 1.4f});
    parked.e.setVehicleSpeed(true, 0.0f);
    for (int i = 0; i < 60; ++i) parked.sec({30, 0.1f}, {30, 0.1f}, {30, 0.1f}, {30, 0.1f});
    for (int i = 0; i < 60; ++i) {
        parked.sec({30, 0.6f}, {30, 0.6f}, {30, 0.6f}, {30, 0.6f});
        TEST_ASSERT_FALSE(parked.e.nodes()[0].baseLeft.moving);
    }
}

void test_security_fake_gps_standstill_does_not_silence_the_cab(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");
    uint32_t t = 1000U;
    for (; t <= 420000U; t += 1000U) {
        securityHear(st, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), t);
        securityHear(st, 0x200042U, securityBody(true, blelr2::WHL_FLAG_MOVING), t);
        st.onGnssUpdate(securityFix(0U), t);
        st.update(t);
    }
    TEST_ASSERT_FALSE(st.snapshot().parkedScreenOff);
    const uint32_t beeps = st.snapshot().buzzerTriggerSeq;
    blelr2::ModulePayloadV3 yellow = securityBody(true, blelr2::WHL_FLAG_MOVING);
    yellow.driverSeverity = rules::SEV_YELLOW;
    yellow.alarmId        = 7U;
    yellow.reasonCode     = blelr2::REASON_ML_BEARING_IMPULSE;
    std::snprintf(yellow.wheelCode, sizeof(yellow.wheelCode), "P2-L");
    securityHear(st, 0x200042U, yellow, t);
    st.update(t);
    TEST_ASSERT_EQUAL_UINT32(beeps + 1U, st.snapshot().buzzerTriggerSeq);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_YELLOW_ONCE, st.snapshot().buzzerPattern);

    // Engine idling shakes only the tractor: with a quiet trailer behind it the truck is parked
    cab::CabState still;
    still.init(0xA1B2C3U, 5U, "3.2.0");
    still.setPairedTractor(0x100001U, "TR_001");
    still.setPairedTrailer(0x200042U, "TL_042");
    for (t = 1000U; t <= 420000U; t += 1000U) {
        securityHear(still, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), t);
        securityHear(still, 0x200042U, securityBody(true), t);
        still.onGnssUpdate(securityFix(0U), t);
        still.update(t);
    }
    TEST_ASSERT_TRUE(still.snapshot().parkedScreenOff);
}

void test_security_impossible_gps_values_never_reach_a_record(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    securityHear(st, 0x100001U, securityBody(false), 1000U);
    st.onGnssUpdate(securityFix(9000U), 1000U); // 900 km/h
    st.update(1000U);
    TEST_ASSERT_EQUAL_UINT16(blelr2::kSpeedUnknown, st.snapshot().gnss.speedKmhX10);
    cab::IngestRecordBin r{};
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_UINT16(blelr2::kSpeedUnknown, r.speedKmhX10);

    // Coordinates outside the globe are no fix at all
    cab::GnssTelemetry off = securityFix(500U);
    off.latDeg = 4000.0;
    st.onGnssUpdate(off, 2000U);
    TEST_ASSERT_EQUAL_UINT8(0U, st.snapshot().gnss.quality);

    // A record written by an older firmware leaves the queue with the speed marked as unknown
    r.speedKmhX10 = 9000U;
    cab::finalizeIngestRecord(r);
    static char json[cab::kIngestBatchJsonCap];
    TEST_ASSERT_TRUE(cab::formatIngestBatchJson("CAB_A1B2C3", "3.2.0", &r, 1U, json, sizeof(json)) > 0U);
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"kmh\":-1,"));
}

void test_security_foreign_alarms_cannot_push_out_our_own(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    st.setPairedTrailer(0x200042U, "TL_042");
    blelr2::ModulePayloadV3 red = securityBody(true);
    red.driverSeverity = rules::SEV_RED;
    red.alarmId        = 3U;
    red.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(red.wheelCode, sizeof(red.wheelCode), "P2-L");
    securityHear(st, 0x200042U, red, 1000U);
    // Seven neighbours take turns and renew their alarm every second, before the modem task empties the ring
    for (uint32_t i = 0U; i < 140U; ++i) {
        red.alarmId = static_cast<uint16_t>(i / 7U + 1U);
        securityHear(st, 0x300000U + i % 7U, red, 1100U + i * 140U);
    }
    cab::CabState copy = st;
    TEST_ASSERT_EQUAL_INT(1, securityCountRecords(copy, cab::REC_ALARM, false));
    TEST_ASSERT_TRUE(securityCountRecords(st, cab::REC_ALARM, true) <= 6);

    // An hour of the same: about one foreign record a minute, not one a second
    int foreign = 0;
    for (uint32_t i = 0U; i < 3600U; ++i) {
        red.alarmId = static_cast<uint16_t>(i / 7U + 100U);
        securityHear(st, 0x300000U + i % 7U, red, 30000U + i * 1000U);
        foreign += securityCountRecords(st, cab::REC_ALARM, true);
    }
    TEST_ASSERT_TRUE(foreign >= 50 && foreign <= 70);
}

void test_security_own_modules_keep_their_replay_counters(void) {
    using Guard = blelr2::ReplayGuardV3;
    constexpr uint8_t kMod = blelr2::kPktTypeModule;
    Guard g;
    g.setOwn(0U, kMod, 0x100001U);
    g.setOwn(1U, kMod, 0x200042U);
    TEST_ASSERT_TRUE(g.accept(kMod, 0x200042U, 5U, 700U));
    // Recordings of twenty other fleet modules fill the common table and more
    for (uint32_t i = 0U; i < 20U; ++i) TEST_ASSERT_TRUE(g.accept(kMod, 0x300000U + i, 1U, 1U));
    TEST_ASSERT_FALSE(g.accept(kMod, 0x200042U, 5U, 699U));
    TEST_ASSERT_FALSE(g.accept(kMod, 0x200042U, 4U, 9999U));

    // The screen restarts: counters come back from NVS, yesterday's recording does not pass
    Guard after;
    after.setOwn(1U, kMod, 0x200042U);
    after.restore(kMod, 0x200042U, 5U, 700U);
    TEST_ASSERT_FALSE(after.accept(kMod, 0x200042U, 5U, 700U));
    TEST_ASSERT_FALSE(after.accept(kMod, 0x200042U, 5U, 10U));
    TEST_ASSERT_TRUE(after.accept(kMod, 0x200042U, 5U, 701U));
    after.restore(kMod, 0x200042U, 5U, 700U); // An older value never moves the limit back
    TEST_ASSERT_FALSE(after.accept(kMod, 0x200042U, 5U, 701U));
    TEST_ASSERT_TRUE(after.accept(kMod, 0x200042U, 5U, 702U));

    // Choosing another trailer and the first one again forgets neither
    after.accept(kMod, 0x200077U, 8U, 50U);
    after.setOwn(1U, kMod, 0x200077U);
    TEST_ASSERT_FALSE(after.accept(kMod, 0x200077U, 8U, 50U));
    TEST_ASSERT_FALSE(after.accept(kMod, 0x200042U, 5U, 702U));
    after.setOwn(1U, kMod, 0x200042U);
    TEST_ASSERT_FALSE(after.accept(kMod, 0x200042U, 5U, 702U));
    TEST_ASSERT_TRUE(after.accept(kMod, 0x200042U, 6U, 1U));
}

void test_security_delayed_playback_of_a_jammed_module_is_refused(void) {
    constexpr uint8_t kMod = blelr2::kPktTypeModule;
    blelr2::ReplayGuardV3 g;
    g.setOwn(1U, kMod, 0x200042U);
    // Uptime runs together with our time, give or take the odd second
    uint32_t t = 10000U, seq = 0U;
    for (; t < 600000U; t += 5000U) {
        TEST_ASSERT_TRUE(g.accept(kMod, 0x200042U, 3U, ++seq, (t + 50000U) / 1000U, t));
    }
    // Jammed from here on: every packet was recorded and is played back two minutes later
    TEST_ASSERT_FALSE(g.accept(kMod, 0x200042U, 3U, seq + 1U, (t + 50000U) / 1000U, t + 120000U));
    TEST_ASSERT_FALSE(g.accept(kMod, 0x200042U, 3U, seq + 40U, (t + 250000U) / 1000U, t + 320000U));
    // The real module, heard again, is welcome at once; so is its restart
    TEST_ASSERT_TRUE(g.accept(kMod, 0x200042U, 3U, seq + 90U, (t + 450000U + 50000U) / 1000U, t + 450000U));
    TEST_ASSERT_TRUE(g.accept(kMod, 0x200042U, 4U, 1U, 2U, t + 460000U));

    // Two months without a restart: millis() wraps on both sides and the crystals drift apart by 80 ppm
    blelr2::ReplayGuardV3 longRun;
    longRun.setOwn(1U, kMod, 0x200042U);
    seq = 0U;
    for (uint64_t ms = 5000U; ms < 60ULL * 86400000ULL; ms += 60000U) {
        const uint32_t modMs = static_cast<uint32_t>(ms - ms * 80U / 1000000U + 1234567U);
        TEST_ASSERT_TRUE(longRun.accept(kMod, 0x200042U, 1U, ++seq, modMs / 1000U, static_cast<uint32_t>(ms)));
    }
}

void test_security_module_refuses_old_packets_of_a_former_cab(void) {
    constexpr uint32_t kNow = 1797674400UL;
    blelr2::CabClockGuard c;
    TEST_ASSERT_TRUE(c.check(0U, true, 500U)); // A cab without GPS brings neither time nor speed
    TEST_ASSERT_FALSE(c.known());
    TEST_ASSERT_TRUE(c.check(kNow, true, 1000U));
    TEST_ASSERT_TRUE(c.check(kNow + 59U, true, 61000U));
    TEST_ASSERT_FALSE(c.check(kNow - 86400U, true, 62000U)); // Yesterday's recording
    TEST_ASSERT_FALSE(c.check(kNow - 30U, true, 65000U));    // Even one that is only a minute and a half old
    TEST_ASSERT_UINT32_WITHIN(2U, kNow + 63U, c.now(65000U));
    // A neighbour with faked GPS cannot throw the clock into the future, our own cab may correct it
    TEST_ASSERT_FALSE(c.check(kNow + 1000000U, false, 66000U));
    TEST_ASSERT_TRUE(c.check(kNow + 65U, false, 66000U));
    TEST_ASSERT_TRUE(c.check(kNow + 7200U, true, 67000U));

    // After a power cut the last known time still holds
    blelr2::CabClockGuard rebooted;
    rebooted.setFloor(kNow);
    TEST_ASSERT_FALSE(rebooted.check(kNow - 86400U, true, 1000U));
    TEST_ASSERT_TRUE(rebooted.check(kNow + 30U * 86400U, true, 2000U));

    // Spoofing once moved our clock a year ahead. The cab tells the right time again: ten minutes later we agree
    blelr2::CabClockGuard spoofed;
    TEST_ASSERT_TRUE(spoofed.check(kNow + 31536000U, true, 0U));
    uint32_t t = 5000U;
    while (t < 700000U && !spoofed.check(kNow + t / 1000U, true, t)) t += 5000U;
    TEST_ASSERT_UINT32_WITHIN(5000U, 605000U, t);
    TEST_ASSERT_UINT32_WITHIN(2U, kNow + t / 1000U, spoofed.now(t));
}

void test_security_muted_module_is_visible_to_driver_and_dispatcher(void) {
    cab::CabState st;
    startTrip(st);
    blelr2::ModulePayloadV3 b = securityBody(true);
    cab::IngestRecordBin r{};
    b.extFlags = blelr2::MOD_EXT_ALARMS_MUTED;
    securityHear(st, 0x200042U, b, 2000U);
    securityHear(st, 0x200042U, b, 7000U);
    TEST_ASSERT_TRUE(st.snapshot().trailer.alarmsMuted);
    TEST_ASSERT_FALSE(st.snapshot().tractor.alarmsMuted);
    TEST_ASSERT_TRUE(st.popPendingRecord(r)); // At once, and once
    TEST_ASSERT_TRUE((r.flags & cab::REC_FLAG_ALARMS_MUTED) != 0U);
    static char json[cab::kIngestBatchJsonCap];
    cab::formatIngestBatchJson("CAB_A1B2C3", "3.2.0", &r, 1U, json, sizeof(json));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "],\"muted\":true}]}"));
    TEST_ASSERT_FALSE(st.popPendingRecord(r));
    b.extFlags = 0U;
    securityHear(st, 0x200042U, b, 12000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_UINT8(0U, r.flags & cab::REC_FLAG_ALARMS_MUTED);
}

void test_security_ota_signature_covers_board_version_and_image(void) {
    static char resp[512];
    char sig[129];
    std::memset(sig, 'a', 128U);
    sig[128] = '\0';
    const char* fmt = "{\"ack\":[],\"fw\":{\"ver\":\"3.3.0\",\"url\":\"/api/ota/download/3.3.0\",\"sha256\":\""
                      "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\",\"size\":918432,\"sig\":\"%s\"}}";
    std::snprintf(resp, sizeof(resp), fmt, sig);
    cab::OtaOffer offer{};
    TEST_ASSERT_TRUE(cab::parseIngestOtaOffer(resp, offer));
    TEST_ASSERT_EQUAL_STRING(sig, offer.sigHex);
    char text[160];
    TEST_ASSERT_TRUE(cab::formatOtaSignedText(offer, text, sizeof(text)) > 0U);
    TEST_ASSERT_EQUAL_STRING("TechBIT-OTA|1|cab_screen_v2|3.3.0|"
                             "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef|918432", text);
    TEST_ASSERT_EQUAL_UINT32(0U, cab::formatOtaSignedText(offer, text, 40U));
    // A short signature counts as none
    sig[126] = '\0';
    std::snprintf(resp, sizeof(resp), fmt, sig);
    TEST_ASSERT_TRUE(cab::parseIngestOtaOffer(resp, offer));
    TEST_ASSERT_EQUAL_STRING("", offer.sigHex);
}

void test_security_console_pin(void) {
    CliLock l;
    TEST_ASSERT_TRUE(l.allowed(0U)); // No PIN: the bench works as before
    TEST_ASSERT_FALSE(l.setPin("12345", 0U));
    TEST_ASSERT_FALSE(l.setPin("123 456", 0U));
    TEST_ASSERT_TRUE(l.setPin("482913", 0U));
    l.lock();
    TEST_ASSERT_FALSE(l.allowed(1000U));
    TEST_ASSERT_EQUAL_UINT8(CliLock::WRONG, l.unlock("482914", 1000U));
    TEST_ASSERT_EQUAL_UINT8(CliLock::WAIT, l.unlock("482913", 2000U));
    TEST_ASSERT_EQUAL_UINT8(CliLock::WRONG, l.unlock("4829130", 3000U));
    TEST_ASSERT_EQUAL_UINT8(CliLock::WAIT, l.unlock("482913", 6000U)); // The delay doubles
    TEST_ASSERT_EQUAL_UINT8(CliLock::OK, l.unlock("482913", 7000U));
    TEST_ASSERT_TRUE(l.allowed(7000U + CliLock::kOpenMs - 1U));
    TEST_ASSERT_FALSE(l.allowed(7000U + CliLock::kOpenMs));
    TEST_ASSERT_TRUE(l.setPin("", 0U));
    TEST_ASSERT_TRUE(l.allowed(0U));
}

void test_security_own_cab_outweighs_a_neighbour_clock(void) {
    constexpr uint32_t kNow = 1797674400UL;
    blelr2::CabClockGuard c;
    TEST_ASSERT_TRUE(c.check(kNow + 90000U, false, 1000U)); // A neighbour with a wrong clock came first
    TEST_ASSERT_TRUE(c.check(kNow, true, 2000U));
    TEST_ASSERT_EQUAL_UINT32(kNow, c.now(2000U));
    TEST_ASSERT_TRUE(c.check(kNow + 5U, true, 7000U, false)); // Network time is compared, not taken
    TEST_ASSERT_FALSE(c.check(kNow - 500U, true, 8000U, false));
}

void test_security_neighbour_never_locks_our_tractor_out(void) {
    AssetLock l;
    TEST_ASSERT_TRUE(l.accept("TR_NEXT", 1000U, false)); // The neighbour at the depot is heard first
    TEST_ASSERT_FALSE(l.accept("TR_OWN", 60000U, false));
    TEST_ASSERT_TRUE(l.accept("TR_NEXT", 100000U, false));
    TEST_ASSERT_FALSE(l.accept("TR_OWN", 219999U, false));
    TEST_ASSERT_TRUE(l.accept("TR_OWN", 220000U, false)); // Out of range for two minutes: the place is free
    TEST_ASSERT_EQUAL_STRING("TR_OWN", l.current());
    TEST_ASSERT_FALSE(l.accept("TR_NEXT", 900000U, true)); // Our alarm is on the screen, our module went silent
    TEST_ASSERT_FALSE(l.isSet());
    TEST_ASSERT_EQUAL_STRING("", l.configured()); // What was only heard is never saved

    l.configure("TR_OWN");
    TEST_ASSERT_FALSE(l.accept("TR_NEXT", 9000000U, false));
    TEST_ASSERT_TRUE(l.accept("TR_OWN", 9000001U, false));
}

void test_security_clock_does_not_jump_when_a_packet_is_newer_than_now(void) {
    blelr2::CabClockGuard c;
    TEST_ASSERT_TRUE(c.check(1797674400UL, true, 5003U));
    TEST_ASSERT_EQUAL_UINT32(1797674400UL, c.now(5000U));
    TEST_ASSERT_EQUAL_UINT32(1797674410UL, c.now(15003U));
}

void test_security_counters_survive_a_trailer_swap_and_a_restart(void) {
    constexpr uint8_t kMod = blelr2::kPktTypeModule;
    blelr2::ReplayCounters nvs{};
    TEST_ASSERT_TRUE(nvs.update(0x200042U, 50U, 10U));
    TEST_ASSERT_FALSE(nvs.update(0x200042U, 50U, 69U)); // Flash is not written for every packet
    TEST_ASSERT_TRUE(nvs.update(0x200042U, 50U, 70U));
    TEST_ASSERT_TRUE(nvs.update(0x200077U, 3U, 1U)); // Another trailer for a week
    TEST_ASSERT_TRUE(nvs.update(0x100001U, 9U, 1U));

    blelr2::ReplayGuardV3 g; // The cab restarts, then the first trailer comes back
    nvs.restoreTo(g, kMod, 0x200042U);
    TEST_ASSERT_FALSE(g.accept(kMod, 0x200042U, 2U, 5000U));
    TEST_ASSERT_FALSE(g.accept(kMod, 0x200042U, 50U, 70U));
    TEST_ASSERT_TRUE(g.accept(kMod, 0x200042U, 51U, 1U));
    TEST_ASSERT_TRUE(nvs.isOlderBoot(0x200042U, 1U)); // Erased memory: `status` tells what to do
    TEST_ASSERT_FALSE(nvs.isOlderBoot(0x200099U, 1U));

    for (uint32_t i = 0U; i < 7U; ++i) nvs.update(0x200100U + i, 1U, 1U); // The oldest places are reused
    int left = 0;
    for (const auto& p : nvs.place) left += (p.id == 0x100001U) ? 1 : 0;
    TEST_ASSERT_EQUAL_INT(1, left);
}

void test_security_recording_made_while_the_cab_was_off_is_refused(void) {
    constexpr uint32_t kNow = 1797674400UL;
    blelr2::ModulePayloadV3 b{};
    b.extFlags = blelr2::MOD_EXT_ALARMS_MUTED;
    blelr2::packModuleClock(b, 4294967U, kNow);
    TEST_ASSERT_EQUAL_UINT32(4294967U, blelr2::moduleUptimeSec(b));
    TEST_ASSERT_TRUE((b.extFlags & blelr2::MOD_EXT_ALARMS_MUTED) != 0U);
    TEST_ASSERT_TRUE(blelr2::moduleTimeFits(b, kNow));
    TEST_ASSERT_TRUE(blelr2::moduleTimeFits(b, kNow + 120U));
    TEST_ASSERT_TRUE(blelr2::moduleTimeFits(b, kNow - 120U));
    TEST_ASSERT_FALSE(blelr2::moduleTimeFits(b, kNow + 240U));
    TEST_ASSERT_FALSE(blelr2::moduleTimeFits(b, kNow + 7U * 86400U));
    TEST_ASSERT_TRUE(blelr2::moduleTimeFits(b, 0U)); // The cab does not know the time
    b.extFlags = 0U;
    blelr2::packModuleClock(b, 60U, 0U); // The module does not know it
    TEST_ASSERT_EQUAL_UINT8(0U, b.extFlags);
    TEST_ASSERT_TRUE(blelr2::moduleTimeFits(b, kNow));
    for (uint32_t m = 0U; m < 40000U; ++m) { // Also where the counter starts again
        blelr2::packModuleClock(b, 1U, kNow + m * 60U);
        TEST_ASSERT_TRUE(blelr2::moduleTimeFits(b, kNow + m * 60U + 90U));
        TEST_ASSERT_FALSE(blelr2::moduleTimeFits(b, kNow + m * 60U + 600U));
    }
}

void test_security_shaking_engine_at_a_parking_place_starts_no_siren(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    blelr2::ModulePayloadV3 red = securityBody(false, blelr2::WHL_FLAG_MOVING);
    red.driverSeverity = rules::SEV_RED;
    red.alarmId        = 3U;
    red.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(red.wheelCode, sizeof(red.wheelCode), "T2-L");
    st.onGnssUpdate(securityFix(800U), 1000U);
    securityHear(st, 0x100001U, red, 1000U);
    st.onKnobPress(2000U);
    blelr2::ModulePayloadV3 parked = red;
    for (auto& w : parked.wheels) w.wheelFlags &= static_cast<uint8_t>(~blelr2::WHL_FLAG_MOVING);
    for (uint32_t t = 5000U; t <= 600000U; t += 1000U) {
        // Stopped, engine off for four minutes, then on: GPS is right, the frame shakes
        securityHear(st, 0x100001U, t < 240000U ? parked : red, t);
        st.onGnssUpdate(securityFix(0U), t);
        st.update(t);
        TEST_ASSERT_TRUE(st.snapshot().redAcked);
        TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, st.snapshot().buzzerPattern);
        cab::IngestRecordBin r{};
        while (st.popPendingRecord(r)) TEST_ASSERT_FALSE(r.type == cab::REC_MOVING_WITH_RED);
    }
}

// ============================================================================
// What the server and the driver are told: sensors, vibration, names, the first record
// ============================================================================

void test_cab_silent_knock_sensor_reaches_the_server(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    blelr2::ModulePayloadV3 b = securityBody(false);
    b.wheels[1].wheelFlags |= blelr2::WHL_FLAG_SILENT;
    b.wheels[2].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN | blelr2::WHL_FLAG_SILENT;
    b.wheels[3].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN;
    securityHear(st, 0x100001U, b, 1000U);
    st.onGnssUpdate(securityFix(800U), 1100U);
    st.update(1100U);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, st.snapshot().highestSeverity);

    cab::IngestRecordBin r{};
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    static char json[cab::kIngestBatchJsonCap];
    TEST_ASSERT_TRUE(cab::formatIngestBatchJson("CAB_A1B2C3", "3.2.0", &r, 1U, json, sizeof(json)) > 0U);
    TEST_ASSERT_NOT_NULL(std::strstr(json, "{\"w\":\"T1-L\",\"c\":30.0,\"vib\":0,\"sev\":0},"));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "{\"w\":\"T1-R\",\"c\":30.0,\"vib\":0,\"sev\":0,\"silent\":true},"));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "{\"w\":\"T2-L\",\"c\":0.0,\"vib\":0,\"sev\":2,\"open\":true,\"silent\":true},"));
    TEST_ASSERT_NOT_NULL(std::strstr(json, "{\"w\":\"T2-R\",\"c\":0.0,\"vib\":0,\"sev\":2,\"open\":true}]"));
}

// The module alarms on hits, high frequencies and the partner wheel too: "norm" next to such an alarm is not true
void test_cab_vibration_alarm_raises_the_word_only_on_its_own_wheel(void) {
    static constexpr uint8_t kReasons[] = {blelr2::REASON_ML_BEARING_IMPULSE, blelr2::REASON_BASELINE_ZSCORE,
                                           blelr2::REASON_VIB_SPIKE};
    static constexpr uint8_t kSeverities[] = {rules::SEV_YELLOW, rules::SEV_RED};
    for (const uint8_t reason : kReasons) {
        for (const uint8_t severity : kSeverities) {
            cab::CabState st;
            st.init(0xA1B2C3U, 5U, "3.2.0");
            st.setPairedTractor(0x100001U, "TR_001");
            blelr2::ModulePayloadV3 b = securityBody(false, blelr2::WHL_FLAG_MOVING);
            for (auto& w : b.wheels) w.vibRmsX100 = 90U;
            b.driverSeverity = severity;
            b.alarmId        = 7U;
            b.reasonCode     = reason;
            std::snprintf(b.wheelCode, sizeof(b.wheelCode), "T1-R");
            b.wheels[1].wheelFlags |= blelr2::WHL_FLAG_ALARM_HOT;
            if (severity == rules::SEV_RED) b.wheels[1].wheelFlags |= blelr2::WHL_FLAG_ALARM_RED;
            b.wheels[2].wheelFlags |= blelr2::WHL_FLAG_ALARM_HOT; // Hot, the reason in the packet is not about it
            securityHear(st, 0x100001U, b, 1000U);

            cab::IngestRecordBin r{};
            TEST_ASSERT_TRUE(st.popPendingRecord(r));
            TEST_ASSERT_EQUAL_UINT8(cab::REC_ALARM, r.type);
            TEST_ASSERT_EQUAL_UINT8(0U, r.wheels[0].vibLevel);
            TEST_ASSERT_EQUAL_UINT8(1U, r.wheels[1].vibLevel);
            TEST_ASSERT_EQUAL_UINT8(2U, r.wheels[2].sev);
            TEST_ASSERT_EQUAL_UINT8(0U, r.wheels[2].vibLevel);
            TEST_ASSERT_EQUAL_UINT8(0U, r.wheels[3].vibLevel);

            st.update(20000U); // The module is not heard for a while, the alarm goes on
            TEST_ASSERT_EQUAL_UINT8(cab::WHL_STALE, st.snapshot().wheels[1].visual);
            TEST_ASSERT_EQUAL_UINT8(1U, st.snapshot().wheels[1].vibLevel);

            b.wheels[1].vibRmsX100 = 900U; // Loud as well: the higher word stays
            securityHear(st, 0x100001U, b, 21000U);
            TEST_ASSERT_EQUAL_UINT8(2U, st.snapshot().wheels[1].vibLevel);

            // The module is calm: a yellow alarm is over, a red one waits for the driver
            securityHear(st, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), 22000U);
            TEST_ASSERT_EQUAL_UINT8(severity == rules::SEV_RED ? 1U : 0U, st.snapshot().wheels[1].vibLevel);
        }
    }

    // A hot wheel says nothing about its vibration
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    blelr2::ModulePayloadV3 hot = securityBody(false, blelr2::WHL_FLAG_MOVING);
    hot.driverSeverity = rules::SEV_RED;
    hot.alarmId        = 8U;
    hot.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(hot.wheelCode, sizeof(hot.wheelCode), "T1-R");
    hot.wheels[1].wheelFlags |= blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    securityHear(st, 0x100001U, hot, 1000U);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, st.snapshot().wheels[1].severity);
    TEST_ASSERT_EQUAL_UINT8(0U, st.snapshot().wheels[1].vibLevel);
}

void test_cab_cut_and_repaired_sensor_is_reported_at_once(void) {
    static constexpr uint8_t kFaults[] = {blelr2::WHL_FLAG_TEMP_OPEN, blelr2::WHL_FLAG_SILENT};
    for (const uint8_t fault : kFaults) {
        cab::CabState st;
        startTrip(st);
        const blelr2::ModulePayloadV3 whole = securityBody(false, blelr2::WHL_FLAG_MOVING);
        blelr2::ModulePayloadV3 cut = whole;
        cut.wheels[1].wheelFlags = blelr2::WHL_FLAG_MOVING | fault;

        securityHear(st, 0x100001U, cut, 5000U);
        TEST_ASSERT_TRUE(st.consumeImmediateUploadRequest());
        cab::IngestRecordBin r{};
        TEST_ASSERT_TRUE(st.popPendingRecord(r));
        TEST_ASSERT_EQUAL_UINT8(cab::REC_STATE, r.type);
        TEST_ASSERT_EQUAL_UINT8(cab::packSlotMeta(false, 1U, true), r.wheels[1].slotMeta);
        TEST_ASSERT_TRUE((r.wheels[1].flags & fault) != 0U);
        TEST_ASSERT_EQUAL_UINT8(cab::packSlotMeta(true, 3U, true), r.wheels[7].slotMeta); // The whole truck, as always
        TEST_ASSERT_FALSE(st.popPendingRecord(r));

        // Once, not with every packet
        for (uint32_t t = 6000U; t <= 40000U; t += 1000U) {
            securityHear(st, 0x100001U, cut, t);
            securityHear(st, 0x200042U, securityBody(true, blelr2::WHL_FLAG_MOVING), t);
            st.update(t);
        }
        TEST_ASSERT_FALSE(st.consumeImmediateUploadRequest());
        TEST_ASSERT_FALSE(st.popPendingRecord(r));

        // A module that is not heard has not repaired its sensor, and the same news again is no news
        for (uint32_t t = 41000U; t <= 200000U; t += 1000U) {
            securityHear(st, 0x200042U, securityBody(true, blelr2::WHL_FLAG_MOVING), t);
            st.update(t);
        }
        TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, st.snapshot().tractor.link);
        securityHear(st, 0x100001U, cut, 200100U);
        TEST_ASSERT_FALSE(st.consumeImmediateUploadRequest());
        TEST_ASSERT_EQUAL_INT(3, securityCountRecords(st, cab::REC_STATE, false)); // Those of the minute: 61, 121 and 181 s

        securityHear(st, 0x100001U, whole, 201000U);
        TEST_ASSERT_TRUE(st.consumeImmediateUploadRequest());
        TEST_ASSERT_TRUE(st.popPendingRecord(r));
        TEST_ASSERT_EQUAL_UINT8(cab::REC_STATE, r.type);
        TEST_ASSERT_EQUAL_UINT8(0U, r.wheels[1].flags & fault);
        TEST_ASSERT_FALSE(st.popPendingRecord(r));
    }
}

void test_cab_sensor_change_adds_no_record_where_another_one_tells_it(void) {
    // An alarm in the same packet already carries the wheels
    cab::CabState st;
    startTrip(st);
    blelr2::ModulePayloadV3 b = securityBody(false, blelr2::WHL_FLAG_MOVING);
    b.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN;
    b.driverSeverity       = rules::SEV_YELLOW;
    b.alarmId              = 7U;
    b.reasonCode           = blelr2::REASON_VIB_SPIKE;
    std::snprintf(b.wheelCode, sizeof(b.wheelCode), "T2-L");
    securityHear(st, 0x100001U, b, 5000U);
    securityHear(st, 0x100001U, b, 6000U);
    TEST_ASSERT_FALSE(st.consumeImmediateUploadRequest());
    cab::IngestRecordBin r{};
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_UINT8(cab::REC_ALARM, r.type);
    TEST_ASSERT_TRUE((r.wheels[1].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U);
    TEST_ASSERT_FALSE(st.popPendingRecord(r));

    // The alarm of another truck carries our wheels too, but the server does not take them from it
    startTrip(st);
    blelr2::ModulePayloadV3 cut = securityBody(false, blelr2::WHL_FLAG_MOVING);
    cut.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN;
    for (uint32_t t = 5000U; t < 9000U; t += 500U) { // Uses up the limit
        securityHear(st, 0x100001U, (t % 1000U) == 0U ? cut : securityBody(false, blelr2::WHL_FLAG_MOVING), t);
    }
    securityCountRecords(st, cab::REC_STATE, false);
    st.consumeImmediateUploadRequest();
    securityHear(st, 0x100001U, cut, 10000U);
    blelr2::ModulePayloadV3 foreign = b;
    securityHear(st, 0x300000U, foreign, 11000U);
    TEST_ASSERT_EQUAL_INT(1, securityCountRecords(st, cab::REC_ALARM, true));
    securityHear(st, 0x100001U, cut, 58000U);
    TEST_ASSERT_FALSE(st.consumeImmediateUploadRequest());
    securityHear(st, 0x100001U, cut, 66000U);
    TEST_ASSERT_TRUE(st.consumeImmediateUploadRequest());

    // Before the first record there is nothing to correct, and the demo tells the server nothing
    cab::CabState early;
    early.init(0xA1B2C3U, 5U, "3.2.0");
    early.setPairedTractor(0x100001U, "TR_001");
    early.setPairedTrailer(0x200042U, "TL_042");
    securityHear(early, 0x100001U, cut, 900U);
    TEST_ASSERT_FALSE(early.popPendingRecord(r));
    startTrip(st);
    st.setDemoMode(true);
    securityHear(st, 0x100001U, cut, 5000U);
    TEST_ASSERT_FALSE(st.consumeImmediateUploadRequest());
    TEST_ASSERT_FALSE(st.popPendingRecord(r));
}

// Without the wheels of a module the panel says that its sensors are silent, so they do not wait for the minute
void test_cab_module_new_to_the_server_is_told_at_once(void) {
    cab::CabState st;
    cab::IngestRecordBin r{};
    blelr2::ModulePayloadV3 other = securityBody(true, blelr2::WHL_FLAG_MOVING);
    std::snprintf(other.assetId, sizeof(other.assetId), "TL_777");

    // Another trailer is chosen on the way. Nothing is wrong with its sensors.
    startTrip(st);
    st.setPairedTrailer(0x200777U, nullptr);
    securityHear(st, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), 19000U);
    TEST_ASSERT_FALSE(st.popPendingRecord(r));
    for (uint32_t t = 20000U; t <= 60000U; t += 1000U) { // Once, not with every packet
        securityHear(st, 0x200777U, other, t);
        st.update(t);
        TEST_ASSERT_EQUAL_INT(t == 20000U ? 1 : 0, st.consumeImmediateUploadRequest());
        TEST_ASSERT_EQUAL_INT(t == 20000U ? 1 : 0, st.popPendingRecord(r));
    }
    TEST_ASSERT_EQUAL_UINT8(cab::REC_STATE, r.type);
    TEST_ASSERT_EQUAL_STRING("TL_777", r.trailerAsset);
    TEST_ASSERT_EQUAL_UINT8(cab::packSlotMeta(true, 3U, true), r.wheels[7].slotMeta);

    // A record that went before its first packet has told nothing about it
    startTrip(st);
    st.setPairedTrailer(0x200777U, nullptr);
    st.update(61000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_UINT8(0xFFU, r.wheels[4].slotMeta);
    other.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN; // One record is enough for both news
    securityHear(st, 0x200777U, other, 62000U);
    TEST_ASSERT_TRUE(st.consumeImmediateUploadRequest());
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_TRUE((r.wheels[5].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U);
    securityHear(st, 0x200777U, other, 63000U);
    TEST_ASSERT_FALSE(st.popPendingRecord(r));

    // The same for a module in pilot mode, one record for both news
    startTrip(st);
    st.setPairedTrailer(0x200777U, nullptr);
    other.extFlags = blelr2::MOD_EXT_ALARMS_MUTED;
    securityHear(st, 0x200777U, other, 20000U);
    TEST_ASSERT_TRUE(st.consumeImmediateUploadRequest());
    TEST_ASSERT_EQUAL_INT(1, securityCountRecords(st, cab::REC_STATE, false));

    // After the demo both modules are new again
    startTrip(st);
    st.setDemoMode(true);
    securityHear(st, 0x100001U, securityBody(false), 10000U);
    st.setDemoMode(false);
    securityHear(st, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), 20000U);
    securityHear(st, 0x200042U, securityBody(true, blelr2::WHL_FLAG_MOVING), 21000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_UINT8(0xFFU, r.wheels[4].slotMeta);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_TRUE(r.wheels[4].slotMeta != 0xFFU);
    TEST_ASSERT_FALSE(st.popPendingRecord(r));

    // The limit is the same as for a loose contact
    startTrip(st);
    for (uint32_t t = 5000U; t < 60000U; t += 1000U) {
        st.setPairedTrailer((t % 2000U) == 0U ? 0x200777U : 0x200042U, nullptr);
        securityHear(st, st.pairedTrailerId(), securityBody(true), t);
    }
    TEST_ASSERT_EQUAL_INT(4, securityCountRecords(st, cab::REC_STATE, false));
}

void test_cab_loose_contact_does_not_flood_the_server(void) {
    cab::CabState st;
    startTrip(st);
    const blelr2::ModulePayloadV3 whole = securityBody(false, blelr2::WHL_FLAG_MOVING);
    blelr2::ModulePayloadV3 cut = whole;
    cut.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN;
    int inTenSeconds = 0, inTenMinutes = 0;
    uint32_t t = 2000U;
    for (; t <= 600000U; t += 1000U) { // The contact opens and closes every second
        securityHear(st, 0x100001U, (t / 1000U) % 2U == 0U ? cut : whole, t);
        st.update(t);
        inTenMinutes += securityCountRecords(st, cab::REC_STATE, false);
        if (t == 11000U) inTenSeconds = inTenMinutes;
    }
    TEST_ASSERT_EQUAL_INT(4, inTenSeconds);
    // Four at once, then one a minute besides the one that goes every minute anyway
    TEST_ASSERT_TRUE(inTenMinutes >= 20 && inTenMinutes <= 24);

    // It stays open now. What the limit held back is told within a minute.
    bool told = false;
    for (const uint32_t end = t + 61000U; t <= end; t += 1000U) {
        securityHear(st, 0x100001U, cut, t);
        st.update(t);
        cab::IngestRecordBin r{};
        while (st.popPendingRecord(r)) told = (r.wheels[1].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U;
    }
    TEST_ASSERT_TRUE(told);
}

void test_cab_loose_contact_after_a_quiet_hour_does_not_flood_the_server(void) {
    cab::CabState st;
    startTrip(st);
    const blelr2::ModulePayloadV3 whole = securityBody(false, blelr2::WHL_FLAG_MOVING);
    blelr2::ModulePayloadV3 cut = whole;
    cut.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN;
    static constexpr uint32_t kQuietEnd = 3602000U;
    static constexpr uint32_t kFlapsEnd = kQuietEnd + 300000U;
    int  extra   = 0; // Besides the one that goes every minute anyway
    bool toldCut = false;
    for (uint32_t t = 2000U; t <= kFlapsEnd + 61000U; t += 1000U) {
        // Cut for an hour, then the contact opens and closes every second, and in the end it is whole
        const bool isCut = t <= kQuietEnd || (t < kFlapsEnd && (t / 1000U) % 2U != 0U);
        securityHear(st, 0x100001U, isCut ? cut : whole, t);
        cab::IngestRecordBin r{};
        while (st.popPendingRecord(r)) {
            extra += t > kQuietEnd ? 1 : 0;
            toldCut = (r.wheels[1].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U;
        }
        st.update(t);
        while (st.popPendingRecord(r)) toldCut = (r.wheels[1].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U;
    }
    TEST_ASSERT_LESS_OR_EQUAL_INT(4 + 5, extra); // Four at once, then one a minute
    TEST_ASSERT_GREATER_OR_EQUAL_INT(4 + 4, extra);
    TEST_ASSERT_FALSE(toldCut);
}

void test_cab_alarms_of_other_trucks_after_a_quiet_hour_do_not_flood_the_server(void) {
    cab::CabState st;
    startTrip(st);
    blelr2::ModulePayloadV3 stranger = securityBody(true);
    stranger.driverSeverity = rules::SEV_RED;
    stranger.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    stranger.alarmId        = 1U;
    std::snprintf(stranger.wheelCode, sizeof(stranger.wheelCode), "P2-L");
    securityHear(st, 0x200099U, stranger, 2000U);
    TEST_ASSERT_EQUAL_INT(1, securityCountRecords(st, cab::REC_ALARM, true));

    int sent = 0;
    for (uint32_t t = 3602000U; t < 3902000U; t += 1000U) { // An hour later a new alarm in every second
        ++stranger.alarmId;
        securityHear(st, 0x200099U, stranger, t);
        sent += securityCountRecords(st, cab::REC_ALARM, true);
    }
    TEST_ASSERT_LESS_OR_EQUAL_INT(6 + 5, sent); // Six at once, then one a minute
    TEST_ASSERT_GREATER_OR_EQUAL_INT(6 + 4, sent);
}

void test_cab_upload_time_for_alarms_and_states(void) {
    static constexpr uint32_t kFull = cab::kIngestBatchMaxRecords;
    TEST_ASSERT_FALSE(cab::isUploadDue(0U, 0U, false, 600000U)); // Nothing to send
    TEST_ASSERT_FALSE(cab::isUploadDue(0U, 0U, true, 600000U));

    TEST_ASSERT_FALSE(cab::isUploadDue(0U, 1U, false, 59999U)); // A state waits for others, up to a minute
    TEST_ASSERT_TRUE(cab::isUploadDue(0U, 1U, false, 60000U));
    TEST_ASSERT_FALSE(cab::isUploadDue(0U, kFull - 1U, false, 5000U));
    TEST_ASSERT_TRUE(cab::isUploadDue(0U, kFull, false, 5000U));

    TEST_ASSERT_TRUE(cab::isUploadDue(1U, 0U, false, 5000U)); // An alarm and an urgent state do not wait
    TEST_ASSERT_TRUE(cab::isUploadDue(0U, 1U, true, 5000U));

    TEST_ASSERT_FALSE(cab::isUploadDue(1U, kFull, true, 4999U)); // The pause between two tries is for everybody
}

void test_cab_never_sends_a_made_up_name(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0xA10F00U, nullptr);
    st.setPairedTrailer(0xB20100U, "");
    st.update(55000U);
    // The driver sees something short, the server is told that the names are not known
    TEST_ASSERT_EQUAL_STRING("TR_F00", st.snapshot().tractor.assetId);
    TEST_ASSERT_EQUAL_STRING("TL_100", st.snapshot().trailer.assetId);
    TEST_ASSERT_FALSE(st.snapshot().tractor.assetKnown);
    TEST_ASSERT_FALSE(st.snapshot().trailer.assetKnown);
    cab::IngestRecordBin r{};
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    static char json[cab::kIngestBatchJsonCap];
    TEST_ASSERT_TRUE(cab::formatIngestBatchJson("CAB_A1B2C3", "3.2.0", &r, 1U, json, sizeof(json)) > 0U);
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"tractor\":\"\",\"trailer\":\"?\","));

    // The real names come with the first packets
    blelr2::ModulePayloadV3 tr = securityBody(false), tl = securityBody(true);
    std::snprintf(tr.assetId, sizeof(tr.assetId), "TR_01");
    std::snprintf(tl.assetId, sizeof(tl.assetId), "TL_001");
    securityHear(st, 0xA10F00U, tr, 56000U);
    securityHear(st, 0xB20100U, tl, 56000U);
    TEST_ASSERT_EQUAL_STRING("TR_01", st.snapshot().tractor.assetId);
    TEST_ASSERT_TRUE(st.snapshot().tractor.assetKnown);
    TEST_ASSERT_TRUE(st.snapshot().trailer.assetKnown);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_STRING("TR_01", r.tractorAsset);
    TEST_ASSERT_EQUAL_STRING("?", r.trailerAsset);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_STRING("TR_01", r.tractorAsset);
    TEST_ASSERT_EQUAL_STRING("TL_001", r.trailerAsset);

    // No trailer at all is another answer than an unknown one
    st.setPairedTrailer(0U, nullptr);
    st.update(115000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_STRING("TR_01", r.tractorAsset);
    TEST_ASSERT_EQUAL_STRING("", r.trailerAsset);
    TEST_ASSERT_EQUAL_STRING("", st.snapshot().trailer.assetId);
}

void test_cab_saves_a_module_name_only_when_it_is_new(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0xA10F00U, "TR_01"); // Known from the flash
    st.setPairedTrailer(0xB20100U, nullptr);
    blelr2::ModulePayloadV3 tr = securityBody(false), tl = securityBody(true);
    std::snprintf(tr.assetId, sizeof(tr.assetId), "TR_01");
    std::snprintf(tl.assetId, sizeof(tl.assetId), "TL_001");
    for (uint32_t t = 1000U; t <= 5000U; t += 1000U) securityHear(st, 0xA10F00U, tr, t);
    TEST_ASSERT_FALSE(st.consumePairingDirty());
    securityHear(st, 0xB20100U, tl, 6000U);
    TEST_ASSERT_TRUE(st.consumePairingDirty());
    for (uint32_t t = 7000U; t <= 60000U; t += 1000U) {
        securityHear(st, 0xA10F00U, tr, t);
        securityHear(st, 0xB20100U, tl, t);
        st.update(t);
        TEST_ASSERT_FALSE(st.consumePairingDirty());
    }
    std::snprintf(tl.assetId, sizeof(tl.assetId), "TL_777"); // Renamed in its settings
    securityHear(st, 0xB20100U, tl, 61000U);
    TEST_ASSERT_TRUE(st.consumePairingDirty());
    securityHear(st, 0xB20100U, tl, 62000U);
    TEST_ASSERT_FALSE(st.consumePairingDirty());

    // A module without a name changes nothing
    tl.assetId[0] = '\0';
    securityHear(st, 0xB20100U, tl, 63000U);
    TEST_ASSERT_FALSE(st.consumePairingDirty());
    TEST_ASSERT_EQUAL_STRING("TL_777", st.snapshot().trailer.assetId);

    // What older firmware made up and saved is not a name
    TEST_ASSERT_TRUE(cab::isPlaceholderAssetId(false, 0xA10F00U, "TR_F00"));
    TEST_ASSERT_TRUE(cab::isPlaceholderAssetId(true, 0xB20100U, "TL_100"));
    TEST_ASSERT_FALSE(cab::isPlaceholderAssetId(true, 0xB20100U, "TL_101"));
    TEST_ASSERT_FALSE(cab::isPlaceholderAssetId(true, 0xB20100U, "TR_100"));
    TEST_ASSERT_FALSE(cab::isPlaceholderAssetId(false, 0xA10F00U, "TR_01"));
    TEST_ASSERT_FALSE(cab::isPlaceholderAssetId(false, 0xA10F00U, ""));
}

void test_cab_demo_mode_keeps_an_unknown_name_unknown(void) {
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0xA10F00U, "TR_01");
    st.setPairedTrailer(0xB20100U, nullptr);
    cab::DemoScript demo;
    demo.resetLoop(st, 5000U);
    for (uint32_t t = 6000U; t <= 20000U; t += 1000U) demo.stepLoop(st, t);
    TEST_ASSERT_EQUAL_STRING("TL_042", st.snapshot().trailer.assetId);
    TEST_ASSERT_FALSE(st.consumePairingDirty());
    st.setDemoMode(false);
    TEST_ASSERT_FALSE(st.consumePairingDirty());
    TEST_ASSERT_TRUE(st.snapshot().tractor.assetKnown);
    TEST_ASSERT_EQUAL_STRING("TR_01", st.snapshot().tractor.assetId);
    TEST_ASSERT_FALSE(st.snapshot().trailer.assetKnown);
    TEST_ASSERT_EQUAL_STRING("TL_100", st.snapshot().trailer.assetId);
}

void test_cab_first_record_waits_for_the_paired_modules(void) {
    // Both modules answer: the first record goes with the later one and has all wheels
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0xA10F00U, nullptr);
    st.setPairedTrailer(0xB20100U, nullptr);
    cab::IngestRecordBin r{};
    for (uint32_t t = 100U; t < 4000U; t += 100U) {
        if (t == 2000U) securityHear(st, 0xA10F00U, securityBody(false), t);
        st.onGnssUpdate(securityFix(0U), t);
        st.update(t);
        TEST_ASSERT_FALSE(st.popPendingRecord(r));
    }
    securityHear(st, 0xB20100U, securityBody(true), 4000U);
    st.update(4000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_UINT8(cab::REC_STATE, r.type);
    for (const auto& w : r.wheels) TEST_ASSERT_TRUE(w.slotMeta != 0xFFU);
    st.update(63900U);
    TEST_ASSERT_FALSE(st.popPendingRecord(r));
    st.update(64000U); // From then on every minute
    TEST_ASSERT_TRUE(st.popPendingRecord(r));

    // The trailer does not answer, with a name from the flash and without one
    for (const char* name : {"TL_777", ""}) {
        st.init(0xA1B2C3U, 5U, "3.2.0");
        st.setPairedTractor(0xA10F00U, "TR_01");
        st.setPairedTrailer(0xB20100U, name);
        int states = 0, lost = 0;
        for (uint32_t t = 100U; t <= 420000U; t += 100U) {
            if (t % 1000U == 0U) {
                securityHear(st, 0xA10F00U, securityBody(false), t);
                st.onGnssUpdate(securityFix(0U), t);
            }
            if (t == 400000U) securityHear(st, 0xB20100U, securityBody(true), t);
            st.update(t);
            while (st.popPendingRecord(r)) {
                states += r.type == cab::REC_STATE ? 1 : 0;
                lost   += r.type == cab::REC_MODULE_LOST ? 1 : 0;
                if (r.type == cab::REC_MODULE_LOST) TEST_ASSERT_EQUAL_UINT32(120000U, t);
                if (states == 1 && lost == 0) TEST_ASSERT_EQUAL_UINT32(15000U, t);
                TEST_ASSERT_TRUE(r.wheels[3].slotMeta != 0xFFU);
                if (t < 400000U) {
                    TEST_ASSERT_EQUAL_STRING(name[0] ? name : "?", r.trailerAsset);
                    TEST_ASSERT_EQUAL_UINT8(0xFFU, r.wheels[4].slotMeta);
                } else { // It is there: its wheels and its real name go at once
                    TEST_ASSERT_EQUAL_UINT32(400000U, t);
                    TEST_ASSERT_EQUAL_STRING("TL_042", r.trailerAsset);
                    TEST_ASSERT_TRUE(r.wheels[4].slotMeta != 0xFFU);
                }
            }
        }
        TEST_ASSERT_EQUAL_INT(8, states); // 15, 75, 135, 195, 255, 315, 375 and 400 s
        TEST_ASSERT_EQUAL_INT(1, lost);
    }

    // Nothing to wait for
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.onGnssUpdate(securityFix(0U), 100U);
    st.update(100U);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
}

// Without a fix the first record would say nothing about speed, place and time, and it is not uploaded in the
// first minute anyway
void test_cab_first_record_waits_for_the_first_fix(void) {
    const uint32_t fixes[] = {31000U, 0U}; // When the satellites are found, 0 = never
    for (const uint32_t fixAt : fixes) {
        cab::CabState st;
        st.init(0xA1B2C3U, 5U, "3.2.0");
        st.setPairedTractor(0x100001U, "TR_001");
        blelr2::ModulePayloadV3 b = securityBody(false, blelr2::WHL_FLAG_MOVING);
        b.extFlags = blelr2::MOD_EXT_ALARMS_MUTED;
        const uint32_t goesAt = fixAt != 0U ? fixAt : 55000U;
        cab::IngestRecordBin r{};
        for (uint32_t t = 1000U; t < goesAt; t += 1000U) {
            if (t == 20000U) b.wheels[1].wheelFlags = blelr2::WHL_FLAG_TEMP_OPEN; // Cut while the record waits
            securityHear(st, 0x100001U, b, t);
            st.update(t);
            TEST_ASSERT_FALSE(st.popPendingRecord(r));
        }
        if (fixAt != 0U) st.onGnssUpdate(securityFix(420U), goesAt);
        st.update(goesAt);
        TEST_ASSERT_TRUE(st.popPendingRecord(r));
        TEST_ASSERT_EQUAL_UINT8(cab::REC_STATE, r.type);
        TEST_ASSERT_EQUAL_UINT16(fixAt != 0U ? 420U : blelr2::kSpeedUnknown, r.speedKmhX10);
        TEST_ASSERT_EQUAL_UINT32(fixAt != 0U ? 1797674400UL : 0U, r.utcSec);
        TEST_ASSERT_TRUE((r.latE6 != 0) == (fixAt != 0U));
        TEST_ASSERT_TRUE((r.wheels[1].flags & blelr2::WHL_FLAG_TEMP_OPEN) != 0U);
        TEST_ASSERT_TRUE((r.flags & cab::REC_FLAG_ALARMS_MUTED) != 0U);
        securityHear(st, 0x100001U, b, goesAt + 1000U);
        TEST_ASSERT_FALSE(st.popPendingRecord(r)); // The first record has told about the cut wire
    }

    // An alarm does not wait
    cab::CabState st;
    st.init(0xA1B2C3U, 5U, "3.2.0");
    st.setPairedTractor(0x100001U, "TR_001");
    blelr2::ModulePayloadV3 red = securityBody(false);
    red.driverSeverity = rules::SEV_RED;
    red.alarmId        = 3U;
    red.reasonCode     = blelr2::REASON_TEMP_CRITICAL_BRAKE;
    std::snprintf(red.wheelCode, sizeof(red.wheelCode), "T1-L");
    securityHear(st, 0x100001U, red, 5000U);
    TEST_ASSERT_EQUAL_INT(1, securityCountRecords(st, cab::REC_ALARM, false));
}

// The cab replaces a speed that it does not know by a safe one for the siren and for parking. The server must not
// take that one for a measurement.
void test_cab_record_carries_only_a_measured_speed(void) {
    cab::CabState st;
    startTrip(st);
    const auto drive = [&st](uint32_t from, uint32_t to, uint16_t gpsSpeedX10) {
        cab::IngestRecordBin r{};
        for (uint32_t t = from; t <= to; t += 1000U) {
            securityHear(st, 0x100001U, securityBody(false, blelr2::WHL_FLAG_MOVING), t);
            securityHear(st, 0x200042U, securityBody(true, blelr2::WHL_FLAG_MOVING), t);
            if (gpsSpeedX10 != blelr2::kSpeedUnknown) st.onGnssUpdate(securityFix(gpsSpeedX10), t);
            st.update(t);
            while (st.popPendingRecord(r)) {}
        }
        return r;
    };
    TEST_ASSERT_EQUAL_UINT16(785U, drive(2000U, 61000U, 785U).speedKmhX10);

    // A tunnel: the wheels roll, how fast nobody knows
    cab::IngestRecordBin r = drive(62000U, 121000U, blelr2::kSpeedUnknown);
    TEST_ASSERT_EQUAL_UINT16(150U, st.snapshot().effectiveSpeedKmhX10);
    TEST_ASSERT_EQUAL_UINT16(blelr2::kSpeedUnknown, r.speedKmhX10);
    static char json[cab::kIngestBatchJsonCap];
    TEST_ASSERT_TRUE(cab::formatIngestBatchJson("CAB_A1B2C3", "3.2.0", &r, 1U, json, sizeof(json)) > 0U);
    TEST_ASSERT_NOT_NULL(std::strstr(json, "\"kmh\":-1,"));

    // GPS insists on a standstill that the wheels deny
    r = drive(122000U, 181000U, 0U);
    TEST_ASSERT_EQUAL_UINT16(50U, st.snapshot().effectiveSpeedKmhX10);
    TEST_ASSERT_EQUAL_UINT16(blelr2::kSpeedUnknown, r.speedKmhX10);
    TEST_ASSERT_TRUE(r.latE6 != 0);

    // A real standstill is a measurement too
    startTrip(st);
    securityHear(st, 0x100001U, securityBody(false), 60000U);
    securityHear(st, 0x200042U, securityBody(true), 60000U);
    st.onGnssUpdate(securityFix(0U), 61000U);
    st.update(61000U);
    TEST_ASSERT_TRUE(st.popPendingRecord(r));
    TEST_ASSERT_EQUAL_UINT16(0U, r.speedKmhX10);
}

// ============================================================================
// A red alarm that waits for the driver, and "check the bearing" after it
// ============================================================================

// What a module says while it reports an alarm of one wheel. SEV_GREEN: nothing to report.
static blelr2::ModulePayloadV3 alarmBody(const char* wheel, uint8_t severity, uint8_t reason = 0U, uint16_t id = 0U) {
    blelr2::ModulePayloadV3 b = securityBody(wheel[0] == 'P', blelr2::WHL_FLAG_BASE_READY);
    if (severity < rules::SEV_YELLOW) return b;
    b.driverSeverity = severity;
    b.reasonCode     = reason;
    b.alarmId        = id;
    std::snprintf(b.wheelCode, sizeof(b.wheelCode), "%s", wheel);
    blelr2::WheelCompactV2& w = b.wheels[(wheel[1] - '0' - b.axle1Num) * 2 + (wheel[3] == 'R' ? 1 : 0)];
    w.tempDeciC  = 1250;
    w.vibRmsX100 = 210U; // Still "normal" in mm/s
    w.wheelFlags |= blelr2::WHL_FLAG_ALARM_HOT | (severity == rules::SEV_RED ? blelr2::WHL_FLAG_ALARM_RED : 0U);
    return b;
}

static const blelr2::ModulePayloadV3 kCalmTractor = alarmBody("T1-L", rules::SEV_GREEN);
static const blelr2::ModulePayloadV3 kCalmTrailer = alarmBody("P2-L", rules::SEV_GREEN);
static constexpr uint32_t            kHourSec     = 3600U;

// A truck with both modules on the air, second by second
struct AlarmTrip {
    cab::CabState           st;
    uint32_t                now;
    uint16_t                speedX10     = 800U;
    uint32_t                utcSec       = 1797674400UL; // Noon in Lviv
    blelr2::ModulePayloadV3 tractor      = kCalmTractor;
    blelr2::ModulePayloadV3 trailer      = kCalmTrailer;
    bool                    tractorOnAir = true;
    bool                    trailerOnAir = true;
    bool                    ignition     = true;
    uint32_t                tractorBoot  = 1U;
    uint32_t                strangerId   = 0U; // Another trailer that is heard all the time
    int                     recs[6]      = {}; // How many records of each type
    cab::IngestRecordBin    last[6]      = {}; // ...and the newest of them

    explicit AlarmTrip(uint32_t startMs = 1000U) : now(startMs) {
        st.init(0xA1B2C3U, 5U, "3.2.0");
        st.setPairedTractor(0x100001U, "TR_001");
        st.setPairedTrailer(0x200042U, "TL_042");
    }

    void hear(uint32_t id, uint32_t boot, blelr2::ModulePayloadV3 b) {
        for (auto& w : b.wheels) {
            if (speedX10 >= cab::kStoppedSpeedX10) w.wheelFlags |= blelr2::WHL_FLAG_MOVING;
        }
        blelr2::PacketHeaderV3 h{};
        h.senderId24 = id;
        h.bootCount  = boot;
        h.seq        = now / 100U + 1U;
        st.onModulePacket(h, b, -60, now);
    }

    void run(uint32_t seconds) {
        for (uint32_t i = 0U; i < seconds; ++i) {
            now += 1000U;
            tractor.moduleFlags = ignition ? blelr2::MOD_FLAG_KL15_ON : 0U;
            if (tractorOnAir) hear(0x100001U, tractorBoot, tractor);
            if (trailerOnAir) hear(st.pairedTrailerId(), 1U, trailer);
            if (strangerId != 0U) hear(strangerId, 1U, kCalmTrailer);
            cab::GnssTelemetry g = securityFix(speedX10);
            g.utcSec = utcSec;
            st.onGnssUpdate(g, now);
            st.update(now);
            cab::IngestRecordBin r{};
            while (st.popPendingRecord(r)) {
                ++recs[r.type];
                last[r.type] = r;
            }
        }
    }

    cab::CabSnapshot snap() const { return st.snapshot(); }

    cab::CabSnapshot press() {
        st.onKnobPress(now);
        return st.snapshot();
    }

    // The module reports a red alarm of the wheel for a few seconds and then nothing more
    void redAndCalm(const char* wheel, uint8_t reason, uint16_t id) {
        blelr2::ModulePayloadV3& module = wheel[0] == 'P' ? trailer : tractor;
        module = alarmBody(wheel, rules::SEV_RED, reason, id);
        run(5U);
        module = wheel[0] == 'P' ? kCalmTrailer : kCalmTractor;
        run(2U);
    }
};

// What the driver sees: level, wheel, and whether only the cab still holds this alarm
#define ASSERT_ALARM(snapshot, severity, wheel, isHeld)             \
    do {                                                            \
        const cab::CabSnapshot s_ = (snapshot);                     \
        TEST_ASSERT_EQUAL_STRING(wheel, s_.alarmWheelCode);         \
        TEST_ASSERT_EQUAL_UINT8(severity, s_.highestSeverity);      \
        TEST_ASSERT_EQUAL_INT((isHeld) ? 1 : 0, s_.alarmHeld);      \
    } while (0)

void test_cab_red_stays_until_the_driver_has_heard_it(void) {
    AlarmTrip t;
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", false);
    TEST_ASSERT_EQUAL_UINT16(5U, t.st.buildCabPayload(t.now).ackTractorAlarmId);

    t.tractor = kCalmTractor;
    t.run(600U);
    cab::CabSnapshot s = t.snap();
    ASSERT_ALARM(s, rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, s.screen);
    TEST_ASSERT_FALSE(s.redAcked);
    // The figures of the last red packet, while the scheme shows the wheel as it is now
    TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_TEMP_CRITICAL_BRAKE, s.alarmReasonCode);
    TEST_ASSERT_EQUAL_UINT16(5U, s.alarmId);
    TEST_ASSERT_TRUE(s.alarmTempValid);
    TEST_ASSERT_FLOAT_WITHIN(0.1f, 125.0f, s.alarmTempC);
    TEST_ASSERT_FLOAT_WITHIN(0.1f, 95.0f, s.alarmDeltaC);
    TEST_ASSERT_FLOAT_WITHIN(0.01f, 2.1f, s.alarmVibRmsMmS);
    TEST_ASSERT_FLOAT_WITHIN(0.1f, 30.0f, s.wheels[1].tempC);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_DANGER, s.wheels[1].visual);
    TEST_ASSERT_EQUAL_UINT8(0U, s.wheels[1].vibLevel); // It was only about heat
    TEST_ASSERT_EQUAL_UINT16(0U, t.st.buildCabPayload(t.now).ackTractorAlarmId); // The module hears its last id, as always

    s = t.press();
    ASSERT_ALARM(s, rules::SEV_GREEN, "OK", false);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, s.screen);
    TEST_ASSERT_EQUAL_UINT8(cab::WHL_OK, s.wheels[1].visual);
    t.run(120U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    TEST_ASSERT_EQUAL_UINT32(s.buzzerTriggerSeq, t.snap().buzzerTriggerSeq);

    // Heard while the wheel was still hot: the alarm goes out with the heat, as before
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 6U);
    t.run(5U);
    TEST_ASSERT_TRUE(t.press().redAcked);
    t.tractor = kCalmTractor;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
}

void test_cab_siren_ends_with_the_danger_and_reminders_follow(void) {
    AlarmTrip t;
    t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);
    const uint32_t beeps = t.snap().buzzerTriggerSeq;
    t.run(297U);
    TEST_ASSERT_EQUAL_UINT32(beeps, t.snap().buzzerTriggerSeq);
    t.run(3U);
    TEST_ASSERT_EQUAL_UINT32(beeps + 1U, t.snap().buzzerTriggerSeq);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_REMINDER, t.snap().buzzerPattern);
    t.run(300U);
    TEST_ASSERT_EQUAL_UINT32(beeps + 2U, t.snap().buzzerTriggerSeq);

    // The module gets lost later: two beeps about that, still no siren
    t.tractorOnAir = false;
    t.run(130U);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, t.snap().tractor.link);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_MODULE_LOST, t.snap().buzzerPattern);
    TEST_ASSERT_EQUAL_UINT32(beeps + 3U, t.snap().buzzerTriggerSeq);

    // No reminders for a truck that stands
    t.speedX10 = 0U;
    t.run(1200U);
    TEST_ASSERT_EQUAL_UINT32(beeps + 3U, t.snap().buzzerTriggerSeq);
}

void test_cab_heard_goes_from_one_red_wheel_to_the_next(void) {
    AlarmTrip t;
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    t.run(2U);
    t.trailer = alarmBody("P2-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U);
    t.run(2U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", false);
    t.tractor = kCalmTractor; // Now the siren is about the other wheel
    t.run(2U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P2-L", false);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);

    // An unanswered wheel goes before an answered one, also when only the cab holds it
    ASSERT_ALARM(t.press(), rules::SEV_RED, "T1-R", true);
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_FALSE(t.snap().redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, t.snap().screen);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);
    ASSERT_ALARM(t.press(), rules::SEV_RED, "P2-L", false);
    TEST_ASSERT_TRUE(t.snap().redAcked);
    t.trailer = kCalmTrailer;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);

    // Two axles of one module: a packet has one reason, it belongs to the wheel that the packet names
    t.trailer = alarmBody("P2-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 10U);
    t.run(2U);
    t.trailer = alarmBody("P3-R", rules::SEV_RED, blelr2::REASON_TEMP_DELTA_HIGH, 11U);
    t.trailer.wheels[0].wheelFlags |= blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    t.run(2U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P2-L", false);
    TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_TEMP_CRITICAL_BRAKE, t.snap().alarmReasonCode);
    t.trailer = alarmBody("P3-R", rules::SEV_RED, blelr2::REASON_TEMP_DELTA_HIGH, 11U);
    t.run(2U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P3-R", false);
    TEST_ASSERT_EQUAL_UINT16(11U, t.snap().alarmId);
    ASSERT_ALARM(t.press(), rules::SEV_RED, "P2-L", true);
    TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_TEMP_CRITICAL_BRAKE, t.snap().alarmReasonCode);
    TEST_ASSERT_EQUAL_UINT16(10U, t.snap().alarmId);
    t.trailer = kCalmTrailer;
    t.press();
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);

    // Both wheels of a hot axle are one alarm and need one press
    t.trailer = alarmBody("P2-R", rules::SEV_RED, blelr2::REASON_AXLE_TEMP_HIGH, 12U);
    t.trailer.wheels[0] = t.trailer.wheels[1];
    t.run(5U);
    t.trailer = kCalmTrailer;
    t.run(2U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P2-R", true);
    TEST_ASSERT_TRUE(t.snap().wheels[10].held && t.snap().wheels[11].held);
    ASSERT_ALARM(t.press(), rules::SEV_GREEN, "OK", false);
}

void test_cab_new_red_alarm_of_a_waiting_wheel_sounds_again(void) {
    AlarmTrip t;
    t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    const uint32_t beeps = t.snap().buzzerTriggerSeq;
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 6U);
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", false);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);
    TEST_ASSERT_EQUAL_UINT32(beeps + 1U, t.snap().buzzerTriggerSeq);
    t.tractor = kCalmTractor;
    t.run(10U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT16(6U, t.snap().alarmId);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);
    ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);

    // The same after the answer: a new alarm needs a new answer, and the bearing is still not checked
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 7U);
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", false);
    TEST_ASSERT_FALSE(t.snap().redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);
    t.press();
    t.tractor = kCalmTractor;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_ML_BEARING_IMPULSE, t.snap().alarmReasonCode);
    TEST_ASSERT_EQUAL_UINT16(7U, t.snap().alarmId);
}

void test_cab_check_the_bearing_follows_a_vibration_alarm(void) {
    static constexpr uint8_t kReasons[] = {blelr2::REASON_ML_BEARING_IMPULSE, blelr2::REASON_BASELINE_ZSCORE,
                                           blelr2::REASON_VIB_SPIKE};
    for (const uint8_t reason : kReasons) {
        AlarmTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_RED, reason, 7U);
        t.run(5U);
        TEST_ASSERT_TRUE(t.press().redAcked);
        t.run(5U);
        const uint32_t beeps = t.snap().buzzerTriggerSeq;
        t.tractor = kCalmTractor;
        for (const uint32_t seconds : {1U, kHourSec}) {
            t.run(seconds);
            const cab::CabSnapshot s = t.snap();
            ASSERT_ALARM(s, rules::SEV_YELLOW, "T1-R", true);
            TEST_ASSERT_EQUAL_UINT8(reason, s.alarmReasonCode);
            TEST_ASSERT_EQUAL_UINT16(7U, s.alarmId);
            TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, s.screen);
            TEST_ASSERT_EQUAL_UINT8(cab::WHL_WARN, s.wheels[1].visual);
            TEST_ASSERT_EQUAL_UINT8(1U, s.wheels[1].vibLevel);
            TEST_ASSERT_EQUAL_UINT32(beeps, s.buzzerTriggerSeq);
        }
    }

    // A bad bearing gets hot. Then the module names only the heat, but a cold wheel does not mean a good bearing.
    AlarmTrip t;
    t.tractor = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_BASELINE_ZSCORE, 7U);
    t.run(5U);
    t.tractor = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 7U);
    t.run(5U);
    TEST_ASSERT_EQUAL_UINT8(1U, t.snap().wheels[1].vibLevel);
    t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 8U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_TEMP_CRITICAL_BRAKE, t.snap().alarmReasonCode);
    TEST_ASSERT_EQUAL_UINT8(1U, t.snap().wheels[1].vibLevel);
    ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_BASELINE_ZSCORE, t.snap().alarmReasonCode);
    TEST_ASSERT_EQUAL_UINT16(8U, t.snap().alarmId);

    { // Or the module names the vibration only after the answer, when the alarm is already yellow
        AlarmTrip late;
        late.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 7U);
        late.run(5U);
        late.press();
        for (const uint8_t reason : {blelr2::REASON_TEMP_DELTA_HIGH, blelr2::REASON_VIB_SPIKE}) {
            late.tractor = alarmBody("T1-R", rules::SEV_YELLOW, reason, 7U);
            late.run(5U);
            ASSERT_ALARM(late.snap(), rules::SEV_YELLOW, "T1-R", false);
        }
        late.tractor = kCalmTractor;
        late.run(1U);
        ASSERT_ALARM(late.snap(), rules::SEV_YELLOW, "T1-R", true);
        TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_VIB_SPIKE, late.snap().alarmReasonCode);
    }

    // An alarm of a module goes before it, also of the same wheel. Afterwards it is there again without a sound.
    const uint32_t beeps = t.snap().buzzerTriggerSeq;
    t.tractor = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 9U);
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", false);
    TEST_ASSERT_FALSE(t.snap().wheels[1].held);
    TEST_ASSERT_EQUAL_UINT8(1U, t.snap().wheels[1].vibLevel);
    TEST_ASSERT_EQUAL_UINT16(9U, t.snap().alarmId);
    TEST_ASSERT_EQUAL_UINT32(beeps + 1U, t.snap().buzzerTriggerSeq);
    t.tractor = kCalmTractor;
    t.trailer = alarmBody("P3-R", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 3U);
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "P3-R", false);
    TEST_ASSERT_EQUAL_UINT32(beeps + 2U, t.snap().buzzerTriggerSeq);
    t.trailer = kCalmTrailer;
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT16(8U, t.snap().alarmId);
    TEST_ASSERT_EQUAL_UINT32(beeps + 2U, t.snap().buzzerTriggerSeq);
}

void test_cab_yellow_vibration_alarm_leaves_no_trace(void) {
    AlarmTrip t;
    t.tractor = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_VIB_SPIKE, 7U);
    t.run(5U);
    TEST_ASSERT_EQUAL_UINT8(1U, t.snap().wheels[1].vibLevel);
    t.tractor = kCalmTractor;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    TEST_ASSERT_EQUAL_UINT8(0U, t.snap().wheels[1].vibLevel);

    // A later red alarm about heat is another alarm
    t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 8U);
    TEST_ASSERT_EQUAL_UINT8(0U, t.snap().wheels[1].vibLevel);
    ASSERT_ALARM(t.press(), rules::SEV_GREEN, "OK", false);
}

// A packet has one reason. A second wheel with an alarm of its own is judged by its numbers, the way the module does it.
void test_cab_second_wheel_in_alarm_is_judged_by_its_own_vibration(void) {
    static constexpr uint8_t kHot  = blelr2::WHL_FLAG_ALARM_HOT;
    static constexpr uint8_t kMute = blelr2::WHL_FLAG_SILENT;
    struct Case {
        uint8_t  kurtX10;
        uint8_t  hfPct;
        uint16_t vibX100;
        uint8_t  flags;
        uint16_t partnerVibX100;
        uint8_t  partnerFlags;
        uint16_t speedX10;
        uint8_t  vibLevel;
    };
    static constexpr Case kCases[] = {
        {55U, 80U, 150U, kHot, 100U, 0U, 800U, 1U},
        {55U, 80U, 90U, kHot, 10U, 0U, 800U, 1U},
        {54U, 80U, 150U, kHot, 100U, 0U, 800U, 0U}, // Without all the signs of a bad bearing it is only hot
        {55U, 79U, 150U, kHot, 100U, 0U, 800U, 0U},
        {55U, 80U, 140U, kHot, 100U, 0U, 800U, 0U},
        {55U, 80U, 80U, kHot, 10U, 0U, 800U, 0U},   // Too quiet for a truck
        {55U, 80U, 150U, kHot, 100U, kMute, 800U, 0U},
        {55U, 80U, 150U, kHot | kMute, 100U, 0U, 800U, 0U},
        {55U, 80U, 150U, kHot, 100U, 0U, 0U, 0U},   // Amplifier noise of a wheel that stands
        {55U, 80U, 150U, 0U, 100U, 0U, 800U, 0U},   // No alarm of its own
    };
    const auto withSecondWheel = [](const Case& c) {
        blelr2::ModulePayloadV3 b = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_ML_BEARING_IMPULSE, 7U);
        b.wheels[2].kurtX10    = c.kurtX10;
        b.wheels[2].hfPct      = c.hfPct;
        b.wheels[2].vibRmsX100 = c.vibX100;
        b.wheels[2].wheelFlags |= c.flags;
        b.wheels[3].vibRmsX100 = c.partnerVibX100;
        b.wheels[3].wheelFlags |= c.partnerFlags;
        return b;
    };
    int n = 0;
    for (const Case& c : kCases) {
        char name[16];
        std::snprintf(name, sizeof(name), "case %d", n++);
        AlarmTrip t;
        t.speedX10 = c.speedX10;
        t.tractor  = withSecondWheel(c);
        t.run(61U);
        const cab::CabSnapshot s = t.snap();
        TEST_ASSERT_EQUAL_UINT8_MESSAGE(1U, s.wheels[1].vibLevel, name);
        TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.vibLevel, s.wheels[2].vibLevel, name);
        TEST_ASSERT_EQUAL_UINT8_MESSAGE(0U, s.wheels[3].vibLevel, name);
        TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.vibLevel, t.last[cab::REC_STATE].wheels[2].vibLevel, name);
        ASSERT_ALARM(s, rules::SEV_YELLOW, "T1-R", false);
    }

    // It counts until the alarm ends: the bearing gets hot, the module names this wheel only now and only its heat
    for (const Case& c : {kCases[0], kCases[2]}) {
        AlarmTrip t;
        t.tractor = withSecondWheel(c);
        t.run(5U);
        t.redAndCalm("T2-L", blelr2::REASON_TEMP_CRITICAL_BRAKE, 8U);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T2-L", true);
        TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_TEMP_CRITICAL_BRAKE, t.snap().alarmReasonCode);
        TEST_ASSERT_EQUAL_UINT8(c.vibLevel, t.snap().wheels[2].vibLevel);
        t.press();
        t.run(5U);
        if (c.vibLevel == 0U) {
            ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
            continue;
        }
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T2-L", true);
        TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_ML_BEARING_IMPULSE, t.snap().alarmReasonCode);
    }
}

void test_cab_bearing_that_was_hot_before_it_knocked_is_checked_too(void) {
    // The module names heat before vibration, so a bearing that heats itself is named for heat in every packet
    for (const uint8_t reason : {blelr2::REASON_TEMP_DELTA_HIGH, blelr2::REASON_TEMP_CRITICAL_BRAKE}) {
        for (const uint8_t severity : {rules::SEV_YELLOW, rules::SEV_RED}) {
            for (const bool knocks : {true, false}) {
                const uint8_t level = knocks ? 1U : 0U;
                AlarmTrip t;
                t.run(5U);
                t.tractor = alarmBody("T1-R", severity, reason, 7U);
                t.run(5U);
                ASSERT_ALARM(t.snap(), severity, "T1-R", false);
                TEST_ASSERT_EQUAL_UINT8(0U, t.snap().wheels[1].vibLevel); // Until now it is only hot

                const blelr2::ModulePayloadV3 onlyHot = t.tractor;
                if (knocks) {
                    t.tractor.wheels[1].kurtX10 = 62U;
                    t.tractor.wheels[1].hfPct   = 84U;
                }
                t.run(1U);
                TEST_ASSERT_EQUAL_UINT8(level, t.snap().wheels[1].vibLevel);
                t.tractor = onlyHot; // A bearing does not knock in every second
                t.run(61U);
                ASSERT_ALARM(t.snap(), severity, "T1-R", false);
                TEST_ASSERT_EQUAL_UINT8(reason, t.snap().alarmReasonCode);
                TEST_ASSERT_EQUAL_UINT8(level, t.snap().wheels[1].vibLevel);
                TEST_ASSERT_EQUAL_UINT8(0U, t.snap().wheels[0].vibLevel);
                TEST_ASSERT_EQUAL_UINT8(level, t.last[cab::REC_STATE].wheels[1].vibLevel);

                if (severity == rules::SEV_YELLOW) { // The alarm ends, and the next one is only about heat again
                    AlarmTrip calm = t;
                    calm.tractor = kCalmTractor;
                    calm.run(1U);
                    ASSERT_ALARM(calm.snap(), rules::SEV_GREEN, "OK", false);
                    TEST_ASSERT_EQUAL_UINT8(0U, calm.snap().wheels[1].vibLevel);
                    calm.tractor = onlyHot;
                    calm.run(1U);
                    TEST_ASSERT_EQUAL_UINT8(0U, calm.snap().wheels[1].vibLevel);
                }

                t.redAndCalm("T1-R", reason, severity == rules::SEV_RED ? 7U : 8U);
                ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
                TEST_ASSERT_EQUAL_UINT8(reason, t.snap().alarmReasonCode);
                TEST_ASSERT_EQUAL_UINT8(level, t.snap().wheels[1].vibLevel);
                t.press();
                t.run(5U);
                TEST_ASSERT_EQUAL_UINT8(level, t.snap().wheels[1].vibLevel);
                if (!knocks) {
                    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
                    continue;
                }
                ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
                TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_ML_BEARING_IMPULSE, t.snap().alarmReasonCode);
            }
        }
    }
}

// Cuts the thermocouple of a wheel in the packets of its module
static void cutThermocouple(blelr2::ModulePayloadV3& b, int wheel) {
    b.wheels[wheel].tempDeciC  = 250;
    b.wheels[wheel].wheelFlags = (b.wheels[wheel].wheelFlags & ~blelr2::WHL_FLAG_TEMP_OK) | blelr2::WHL_FLAG_TEMP_OPEN;
}

#define ASSERT_FIGURES(snapshot, tempC, deltaC)                             \
    do {                                                                    \
        const cab::CabSnapshot f_ = (snapshot);                             \
        TEST_ASSERT_TRUE(f_.alarmTempValid);                                \
        TEST_ASSERT_FLOAT_WITHIN(0.1f, tempC, f_.alarmTempC);               \
        TEST_ASSERT_FLOAT_WITHIN(0.1f, deltaC, f_.alarmDeltaC);             \
    } while (0)

#define ASSERT_NO_FIGURES(snapshot)                                         \
    do {                                                                    \
        const cab::CabSnapshot f_ = (snapshot);                             \
        TEST_ASSERT_FALSE(f_.alarmTempValid);                               \
        TEST_ASSERT_TRUE(f_.alarmDeltaC < 0.0f);                            \
    } while (0)

void test_cab_alarm_shows_no_difference_that_nobody_has_measured(void) {
    for (const uint8_t severity : {rules::SEV_YELLOW, rules::SEV_RED}) {
        const blelr2::ModulePayloadV3 hot = alarmBody("T1-R", severity, blelr2::REASON_TEMP_DELTA_HIGH, 7U);
        blelr2::ModulePayloadV3 hotAndCut = hot;
        cutThermocouple(hotAndCut, 0);
        { // The wire of the partner wheel breaks during the alarm: the last difference stays, also without the module
            AlarmTrip t;
            t.tractor = hot;
            t.run(5U);
            ASSERT_FIGURES(t.snap(), 125.0f, 95.0f);
            t.tractor = hotAndCut;
            t.tractor.wheels[1].tempDeciC = 1300;
            t.run(5U);
            ASSERT_FIGURES(t.snap(), 130.0f, 95.0f);
            t.tractorOnAir = false;
            t.run(130U);
            ASSERT_FIGURES(t.snap(), 130.0f, 95.0f);
            t.tractorOnAir = true;
            t.tractor      = hot;
            t.run(1U);
            ASSERT_FIGURES(t.snap(), 125.0f, 95.0f);
        }
        for (const bool otherAlarm : {false, true}) { // It was broken before. An alarm of another wheel changes nothing.
            AlarmTrip t;
            if (otherAlarm) t.tractor = alarmBody("T2-L", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 6U);
            t.run(5U);
            cutThermocouple(t.tractor, 0);
            t.run(5U);
            t.tractor = hotAndCut;
            t.run(5U);
            ASSERT_FIGURES(t.snap(), 125.0f, -1.0f);
            t.tractorOnAir = false;
            t.run(130U);
            ASSERT_FIGURES(t.snap(), 125.0f, -1.0f);
        }
    }

    // The other axle is something to compare with, but only as long as the module speaks of the whole axle
    const blelr2::ModulePayloadV3 axle = alarmBody("P2-R", rules::SEV_RED, blelr2::REASON_AXLE_TEMP_HIGH, 9U);
    for (const bool cutBefore : {true, false}) {
        AlarmTrip t;
        if (cutBefore) cutThermocouple(t.trailer, 0);
        t.run(5U);
        t.trailer = axle;
        if (cutBefore) cutThermocouple(t.trailer, 0);
        t.run(5U);
        ASSERT_FIGURES(t.snap(), 125.0f, 95.0f);
        t.trailer            = axle;
        t.trailer.reasonCode = blelr2::REASON_TEMP_CRITICAL_BRAKE;
        cutThermocouple(t.trailer, 0);
        t.run(5U);
        ASSERT_FIGURES(t.snap(), 125.0f, cutBefore ? -1.0f : 95.0f);
    }

    // It says nothing about a red wheel of the other axle: that one is compared with its partner
    AlarmTrip t;
    t.trailer = alarmBody("P3-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 10U);
    t.run(5U);
    const blelr2::WheelCompactV2 hotWheel = t.trailer.wheels[2];
    t.trailer            = axle;
    t.trailer.wheels[0]  = axle.wheels[1];
    t.trailer.wheels[2]  = hotWheel;
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P3-L", false);
    ASSERT_FIGURES(t.snap(), 125.0f, 95.0f);
}

void test_cab_new_alarm_shows_no_figures_of_the_old_one(void) {
    const blelr2::ModulePayloadV3 bad = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_VIB_SPIKE, 8U);
    for (const bool heard : {false, true}) { // The first alarm is still held red, or has left "check the bearing"
        AlarmTrip t;
        t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
        if (heard) t.press();
        cutThermocouple(t.tractor, 1);
        t.run(1800U);
        t.tractor = bad;
        cutThermocouple(t.tractor, 1);
        t.run(5U);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", false);
        TEST_ASSERT_FALSE(t.snap().alarmTempValid);
    }
}

void test_cab_alarm_shows_no_temperature_from_before_a_broken_wire(void) {
    for (const uint8_t severity : {rules::SEV_YELLOW, rules::SEV_RED}) {
        const blelr2::ModulePayloadV3 bad = alarmBody("T1-R", severity, blelr2::REASON_VIB_SPIKE, 7U);
        blelr2::ModulePayloadV3 badAndCut = bad;
        cutThermocouple(badAndCut, 1);
        for (const bool otherAlarm : {false, true}) { // An alarm of another wheel does not keep the old number alive
            AlarmTrip t;
            if (otherAlarm) t.tractor = alarmBody("T2-L", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 6U);
            t.run(5U);
            cutThermocouple(t.tractor, 1);
            t.run(1500U);
            t.tractor = badAndCut;
            t.run(5U);
            ASSERT_ALARM(t.snap(), severity, "T1-R", false);
            ASSERT_NO_FIGURES(t.snap());
            TEST_ASSERT_FLOAT_WITHIN(0.01f, 2.1f, t.snap().alarmVibRmsMmS);
            t.tractorOnAir = false;
            t.run(130U);
            ASSERT_NO_FIGURES(t.snap());

            t.tractorOnAir = true; // Repaired
            t.tractor      = bad;
            t.run(1U);
            ASSERT_FIGURES(t.snap(), 125.0f, 95.0f);
        }
        { // It breaks during the alarm: the last number stays until this alarm ends, but not for the next one
            AlarmTrip t;
            t.tractor = bad;
            t.run(5U);
            t.tractor = badAndCut;
            t.run(600U);
            ASSERT_FIGURES(t.snap(), 125.0f, 95.0f);
            t.tractor = kCalmTractor;
            cutThermocouple(t.tractor, 1);
            t.run(5U);
            if (severity == rules::SEV_RED) {
                ASSERT_FIGURES(t.snap(), 125.0f, 95.0f); // It waits for the driver
                t.press();
                t.ignition = false; // Ends "check the bearing"
                t.run(15U);
                t.ignition = true;
            }
            ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
            t.tractor = badAndCut;
            t.run(5U);
            ASSERT_ALARM(t.snap(), severity, "T1-R", false);
            ASSERT_NO_FIGURES(t.snap());
        }
        { // The wire broke and the alarm began while the module was out of reach
            AlarmTrip t;
            t.run(5U);
            t.tractorOnAir = false;
            t.run(600U);
            t.tractorOnAir = true;
            t.tractor      = badAndCut;
            t.run(1U);
            ASSERT_ALARM(t.snap(), severity, "T1-R", false);
            ASSERT_NO_FIGURES(t.snap());
        }
    }
}

void test_cab_check_the_bearing_ends_with_the_ignition(void) {
    const uint8_t kBearing = blelr2::REASON_ML_BEARING_IMPULSE;
    { // Off, and at least ten seconds later still off. The state of a trailer wheel ends too.
        AlarmTrip t;
        t.redAndCalm("P2-L", kBearing, 7U);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "P2-L", true);
        t.ignition = false;
        t.run(10U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "P2-L", true);
        t.run(1U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    { // The starter takes the ignition away for a moment, and silence proves nothing: a packet has to say it
        AlarmTrip t;
        t.redAndCalm("T1-R", kBearing, 7U);
        t.press();
        t.ignition = false;
        t.run(8U);
        t.ignition = true;
        t.run(60U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        t.ignition = false;
        t.run(3U);
        t.tractorOnAir = false;
        t.run(300U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        t.tractorOnAir = true;
        t.run(1U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    { // Another module on the tractor has to say itself that the ignition was on
        AlarmTrip t;
        t.redAndCalm("P2-L", kBearing, 7U);
        t.press();
        t.ignition = false;
        t.run(3U);
        t.st.setPairedTractor(0x100001U, "TR_001");
        t.run(60U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "P2-L", true);
    }
    { // A trailer has no ignition wire: its flag means nothing, also without the tractor
        AlarmTrip t;
        t.redAndCalm("P2-L", kBearing, 7U);
        t.press();
        t.tractorOnAir = false;
        t.trailer.moduleFlags = blelr2::MOD_FLAG_KL15_ON;
        t.run(130U);
        t.trailer.moduleFlags = 0U;
        t.run(60U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "P2-L", true);
    }
    // The driver answers with the ignition already off, or in those ten seconds: it lasts through the next trip
    for (const uint32_t offBefore : {60U, 5U}) {
        AlarmTrip t;
        t.redAndCalm("P2-L", kBearing, 6U);
        t.press();
        t.redAndCalm("T1-R", kBearing, 7U);
        t.ignition = false;
        t.run(offBefore);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
        t.press();
        t.run(60U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        TEST_ASSERT_FALSE(t.snap().wheels[10].held); // P2-L was answered on the way: its trip is over
        t.ignition = true;
        t.run(600U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        t.ignition = false;
        t.run(12U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    // He has answered before, but the module calms down only on the parking place, slowly: red, or already yellow
    for (const uint8_t severity : {rules::SEV_RED, rules::SEV_YELLOW}) {
        AlarmTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_RED, kBearing, 7U);
        t.run(5U);
        t.press();
        t.tractor = alarmBody("T1-R", severity, kBearing, 7U);
        t.run(5U);
        t.ignition = false;
        t.run(60U);
        ASSERT_ALARM(t.snap(), severity, "T1-R", false);
        t.tractor = kCalmTractor;
        t.run(60U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        t.ignition = true;
        t.run(60U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        t.ignition = false;
        t.run(12U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    { // It is already there, but a yellow alarm of the module covers it
        AlarmTrip t;
        t.redAndCalm("T1-R", kBearing, 7U);
        t.press();
        t.tractor = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 8U);
        t.run(5U);
        t.ignition = false;
        t.run(12U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", false);
        t.tractor = kCalmTractor;
        t.run(1U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
}

// The ignition wire is optional: without it the module always says "off"
void test_cab_check_the_bearing_ends_with_a_long_rest(void) {
    const uint8_t kBearing = blelr2::REASON_ML_BEARING_IMPULSE;
    {
        AlarmTrip t;
        t.ignition = false;
        t.redAndCalm("T1-R", kBearing, 7U);
        t.press();
        t.speedX10 = 0U;
        t.run(5U * kHourSec); // Loading
        t.speedX10 = 800U;
        t.run(60U);
        t.speedX10 = 0U;
        t.run(4U * kHourSec);
        // Only driving starts the hours again: not a touch, not a jump of the GPS position, not a red alarm
        TEST_ASSERT_TRUE(t.snap().parkedScreenOff);
        TEST_ASSERT_FALSE(t.press().parkedScreenOff);
        t.st.onGnssUpdate(securityFix(60U), t.now + 500U);
        t.st.update(t.now + 500U);
        t.redAndCalm("P2-L", kBearing, 3U);
        t.run(4U * kHourSec - 7U);
        TEST_ASSERT_TRUE(t.snap().wheels[1].held);
        t.run(1U);
        TEST_ASSERT_FALSE(t.snap().wheels[1].held);

        // The red alarm waits until the morning. The rest is over then: "check the bearing" is for the next trip.
        t.run(kHourSec);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "P2-L", true);
        TEST_ASSERT_TRUE(t.press().parkedScreenOff == false);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "P2-L", true);
        t.run(600U);
        t.speedX10 = 800U;
        t.run(kHourSec);
        t.speedX10 = 0U;
        t.run(7U * kHourSec);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "P2-L", true);
        t.run(kHourSec + 1U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    // The module calms down only on the parking place: "check the bearing" stays for the next trip, however long the rest
    // is, and goes with the end of that one. The truck has no ignition wire, or the key goes off before "heard".
    for (const bool hasWire : {false, true}) {
        AlarmTrip t;
        t.ignition = hasWire;
        t.tractor  = alarmBody("T1-R", rules::SEV_RED, kBearing, 7U);
        t.run(60U);
        t.speedX10 = 0U;
        t.ignition = false;
        t.run(60U);
        ASSERT_ALARM(t.press(), rules::SEV_RED, "T1-R", false);
        t.run(480U);
        t.tractor = kCalmTractor;
        t.run(60U);
        t.speedX10 = 80U; // To another place in the yard: that is not the next trip
        t.run(20U);
        t.speedX10 = 0U;
        t.run(9U * kHourSec);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        t.speedX10 = 800U;
        t.ignition = hasWire;
        t.run(kHourSec);
        t.speedX10 = 0U;
        t.run(7U * kHourSec);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        t.ignition = false;
        t.run(hasWire ? 11U : kHourSec + 1U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    { // It was there at the stop, but then the wheel was red again: that is a new alarm, and it leaves a new state
        AlarmTrip t;
        t.ignition = false;
        t.redAndCalm("T1-R", kBearing, 7U);
        t.press();
        t.speedX10 = 0U;
        t.run(kHourSec);
        t.redAndCalm("T1-R", kBearing, 8U);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
        t.run(9U * kHourSec);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    }
    { // Red on the road, and nobody has pressed until the morning
        AlarmTrip t;
        t.ignition = false;
        t.redAndCalm("T1-R", kBearing, 7U);
        t.speedX10 = 0U;
        t.run(10U * kHourSec);
        ASSERT_ALARM(t.press(), rules::SEV_RED, "T1-R", true); // The first touch only wakes the screen
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
        t.run(600U);
        t.speedX10 = 800U;
        t.run(kHourSec);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    }
    // Answered in the evening, but the module still reports the wheel or is not heard: it starts later, for the next trip
    for (const bool onAir : {true, false}) {
        AlarmTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_RED, kBearing, 7U);
        t.run(5U);
        t.press();
        t.speedX10     = 0U;
        t.tractorOnAir = onAir;
        t.run(9U * kHourSec);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", false);
        t.tractorOnAir = true;
        t.tractor      = kCalmTractor;
        t.run(60U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    }
}

void test_cab_relearn_or_another_module_ends_check_the_bearing(void) {
    const uint8_t kForget = static_cast<uint8_t>(~blelr2::WHL_FLAG_BASE_READY);
    AlarmTrip t;
    t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    t.press();
    t.tractor.wheels[0].wheelFlags &= kForget; // The norm of another wheel
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    t.tractor.wheels[1].wheelFlags &= kForget;
    t.tractorBoot = 2U; // After a restart a module can be without its norm for a while, that is no repair
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    t.tractor = kCalmTractor;
    t.run(5U);
    t.tractor.wheels[1].wheelFlags &= kForget;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);

    // It never removes a red alarm that nobody has heard. After the answer nothing is left of it.
    t.tractor = kCalmTractor;
    t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 8U);
    t.tractor.wheels[1].wheelFlags &= kForget;
    t.run(60U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    ASSERT_ALARM(t.press(), rules::SEV_GREEN, "OK", false);

    // Answered, but the module has not calmed down yet: `relearn` ends the alarm and nothing follows
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 9U);
    t.run(5U);
    t.press();
    t.tractor = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_ML_BEARING_IMPULSE, 9U);
    t.run(5U);
    t.tractor = kCalmTractor;
    t.tractor.wheels[1].wheelFlags &= kForget;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);

    // Another trailer takes away the alarms of the old one, not those of the tractor
    t.tractor = kCalmTractor;
    t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 10U);
    t.press();
    t.redAndCalm("P2-L", blelr2::REASON_ML_BEARING_IMPULSE, 3U);
    t.press();
    t.redAndCalm("P3-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 4U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P3-R", true);
    t.st.setPairedTrailer(0x200050U, "TL_050");
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    for (int i = cab::kMaxWheelsPerUnit; i < cab::kMaxTotalWheels; ++i) TEST_ASSERT_FALSE(t.snap().wheels[i].held);
    t.st.setPairedTractor(0x100002U, "TR_002");
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
}

void test_cab_lost_or_restarted_module_does_not_end_a_held_alarm(void) {
    { // Calm, then quiet, then lost
        AlarmTrip t;
        t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
        t.tractorOnAir = false;
        for (const uint32_t seconds : {20U, 110U}) {
            t.run(seconds);
            ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
            TEST_ASSERT_FLOAT_WITHIN(0.1f, 125.0f, t.snap().alarmTempC);
            TEST_ASSERT_TRUE(t.snap().buzzerPattern != cab::BUZ_RED_CONTINUOUS);
        }
        TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, t.snap().tractor.link);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
        TEST_ASSERT_TRUE(t.snap().wheels[1].held);
        TEST_ASSERT_EQUAL_UINT8(cab::WHL_NO_DATA, t.snap().wheels[1].visual);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true); // The knob dismisses only what the lost module reported
        t.run(600U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
        const cab::IngestRecordBin& state = t.last[cab::REC_STATE]; // Without the wheels of the lost module, but with its alarm
        TEST_ASSERT_EQUAL_STRING("T1-R", state.alarmWheelCode);
        TEST_ASSERT_EQUAL_UINT16(7U, state.alarmId);
        TEST_ASSERT_EQUAL_HEX8(cab::packSlotMeta(true, 2U, false), state.wheels[0].slotMeta);
        TEST_ASSERT_EQUAL_HEX8(0xFFU, state.wheels[4].slotMeta);
        t.tractorOnAir = true;
        t.tractorBoot  = 2U;
        t.run(5U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    }
    { // Red when it got lost: the siren goes on as before, the answer leads to "check the bearing" at once
        AlarmTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 7U);
        t.run(5U);
        t.tractorOnAir = false;
        t.run(130U);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", false);
        TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
        TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);
    }
    { // The same without an answer: the module comes back after a restart and knows nothing of the alarm
        AlarmTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 7U);
        t.run(5U);
        t.tractorOnAir = false;
        t.run(130U);
        t.tractorOnAir = true;
        t.tractorBoot  = 2U;
        t.tractor      = kCalmTractor;
        t.run(5U);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
        TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);
        ASSERT_ALARM(t.press(), rules::SEV_GREEN, "OK", false);
    }
    // A yellow alarm of a lost module is still an alarm of the module. One press dismisses it, but not what lies under
    // it. On the same wheel it is the rest of the red alarm that the driver has answered.
    for (const char* wheel : {"T2-R", "T1-R"}) {
        AlarmTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 7U);
        t.run(5U);
        t.press();
        t.tractor = alarmBody(wheel, rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 8U);
        t.run(5U);
        t.tractorOnAir = false;
        t.run(130U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, wheel, false);
        TEST_ASSERT_FALSE(t.snap().wheels[3].held);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
    }
}

void test_cab_records_tell_the_server_what_the_driver_sees(void) {
    AlarmTrip t;
    const cab::IngestRecordBin& state = t.last[cab::REC_STATE];
    t.run(5U);
    t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    for (const uint8_t sev : {3U, 2U}) {
        if (sev == 2U) t.press();
        for (const bool heard : {false, true}) { // The other wheels of a silent module are stale, the alarm is not
            t.tractorOnAir = heard;
            t.run(61U);
            TEST_ASSERT_EQUAL_STRING("T1-R", state.alarmWheelCode);
            TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_ML_BEARING_IMPULSE, state.reasonCode);
            TEST_ASSERT_EQUAL_UINT16(7U, state.alarmId);
            TEST_ASSERT_EQUAL_UINT8(sev, state.alarmSev);
            for (int i = 0; i < 8; ++i) {
                TEST_ASSERT_EQUAL_UINT8(i == 1 ? sev : (i < 4 && !heard ? 1U : 0U), state.wheels[i].sev);
                TEST_ASSERT_EQUAL_UINT8(i == 1 ? 1U : 0U, state.wheels[i].vibLevel);
            }
        }
    }
    t.ignition = false;
    t.run(72U);
    TEST_ASSERT_EQUAL_STRING("OK", state.alarmWheelCode);
    TEST_ASSERT_EQUAL_UINT16(0U, state.alarmId);
    TEST_ASSERT_EQUAL_UINT8(0U, state.alarmSev);
    TEST_ASSERT_EQUAL_UINT8(0U, state.wheels[1].sev);

    // No record more than without all this: one alarm and one state a minute
    int all = 0;
    for (const int n : t.recs) all += n;
    TEST_ASSERT_EQUAL_INT(1, t.recs[cab::REC_ALARM]);
    TEST_ASSERT_EQUAL_INT(6, t.recs[cab::REC_STATE]);
    TEST_ASSERT_EQUAL_INT(7, all);
}

void test_cab_records_say_how_bad_the_alarm_is(void) {
    // The module gets lost with the alarm. Its wheels are missing in the records, so only the alarm itself can tell.
    for (const bool vibration : {true, false}) {
        AlarmTrip t;
        const cab::IngestRecordBin& state = t.last[cab::REC_STATE];
        t.run(5U);
        TEST_ASSERT_EQUAL_INT(1, t.recs[cab::REC_STATE]);
        TEST_ASSERT_EQUAL_UINT8(0U, state.alarmSev);
        t.tractor = alarmBody("T1-R", rules::SEV_RED,
                              vibration ? blelr2::REASON_ML_BEARING_IMPULSE : blelr2::REASON_TEMP_CRITICAL_BRAKE, 7U);
        t.run(5U);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, t.last[cab::REC_ALARM].alarmSev);
        t.tractorOnAir = false;
        t.run(190U);
        TEST_ASSERT_EQUAL_INT(1, t.recs[cab::REC_MODULE_LOST]);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, t.last[cab::REC_MODULE_LOST].alarmSev);
        TEST_ASSERT_EQUAL_STRING("T1-R", state.alarmWheelCode);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, state.alarmSev);
        t.press();
        t.run(61U);
        TEST_ASSERT_EQUAL_STRING(vibration ? "T1-R" : "OK", state.alarmWheelCode);
        TEST_ASSERT_EQUAL_UINT8(vibration ? rules::SEV_YELLOW : rules::SEV_GREEN, state.alarmSev);
    }

    // An alarm record names an alarm of its own, which can be milder than the one on the screen
    AlarmTrip t;
    const cab::IngestRecordBin& alarm = t.last[cab::REC_ALARM];
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 7U);
    t.run(5U);
    t.trailer = alarmBody("P2-L", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 3U);
    t.run(1U);
    TEST_ASSERT_EQUAL_STRING("P2-L", alarm.alarmWheelCode);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, alarm.alarmSev);
    t.run(61U);
    TEST_ASSERT_EQUAL_STRING("T1-R", t.last[cab::REC_STATE].alarmWheelCode);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, t.last[cab::REC_STATE].alarmSev);
    t.hear(0x200099U, 1U, alarmBody("P3-R", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 9U));
    t.run(1U);
    TEST_ASSERT_TRUE((alarm.flags & cab::REC_FLAG_UNBOUND) != 0U);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, alarm.alarmSev);

    // ...or worse
    t.tractor = kCalmTractor;
    t.trailer = kCalmTrailer;
    t.run(1U);
    t.press();
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    t.hear(0x200099U, 1U, alarmBody("P3-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U));
    t.run(1U);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, alarm.alarmSev);
}

void test_cab_driving_off_with_a_waiting_red_alarm(void) {
    AlarmTrip t;
    t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    t.speedX10 = 0U;
    t.run(40U);
    const uint32_t beeps = t.snap().buzzerTriggerSeq;
    TEST_ASSERT_EQUAL_INT(0, t.recs[cab::REC_MOVING_WITH_RED]);
    t.speedX10 = 140U;
    t.run(1U);
    TEST_ASSERT_EQUAL_INT(1, t.recs[cab::REC_MOVING_WITH_RED]);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, t.last[cab::REC_MOVING_WITH_RED].alarmSev);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_FALSE(t.snap().redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_REMINDER, t.snap().buzzerPattern);
    TEST_ASSERT_EQUAL_UINT32(beeps + 1U, t.snap().buzzerTriggerSeq);

    // With another wheel that is red right now, answered or not, the siren comes back as before
    t.trailer = alarmBody("P2-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U);
    t.run(2U);
    ASSERT_ALARM(t.press(), rules::SEV_RED, "T1-R", true);
    t.speedX10 = 0U;
    t.run(40U);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);
    const uint32_t before = t.snap().buzzerTriggerSeq;
    t.speedX10 = 140U;
    for (int i = 0; i < 2; ++i) {
        t.run(1U);
        TEST_ASSERT_EQUAL_INT(2, t.recs[cab::REC_MOVING_WITH_RED]);
        TEST_ASSERT_EQUAL_STRING("P2-L", t.last[cab::REC_MOVING_WITH_RED].alarmWheelCode);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "P2-L", false);
        TEST_ASSERT_FALSE(t.snap().redAcked);
        TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);
        TEST_ASSERT_EQUAL_UINT32(before + 1U, t.snap().buzzerTriggerSeq);
    }
}

void test_cab_waiting_red_alarm_lets_a_parked_screen_go_dark(void) {
    AlarmTrip t;
    t.speedX10 = 0U;
    t.tractor  = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    t.run(600U);
    TEST_ASSERT_FALSE(t.snap().parkedScreenOff); // Red by the module: lit, as before
    t.tractor = kCalmTractor;
    t.run(290U);
    TEST_ASSERT_FALSE(t.snap().parkedScreenOff);
    t.run(20U);
    TEST_ASSERT_TRUE(t.snap().parkedScreenOff);

    TEST_ASSERT_FALSE(t.press().parkedScreenOff); // The first touch only wakes it
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, t.snap().screen);
    t.run(310U);
    TEST_ASSERT_TRUE(t.snap().parkedScreenOff);
    t.speedX10 = 200U;
    t.run(1U);
    TEST_ASSERT_FALSE(t.snap().parkedScreenOff);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);

    t.speedX10 = 0U;
    t.run(310U);
    TEST_ASSERT_TRUE(t.snap().parkedScreenOff);
    t.trailer = alarmBody("P2-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U);
    t.run(1U);
    TEST_ASSERT_FALSE(t.snap().parkedScreenOff);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P2-L", false);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);
}

// It can wait from the evening until the morning, and with the brightness of the night nobody sees it in the sun
void test_cab_waiting_red_alarm_lets_the_day_come(void) {
    static constexpr uint32_t kNight = 1797638400UL, kNoon = 1797674400UL;
    AlarmTrip t;
    t.utcSec = kNight;
    t.run(5U);
    TEST_ASSERT_FALSE(t.snap().isDayTheme);
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    t.run(5U);
    t.utcSec = kNoon;
    t.run(5U);
    TEST_ASSERT_FALSE(t.snap().isDayTheme); // Not while the module reports the danger, as before
    t.tractor = kCalmTractor;
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_TRUE(t.snap().isDayTheme);
}

void test_cab_silent_pilot_and_demo_hold_nothing(void) {
    AlarmTrip t;
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    t.run(5U);
    t.tractor          = kCalmTractor;
    t.tractor.extFlags = blelr2::MOD_EXT_ALARMS_MUTED;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    t.tractor = kCalmTractor;
    t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 8U);
    t.press();
    t.tractor.extFlags = blelr2::MOD_EXT_ALARMS_MUTED;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);

    // Alarms of the truck do not come into the demo or back from it
    t.tractor = kCalmTractor;
    t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 9U);
    t.press();
    t.redAndCalm("P2-L", blelr2::REASON_TEMP_CRITICAL_BRAKE, 3U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "P2-L", true);
    cab::DemoScript demo;
    demo.resetLoop(t.st, t.now);
    demo.stepLoop(t.st, t.now + 1000U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);

    // And an alarm of the demo goes out with its story, as before
    t.redAndCalm("P2-L", blelr2::REASON_ML_BEARING_IMPULSE, 4U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    t.st.setDemoMode(false);
    t.run(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
}

void test_cab_new_trailer_question_goes_before_check_the_bearing(void) {
    AlarmTrip t;
    t.redAndCalm("P2-L", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    t.press();
    t.trailerOnAir = false; // Another trailer with the engine running
    t.strangerId   = 0x200050U;
    t.run(130U);
    TEST_ASSERT_TRUE(t.snap().rehookPrompt.active);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "P2-L", true);

    // A yellow alarm of a module goes before the question: the knob selects wheels, the press answers nothing
    t.tractor = alarmBody("T2-L", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 3U);
    t.run(2U);
    t.st.onKnobRotate(1, t.now);
    TEST_ASSERT_TRUE(t.snap().rehookChoiceYes);
    TEST_ASSERT_TRUE(t.snap().selectedWheelIdx >= 0);
    t.st.onButtonShort(t.now);
    TEST_ASSERT_TRUE(t.press().rehookPrompt.active);
    // So does a red one that waits: the press is its answer
    t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 4U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "P2-L", true);
    TEST_ASSERT_EQUAL_UINT32(0x200042U, t.st.pairedTrailerId());

    t.st.onKnobRotate(1, t.now);
    TEST_ASSERT_FALSE(t.snap().rehookChoiceYes);
    t.st.onKnobRotate(1, t.now);
    TEST_ASSERT_TRUE(t.snap().rehookChoiceYes);
    TEST_ASSERT_EQUAL_INT(-1, t.snap().selectedWheelIdx);
    ASSERT_ALARM(t.press(), rules::SEV_GREEN, "OK", false); // The old trailer has taken its bearing along
    TEST_ASSERT_EQUAL_UINT32(0x200050U, t.st.pairedTrailerId());
    TEST_ASSERT_FALSE(t.snap().rehookPrompt.active);
}

void test_cab_every_wheel_that_only_the_cab_holds_is_marked(void) {
    AlarmTrip t;
    t.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    t.press();
    t.redAndCalm("P2-L", blelr2::REASON_VIB_SPIKE, 3U);
    t.press();
    t.redAndCalm("P3-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 4U);
    t.tractor = alarmBody("T2-L", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 8U);
    t.run(2U);
    const cab::CabSnapshot s = t.snap();
    ASSERT_ALARM(s, rules::SEV_RED, "P3-R", true);
    for (int i = 0; i < cab::kMaxTotalWheels; ++i) {
        const bool check = i == 1 || i == 10, waits = i == 13, live = i == 2; // T1-R and P2-L, P3-R, T2-L
        TEST_ASSERT_EQUAL_INT(check || waits, s.wheels[i].held);
        TEST_ASSERT_EQUAL_UINT8(waits ? rules::SEV_RED : (check || live ? rules::SEV_YELLOW : rules::SEV_GREEN),
                                s.wheels[i].severity);
    }
    // The alarm that is shown now is reported by its module, the marks of the other wheels stay
    ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T2-L", false);
    TEST_ASSERT_TRUE(t.snap().wheels[1].held && t.snap().wheels[10].held && !t.snap().wheels[2].held);
    t.tractor = kCalmTractor;
    t.run(1U);
    ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
}

// ============================================================================
// The screen loses its power while a red alarm waits for the driver
// ============================================================================

// An AlarmTrip whose cab has a flash memory, as the firmware uses it
struct FlashTrip : AlarmTrip {
    cab::SavedRedAlarms flash{};
    int                 writes = 0;

    void drive(uint32_t seconds) {
        for (uint32_t i = 0U; i < seconds; ++i) {
            run(1U);
            save();
        }
    }

    void save() {
        cab::SavedRedAlarms out{};
        if (!st.consumeRedAlarmsDirty(out, now)) return;
        flash = out;
        ++writes;
    }

    // Everything but the flash is gone and millis() starts again
    void restart(uint32_t trailerId = 0x200042U) {
        st.init(0xA1B2C3U, 6U, "3.2.0");
        st.setPairedTractor(0x100001U, "TR_001");
        st.setPairedTrailer(trailerId, "TL_042");
        st.restoreRedAlarms(flash);
        now = 1000U;
        std::memset(recs, 0, sizeof(recs));
    }
};

void test_cab_unanswered_red_survives_a_restart(void) {
    FlashTrip t;
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 5U);
    t.drive(5U);
    t.tractor = kCalmTractor; // Only the cab holds it now
    t.drive(60U);
    const cab::CabSnapshot before = t.snap();
    ASSERT_ALARM(before, rules::SEV_RED, "T1-R", true);

    t.speedX10 = 0U;
    t.restart();
    cab::CabSnapshot s = t.snap(); // The very first picture, no module has spoken yet
    ASSERT_ALARM(s, rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, s.screen);
    TEST_ASSERT_FALSE(s.redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, s.buzzerPattern); // The danger is over, the siren stays silent
    TEST_ASSERT_EQUAL_UINT8(before.alarmReasonCode, s.alarmReasonCode);
    TEST_ASSERT_EQUAL_UINT16(5U, s.alarmId);
    TEST_ASSERT_TRUE(s.alarmTempValid);
    TEST_ASSERT_FLOAT_WITHIN(0.06f, before.alarmTempC, s.alarmTempC);
    TEST_ASSERT_FLOAT_WITHIN(0.06f, before.alarmDeltaC, s.alarmDeltaC);
    TEST_ASSERT_FLOAT_WITHIN(0.006f, before.alarmVibRmsMmS, s.alarmVibRmsMmS);

    // The server never hears that all is well
    t.drive(5U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_INT(1, t.recs[cab::REC_STATE]);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, t.last[cab::REC_STATE].alarmSev);
    TEST_ASSERT_EQUAL_STRING("T1-R", t.last[cab::REC_STATE].alarmWheelCode);
    TEST_ASSERT_EQUAL_UINT8(3U, t.last[cab::REC_STATE].wheels[1].sev);

    // He starts at once, long before the 30 s of a stop: still "drove off with a red alarm"
    const uint32_t beeps = t.snap().buzzerTriggerSeq;
    t.speedX10 = 300U;
    t.drive(1U);
    TEST_ASSERT_EQUAL_INT(1, t.recs[cab::REC_MOVING_WITH_RED]);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_REMINDER, t.snap().buzzerPattern);
    TEST_ASSERT_EQUAL_UINT32(beeps + 1U, t.snap().buzzerTriggerSeq);
    t.drive(60U);
    TEST_ASSERT_EQUAL_INT(1, t.recs[cab::REC_MOVING_WITH_RED]);

    // It waits through any number of restarts, and the answer ends it for good
    t.restart();
    t.drive(3U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true); // "Check the bearing", as without the restart
    t.save();
    TEST_ASSERT_EQUAL_UINT16(0U, t.flash.waitsMask);
    t.restart();
    t.drive(3U);
    ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
}

void test_cab_red_that_calms_down_while_the_screen_is_dark(void) {
    { // The module has nothing to report any more when the screen comes back
        FlashTrip t;
        t.trailer = alarmBody("P3-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U);
        t.drive(5U);
        t.restart();
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "P3-L", false);
        TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern); // The last word was "danger"
        t.trailer = kCalmTrailer;
        t.drive(1U);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "P3-L", true);
        TEST_ASSERT_NOT_EQUAL(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);
        ASSERT_ALARM(t.press(), rules::SEV_GREEN, "OK", false); // It was only about heat
    }
    { // It is still red: one alarm, not two
        FlashTrip t;
        t.trailer = alarmBody("P3-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U);
        t.drive(5U);
        t.speedX10 = 0U;
        t.restart();
        const uint32_t beeps = t.snap().buzzerTriggerSeq;
        t.drive(5U);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "P3-L", false);
        TEST_ASSERT_EQUAL_UINT32(beeps, t.snap().buzzerTriggerSeq);
        TEST_ASSERT_TRUE(t.press().redAcked);
        t.save();
        TEST_ASSERT_EQUAL_UINT16(0U, t.flash.waitsMask);
        t.trailer = kCalmTrailer;
        t.drive(1U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    { // The module never speaks again: the siren does not give up, the answer still works
        FlashTrip t;
        t.trailer = alarmBody("P3-L", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U);
        t.drive(5U);
        t.trailerOnAir = false;
        t.restart();
        t.drive(130U);
        TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, t.snap().trailer.link);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "P3-L", false);
        TEST_ASSERT_EQUAL_UINT8(cab::BUZ_RED_CONTINUOUS, t.snap().buzzerPattern);
        TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, t.last[cab::REC_MODULE_LOST].alarmSev);
        ASSERT_ALARM(t.press(), rules::SEV_GREEN, "OK", false);
        t.save();
        TEST_ASSERT_EQUAL_UINT16(0U, t.flash.waitsMask);
    }
    { // The same for one that was calm already: heard before the module has said a word
        FlashTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 5U);
        t.drive(5U);
        t.tractor = kCalmTractor;
        t.drive(2U);
        t.tractorOnAir = false;
        t.restart();
        t.drive(3U);
        ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "T1-R", true);
        t.tractorOnAir = true;
        t.drive(5U);
        ASSERT_ALARM(t.snap(), rules::SEV_YELLOW, "T1-R", true);
    }
}

void test_cab_restart_brings_back_every_waiting_wheel(void) {
    FlashTrip t;
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    t.drive(2U);
    t.trailer = alarmBody("P2-L", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 9U);
    t.drive(2U);
    t.tractor = kCalmTractor;
    t.trailer = kCalmTrailer;
    t.drive(2U);
    const cab::CabSnapshot before = t.snap();
    t.restart();
    t.drive(2U);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, before.alarmWheelCode, true); // The same wheel is on the screen
    const bool tractorFirst = before.alarmWheelCode[0] == 'T';
    ASSERT_ALARM(t.press(), rules::SEV_RED, tractorFirst ? "P2-L" : "T1-R", true);
    ASSERT_ALARM(t.press(), rules::SEV_YELLOW, "P2-L", true); // Heat leaves nothing, vibration leaves "check the bearing"
}

void test_cab_restart_drops_an_alarm_that_is_not_ours(void) {
    { // Another trailer: its wheels have nothing to do with the old alarm
        FlashTrip t;
        t.redAndCalm("P2-L", blelr2::REASON_TEMP_CRITICAL_BRAKE, 9U);
        t.save();
        TEST_ASSERT_NOT_EQUAL(0U, t.flash.waitsMask);
        t.restart(0x200099U);
        t.drive(2U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
        TEST_ASSERT_EQUAL_UINT16(0U, t.flash.waitsMask); // ...and it does not come back with the old trailer
    }
    { // Answered while the module still reported it, or never red at all: nothing to keep
        FlashTrip t;
        t.tractor = alarmBody("T1-R", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 4U);
        t.drive(5U);
        TEST_ASSERT_EQUAL_INT(0, t.writes);
        t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
        t.drive(5U);
        t.press();
        t.save();
        TEST_ASSERT_EQUAL_UINT16(0U, t.flash.waitsMask);
    }
    { // Flash of another firmware
        FlashTrip t;
        t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
        t.save();
        t.flash.version    = cab::SavedRedAlarms::kVersion + 1U;
        t.flash.shownWheel = 100;
        t.restart();
        t.drive(2U);
        ASSERT_ALARM(t.snap(), rules::SEV_GREEN, "OK", false);
    }
    { // The demo is no answer: neither when the power ends it, nor the command
        FlashTrip t;
        t.redAndCalm("T1-R", blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
        t.save();
        const int writes = t.writes;
        cab::DemoScript demo;
        demo.resetLoop(t.st, t.now);
        for (int i = 0; i < 100; ++i) {
            t.now += 1000U;
            demo.stepLoop(t.st, t.now);
            t.save();
        }
        TEST_ASSERT_EQUAL_INT(writes, t.writes);
        t.st.setDemoMode(false);
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
        t.restart();
        ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    }
}

void test_cab_long_red_alarm_spares_the_flash(void) {
    FlashTrip t;
    t.drive(600U);
    TEST_ASSERT_EQUAL_INT(0, t.writes);
    for (int i = 0; i < 600; ++i) { // The wheel gets hotter with every packet
        t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
        t.tractor.wheels[1].tempDeciC = static_cast<int16_t>(1250 + i);
        t.drive(1U);
        if (i == 0) TEST_ASSERT_EQUAL_INT(1, t.writes); // The alarm itself does not wait
    }
    TEST_ASSERT_LESS_OR_EQUAL_INT(11, t.writes);
    t.tractor = kCalmTractor;
    t.drive(1U); // The last figures go to flash together with the end of the danger
    TEST_ASSERT_EQUAL_INT16(1849, t.flash.wheels[1].tempDeciC);
    const int writes = t.writes;
    t.drive(3600U);
    TEST_ASSERT_LESS_OR_EQUAL_INT(writes + 1, t.writes);
}

// 49.7 days after power-on millis() starts from 0 again
// The radio stamps a packet when it arrives. When its turn comes, the screen can be a few ms further.
void test_cab_packet_older_than_the_last_update_upsets_no_timer(void) {
    AlarmTrip t;
    const auto hearLate = [&t](const blelr2::ModulePayloadV3& body) {
        t.now -= 5U;
        t.hear(0x100001U, 1U, body);
        t.now += 5U;
    };

    // The siren ends with such a packet: silence, and not the reminder that is due five minutes later
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 5U);
    t.run(5U);
    const uint32_t beeps = t.snap().buzzerTriggerSeq;
    hearLate(kCalmTractor);
    ASSERT_ALARM(t.snap(), rules::SEV_RED, "T1-R", true);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);
    TEST_ASSERT_EQUAL_UINT32(beeps, t.snap().buzzerTriggerSeq);

    // The truck has stood for a second, not for thirty: driving on is no "drove off with a red alarm"
    t.speedX10 = 0U;
    t.run(1U);
    hearLate(t.tractor);
    t.speedX10 = 300U;
    t.run(5U);
    TEST_ASSERT_EQUAL_INT(0, t.recs[cab::REC_MOVING_WITH_RED]);
}

void test_cab_held_alarm_survives_the_restart_of_millis(void) {
    AlarmTrip reminder(0xFFFFFFFFU - 100000U);
    reminder.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    const uint32_t beeps = reminder.snap().buzzerTriggerSeq;
    reminder.run(297U);
    TEST_ASSERT_TRUE(reminder.now < 1000000U);
    TEST_ASSERT_EQUAL_UINT32(beeps, reminder.snap().buzzerTriggerSeq);
    reminder.run(3U);
    TEST_ASSERT_EQUAL_UINT32(beeps + 1U, reminder.snap().buzzerTriggerSeq);

    AlarmTrip key(0xFFFFFFFFU - 12000U);
    key.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    key.press();
    key.ignition = false;
    key.run(10U);
    TEST_ASSERT_TRUE(key.now < 1000000U);
    ASSERT_ALARM(key.snap(), rules::SEV_YELLOW, "T1-R", true);
    key.run(1U);
    ASSERT_ALARM(key.snap(), rules::SEV_GREEN, "OK", false);

    AlarmTrip parked(0xFFFFFFFFU - 100000U);
    parked.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    parked.speedX10 = 0U;
    parked.run(290U);
    TEST_ASSERT_FALSE(parked.snap().parkedScreenOff);
    parked.run(20U);
    TEST_ASSERT_TRUE(parked.snap().parkedScreenOff);

    AlarmTrip rest(0xFFFFFFFFU - 100000U);
    rest.redAndCalm("T1-R", blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    rest.press();
    rest.speedX10 = 0U;
    rest.run(8U * kHourSec);
    TEST_ASSERT_TRUE(rest.now < 0x80000000U);
    ASSERT_ALARM(rest.snap(), rules::SEV_YELLOW, "T1-R", true);
    rest.run(1U);
    ASSERT_ALARM(rest.snap(), rules::SEV_GREEN, "OK", false);

    // A module that falls silent just before it is lost two minutes later, as at any other time
    AlarmTrip silent(0xFFFFFFFFU - 30000U);
    silent.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_ML_BEARING_IMPULSE, 7U);
    silent.run(20U);
    silent.tractorOnAir = false;
    silent.run(125U);
    TEST_ASSERT_TRUE(silent.now < 1000000U);
    TEST_ASSERT_EQUAL_UINT8(cab::MOD_LINK_LOST, silent.snap().tractor.link);
    TEST_ASSERT_EQUAL_INT(1, silent.recs[cab::REC_MODULE_LOST]);
    ASSERT_ALARM(silent.press(), rules::SEV_YELLOW, "T1-R", true);
}

void test_all_wheels_hot_held_when_both_thermocouples_open_and_acked(void) {
    // All 4 wheels reach 145 C -> ALL_WHEELS_HOT RED with thermalAllLatched set on both axles.
    rules::RuleEngine e;
    e.init();
    e.config().vehicleClass     = rules::VEHICLE_TRUCK;
    e.config().tempRulesEnabled = true;
    const uint32_t kAx1 = 0x550000U;
    const uint32_t kAx2 = 0x550001U;
    e.assignNodeSlot(kAx1, rules::SLOT_TRAILER_A2, rules::SIDE_BOTH);
    e.assignNodeSlot(kAx2, rules::SLOT_TRAILER_A3, rules::SIDE_BOTH);

    uint32_t tMs = 1000U;
    auto pushSec = [&](float t1L, float t1R, float t2L, float t2R, uint8_t flags1, uint8_t flags2) {
        can2::AxleTelemetry a1{};
        a1.nodeId = kAx1; a1.tempLeftC = t1L; a1.tempRightC = t1R;
        a1.vibRmsLeft = a1.vibRmsRight = 1.4f;
        a1.crestLeft = a1.crestRight = 1.5f;
        a1.kurtosisLeft = a1.kurtosisRight = 3.0f;
        a1.statusFlags = flags1;
        can2::AxleTelemetry a2{};
        a2.nodeId = kAx2; a2.tempLeftC = t2L; a2.tempRightC = t2R;
        a2.vibRmsLeft = a2.vibRmsRight = 1.4f;
        a2.crestLeft = a2.crestRight = 1.5f;
        a2.kurtosisLeft = a2.kurtosisRight = 3.0f;
        a2.statusFlags = flags2;
        e.onAxleTelemetry(a1, true, tMs);
        e.onAxleTelemetry(a2, true, tMs);
        e.update(tMs);
        tMs += 1000U;
    };

    const uint8_t kBothOk   = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;
    const uint8_t kBothOpen = can2::FLAG_LEFT_OPEN | can2::FLAG_RIGHT_OPEN;

    for (int i = 0; i < 10; ++i) pushSec(145.0f, 144.0f, 143.0f, 145.0f, kBothOk, kBothOk);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("ALL_WHEELS_HOT", e.nodes()[0].lastReason);
    TEST_ASSERT_TRUE(e.nodes()[0].thermalAllLatched);
    TEST_ASSERT_TRUE(e.nodes()[1].thermalAllLatched);

    // Both thermocouples on axle 1 and axle 2 burn open during ALL_WHEELS_HOT: RED must stay held past 60 s!
    for (int i = 0; i < 80; ++i) pushSec(0.0f, 0.0f, 0.0f, 0.0f, kBothOpen, kBothOpen);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, e.indicator().driverSeverity);

    // Driver acknowledgment clears the held open-TC alarm cleanly.
    TEST_ASSERT_TRUE(e.acknowledgeHeldAlarms());
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, e.indicator().driverSeverity);
}

void test_cab_all_wheels_hot_acks_all_unit_wheels_at_once(void) {
    // When all 4 trailer wheels report RED with REASON_ALL_WHEELS_HOT, one press of "Почув"
    // confirms all 4 trailer wheels at once without touching an independent tractor RED alarm.
    AlarmTrip t;
    t.trailer = kCalmTrailer;
    t.trailer.driverSeverity = rules::SEV_RED;
    t.trailer.alarmId        = 42U;
    t.trailer.reasonCode     = blelr2::REASON_ALL_WHEELS_HOT;
    std::snprintf(t.trailer.wheelCode, sizeof(t.trailer.wheelCode), "P2-L");
    for (int i = 0; i < 4; ++i) {
        t.trailer.wheels[i].tempDeciC  = 1450;
        t.trailer.wheels[i].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING |
                                         blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    }
    t.run(5U);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_RED_FULL, t.snap().screen);
    TEST_ASSERT_FALSE(t.snap().redAcked);
    TEST_ASSERT_EQUAL_UINT8(blelr2::REASON_ALL_WHEELS_HOT, t.snap().alarmReasonCode);

    // Single press acknowledges all 4 trailer wheels together (no 3 extra presses required!)
    t.press();
    TEST_ASSERT_TRUE(t.snap().redAcked);
    TEST_ASSERT_EQUAL_UINT8(cab::BUZ_OFF, t.snap().buzzerPattern);

    // Once the trailer cools back to calm, no unacknowledged trailer wheels remain held
    t.trailer = kCalmTrailer;
    t.run(2U);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, t.snap().highestSeverity);
    TEST_ASSERT_EQUAL_UINT8(cab::SCR_MAIN, t.snap().screen);

    // Verify independent tractor RED alarm is NOT dismissed by acking trailer ALL_WHEELS_HOT
    t.trailer.driverSeverity = rules::SEV_RED;
    t.trailer.alarmId        = 43U;
    t.trailer.reasonCode     = blelr2::REASON_ALL_WHEELS_HOT;
    std::snprintf(t.trailer.wheelCode, sizeof(t.trailer.wheelCode), "P2-L");
    for (int i = 0; i < 4; ++i) {
        t.trailer.wheels[i].tempDeciC  = 1460;
        t.trailer.wheels[i].wheelFlags = blelr2::WHL_FLAG_TEMP_OK | blelr2::WHL_FLAG_MOVING |
                                         blelr2::WHL_FLAG_ALARM_HOT | blelr2::WHL_FLAG_ALARM_RED;
    }
    t.tractor = alarmBody("T1-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 44U);
    t.run(3U);
    // First press acks whichever unit is shown; the other unit must still remain unacked RED
    t.press();
    TEST_ASSERT_FALSE(t.snap().redAcked);
    // Second press acks the remaining unit
    t.press();
    TEST_ASSERT_TRUE(t.snap().redAcked);
}

void test_s3_single_and_dual_channel_node_norm_export_import_roundtrip(void) {
    // Both single-channel v1 pairs (SIDE_LEFT + SIDE_RIGHT) and dual-channel v1.1 nodes (SIDE_BOTH)
    // must export and restore learned wheel norms across power cycles.
    rules::RuleEngine src;
    src.init();
    src.config().vehicleClass     = rules::VEHICLE_TRUCK;
    src.config().tempRulesEnabled = false;
    const uint32_t kLeftId  = 0xAA0001U;
    const uint32_t kRightId = 0xAA0002U;
    const uint32_t kDualId  = 0xBB0001U;
    src.assignNodeSlot(kLeftId,  rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    src.assignNodeSlot(kRightId, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);
    src.assignNodeSlot(kDualId,  rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);

    uint32_t tMs = 1000U;
    auto push = [&](rules::RuleEngine& eng, float rms) {
        can2::AxleTelemetry l{};
        l.nodeId = kLeftId; l.vibRmsLeft = l.vibRmsRight = rms;
        l.crestLeft = l.crestRight = 1.5f; l.kurtosisLeft = l.kurtosisRight = 3.0f;
        l.statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OPEN | can2::FLAG_RIGHT_MIRROR;
        can2::AxleTelemetry r{};
        r.nodeId = kRightId; r.vibRmsLeft = r.vibRmsRight = rms;
        r.crestLeft = r.crestRight = 1.5f; r.kurtosisLeft = r.kurtosisRight = 3.0f;
        r.statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OPEN | can2::FLAG_RIGHT_MIRROR;
        can2::AxleTelemetry d{};
        d.nodeId = kDualId; d.vibRmsLeft = d.vibRmsRight = rms;
        d.crestLeft = d.crestRight = 1.5f; d.kurtosisLeft = d.kurtosisRight = 3.0f;
        d.statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;
        eng.onAxleTelemetry(l, false, tMs);
        eng.onAxleTelemetry(r, false, tMs);
        eng.onAxleTelemetry(d, false, tMs);
        eng.update(tMs);
        tMs += 1000U;
    };

    // Establish idle floor then drive 150 s so all three nodes become baseline-ready
    for (int i = 0; i < 15; ++i) push(src, 0.25f);
    for (int i = 0; i < 150; ++i) push(src, 1.30f + 0.05f * static_cast<float>(i % 3));

    rules::SavedAxleNorm normL{}, normR{}, normD{};
    TEST_ASSERT_TRUE(src.exportNorm(kLeftId, normL));
    TEST_ASSERT_TRUE(src.exportNorm(kRightId, normR));
    TEST_ASSERT_TRUE(src.exportNorm(kDualId, normD));
    TEST_ASSERT_GREATER_OR_EQUAL_UINT32(120U, normL.wheel[0].samples);
    TEST_ASSERT_EQUAL_UINT32(0U, normL.wheel[1].samples);
    TEST_ASSERT_GREATER_OR_EQUAL_UINT32(120U, normR.wheel[0].samples);
    TEST_ASSERT_GREATER_OR_EQUAL_UINT32(120U, normD.wheel[0].samples);
    TEST_ASSERT_GREATER_OR_EQUAL_UINT32(120U, normD.wheel[1].samples);

    // Fresh engine after reboot restores norms immediately as ready
    rules::RuleEngine dst;
    dst.init();
    dst.config().vehicleClass     = rules::VEHICLE_TRUCK;
    dst.config().tempRulesEnabled = false;
    dst.assignNodeSlot(kLeftId,  rules::SLOT_TRACTOR_A1, rules::SIDE_LEFT);
    dst.assignNodeSlot(kRightId, rules::SLOT_TRACTOR_A1, rules::SIDE_RIGHT);
    dst.assignNodeSlot(kDualId,  rules::SLOT_TRACTOR_A2, rules::SIDE_BOTH);
    TEST_ASSERT_TRUE(dst.importNorm(kLeftId, normL));
    TEST_ASSERT_TRUE(dst.importNorm(kRightId, normR));
    TEST_ASSERT_TRUE(dst.importNorm(kDualId, normD));

    const auto* nodes = dst.nodes();
    TEST_ASSERT_TRUE(nodes[0].baseLeft.ready);
    TEST_ASSERT_TRUE(nodes[1].baseLeft.ready);
    TEST_ASSERT_TRUE(nodes[2].baseLeft.ready);
    TEST_ASSERT_TRUE(nodes[2].baseRight.ready);
    TEST_ASSERT_FLOAT_WITHIN(0.05f, normL.wheel[0].meanRms, nodes[0].baseLeft.meanRms);
    TEST_ASSERT_FLOAT_WITHIN(0.05f, normD.wheel[1].meanRms, nodes[2].baseRight.meanRms);
}

void test_stress_rule_engine_millis_wraparound_preserves_exact_timers(void) {
    // Steps RuleEngine at 100 ms ticks directly across 49.7-day uint32 rollover
    // (0xFFFFFA24 -> 0x00000000 -> 0x00003A98) and verifies red/yellow accumulators
    // advance by exact 100 ms increments (no 10x spike on rollover or nowMs == 0).
    rules::RuleEngine e;
    e.init();
    e.config().vehicleClass     = rules::VEHICLE_TRUCK;
    e.config().tempRulesEnabled = true;
    e.config().redConfirmMs     = 5000U;
    const uint32_t kNode = 0xCC0001U;
    e.assignNodeSlot(kNode, rules::SLOT_TRAILER_A2, rules::SIDE_BOTH);

    can2::AxleTelemetry hot{};
    hot.nodeId = kNode;
    hot.tempLeftC = 42.0f;
    hot.tempRightC = 115.0f; // Critical brake overheat on P2-R
    hot.vibRmsLeft = hot.vibRmsRight = 1.2f;
    hot.crestLeft = hot.crestRight = 1.8f;
    hot.kurtosisLeft = hot.kurtosisRight = 3.0f;
    hot.statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;

    // Warm up right before wraparound with 100 ms ticks (starting 1500 ms before 2^32)
    uint32_t tMs = 0xFFFFFFFFU - 1499U; // 0xFFFFFA24
    // First tick initializes lastUpdateMs_ (uses calm sample so redAccumMs stays 0)
    can2::AxleTelemetry calm = hot;
    calm.tempRightC = 43.0f;
    e.onAxleTelemetry(calm, true, tMs);
    e.update(tMs);

    // Now feed 40 ticks of 100 ms (= 4.0 s total), crossing 0xFFFFFFFF -> 0x00000000 mid-way!
    bool crossedZero = false;
    for (int i = 0; i < 40; ++i) {
        const uint32_t prev = tMs;
        tMs += 100U;
        if (tMs < prev || tMs == 0U) crossedZero = true;
        e.onAxleTelemetry(hot, true, tMs);
        e.update(tMs);
    }
    TEST_ASSERT_TRUE(crossedZero);
    // 4.0 s < 5.0 s confirm window: MUST NOT have prematurely jumped to RED on wraparound!
    TEST_ASSERT_EQUAL_UINT32(4000U, e.nodes()[0].redAccumMs);
    TEST_ASSERT_FALSE(e.nodes()[0].redLatched);

    // 10 more 100 ms ticks (= 5.0 s exact) latches RED on P2-R
    for (int i = 0; i < 10; ++i) {
        tMs += 100U;
        e.onAxleTelemetry(hot, true, tMs);
        e.update(tMs);
    }
    TEST_ASSERT_TRUE(e.nodes()[0].redLatched);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, e.indicator().driverSeverity);
    TEST_ASSERT_EQUAL_STRING("P2-R", e.indicator().wheelCode);

    // Node silence across wraparound: stop sending and advance past kNodeOfflineTimeoutMs
    const uint32_t lastRx = tMs;
    tMs = lastRx + kNodeOfflineTimeoutMs + 1000U;
    e.update(tMs);
    TEST_ASSERT_FALSE(e.nodes()[0].online);
}

void test_stress_pairing_eviction_across_millis_wraparound_keeps_newest_trailer(void) {
    // At a full truck stop (16 nearby trailers) right after 49.7-day millis() rollover,
    // PairingManager must evict the oldest pre-rollover trailer, NEVER a brand-new post-rollover trailer.
    cab::PairingManager pm;
    pm.setPairedTractor(0x100001U, "TR_001");
    pm.setPairedTrailer(0x200001U, "TL_OLD");

    blelr2::ModulePayloadV3 body{};
    body.role           = blelr2::ROLE_TRAILER;
    body.axleTotalCount = 3U;
    body.axle1Num       = 2U;
    body.axle2Num       = 3U;

    // 15 foreign trailers heard BEFORE rollover (oldest is 0x300000 at 0xFFFF8000)
    for (uint32_t i = 0; i < 15U; ++i) {
        std::snprintf(body.assetId, sizeof(body.assetId), "TL_%03u", static_cast<unsigned>(i));
        pm.onModuleHeard(0x300000U + i, body, -80, 0xFFFF8000U + i * 1000U);
    }

    // 16th slot: our brand-new trailer heard AFTER rollover at nowMs = 0x00000100 (100 ms)
    const uint32_t kNewTrailer = 0x400099U;
    std::snprintf(body.assetId, sizeof(body.assetId), "TL_NEW");
    pm.onModuleHeard(kNewTrailer, body, -52, 0x00000100U);

    // 17th trailer arrives at nowMs = 0x00000500 -> forces eviction of 1 slot
    std::snprintf(body.assetId, sizeof(body.assetId), "TL_17");
    pm.onModuleHeard(0x3000FFU, body, -85, 0x00000500U);

    // Verify kNewTrailer survived eviction and oldest 0x300000 was evicted instead
    cab::HeardModuleInfo heard[cab::kMaxHeardModules] = {};
    const size_t count = pm.listHeardByRole(blelr2::ROLE_TRAILER, heard, cab::kMaxHeardModules, 0x00000500U);
    bool foundNew = false;
    bool foundOldest = false;
    for (size_t i = 0; i < count; ++i) {
        if (heard[i].moduleId24 == kNewTrailer) foundNew = true;
        if (heard[i].moduleId24 == 0x300000U) foundOldest = true;
    }
    TEST_ASSERT_TRUE(foundNew);
    TEST_ASSERT_FALSE(foundOldest);

    // Keep hearing kNewTrailer across 65 s -> continuousStartMs was preserved -> re-hitch prompt fires!
    std::snprintf(body.assetId, sizeof(body.assetId), "TL_NEW");
    for (uint32_t sec = 1U; sec <= 65U; ++sec) {
        const uint32_t t = 0x00000100U + sec * 1000U;
        pm.onModuleHeard(kNewTrailer, body, -52, t);
        pm.update(t, true, 650U);
    }
    TEST_ASSERT_TRUE(pm.rehookPrompt().active);
    TEST_ASSERT_EQUAL_UINT32(kNewTrailer, pm.rehookPrompt().candidateId24);
}

void test_stress_blackbox_json_small_buffers_never_overrun_or_underflow(void) {
    // Canary-guarded buffers of tiny & tight sizes must never overrun past buf[cap]
    // and must always return len < cap with null-termination.
    rules::BlackBoxBuffer bb;
    can2::AxleTelemetry nodes[12] = {};
    for (int i = 0; i < 12; ++i) {
        nodes[i].nodeId      = 0xAA0000U + static_cast<uint32_t>(i);
        nodes[i].tempLeftC   = 45.0f + static_cast<float>(i);
        nodes[i].tempRightC  = 46.0f + static_cast<float>(i);
        nodes[i].vibRmsLeft  = 1.5f;
        nodes[i].vibRmsRight = 1.6f;
        nodes[i].vibPeakLeft = 3.2f;
        nodes[i].vibPeakRight = 3.3f;
        nodes[i].statusFlags = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;
        bb.pushSample(1798600000UL + static_cast<uint32_t>(i), nodes[i]);
    }

    const size_t caps[] = {1U, 2U, 8U, 32U, 96U, 192U, 512U, 2048U};
    static constexpr uint8_t kCanary = 0xA5U;
    uint8_t raw[2064];
    for (size_t cap : caps) {
        std::memset(raw, kCanary, sizeof(raw));
        char* buf = reinterpret_cast<char*>(raw);

        const size_t burstLen = bb.buildAnomalyBurstJson(
            buf, cap, "S3_5BCA80", "TR_001", "TL_042", "2027-01-02T12:00:00Z",
            "00000001-0002-4003-8004-000000000005", "RED", 0xAA0001U,
            "TEMP_CRITICAL_BRAKE", nodes, 12U, 32U);
        TEST_ASSERT_TRUE(burstLen < cap);
        TEST_ASSERT_EQUAL_CHAR('\0', buf[burstLen]);
        for (size_t k = cap; k < cap + 16U; ++k) {
            TEST_ASSERT_EQUAL_HEX8(kCanary, raw[k]);
        }

        std::memset(raw, kCanary, sizeof(raw));
        const size_t hbLen = bb.buildHeartbeatJson(
            buf, cap, "S3_5BCA80", "TR_001", "TL_042", "2027-01-02T12:00:00Z",
            nodes, 12U, 7U);
        TEST_ASSERT_TRUE(hbLen < cap);
        TEST_ASSERT_EQUAL_CHAR('\0', buf[hbLen]);
        for (size_t k = cap; k < cap + 16U; ++k) {
            TEST_ASSERT_EQUAL_HEX8(kCanary, raw[k]);
        }
    }
}

void test_stress_ten_hour_endurance_gradual_bearing_wear_caught_after_freeze(void) {
    // 10-hour simulated haul:
    // - Hour 1 (3600 s): healthy rolling -> norm learns and freezes at kBaselineMatureSamples (3600).
    // - Hours 2..10: bearing on P2-R slowly wears upward (1.2 -> 3.0 mm/s, kurtosis & HF rise).
    // Verifies the frozen norm does NOT drift upward with the wear and reliably raises YELLOW/RED.
    rules::RuleEngine e;
    e.init();
    e.config().vehicleClass     = rules::VEHICLE_TRUCK;
    e.config().tempRulesEnabled = false; // v1.1 vibration-only haul
    const uint32_t kAx = 0xDD0001U;
    e.assignNodeSlot(kAx, rules::SLOT_TRAILER_A2, rules::SIDE_BOTH);
    e.setVehicleSpeed(true, 80.0f);

    uint32_t tMs = 1000U;
    auto step = [&](float vL, float vR, float kR, float hfR) {
        can2::AxleTelemetry t{};
        t.nodeId        = kAx;
        t.vibRmsLeft    = vL;
        t.vibRmsRight   = vR;
        t.crestLeft     = 2.1f;
        t.crestRight    = 2.1f + (vR - 1.2f);
        t.kurtosisLeft  = 3.0f;
        t.kurtosisRight = kR;
        t.hfEnergyLeft  = 0.25f;
        t.hfEnergyRight = hfR;
        t.statusFlags   = can2::FLAG_LEFT_OK | can2::FLAG_RIGHT_OK;
        e.onAxleTelemetry(t, true, tMs);
        e.update(tMs);
        tMs += 1000U;
    };

    // Parked 10 s to establish idle floor, then 3700 s (~1 hour) healthy cruise
    e.setVehicleSpeed(true, 0.0f);
    for (int i = 0; i < 10; ++i) step(0.20f, 0.20f, 3.0f, 0.20f);
    e.setVehicleSpeed(true, 80.0f);
    for (int i = 0; i < 3700; ++i) {
        const float jitter = 0.05f * static_cast<float>((i % 5) - 2);
        step(1.20f + jitter, 1.22f + jitter, 3.0f, 0.25f);
    }
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_GREEN, e.indicator().driverSeverity);
    const float frozenMeanR = e.nodes()[0].baseRight.meanRms;
    const uint32_t frozenSamplesR = e.nodes()[0].baseRight.samples;
    TEST_ASSERT_GREATER_OR_EQUAL_UINT32(3600U, frozenSamplesR);
    TEST_ASSERT_FLOAT_WITHIN(0.15f, 1.22f, frozenMeanR);

    // Hours 2..10 (simulated via 900 s slow ramp — 100 s per simulated hour — enough to exceed confirm windows):
    // Right bearing slowly degrades while left stays healthy at 1.20 mm/s.
    bool alarmTriggered = false;
    for (int i = 0; i < 900; ++i) {
        const float frac = static_cast<float>(i) / 899.0f;
        const float vR   = 1.25f + frac * 2.00f; // 1.25 -> 3.25 mm/s
        const float kR   = 3.1f + frac * 3.8f;   // 3.1 -> 6.9
        const float hfR  = 0.26f + frac * 0.62f; // 0.26 -> 0.88
        step(1.20f, vR, kR, hfR);
        if (e.indicator().driverSeverity >= rules::SEV_YELLOW) {
            alarmTriggered = true;
            TEST_ASSERT_EQUAL_STRING("P2-R", e.indicator().wheelCode);
            break;
        }
    }
    TEST_ASSERT_TRUE(alarmTriggered);
    // Frozen norm MUST NOT have crept upward while the bearing degraded!
    TEST_ASSERT_EQUAL_UINT32(frozenSamplesR, e.nodes()[0].baseRight.samples);
    TEST_ASSERT_FLOAT_WITHIN(0.001f, frozenMeanR, e.nodes()[0].baseRight.meanRms);
}

void test_stress_corrupt_ble_v3_and_nvs_norm_blobs_rejected_safely(void) {
    // 1. Fuzz BLE LR v3 module & cab packet decoders with truncated lengths and bit-flips
    const uint8_t key[16] = {
        0x10, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88,
        0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF, 0x01
    };
    blelr2::PacketHeaderV3 hdr{};
    hdr.senderId24 = 0x123456U;
    hdr.bootCount  = 3U;
    hdr.seq        = 9U;
    blelr2::ModulePayloadV3 modBody{};
    modBody.role = blelr2::ROLE_TRACTOR;
    std::snprintf(modBody.assetId, sizeof(modBody.assetId), "TR_777");
    uint8_t modWire[blelr2::kModuleWireSizeV3] = {};
    TEST_ASSERT_TRUE(blelr2::sealModulePacketV3(hdr, modBody, key, modWire));

    blelr2::PacketHeaderV3 outHdr{};
    blelr2::ModulePayloadV3 outMod{};
    // Every truncated length 0 .. kModuleWireSizeV3-1 must cleanly return false
    for (size_t len = 0U; len < sizeof(modWire); ++len) {
        TEST_ASSERT_FALSE(blelr2::openModulePacketV3(modWire, len, key, outHdr, outMod));
    }
    // Single-bit flip in EVERY byte of the sealed module frame must fail authentication
    for (size_t i = 0U; i < sizeof(modWire); ++i) {
        uint8_t tampered[blelr2::kModuleWireSizeV3];
        std::memcpy(tampered, modWire, sizeof(modWire));
        tampered[i] ^= 0x40U;
        TEST_ASSERT_FALSE(blelr2::openModulePacketV3(tampered, sizeof(tampered), key, outHdr, outMod));
    }

    blelr2::CabPayloadV3 cabBody{};
    cabBody.utcSec = 1798600000UL;
    uint8_t cabWire[blelr2::kCabWireSizeV3] = {};
    TEST_ASSERT_TRUE(blelr2::sealCabPacketV3(hdr, cabBody, key, cabWire));
    blelr2::CabPayloadV3 outCab{};
    for (size_t len = 0U; len < sizeof(cabWire); ++len) {
        TEST_ASSERT_FALSE(blelr2::openCabPacketV3(cabWire, len, key, outHdr, outCab));
    }
    for (size_t i = 0U; i < sizeof(cabWire); ++i) {
        uint8_t tampered[blelr2::kCabWireSizeV3];
        std::memcpy(tampered, cabWire, sizeof(cabWire));
        tampered[i] ^= 0x08U;
        TEST_ASSERT_FALSE(blelr2::openCabPacketV3(tampered, sizeof(tampered), key, outHdr, outCab));
    }

    // Valid packets still open cleanly after fuzzing
    TEST_ASSERT_TRUE(blelr2::openModulePacketV3(modWire, sizeof(modWire), key, outHdr, outMod));
    TEST_ASSERT_TRUE(blelr2::openCabPacketV3(cabWire, sizeof(cabWire), key, outHdr, outCab));

    // 2. Corrupt NVS SavedAxleNorm blobs (NaN, Inf, negative m2, absurd mean, zero mean w/ samples)
    rules::RuleEngine e;
    e.init();
    e.assignNodeSlot(0xEE0001U, rules::SLOT_TRACTOR_A1, rules::SIDE_BOTH);

    rules::SavedAxleNorm badNaN{};
    badNaN.wheel[0] = {std::nanf(""), 1.0f, 0.2f, 200U};
    TEST_ASSERT_FALSE(e.importNorm(0xEE0001U, badNaN));

    rules::SavedAxleNorm badInf{};
    badInf.wheel[0] = {1.2f, INFINITY, 0.2f, 200U};
    TEST_ASSERT_FALSE(e.importNorm(0xEE0001U, badInf));

    rules::SavedAxleNorm badNegM2{};
    badNegM2.wheel[0] = {1.2f, -5.0f, 0.2f, 200U};
    TEST_ASSERT_FALSE(e.importNorm(0xEE0001U, badNegM2));

    rules::SavedAxleNorm badHugeMean{};
    badHugeMean.wheel[0] = {500.0f, 1.0f, 0.2f, 200U};
    TEST_ASSERT_FALSE(e.importNorm(0xEE0001U, badHugeMean));

    rules::SavedAxleNorm badZeroMean{};
    badZeroMean.wheel[0] = {0.0f, 0.0f, 0.0f, 200U};
    TEST_ASSERT_FALSE(e.importNorm(0xEE0001U, badZeroMean));

    // Rejected imports must leave baseline fresh (not ready)
    TEST_ASSERT_FALSE(e.nodes()[0].baseLeft.ready);
}

void test_stress_rapid_trailer_swaps_isolate_held_alarms_and_keep_tractor_intact(void) {
    // Verifies that swapping from trailer A (with an unacknowledged RED overheat) to trailer B
    // clears trailer A's held alarm so it never bleeds onto trailer B, while keeping an independent
    // tractor YELLOW/RED alarm completely untouched across the swap.
    AlarmTrip t;
    t.tractor = alarmBody("T1-L", rules::SEV_YELLOW, blelr2::REASON_TEMP_DELTA_HIGH, 10U);
    t.trailer = alarmBody("P3-R", rules::SEV_RED, blelr2::REASON_TEMP_CRITICAL_BRAKE, 20U);
    t.run(5U);
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_RED, t.snap().highestSeverity);
    TEST_ASSERT_EQUAL_STRING("P3-R", t.snap().alarmWheelCode);

    // Swap directly to a different, healthy trailer TL_099
    t.st.setPairedTrailer(0x200099U, "TL_099");
    t.trailer = kCalmTrailer;
    std::snprintf(t.trailer.assetId, sizeof(t.trailer.assetId), "TL_099");
    t.hear(0x200099U, 1U, t.trailer);
    t.st.update(t.now);

    // Old trailer A's RED alarm MUST NOT bleed onto healthy trailer TL_099!
    TEST_ASSERT_NOT_EQUAL(rules::SEV_RED, t.snap().highestSeverity);
    TEST_ASSERT_NOT_EQUAL(cab::SCR_RED_FULL, t.snap().screen);
    // Independent tractor YELLOW alarm on T1-L MUST survive the trailer swap cleanly!
    TEST_ASSERT_EQUAL_UINT8(rules::SEV_YELLOW, t.snap().highestSeverity);
    TEST_ASSERT_EQUAL_STRING("T1-L", t.snap().alarmWheelCode);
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
    RUN_TEST(test_single_sensor_left_right_pair_delta_temp_names_the_hot_wheel);
    RUN_TEST(test_single_sensor_nodes_without_pairing_never_see_delta_temp);
    RUN_TEST(test_single_sensor_pair_falls_back_to_lone_wheel_when_partner_is_offline);
    RUN_TEST(test_norm_is_not_learned_while_parked_and_a_healthy_drive_stays_green);
    RUN_TEST(test_uncoupled_sensor_is_reported_once_and_never_raises_a_wheel_alarm);
    RUN_TEST(test_both_cut_sensors_of_an_axle_are_found_with_the_help_of_the_other_axle);
    RUN_TEST(test_both_cut_sensors_are_found_when_the_axles_did_not_start_together);
    RUN_TEST(test_three_cut_sensors_of_two_axles_are_all_found);
    RUN_TEST(test_quiet_sensors_are_not_blamed_without_a_witness);
    RUN_TEST(test_a_silent_axle_does_not_make_the_healthy_one_look_bad);
    RUN_TEST(test_fault_on_one_wheel_of_a_pair_is_still_caught_after_the_norm_is_learned_on_the_move);
    RUN_TEST(test_knock_sensor_calibrated_pothole_guard_and_baseline_learning);
    RUN_TEST(test_symmetric_rough_asphalt_never_triggers_ml_bearing_impulse);
    RUN_TEST(test_disconnected_temp_sensor_never_triggers_false_delta_temp_on_pair);
    RUN_TEST(test_reset_baselines_clears_activity_window_and_silent_state);
    RUN_TEST(test_ads1118_internal_cjc_temp_positive_and_negative);
    RUN_TEST(test_type_k_its90_linearization_cjc_and_open_circuit_detection);
    RUN_TEST(test_ble_lr_v2_ext_adv_pack_parse_and_crc_rejection);
    RUN_TEST(test_v2_four_wheel_module_thermocouple_alarm_on_axle2_with_open_tc_on_axle1);
    RUN_TEST(test_aes128_ccm_rfc3610_vectors_and_key_helpers);
    RUN_TEST(test_ble_lr_v3_module_and_cab_packets_aes_ccm_roundtrip_and_tamper);
    RUN_TEST(test_ble_lr_v3_replay_guard_rejects_duplicates_and_old_boots);
    RUN_TEST(test_cab_wheel_states_and_silence_thresholds);
    RUN_TEST(test_cab_red_alarm_ack_stop_and_moving_with_red_rules);
    RUN_TEST(test_cab_parking_and_first_input_wakeup);
    RUN_TEST(test_cab_packet_builder_monotonic_nonce_across_reboot);
    RUN_TEST(test_cab_sun_clock_lviv_and_kyiv_solstices_and_equinoxes);
    RUN_TEST(test_cab_queue_codec_binary_json_and_corrupt_rejection);
    RUN_TEST(test_cab_full_upload_batch_fits_the_json_buffer);
    RUN_TEST(test_cab_longest_possible_upload_batch_fits_the_json_buffer);
    RUN_TEST(test_cab_json_says_how_bad_the_alarm_is);
    RUN_TEST(test_cab_gnss_stamped_slightly_later_than_now_is_fresh);
    RUN_TEST(test_cab_quick_knob_turn_moves_the_menu_by_every_click);
    RUN_TEST(test_cab_knob_wheel_traversal_skips_the_lift_axle);
    RUN_TEST(test_cab_trailer_layout_starts_with_the_lift_axle_and_cycles_in_the_menu);
    RUN_TEST(test_v1_vibration_only_mode_ignores_temperature_and_detects_bearing_fault);
    RUN_TEST(test_e2e_encrypted_v3_pipeline_main_module_to_cab_screen_and_ingest_json);
    RUN_TEST(test_cab_unbound_foreign_alarm_isolated_and_deduped);
    RUN_TEST(test_cab_canonical_wheel_sev_and_sensor_open_encoding);
    RUN_TEST(test_ota_offer_parser_semver_url_resolver_and_safety_gates);
    RUN_TEST(test_rule_engine_silent_pilot_mode_records_events_while_keeping_cab_green);
    RUN_TEST(test_s3_link_health_seq_loss_uptime_resync_and_offline_seconds);
    RUN_TEST(test_s3_health_json_serialization_full_12_nodes_and_buffer_safety);
    RUN_TEST(test_rule_engine_holds_alarm_when_thermocouple_opens_or_node_goes_offline);
    RUN_TEST(test_rules_long_descent_heats_all_wheels_without_false_stop);
    RUN_TEST(test_rules_whole_axle_dragging_is_compared_with_the_other_axle);
    RUN_TEST(test_rules_stop_does_not_blink_on_the_edge_of_a_limit);
    RUN_TEST(test_rules_saved_wheel_norm_catches_wear_over_many_trips);
    RUN_TEST(test_rules_cab_speed_decides_whether_the_wheel_rolls);
    RUN_TEST(test_cab_whole_axle_alarm_shows_axle_difference_and_one_press_confirms_it);
    RUN_TEST(test_cab_holds_red_and_yellow_alarm_on_module_silence_until_driver_ack);
    RUN_TEST(test_cab_multiple_red_wheels_each_sound_and_track_ack_independently);
    RUN_TEST(test_rule_engine_side_does_not_bounce_while_alarm_active_and_newest_red_wins);
    RUN_TEST(test_open_right_thermocouple_on_two_channel_axle_keeps_bearing_monitoring_active);
    RUN_TEST(test_buzzer_rhythm_yellow_module_lost_and_reminder_fire_strictly_once);
    RUN_TEST(test_main_module_v2_defaults_to_truck_thresholds);
    RUN_TEST(test_cobblestone_filter_does_not_hide_single_bad_wheel_when_other_axle_shakes);
    RUN_TEST(test_stale_gps_from_hung_modem_is_not_treated_as_fresh);
    RUN_TEST(test_demo_mode_never_overwrites_or_dirties_saved_pairing);
    RUN_TEST(test_https_tls_gate_cclk_timezone_and_asset_id_validation);
    RUN_TEST(test_v1_unmapped_nodes_stay_unassigned_and_ble_map_parses_side);
    RUN_TEST(test_cab_unit_v2_protocol_v3_axle_population);
    RUN_TEST(test_security_paired_module_silent_since_power_on_is_reported);
    RUN_TEST(test_security_fake_gps_standstill_does_not_mute_bearing_rules);
    RUN_TEST(test_security_fake_gps_standstill_does_not_silence_the_cab);
    RUN_TEST(test_security_impossible_gps_values_never_reach_a_record);
    RUN_TEST(test_security_foreign_alarms_cannot_push_out_our_own);
    RUN_TEST(test_security_own_modules_keep_their_replay_counters);
    RUN_TEST(test_security_delayed_playback_of_a_jammed_module_is_refused);
    RUN_TEST(test_security_module_refuses_old_packets_of_a_former_cab);
    RUN_TEST(test_security_muted_module_is_visible_to_driver_and_dispatcher);
    RUN_TEST(test_security_ota_signature_covers_board_version_and_image);
    RUN_TEST(test_security_console_pin);
    RUN_TEST(test_security_own_cab_outweighs_a_neighbour_clock);
    RUN_TEST(test_security_neighbour_never_locks_our_tractor_out);
    RUN_TEST(test_security_clock_does_not_jump_when_a_packet_is_newer_than_now);
    RUN_TEST(test_security_counters_survive_a_trailer_swap_and_a_restart);
    RUN_TEST(test_security_recording_made_while_the_cab_was_off_is_refused);
    RUN_TEST(test_security_shaking_engine_at_a_parking_place_starts_no_siren);
    RUN_TEST(test_cab_silent_knock_sensor_reaches_the_server);
    RUN_TEST(test_cab_vibration_alarm_raises_the_word_only_on_its_own_wheel);
    RUN_TEST(test_cab_cut_and_repaired_sensor_is_reported_at_once);
    RUN_TEST(test_cab_sensor_change_adds_no_record_where_another_one_tells_it);
    RUN_TEST(test_cab_module_new_to_the_server_is_told_at_once);
    RUN_TEST(test_cab_loose_contact_does_not_flood_the_server);
    RUN_TEST(test_cab_loose_contact_after_a_quiet_hour_does_not_flood_the_server);
    RUN_TEST(test_cab_alarms_of_other_trucks_after_a_quiet_hour_do_not_flood_the_server);
    RUN_TEST(test_cab_upload_time_for_alarms_and_states);
    RUN_TEST(test_cab_never_sends_a_made_up_name);
    RUN_TEST(test_cab_saves_a_module_name_only_when_it_is_new);
    RUN_TEST(test_cab_demo_mode_keeps_an_unknown_name_unknown);
    RUN_TEST(test_cab_first_record_waits_for_the_paired_modules);
    RUN_TEST(test_cab_first_record_waits_for_the_first_fix);
    RUN_TEST(test_cab_record_carries_only_a_measured_speed);
    RUN_TEST(test_cab_red_stays_until_the_driver_has_heard_it);
    RUN_TEST(test_cab_siren_ends_with_the_danger_and_reminders_follow);
    RUN_TEST(test_cab_heard_goes_from_one_red_wheel_to_the_next);
    RUN_TEST(test_cab_new_red_alarm_of_a_waiting_wheel_sounds_again);
    RUN_TEST(test_cab_check_the_bearing_follows_a_vibration_alarm);
    RUN_TEST(test_cab_yellow_vibration_alarm_leaves_no_trace);
    RUN_TEST(test_cab_second_wheel_in_alarm_is_judged_by_its_own_vibration);
    RUN_TEST(test_cab_bearing_that_was_hot_before_it_knocked_is_checked_too);
    RUN_TEST(test_cab_alarm_shows_no_difference_that_nobody_has_measured);
    RUN_TEST(test_cab_new_alarm_shows_no_figures_of_the_old_one);
    RUN_TEST(test_cab_alarm_shows_no_temperature_from_before_a_broken_wire);
    RUN_TEST(test_cab_check_the_bearing_ends_with_the_ignition);
    RUN_TEST(test_cab_check_the_bearing_ends_with_a_long_rest);
    RUN_TEST(test_cab_relearn_or_another_module_ends_check_the_bearing);
    RUN_TEST(test_cab_lost_or_restarted_module_does_not_end_a_held_alarm);
    RUN_TEST(test_cab_records_tell_the_server_what_the_driver_sees);
    RUN_TEST(test_cab_records_say_how_bad_the_alarm_is);
    RUN_TEST(test_cab_driving_off_with_a_waiting_red_alarm);
    RUN_TEST(test_cab_waiting_red_alarm_lets_a_parked_screen_go_dark);
    RUN_TEST(test_cab_waiting_red_alarm_lets_the_day_come);
    RUN_TEST(test_cab_silent_pilot_and_demo_hold_nothing);
    RUN_TEST(test_cab_new_trailer_question_goes_before_check_the_bearing);
    RUN_TEST(test_cab_every_wheel_that_only_the_cab_holds_is_marked);
    RUN_TEST(test_cab_packet_older_than_the_last_update_upsets_no_timer);
    RUN_TEST(test_cab_held_alarm_survives_the_restart_of_millis);
    RUN_TEST(test_cab_unanswered_red_survives_a_restart);
    RUN_TEST(test_cab_red_that_calms_down_while_the_screen_is_dark);
    RUN_TEST(test_cab_restart_brings_back_every_waiting_wheel);
    RUN_TEST(test_cab_restart_drops_an_alarm_that_is_not_ours);
    RUN_TEST(test_cab_long_red_alarm_spares_the_flash);
    RUN_TEST(test_all_wheels_hot_held_when_both_thermocouples_open_and_acked);
    RUN_TEST(test_cab_all_wheels_hot_acks_all_unit_wheels_at_once);
    RUN_TEST(test_s3_single_and_dual_channel_node_norm_export_import_roundtrip);
    RUN_TEST(test_stress_rule_engine_millis_wraparound_preserves_exact_timers);
    RUN_TEST(test_stress_pairing_eviction_across_millis_wraparound_keeps_newest_trailer);
    RUN_TEST(test_stress_blackbox_json_small_buffers_never_overrun_or_underflow);
    RUN_TEST(test_stress_ten_hour_endurance_gradual_bearing_wear_caught_after_freeze);
    RUN_TEST(test_stress_corrupt_ble_v3_and_nvs_norm_blobs_rejected_safely);
    RUN_TEST(test_stress_rapid_trailer_swaps_isolate_held_alarms_and_keep_tractor_intact);
    return UNITY_END();
}
