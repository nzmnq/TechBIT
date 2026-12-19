#ifdef ARDUINO

#include "FlashQueue.h"

#include <Arduino.h>
#include <FS.h>
#include <LittleFS.h>
#include <cstring>

#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace cabhw {

namespace {

static constexpr uint32_t    kMetaMagic  = 0x54425131UL; // "TBQ1"
static constexpr const char* kMetaPath   = "/qmeta.bin";
static constexpr const char* kAlarmPath  = "/alarm.bin";
static constexpr const char* kStatePath  = "/state.bin";

} // namespace

FlashQueue::FlashQueue() : ready_(false), meta_{} {}

bool FlashQueue::begin() {
    ready_ = LittleFS.begin(true, "/littlefs", 6, "littlefs");
    if (!ready_) {
        ready_ = LittleFS.begin(true);
    }
    if (!ready_) return false;

    if (!loadMeta()) {
        std::memset(&meta_, 0, sizeof(meta_));
        meta_.magic = kMetaMagic;
        saveMeta();
    }
    return true;
}

bool FlashQueue::loadMeta() {
    if (!LittleFS.exists(kMetaPath)) return false;
    File f = LittleFS.open(kMetaPath, "r");
    if (!f || f.size() < sizeof(RingMeta)) {
        if (f) f.close();
        return false;
    }
    RingMeta tmp{};
    const size_t n = f.read(reinterpret_cast<uint8_t*>(&tmp), sizeof(tmp));
    f.close();
    if (n != sizeof(tmp) || tmp.magic != kMetaMagic) return false;

    const uint16_t crc = blelr2::computeCrc16(
        reinterpret_cast<const uint8_t*>(&tmp), sizeof(tmp) - sizeof(tmp.crc16));
    if (crc != tmp.crc16) return false;
    if (tmp.alarmCount > kAlarmCapacity || tmp.stateCount > kStateCapacity) return false;

    meta_ = tmp;
    return true;
}

void FlashQueue::saveMeta() {
    if (!ready_) return;
    meta_.magic = kMetaMagic;
    meta_.crc16 = blelr2::computeCrc16(
        reinterpret_cast<const uint8_t*>(&meta_), sizeof(meta_) - sizeof(meta_.crc16));
    File f = LittleFS.open(kMetaPath, "w");
    if (!f) return;
    f.write(reinterpret_cast<const uint8_t*>(&meta_), sizeof(meta_));
    f.flush();
    f.close();
}

bool FlashQueue::writeSlot(const char* path, uint32_t slotIdx, const cab::IngestRecordBin& rec) {
    const char* mode = LittleFS.exists(path) ? "r+" : "w+";
    File f = LittleFS.open(path, mode);
    if (!f) return false;

    const uint32_t offset = slotIdx * static_cast<uint32_t>(sizeof(cab::IngestRecordBin));
    if (!f.seek(offset, SeekSet)) {
        f.close();
        return false;
    }
    const size_t w = f.write(reinterpret_cast<const uint8_t*>(&rec), sizeof(rec));
    f.flush();
    f.close();
    return w == sizeof(rec);
}

bool FlashQueue::readSlot(const char* path, uint32_t slotIdx, cab::IngestRecordBin& out) {
    if (!LittleFS.exists(path)) return false;
    File f = LittleFS.open(path, "r");
    if (!f) return false;

    const uint32_t offset = slotIdx * static_cast<uint32_t>(sizeof(cab::IngestRecordBin));
    if (offset + sizeof(cab::IngestRecordBin) > static_cast<uint32_t>(f.size())) {
        f.close();
        return false;
    }
    if (!f.seek(offset, SeekSet)) {
        f.close();
        return false;
    }
    uint8_t raw[sizeof(cab::IngestRecordBin)];
    const size_t n = f.read(raw, sizeof(raw));
    f.close();
    if (n != sizeof(raw)) return false;
    return cab::decodeIngestRecord(raw, sizeof(raw), out);
}

bool FlashQueue::push(const cab::IngestRecordBin& rec) {
    if (!ready_) return false;
    const bool isAlarm = (rec.type != cab::REC_STATE);

    if (isAlarm) {
        if (meta_.alarmCount >= kAlarmCapacity) {
            meta_.alarmHead  = (meta_.alarmHead + 1U) % kAlarmCapacity;
            --meta_.alarmCount;
        }
        const uint32_t tail = (meta_.alarmHead + meta_.alarmCount) % kAlarmCapacity;
        if (!writeSlot(kAlarmPath, tail, rec)) return false;
        ++meta_.alarmCount;
    } else {
        if (meta_.stateCount >= kStateCapacity) {
            meta_.stateHead  = (meta_.stateHead + 1U) % kStateCapacity;
            --meta_.stateCount;
        }
        const uint32_t tail = (meta_.stateHead + meta_.stateCount) % kStateCapacity;
        if (!writeSlot(kStatePath, tail, rec)) return false;
        ++meta_.stateCount;
    }
    saveMeta();
    return true;
}

size_t FlashQueue::peekBatch(cab::IngestRecordBin* out, size_t maxCount, bool& outFromAlarm) {
    if (!ready_ || !out || maxCount == 0U) return 0U;

    // Spec 9.2: Always drain alarms first (FIFO), skipping corrupt slots cleanly
    if (meta_.alarmCount > 0U) {
        outFromAlarm = true;
        size_t collected = 0U;
        while (collected < maxCount && meta_.alarmCount > 0U) {
            const uint32_t idx = (meta_.alarmHead + static_cast<uint32_t>(collected)) % kAlarmCapacity;
            if (collected >= meta_.alarmCount) break;
            cab::IngestRecordBin rec{};
            if (readSlot(kAlarmPath, idx, rec)) {
                out[collected++] = rec;
            } else if (collected == 0U) {
                // Skip leading corrupt slot (abrupt power cut recovery)
                meta_.alarmHead = (meta_.alarmHead + 1U) % kAlarmCapacity;
                --meta_.alarmCount;
                saveMeta();
            } else {
                break;
            }
        }
        if (collected > 0U) return collected;
    }

    // Spec 9.2: Send newest state/history first (LIFO from tail)
    outFromAlarm = false;
    size_t collected = 0U;
    while (collected < maxCount && meta_.stateCount > collected) {
        const uint32_t offsetFromTail = meta_.stateCount - 1U - static_cast<uint32_t>(collected);
        const uint32_t idx = (meta_.stateHead + offsetFromTail) % kStateCapacity;
        cab::IngestRecordBin rec{};
        if (readSlot(kStatePath, idx, rec)) {
            out[collected++] = rec;
        } else if (collected == 0U) {
            // Skip corrupt trailing slot
            --meta_.stateCount;
            saveMeta();
        } else {
            break;
        }
    }
    return collected;
}

void FlashQueue::commitPop(bool fromAlarm, size_t count) {
    if (!ready_ || count == 0U) return;
    if (fromAlarm) {
        const uint32_t n = (count > meta_.alarmCount) ? meta_.alarmCount : static_cast<uint32_t>(count);
        meta_.alarmHead  = (meta_.alarmHead + n) % kAlarmCapacity;
        meta_.alarmCount -= n;
    } else {
        const uint32_t n = (count > meta_.stateCount) ? meta_.stateCount : static_cast<uint32_t>(count);
        meta_.stateCount -= n;
    }
    saveMeta();
}

void FlashQueue::clearAll() {
    if (!ready_) return;
    LittleFS.remove(kAlarmPath);
    LittleFS.remove(kStatePath);
    std::memset(&meta_, 0, sizeof(meta_));
    meta_.magic = kMetaMagic;
    saveMeta();
}

} // namespace cabhw
} // namespace techbit

#endif // ARDUINO
