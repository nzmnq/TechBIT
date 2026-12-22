#include "radio.h"

#include <algorithm>
#include <cmath>

#include "sim_abi.h"

namespace {
// Coded PHY S=8: 80 us preamble, 256 us address, 16 us CI, 24 us TERM1, then 64 us per byte with CRC, 24 us TERM2
constexpr uint32_t codedUs(uint32_t pduBytes) { return 80 + 256 + 16 + 24 + (pduBytes + 3) * 64 + 24; }
constexpr uint32_t kPrimaryUs = codedUs(2 + 7); // ADV_EXT_IND: ADI and AuxPtr only
constexpr uint32_t kGapUs = 400;
constexpr float kSensitivityDbm = -104; // ESP32-S3 at 125 kbit/s
} // namespace

int Radio::addNode(const std::string& name) {
    nodes_.emplace_back();
    nodes_.back().name = name;
    return static_cast<int>(nodes_.size()) - 1;
}

void Radio::notify(int n, int ev, uint64_t delayUs) {
    const unsigned gen = node(n).gen;
    sched_.after(delayUs, [this, n, ev, gen] {
        Node& d = node(n);
        if (d.on && d.gen == gen && d.event) d.event(ev, nullptr, 0, 0);
    });
}

void Radio::reset(int n) {
    Node& d = node(n);
    ++d.gen;
    d.advertising = d.scanning = false;
}

void Radio::advParams(int n, uint32_t itvMin, uint32_t itvMax, float dbm) {
    Node& d = node(n);
    d.itvMin = itvMin;
    d.itvMax = itvMax;
    d.txDbm = dbm;
    notify(n, SIM_BLE_PARAMS_SET, 1500);
}
void Radio::advData(int n, const uint8_t* p, size_t len) {
    node(n).data.assign(p, p + len);
    notify(n, SIM_BLE_DATA_SET, 1500);
}
void Radio::advStart(int n, int events, int durationMs) {
    Node& d = node(n);
    d.advertising = true;
    d.left = events > 0 ? events : 1 << 30;
    d.nth = 0;
    ++d.burst;
    d.advEnd = durationMs > 0 ? sched_.now() + static_cast<uint64_t>(durationMs) * 1000U : ~0ULL;
    lastSent[n] = d.data;
    notify(n, SIM_BLE_ADV_STARTED, 1000);
    const unsigned gen = d.gen;
    const int burst = d.burst;
    sched_.at(sched_.now() + 1500 + rng_.next() % 3000U, [this, n, gen, burst] {
        if (node(n).gen == gen && node(n).burst == burst) advEvent(n, gen);
    });
}
void Radio::advStop(int n) {
    node(n).advertising = false;
    ++node(n).burst;
    notify(n, SIM_BLE_ADV_STOPPED, 1000);
}
void Radio::scanParams(int n, uint32_t itv, uint32_t win) {
    node(n).scanItv = itv;
    node(n).scanWin = win;
    notify(n, SIM_BLE_SCAN_SET, 1500);
}
void Radio::scan(int n, bool on) {
    node(n).scanning = on;
    node(n).scanPhase = sched_.now();
}

float Radio::rssi(int from, int to) {
    const Node &a = node(from), &b = node(to);
    const float pl = pathLossDb ? pathLossDb(from, to) : 60.0f;
    auto& f = fade_[{std::min(from, to), std::max(from, to)}]; // slow shadowing, 3 dB, renewed over about 5 s
    const float dt = static_cast<float>(sched_.now() - f.first) * 1e-6f;
    const float k = std::exp(-dt / 5.0f);
    f.second = f.second * k + 3.0f * std::sqrt(1.0f - k * k) * rng_.gauss();
    f.first = sched_.now();
    // Fast fading: a strong direct ray plus reflections from the frame and the body
    const float i = 1.0f + 0.35f * rng_.gauss(), q = 0.35f * rng_.gauss();
    const float fast = 10.0f * std::log10(std::max(1e-4f, i * i + q * q));
    return a.txDbm - a.cableLossDb + a.antennaDbi - pl + b.antennaDbi - b.cableLossDb + f.second + fast;
}

void Radio::advEvent(int n, unsigned gen) {
    Node& d = node(n);
    if (!d.on || !d.advertising || d.left <= 0 || sched_.now() >= d.advEnd) {
        if (d.advertising && d.gen == gen) {
            d.advertising = false;
            if (d.event && d.on) d.event(SIM_BLE_ADV_STOPPED, nullptr, 0, 0);
        }
        return;
    }
    const uint64_t t0 = sched_.now();
    const uint32_t auxUs = codedUs(2 + 1 + 10 + static_cast<uint32_t>(d.data.size()));
    const uint64_t aux0 = t0 + 3ULL * (kPrimaryUs + kGapUs) + 1200, aux1 = aux0 + auxUs;
    const int auxCh = static_cast<int>(rng_.next() % 37U);
    d.txFrom = t0;
    d.txTo = aux1;
    air_.erase(std::remove_if(air_.begin(), air_.end(), [&](const Tx& x) { return x.t1 + 100000 < t0; }), air_.end());
    for (int c = 0; c < 3; ++c) {
        const uint64_t a = t0 + static_cast<uint64_t>(c) * (kPrimaryUs + kGapUs);
        air_.push_back({a, a + kPrimaryUs, n, 37 + c});
    }
    air_.push_back({aux0, aux1, n, auxCh});
    const std::vector<uint8_t> data = d.data;
    const int nth = d.nth++, burst = d.burst;

    // Decide at the end of the packet, when everything that could overlap is known
    sched_.at(aux1 + 200, [this, n, t0, aux0, aux1, auxCh, data, nth, burst] {
        for (int r = 0; r < static_cast<int>(nodes_.size()); ++r) {
            Node& b = node(r);
            if (r == n || !b.on || !b.scanning) continue;
            const float level = rssi(n, r);
            if (level < -140) continue; // not even in the area
            const char* why = "";
            const auto since = static_cast<uint64_t>(static_cast<double>(t0 - std::min(t0, b.scanPhase)) / b.clock);
            const uint64_t off = since % b.scanItv;
            const int ch = static_cast<int>((since / b.scanItv) % 3U);
            const uint64_t p0 = static_cast<uint64_t>(ch) * (kPrimaryUs + kGapUs);
            auto hit = [&](uint64_t a, uint64_t z, int channel) { // someone else at least as loud on this channel
                for (const Tx& x : air_)
                    if (x.from != n && x.from != r && x.channel == channel && x.t0 < z && x.t1 > a && pathLossDb && rssi(x.from, r) > level - 6.0f)
                        return true;
                return false;
            };
            if (off + p0 + kPrimaryUs > b.scanWin) why = "window";
            else if (b.txFrom < aux1 && b.txTo > t0 && b.txTo != 0) why = "busy";
            else if (hit(t0 + p0, t0 + p0 + kPrimaryUs, 37 + ch) || hit(aux0, aux1, auxCh)) why = "collision";
            else {
                const float floor = std::max(kSensitivityDbm, noiseFloorDbm);
                if (rng_.uni() > 1.0f / (1.0f + std::exp(-(level - floor - 1.0f) * 1.6f))) why = "weak";
            }
            const bool ok = why[0] == '\0';
            auto& st = stats[{n, r}];
            if (nth == 0) ++st.sent;
            if (ok) st.rssi = st.rssi < -120 ? level : st.rssi + 0.3f * (level - st.rssi);
            log.push_back({sched_.now(), n, r, burst, nth, ok, static_cast<int>(std::lround(level)), why});
            if (log.size() > 4000) log.pop_front();
            if (ok && b.event) b.event(SIM_BLE_REPORT, data.data(), static_cast<int>(data.size()), static_cast<int>(std::lround(std::max(-127.0f, level))));
        }
    });

    --d.left;
    const uint32_t itv = d.itvMin + (d.itvMax > d.itvMin ? (d.itvMax - d.itvMin) / 2 : 0) + rng_.next() % 10000U; // advDelay 0..10 ms
    sched_.at(t0 + itv, [this, n, gen, burst] {
        if (node(n).gen == gen && node(n).burst == burst) advEvent(n, gen);
    });
}
