#pragma once

#include <atomic>
#include <cstdint>

namespace techbit {

struct CanFrame {
    uint32_t id;
    uint8_t  dlc;
    bool     extended;
    uint8_t  data[8];
};

// Hardware TWAI (CAN 2.0A/2.0B @ 500 kbps) wrapper for ESP32-C3 and ESP32-S3
// with automatic bus-off recovery. Supports 29-bit Node-ID extended frames.
class CanBusManager {
public:
    CanBusManager();

    bool begin(int txPin, int rxPin, bool noAckLoopback = false);
    void end();

    bool sendFrame(uint32_t stdId, const uint8_t data[8], uint8_t dlc = 8);
    bool sendExtendedFrame(uint32_t extId, const uint8_t data[8], uint8_t dlc = 8);

    // Non-blocking receive
    bool receiveFrame(CanFrame& outFrame);

    // Must be called periodically to recover automatically from CAN Bus-Off states
    void serviceRecovery();

    bool     isReady() const { return ready_; }
    uint32_t txCount() const { return txCount_.load(std::memory_order_relaxed); }
    uint32_t rxCount() const { return rxCount_.load(std::memory_order_relaxed); }
    uint32_t txErrors() const { return txErrorCount_.load(std::memory_order_relaxed); }
    uint32_t busOffRecoveries() const { return busOffRecoveries_.load(std::memory_order_relaxed); }
    uint32_t rxMissed() const { return rxMissedCount_.load(std::memory_order_relaxed); }
    uint32_t rxOverrun() const { return rxOverrunCount_.load(std::memory_order_relaxed); }

private:
    bool                  ready_;
    bool                  recovering_;
    std::atomic<uint32_t> txCount_;
    std::atomic<uint32_t> rxCount_;
    std::atomic<uint32_t> txErrorCount_;
    std::atomic<uint32_t> busOffRecoveries_;
    std::atomic<uint32_t> rxMissedCount_;
    std::atomic<uint32_t> rxOverrunCount_;
};

} // namespace techbit
