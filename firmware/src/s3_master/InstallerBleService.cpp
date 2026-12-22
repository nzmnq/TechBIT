#include "InstallerBleService.h"

#include <Arduino.h>
#include <BLE2902.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "techbit_config.h"

namespace techbit {

static constexpr const char* kServiceUuid  = "74656368-6269-7400-0001-000000000001";
static constexpr const char* kCharNodesId  = "74656368-6269-7400-0001-000000000002";
static constexpr const char* kCharCmdId    = "74656368-6269-7400-0001-000000000003";

namespace {

BLECharacteristic* g_nodesChar = nullptr;
rules::RuleEngine* g_cbEngine  = nullptr;
bool*              g_cbSavePtr = nullptr;
bool*              g_cbTestPtr = nullptr;

class BleCmdCallbacks : public BLECharacteristicCallbacks {
    void onWrite(BLECharacteristic* pChar) override {
        std::string val = pChar->getValue();
        if (val.empty() || !g_cbEngine) return;

        // Command formats for Web Bluetooth Installer UI:
        //   MAP:[C3_]<HEX_NODE_ID>=<SLOT_1_TO_5>[L|R|B]  (e.g. MAP:998877=1L -> T1-L)
        //   TRACTOR:<PLATE_OR_ID>
        //   TRAILER:<ID>  (empty clears trailer ID)
        //   LED_TEST
        if (val.rfind("MAP:", 0) == 0) {
            uint32_t nid = 0U;
            rules::WheelSlot slot = rules::SLOT_UNASSIGNED;
            rules::WheelSide side = rules::SIDE_BOTH;
            if (rules::parseBleMapCommand(val.c_str(), nid, slot, side)) {
                g_cbEngine->mapNodeSlotExclusive(nid, slot, side);
                if (g_cbSavePtr) *g_cbSavePtr = true;
            }
        } else if (val.rfind("TRACTOR:", 0) == 0) {
            const char* id = val.c_str() + 8;
            if (rules::isValidAssetId(id, 15U)) {
                g_cbEngine->setAssetIds(id, g_cbEngine->trailerId());
                if (g_cbSavePtr) *g_cbSavePtr = true;
            }
        } else if (val.rfind("TRAILER:", 0) == 0) {
            const char* id = val.c_str() + 8;
            if (id[0] == '\0' || rules::isValidAssetId(id, 15U)) {
                g_cbEngine->setAssetIds(g_cbEngine->tractorId(), id);
                if (g_cbSavePtr) *g_cbSavePtr = true;
            }
        } else if (val == "LED_TEST") {
            if (g_cbTestPtr) *g_cbTestPtr = true;
        }
    }
};

BleCmdCallbacks g_cmdCallbacks;

} // namespace

InstallerBleService::InstallerBleService()
    : active_(false),
      expiresAtMs_(0),
      lastRefreshMs_(0),
      engine_(nullptr),
      pendingNvsSave_(false),
      ledTestRequested_(false) {}

void InstallerBleService::enableFor15Min(uint32_t nowMs, rules::RuleEngine* engine) {
    engine_ = engine;
    g_cbEngine  = engine;
    g_cbSavePtr = &pendingNvsSave_;
    g_cbTestPtr = &ledTestRequested_;
    expiresAtMs_ = nowMs + kBleServiceTimeoutMs;

    if (active_) return;

    BLEDevice::init("TechBIT-Service-S3");
    BLEServer* server   = BLEDevice::createServer();
    BLEService* service = server->createService(kServiceUuid);

    g_nodesChar = service->createCharacteristic(
        kCharNodesId, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_NOTIFY);
    g_nodesChar->addDescriptor(new BLE2902());

    BLECharacteristic* cmdChar = service->createCharacteristic(
        kCharCmdId, BLECharacteristic::PROPERTY_WRITE);
    cmdChar->setCallbacks(&g_cmdCallbacks);

    service->start();
    BLEAdvertising* adv = BLEDevice::getAdvertising();
    adv->addServiceUUID(kServiceUuid);
    adv->setScanResponse(true);
    BLEDevice::startAdvertising();

    active_ = true;
    Serial.println("[TechBIT BLE] Service Mode ACTIVE for 15 min (Web Bluetooth Installer).");
}

void InstallerBleService::disable() {
    if (!active_) return;
    BLEDevice::deinit(false);
    g_nodesChar = nullptr;
    active_     = false;
    Serial.println("[TechBIT BLE] Service Mode DISABLED (radio returned exclusively to ESP-NOW).");
}

uint32_t InstallerBleService::remainingSec(uint32_t nowMs) const {
    if (!active_ || nowMs >= expiresAtMs_) return 0;
    return (expiresAtMs_ - nowMs) / 1000U;
}

void InstallerBleService::service(uint32_t nowMs) {
    if (!active_) return;
    if (nowMs >= expiresAtMs_) {
        disable();
        return;
    }

    if (g_nodesChar && engine_ && (nowMs - lastRefreshMs_ >= 1000U)) {
        lastRefreshMs_ = nowMs;
        char buf[512];
        const int hdrLen = std::snprintf(
            buf, sizeof(buf), "{\"tractor\":\"%s\",\"trailer\":\"%s\",\"nodes\":[",
            engine_->tractorId(), engine_->trailerId());
        if (hdrLen <= 0 || static_cast<size_t>(hdrLen) + 3U > sizeof(buf)) {
            return;
        }
        size_t pos = static_cast<size_t>(hdrLen);

        bool first = true;
        const auto* nodes = engine_->nodes();
        for (uint8_t i = 0; i < kMaxTrackedNodes; ++i) {
            if (!nodes[i].used) continue;
            char nid[12];
            can2::formatNodeIdString(nodes[i].telemetry.nodeId, nid);
            const char* sideStr = (nodes[i].side == rules::SIDE_LEFT)
                                      ? "L"
                                      : ((nodes[i].side == rules::SIDE_RIGHT) ? "R" : "B");
            char item[128];
            const int itemLen = std::snprintf(
                item, sizeof(item),
                "%s{\"id\":\"%s\",\"slot\":%u,\"side\":\"%s\",\"tL\":%.1f,\"tR\":%.1f,\"vL\":%.2f,\"vR\":%.2f}",
                first ? "" : ",",
                nid,
                static_cast<unsigned>(nodes[i].slot),
                sideStr,
                nodes[i].telemetry.tempLeftC,
                nodes[i].telemetry.tempRightC,
                nodes[i].telemetry.vibRmsLeft,
                nodes[i].telemetry.vibRmsRight);
            if (itemLen <= 0 || static_cast<size_t>(itemLen) >= sizeof(item)) {
                continue;
            }
            // Reserve 3 bytes for "]}\0" so closing JSON is guaranteed valid and never overflows
            if (pos + static_cast<size_t>(itemLen) + 3U > sizeof(buf)) {
                break;
            }
            std::memcpy(buf + pos, item, static_cast<size_t>(itemLen));
            pos += static_cast<size_t>(itemLen);
            first = false;
        }
        buf[pos++] = ']';
        buf[pos++] = '}';
        buf[pos]   = '\0';
        g_nodesChar->setValue(buf);
        g_nodesChar->notify();
    }
}

} // namespace techbit
