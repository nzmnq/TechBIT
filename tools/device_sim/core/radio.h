// 2.4 GHz air: Bluetooth LE extended advertising on the Coded PHY (125 kbit/s).
//
// Whether a packet arrives follows from timing (is the receiver's 60 ms window open on that channel,
// is it transmitting itself, did two packets overlap) and from the link budget of
// hardware/v2/docs/comm-node-v2-spec.md section 17.4.
#pragma once

#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <string>
#include <vector>

#include "vclock.h"
#include "truck.h"

struct AirPacket { // one advertising event as one receiver saw it
    uint64_t t;
    int from, to, burst, nth; // nth repeat of this burst
    bool ok;
    int rssi;
    const char* why; // "", "window", "busy", "collision", "weak"
};

class Radio {
public:
    explicit Radio(Sched& s, uint64_t seed) : sched_(s), rng_(seed) {}

    struct Node {
        std::string name;
        bool on = false; // powered
        float txDbm = 9, cableLossDb = 0, antennaDbi = 3;
        uint32_t itvMin = 100000, itvMax = 120000;
        std::vector<uint8_t> data;
        bool advertising = false;
        int left = 0, burst = 0, nth = 0;
        uint64_t advEnd = 0, txFrom = 0, txTo = 0;
        unsigned gen = 0;
        bool scanning = false;
        uint32_t scanItv = 100000, scanWin = 60000;
        uint64_t scanPhase = 0;
        double clock = 1.0; // of the board, relative to true time
        std::function<void(int ev, const uint8_t*, int, int)> event;
    };
    int addNode(const std::string& name);
    Node& node(int i) { return nodes_[static_cast<size_t>(i)]; }
    size_t count() const { return nodes_.size(); }

    // Set by the world
    std::function<float(int from, int to)> pathLossDb; // free space plus obstacles; > 200 = out of reach
    float noiseFloorDbm = -104;                        // 2.4 GHz at a busy depot is worse than on the road
    bool trailerCableCut = false;

    void advParams(int n, uint32_t itvMin, uint32_t itvMax, float dbm);
    void advData(int n, const uint8_t* d, size_t len);
    void advStart(int n, int events, int durationMs);
    void advStop(int n);
    void scanParams(int n, uint32_t itv, uint32_t win);
    void scan(int n, bool on);
    void reset(int n);

    std::deque<AirPacket> log; // drained by the output
    struct LinkStats { uint32_t sent = 0, got = 0; float rssi = -127; };
    std::map<std::pair<int, int>, LinkStats> stats;
    std::map<int, std::vector<uint8_t>> lastSent; // raw advertising data, for the signal view

private:
    void advEvent(int n, unsigned gen);
    void notify(int n, int ev, uint64_t delayUs);
    float rssi(int from, int to);

    struct Tx { uint64_t t0, t1; int from, channel; };
    Sched& sched_;
    Rng rng_;
    std::deque<Node> nodes_;
    std::vector<Tx> air_;
    std::map<std::pair<int, int>, std::pair<uint64_t, float>> fade_;
};
