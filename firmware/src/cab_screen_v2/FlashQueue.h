#pragma once

#include <cstddef>
#include <cstdint>
#include "QueueCodec.h"

namespace techbit {
namespace cabhw {

// LittleFS Dual-Ring Binary Queue (Spec Section 9.2):
//   - `/alarm.bin` : 128 KB (1024 x 128-byte records) — alarms NEVER evicted by state rows
//   - `/state.bin` : 1.5 MB (12000 x 128-byte records, > 8 days @ 1 rec/min)
// Each slot is CRC-16 protected so abrupt power loss corrupts at most the last record.
// Drain priority: alarms first, then newest state / history.
class FlashQueue {
public:
    static constexpr uint32_t kAlarmCapacity = 1024U;  // 128 KB
    static constexpr uint32_t kStateCapacity = 12000U; // ~1.5 MB

    FlashQueue();

    bool begin();
    bool push(const cab::IngestRecordBin& rec);

    // Peeks up to `maxCount` records (alarms first; then newest state) without removing them.
    // Returns count written to `out`. `outFromAlarm` indicates which ring supplied the batch.
    size_t peekBatch(cab::IngestRecordBin* out, size_t maxCount, bool& outFromAlarm);

    // Removes `count` acknowledged records from the specified ring.
    void commitPop(bool fromAlarm, size_t count);

    void clearAll();

    bool     isReady() const { return ready_; }
    uint32_t alarmPending() const { return meta_.alarmCount; }
    uint32_t statePending() const { return meta_.stateCount; }

private:
    struct RingMeta {
        uint32_t magic;
        uint32_t alarmHead; // Oldest unread alarm index
        uint32_t alarmCount;
        uint32_t stateHead; // Oldest unread state index
        uint32_t stateCount;
        uint16_t crc16;
    };

    bool loadMeta();
    void saveMeta();
    bool writeSlot(const char* path, uint32_t slotIdx, const cab::IngestRecordBin& rec);
    bool readSlot(const char* path, uint32_t slotIdx, cab::IngestRecordBin& out);

    bool     ready_;
    RingMeta meta_;
};

} // namespace cabhw
} // namespace techbit
