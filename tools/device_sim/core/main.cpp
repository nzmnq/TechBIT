// device_sim: a whole WheelGuard installation on a virtual clock.
//
//   device_sim --build <dir>                       live: commands on stdin, frames on stdout
//   device_sim --build <dir> --script f --until s  replay as fast as the computer can, history on stdout
//
// Frames on stdout: u32 length, one type byte, payload.
//   J state (JSON, 10 per second), S cab screen (480x320 RGB565), L event (JSON), H history point (JSON), R road (JSON)
#include <algorithm>
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>

#include "boards.h"

namespace {

std::string fmt(const char* f, ...) __attribute__((format(printf, 1, 2)));
std::string fmt(const char* f, ...) {
    char b[1024];
    va_list ap;
    va_start(ap, f);
    std::vsnprintf(b, sizeof(b), f, ap);
    va_end(ap);
    return b;
}
std::string num(float v, int digits = 2) { return std::isfinite(v) ? fmt("%.*f", digits, static_cast<double>(v)) : "null"; }
std::string quoted(const std::string& s) {
    std::string o = "\"";
    for (char c : s) {
        if (c == '"' || c == '\\') o += '\\';
        if (static_cast<unsigned char>(c) < 0x20) o += fmt("\\u%04x", c);
        else o += c;
    }
    return o + "\"";
}
std::string hex(const std::vector<uint8_t>& v) {
    std::string o;
    for (uint8_t b : v) o += fmt("%02x", b);
    return o;
}

void emit(char type, const void* data, size_t n) {
    const auto len = static_cast<uint32_t>(n);
    std::fwrite(&len, 4, 1, stdout);
    std::fputc(type, stdout);
    std::fwrite(data, 1, n, stdout);
}
void emit(char type, const std::string& s) { emit(type, s.data(), s.size()); }

// The real cab_ingest server, always on this computer whatever URL the firmware was given
HttpReply postLocal(int port, const std::string& body, const std::string& key) {
    HttpReply r;
    const int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return r;
    timeval tv{3, 0};
    ::setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons(static_cast<uint16_t>(port));
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    std::string in;
    if (::connect(fd, reinterpret_cast<sockaddr*>(&a), sizeof(a)) == 0) {
        const std::string req = "POST /api/ingest HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nConnection: close\r\nX-Device-Key: " + key +
                                "\r\nContent-Length: " + std::to_string(body.size()) + "\r\n\r\n" + body;
        ::send(fd, req.data(), req.size(), 0);
        char b[4096];
        size_t need = 0;
        for (;;) {
            const ssize_t n = ::recv(fd, b, sizeof(b), 0);
            if (n <= 0) break;
            in.append(b, static_cast<size_t>(n));
            const size_t h = in.find("\r\n\r\n"), cl = in.find("Content-Length: ");
            if (h != std::string::npos && cl != std::string::npos && !need) need = h + 4 + static_cast<size_t>(std::atoi(in.c_str() + cl + 16));
            if (need && in.size() >= need) break;
        }
    }
    ::close(fd);
    const size_t h = in.find("\r\n\r\n");
    if (h == std::string::npos) return r;
    std::sscanf(in.c_str(), "HTTP/%*s %d", &r.status);
    r.body = in.substr(h + 4);
    return r;
}

HttpReply cannedAck(const std::string& body) { // replay has no server: acknowledge every record, as cab_ingest does
    HttpReply r{200, "{\"ack\":["};
    bool first = true;
    for (size_t i = body.find("{\"id\":\""); i != std::string::npos; i = body.find("{\"id\":\"", i + 1)) {
        const size_t a = i + 7, z = body.find('"', a);
        r.body += (first ? "\"" : ",\"") + body.substr(a, z - a) + "\"";
        first = false;
    }
    r.body += "],\"cfg\":1,\"fw\":null}";
    return r;
}

constexpr const char* kFleetKey = "00112233445566778899aabbccddeeff"; // a test key, only for the simulator
constexpr uint32_t kTractorId = 0xA10F00, kTrailerId[2] = {0xB20100, 0xB20200}, kCabId = 0xC30001;

class World {
public:
    World(std::string build, uint64_t seed, double epoch)
        : radio(sched, seed + 1), truck(seed, params), build_(build), epoch_(epoch) {
        const std::string mod = image("module"), cab_ = image("cab");
        for (int k = 0; k < 2; ++k) {
            holder[k] = std::make_unique<Truck>(seed + 20 + static_cast<uint64_t>(k), params);
            for (int i = 4; i < 10; ++i) std::swap(holder[k]->wheels[static_cast<size_t>(i)], spare_[k][static_cast<size_t>(i - 4)]);
            holder[k]->wheels = Truck(seed + 40 + static_cast<uint64_t>(k), params).wheels;
        }
        tractor = std::make_unique<MainModuleBoard>(sched, radio, truck, battery, "tractor", mod, kTractorId, seed + 2, std::array<int, 4>{0, 1, 2, 3});
        for (int k = 0; k < 2; ++k) {
            trailer[k] = std::make_unique<MainModuleBoard>(sched, radio, truck, battery, k ? "trailer2" : "trailer1", mod, kTrailerId[k],
                                                           seed + 3 + static_cast<uint64_t>(k), std::array<int, 4>{6, 7, 8, 9});
            trailer[k]->source = [this, k]() -> const Truck& { return hitched == k ? truck : *holder[k]; };
        }
        cov.rsrpDbm = [this] { return rsrp(); };
        cov.position = [this](double& la, double& lo) { place(la, lo); };
        cov.kmh = [this] { return truck.kmh(); };
        cov.utc = [this] { return utc(); };
        cov.post = [this](const std::string& body, const std::string& key) { return upload(body, key); };
        cab = std::make_unique<CabBoard>(sched, radio, cov, "cab", cab_, kCabId, seed + 7);

        // Cables and antennas: hardware/v2/docs/comm-node-v2-spec.md 17.4 (RG58 0.9 dB/m, pigtail, connectors)
        radio.node(0).cableLossDb = 6.0f;
        radio.node(1).cableLossDb = radio.node(2).cableLossDb = 10.5f;
        radio.node(3).antennaDbi = 2.0f;
        radio.pathLossDb = [this](int a, int b) { return pathLoss(a, b); };
        for (Device* d : devices()) {
            d->onConsole = [this, d](const std::string& s) { console(*d, s); };
        }
        bench();
        if (hitched >= 0) hitch(hitched, true);
        sched.at(sched.global() + 20000, [this] { tick(); });
    }

    static const char* ext() {
#if defined(__APPLE__)
        return ".dylib";
#else
        return ".so";
#endif
    }
    std::string image(const char* what) const { return build_ + "/" + what + ext(); }
    std::vector<Device*> devices() { return {tractor.get(), trailer[0].get(), trailer[1].get(), cab.get()}; }
    double t() const { return static_cast<double>(sched.global() - t0_) * 1e-6; }
    uint64_t t0() const { return t0_; }
    double utc() const { return epoch_ + t(); }

    void event(const char* src, const char* kind, const std::string& text) {
        if (!ready_) return;
        emit('L', fmt("{\"t\":%.2f,\"src\":\"%s\",\"kind\":\"%s\",\"text\":", t(), src, kind) + quoted(text) + "}");
    }

    bool command(const std::string& line);
    std::string state();
    std::string roadJson() const;
    void historyPoint();

    Sched sched;
    Radio radio;
    TruckParams params;
    Truck truck;
    std::unique_ptr<Truck> holder[2]; // where a trailer stands when it is not ours
    Battery battery, otherBattery;
    std::unique_ptr<MainModuleBoard> tractor, trailer[2];
    std::unique_ptr<CabBoard> cab;
    Coverage cov;
    int hitched = 0;
    bool foreign = false;
    float jamDb = 0;
    float wallLossDb = 10;
    int port = 0;
    int watchWheel = 7;
    bool roadChanged = true;

private:
    // Installation on the bench: the same console commands an installer types
    void bench() {
        battery.volts = 24;
        const char* names[3] = {"TR_01", "TL_001", "TL_002"};
        MainModuleBoard* m[3] = {tractor.get(), trailer[0].get(), trailer[1].get()};
        for (int i = 0; i < 3; ++i) m[i]->supplyStep();
        cab->powerOn();
        sched.runUntil(4000000);
        for (int i = 0; i < 3; ++i) {
            m[i]->type("human");
            m[i]->type(i ? "role trailer" : "role tractor");
            m[i]->type(std::string("asset ") + names[i]);
            m[i]->type(i ? "set axles 3 2 3" : "set axles 2 1 2");
            m[i]->type("vehicle truck");
            m[i]->type(std::string("set fleetkey ") + kFleetKey);
        }
        cab->type(std::string("set fleetkey ") + kFleetKey);
        cab->type("set url http://device-sim.localhost/api/ingest");
        cab->type("set devkey sim-test-device-key-0001");
        cab->type(fmt("set tractor %06X", kTractorId));
        cab->type(fmt("set trailer %06X", kTrailerId[0]));
        sched.runUntil(9000000);
        for (Device* d : devices()) d->powerOff();
        for (Device* d : devices()) {
            d->vol[0].files.clear();
            d->boots = 0;
        }
        radio.log.clear();
        radio.stats.clear();
        truck.trailerHitched = true;
        t0_ = sched.global();
        ready_ = true;
        battery.volts = 25.3f;
    }

    void hitch(int k, bool quiet = false) {
        auto swapIn = [&](int i) { // trailer i changes places between us and its own spot
            for (int w = 4; w < 10; ++w) std::swap(truck.wheels[static_cast<size_t>(w)], holder[i]->wheels[static_cast<size_t>(w)]);
        };
        if (!quiet && hitched >= 0) swapIn(hitched);
        hitched = k;
        if (k >= 0) swapIn(k);
        truck.trailerHitched = k >= 0;
        for (int i = 0; i < 2; ++i) {
            trailer[i]->setSupply(i == k ? battery : otherBattery);
            trailer[i]->connected = i == k || (i == 1 && foreign);
        }
        watchClamp();
    }
    void watchClamp() { if (hitched < 0 && watchWheel >= 4) watchWheel = 0; }

    float pathLoss(int a, int b) const {
        // Nodes: 0 tractor module, 1 and 2 trailer modules, 3 cab screen
        auto near = [&](int n) { return n == 0 || n == 3 || (n - 1) == hitched; };
        auto there = [&](int n) { return near(n) || (n == 2 && foreign); };
        if (!there(a) || !there(b)) return 300;
        const bool cabIn = a == 3 || b == 3;
        const int other = a == 3 ? b : a;
        float d = 1.5f;
        if (cabIn) d = other == 0 ? 3.0f : 5.0f;
        if (near(a) != near(b)) d = 4.5f; // the next lane or parking place
        float pl = 40.2f + 20.0f * std::log10(d) + (cabIn ? wallLossDb : 0.0f);
        const int tl = hitched + 1;
        if (radio.trailerCableCut && tl > 0 && (a == tl || b == tl)) pl += 58; // open coax: only what leaks from the pigtail
        return pl;
    }

    static float smoothNoise(double x, uint32_t salt) {
        auto h = [&](int64_t i) {
            uint64_t v = static_cast<uint64_t>(i) * 0x9E3779B97F4A7C15ULL + salt * 0xD1B54A32D192ED03ULL;
            v ^= v >> 31; v *= 0x94D049BB133111EBULL; v ^= v >> 29;
            return static_cast<float>(v >> 40) / 16777216.0f;
        };
        const double f = std::floor(x);
        const auto u = static_cast<float>(x - f), w = u * u * (3 - 2 * u);
        const auto i = static_cast<int64_t>(f);
        return h(i) + (h(i + 1) - h(i)) * w;
    }
    float rsrp() const {
        const double km = truck.pos / 1000;
        float v = -108 + 26 * smoothNoise(km / 4.0, 11) + 5 * (smoothNoise(km / 0.35, 12) - 0.5f);
        if (km > 52.6 && km < 55.4) v -= 34; // a mountain valley without a base station
        return v;
    }
    void place(double& la, double& lo) const { // an invented track along a real corridor, so that the map has something to show
        static constexpr double p[][3] = {{0, 49.7900, 23.9830}, {35, 49.5230, 23.9810}, {68, 49.2560, 23.8500}, {108, 49.0390, 23.5130}, {190, 48.4430, 22.7180}, {400, 47.5, 21.6}};
        const double km = truck.pos / 1000;
        for (size_t i = 0; i + 1 < sizeof(p) / sizeof(p[0]); ++i)
            if (km <= p[i + 1][0]) {
                const double k = (km - p[i][0]) / (p[i + 1][0] - p[i][0]);
                la = p[i][1] + (p[i + 1][1] - p[i][1]) * k + 0.004 * std::sin(km * 1.7);
                lo = p[i][2] + (p[i + 1][2] - p[i][2]) * k + 0.006 * std::sin(km * 1.1);
                return;
            }
        la = p[5][1];
        lo = p[5][2];
    }

    HttpReply upload(const std::string& body, const std::string& key) {
        HttpReply r = port ? postLocal(port, body, key) : cannedAck(body);
        event("cab", "http", fmt("%d ", r.status) + body);
        return r;
    }

    void console(Device& d, const std::string& s) {
        if (!s.empty() && s[0] != '{') event(d.name.c_str(), "console", s);
    }

    void tick() {
        sched.after(20000, [this] { tick(); });
        const double now = t();
        ++ticks_;
        // Vehicle electrics
        const bool cranking = now < crankUntil_;
        if (crankUntil_ > 0 && !cranking) { truck.engine = truck.ignition; crankUntil_ = 0; }
        const float target = truck.engine ? 28.2f : truck.ignition ? 25.0f : 25.3f;
        if (cranking) battery.volts = now < crankUntil_ - 0.9 ? 17.4f : 19.6f; // 12 l diesel, healthy batteries, +10 deg C
        else battery.volts += (target - battery.volts) * 0.02f;
        truck.crank = cranking ? 1.0f : 0.0f;
        otherBattery.volts = 28.2f;

        truck.step(0.02f);
        if (ticks_ % 5 == 0)
            for (int k = 0; k < 2; ++k) {
                if (k == hitched) continue;
                Truck& h = *holder[k];
                h.ambientC = truck.ambientC;
                const bool drives = k == 1 && foreign;
                h.ignition = h.engine = h.wantDrive = drives;
                h.pos = truck.pos;
                h.v = drives ? truck.v : 0;
                h.step(0.1f);
            }
        tractor->supplyStep();
        for (auto& m : trailer) m->supplyStep();
        const bool cabPower = cab->plugged && !battery.cut && battery.volts > 9.0f;
        if (cabPower && !cab->running()) { cab->powerOn(); event("cab", "power", "увімкнено"); }
        if (!cabPower && cab->running()) { cab->powerOff(); event("cab", "power", "вимкнено"); }
        for (MainModuleBoard* m : {tractor.get(), trailer[0].get(), trailer[1].get()}) {
            bool& was = on_[m->name];
            if (was != m->running()) event(m->name.c_str(), "power", m->running() ? "увімкнено" : "живлення зникло");
            was = m->running();
        }
        radio.noiseFloorDbm = -104 + jamDb;

        if (ticks_ % 10 == 0) watchSeverity();
        if (now >= nextHist_) {
            nextHist_ = now + 5;
            historyPoint();
        }
    }

    static int field(const std::string& s, const char* key) {
        const size_t i = s.find(std::string("\"") + key + "\":");
        return i == std::string::npos ? -1 : std::atoi(s.c_str() + i + std::strlen(key) + 3);
    }
    static std::string text(const std::string& s, const char* key) {
        const std::string k = std::string("\"") + key + "\":\"";
        const size_t i = s.find(k);
        return i == std::string::npos ? "" : s.substr(i + k.size(), s.find('"', i + k.size()) - i - k.size());
    }
    void watchSeverity() {
        for (MainModuleBoard* m : {tractor.get(), trailer[0].get(), trailer[1].get()}) {
            const std::string p = m->probe();
            const int sev = p == "null" ? 0 : field(p, "sev");
            if (sev != sev_[m->name]) {
                std::string why;
                for (size_t i = p.find("\"reason\":\""); i != std::string::npos; i = p.find("\"reason\":\"", i + 1)) {
                    const std::string r = p.substr(i + 10, p.find('"', i + 10) - i - 10);
                    if (r != "NORMAL") why = r;
                }
                event(m->name.c_str(), "sev", fmt("%d %s %s", sev, text(p, "wheel").c_str(), why.c_str()));
                sev_[m->name] = sev;
            }
        }
        const std::string c = cab->probe();
        const int sev = c == "null" ? 0 : field(c, "sev");
        if (sev != sev_["cab"]) event("cab", "sev", fmt("%d %s %s", sev, text(c, "wheel").c_str(), text(c, "reason").c_str()));
        sev_["cab"] = sev;
        const int link = c == "null" ? -1 : field(c.substr(c.rfind("\"trailer\":")), "link");
        if (link != trailerLink_) event("cab", "link", fmt("%d", link));
        trailerLink_ = link;
    }

    std::string wheelJson(const Truck& tr, int i) const {
        const Wheel& w = tr.wheels[static_cast<size_t>(i)];
        return fmt("{\"disc\":%.1f,\"carrier\":%.1f,\"hub\":%.1f,\"beam\":%.1f,\"seat\":%.2f,\"tc\":%.2f,\"brakeW\":%.0f,\"dragW\":%.0f,"
                   "\"stuck\":%.2f,\"bearing\":%.2f,\"knockCut\":%d,\"tcCut\":%d,\"pos\":%.2f,\"lift\":%d}",
                   static_cast<double>(w.disc), static_cast<double>(w.carrier), static_cast<double>(w.hub), static_cast<double>(w.beam),
                   static_cast<double>(tr.seatTemp(w)), static_cast<double>(w.tc), static_cast<double>(w.brakeW), static_cast<double>(w.dragW),
                   static_cast<double>(w.stuck), static_cast<double>(w.bearing), w.knockCut, w.tcCut, static_cast<double>(w.sensorPos), w.lifted);
    }

    std::array<Wheel, 6> spare_[2];
    uint64_t t0_ = 0, ticks_ = 0;
    const std::string build_;
    double epoch_;
    bool ready_ = false;
    double crankUntil_ = 0, nextHist_ = 0;
    std::map<std::string, bool> on_;
    std::map<std::string, int> sev_;
    int trailerLink_ = -2;
};

std::string World::roadJson() const {
    std::string o = "{\"segs\":[";
    bool first = true;
    for (const RoadSeg& s : truck.road.segs()) {
        o += fmt("%s[%.0f,%.0f,%.4f,%.0f,%d,%.1f]", first ? "" : ",", s.fromM, s.lenM, static_cast<double>(s.grade), static_cast<double>(s.limitKmh),
                 static_cast<int>(s.kind), truck.road.elevation(s.fromM));
        first = false;
    }
    return o + "]}";
}

void World::historyPoint() {
    // What is true and what the firmware believes, per monitored wheel
    std::string o = fmt("{\"t\":%.1f,\"pos\":%.0f,\"kmh\":%.1f,\"hitched\":%d,\"w\":[", t(), truck.pos, static_cast<double>(truck.kmh()), hitched);
    for (int i = 0; i < kWheels; ++i) {
        const Wheel& w = truck.wheels[static_cast<size_t>(i)];
        o += fmt("%s[%.1f,%.1f,%.1f]", i ? "," : "", static_cast<double>(w.disc), static_cast<double>(truck.seatTemp(w)), static_cast<double>(w.tc));
    }
    o += "],\"tr\":" + tractor->probe() + ",\"tl\":" + (hitched >= 0 ? trailer[hitched]->probe() : std::string("null")) + ",\"cab\":" + cab->probe() + "}";
    emit('H', o);
    std::fflush(stdout); // the page shows the progress of a replay
}

std::string World::state() {
    std::string o = fmt("{\"t\":%.3f,\"utc\":%.0f,\"truck\":{\"pos\":%.1f,\"kmh\":%.2f,\"acc\":%.2f,\"grade\":%.4f,\"limit\":%.0f,\"kind\":%d,"
                        "\"engKw\":%.0f,\"brkKw\":%.0f,\"retKw\":%.0f,\"amb\":%.1f,\"ign\":%d,\"eng\":%d,\"crank\":%d,\"drive\":%d,\"cruise\":%.0f,"
                        "\"hitched\":%d,\"foreign\":%d,\"elev\":%.1f,\"rough\":%.2f},",
                        t(), utc(), truck.pos, static_cast<double>(truck.kmh()), static_cast<double>(truck.accel),
                        static_cast<double>(truck.road.at(truck.pos).grade), static_cast<double>(truck.road.at(truck.pos).limitKmh),
                        static_cast<int>(truck.road.at(truck.pos).kind), static_cast<double>(truck.engineKw), static_cast<double>(truck.brakeKw),
                        static_cast<double>(truck.retarderKw), static_cast<double>(truck.ambientC), truck.ignition, truck.engine, truck.crank > 0,
                        truck.wantDrive, static_cast<double>(truck.cruiseKmh), hitched, foreign, truck.road.elevation(truck.pos),
                        static_cast<double>(truck.roughness()));
    o += "\"wheels\":[";
    for (int i = 0; i < kWheels; ++i) o += (i ? "," : "") + wheelJson(truck, i);
    o += "],\"bat\":" + num(battery.volts - battery.sagV) + ",\"batSag\":" + num(battery.sagV) + fmt(",\"batCut\":%d", battery.cut);
    o += ",\"dev\":{";
    for (MainModuleBoard* m : {tractor.get(), trailer[0].get(), trailer[1].get()})
        o += "\"" + m->name + "\":{\"on\":" + (m->running() ? "1" : "0") + ",\"vin\":" + num(m->vin()) +
             fmt(",\"boots\":%d,\"zero\":%.3f,\"win\":%llu,\"fw\":", m->boots, m->samples ? static_cast<double>(m->zeroSamples) / static_cast<double>(m->samples) : 0.0,
                 static_cast<unsigned long long>(m->windows)) + m->probe() + "},";
    o += "\"cab\":{\"on\":" + std::string(cab->running() ? "1" : "0") + ",\"vbus\":" + num(cab->vbus()) + ",\"plugged\":" + (cab->plugged ? "1" : "0") +
         ",\"ohm\":" + num(cab->cableOhm, 3) + ",\"bl\":" + num(cab->displayOn ? cab->backlight : 0.0f) + fmt(",\"buz\":%d,\"buzUs\":%llu,\"mdm\":%d,\"reg\":%d,\"fix\":%d,\"posts\":%llu,\"fails\":%llu,\"fw\":",
         cab->buzzer, static_cast<unsigned long long>(cab->buzzerOnUs), cab->modem.powered(), cab->modem.registered(), cab->modem.fix(),
         static_cast<unsigned long long>(cab->modem.posts), static_cast<unsigned long long>(cab->modem.failures)) + cab->probe() + "}}";

    // Signal of the selected wheel
    const int w = watchWheel;
    MainModuleBoard* m = w < 4 ? tractor.get() : hitched >= 0 ? trailer[hitched].get() : nullptr;
    int ch = -1;
    if (m)
        for (int c = 0; c < 4; ++c)
            if (m->wheelIdx[static_cast<size_t>(c)] == w) ch = c;
    if (ch >= 0) {
        const WheelScope& s = m->scope[ch];
        o += fmt(",\"scope\":{\"wheel\":%d,\"ch\":%d,\"uv\":%.1f,\"pin\":%.1f,\"code\":%d,\"zeroed\":%d,\"mvg\":%.1f,\"board\":%.1f,\"g\":[", w, ch,
                 static_cast<double>(s.tcUv), static_cast<double>(s.pinUv), s.adcCode, s.zeroed,
                 static_cast<double>(m->bp.knockPcPerG * truck.wheels[static_cast<size_t>(w)].sensitivity / (m->bp.cfF * 1e12f) * 1000.0f),
                 static_cast<double>(truck.ambientC + m->bp.selfHeatC));
        for (int i = 0; i < 256; ++i) o += (i ? "," : "") + num(s.g[i], 4);
        o += "],\"mv\":[";
        for (int i = 0; i < 256; ++i) o += (i ? "," : "") + num(s.mv[i], 2);
        o += "]}";
    } else {
        o += fmt(",\"scope\":{\"wheel\":%d,\"ch\":-1}", w);
    }

    // Air: link quality and the last raw packets
    o += ",\"air\":{\"jam\":" + num(jamDb, 0) + ",\"cut\":" + (radio.trailerCableCut ? "1" : "0") + ",\"links\":[";
    bool first = true;
    for (const auto& [k, s] : radio.stats) {
        o += fmt("%s[%d,%d,%u,%u,%.1f]", first ? "" : ",", k.first, k.second, s.sent, s.got, static_cast<double>(s.rssi));
        first = false;
    }
    o += "],\"raw\":{";
    first = true;
    for (const auto& [n, d] : radio.lastSent) {
        o += fmt("%s\"%s\":\"", first ? "" : ",", radio.node(n).name.c_str()) + hex(d) + "\"";
        first = false;
    }
    o += "},\"log\":[";
    first = true;
    for (const AirPacket& p : radio.log) {
        o += fmt("%s[%.3f,%d,%d,%d,%d,%d,%d,\"%s\"]", first ? "" : ",", static_cast<double>(p.t - t0_) * 1e-6, p.from, p.to, p.burst, p.nth, p.ok, p.rssi, p.why);
        first = false;
    }
    radio.log.clear();
    o += "]},\"at\":[";
    first = true;
    for (const auto& [when, what] : cab->modem.talk) {
        o += fmt("%s[%.3f,", first ? "" : ",", static_cast<double>(when - t0_) * 1e-6) + quoted(what.substr(0, 300)) + "]";
        first = false;
    }
    cab->modem.talk.clear();
    o += "],\"lte\":{\"off\":" + std::string(cov.lteOff ? "1" : "0") + ",\"gnssOff\":" + (cov.gnssOff ? "1" : "0") + ",\"rsrp\":" + num(rsrp(), 1) + "}}";
    return o;
}

bool World::command(const std::string& line) {
    std::istringstream in(line);
    std::string a, b, c;
    in >> a >> b;
    std::getline(in >> std::ws, c);
    const float f = static_cast<float>(std::atof(c.empty() ? b.c_str() : c.c_str()));
    const bool on = b == "on" || b == "1";
    if (a == "ign") {
        truck.ignition = on;
        if (!on) truck.engine = truck.wantDrive = false;
    } else if (a == "engine") {
        if (on && !truck.engine) { truck.ignition = true; crankUntil_ = t() + 1.4; }
        if (!on) truck.engine = truck.wantDrive = false;
    } else if (a == "drive") {
        if (on && !truck.engine) command("engine on");
        truck.wantDrive = on;
    } else if (a == "cruise") truck.cruiseKmh = f;
    else if (a == "ambient") truck.ambientC = f;
    else if (a == "warm") { // everything already at outside temperature
        for (Truck* t : {&truck, holder[0].get(), holder[1].get()})
            for (Wheel& w : t->wheels) w.disc = w.carrier = w.hub = w.beam = w.tc = f;
        truck.ambientC = f;
    } else if (a == "hitch") hitch(b == "none" ? -1 : std::atoi(b.c_str()) - 1);
    else if (a == "foreign") {
        foreign = on;
        if (hitched != 1) trailer[1]->connected = on;
    } else if (a == "road") {
        const double at = truck.pos + 300;
        if (b == "descent") truck.road.insert(at, 5000, -0.06f, 58, ROAD_ASPHALT);
        else if (b == "climb") truck.road.insert(at, 4000, 0.05f, 82, ROAD_ASPHALT);
        else if (b == "cobble") truck.road.insert(at, 1500, 0, 40, ROAD_COBBLE);
        else if (b == "jam") truck.road.insert(at, 1200, 0, 15, ROAD_JAM);
        else return false;
        roadChanged = true;
    } else if (a == "wheel") {
        const int i = std::atoi(b.c_str());
        std::string k;
        float v = 0;
        std::istringstream(c) >> k >> v;
        if (i < 0 || i >= kWheels) return false;
        Wheel& w = truck.wheels[static_cast<size_t>(i)];
        if (k == "stuck") w.stuck = v;
        else if (k == "bearing") w.bearing = v;
        else if (k == "knockcut") w.knockCut = v > 0;
        else if (k == "tccut") w.tcCut = v > 0;
        else if (k == "pos") w.sensorPos = v;
        else if (k == "lift") w.lifted = v > 0;
        else return false;
    } else if (a == "ble") {
        if (b == "jam") jamDb = f;
        else if (b == "cut") radio.trailerCableCut = f > 0;
        else return false;
    } else if (a == "lte") cov.lteOff = !on;
    else if (a == "gnss") cov.gnssOff = !on;
    else if (a == "bat") {
        if (b == "sag") battery.sagV = f;
        else if (b == "cut") battery.cut = f > 0;
        else return false;
    } else if (a == "cab") {
        if (b == "plug") cab->plugged = f > 0;
        else if (b == "ohm") cab->cableOhm = f;
        else if (b == "knob") cab->knob(static_cast<int>(f));
        else if (b == "press") cab->pressKnob(static_cast<uint32_t>(f));
        else if (b == "button") cab->pressButton(static_cast<uint32_t>(f));
        else if ((b == "hold" || b == "release") && (c == "knob" || c == "button")) cab->hold(c == "knob" ? 40 : 41, b == "hold");
        else return false;
    } else if (a == "cli") {
        for (Device* d : devices())
            if (d->name == b) { d->type(c); return true; }
        return false;
    } else if (a == "param") {
        const float v = static_cast<float>(std::atof(c.c_str()));
        if (params.find(b)) {
            for (TruckParams* p : {&params, &truck.P, &holder[0]->P, &holder[1]->P}) *p->find(b) = v;
        } else {
            for (MainModuleBoard* m : {tractor.get(), trailer[0].get(), trailer[1].get()}) {
                BoardParams& p = m->bp;
                const std::map<std::string, float*> q = {{"cf_pf", &p.cfF}, {"rf_mohm", &p.rfOhm}, {"cin_uf", &p.cInF}, {"knock_pc_g", &p.knockPcPerG},
                                                         {"pickup_mv", &p.pickupMv}, {"r55_k", &p.r55}, {"tc_filter_ohm", &p.tcFilterOhm}, {"self_heat_c", &p.selfHeatC}};
                const auto it = q.find(b);
                if (it == q.end()) return false;
                *it->second = v * (b == "cf_pf" ? 1e-12f : b == "rf_mohm" ? 1e6f : b == "cin_uf" ? 1e-6f : b == "r55_k" ? 1e3f : 1.0f);
            }
        }
    } else if (a == "watch") watchWheel = std::clamp(std::atoi(b.c_str()), 0, kWheels - 1);
    else return false;
    return true;
}

} // namespace

int main(int argc, char** argv) {
    std::signal(SIGPIPE, SIG_IGN);
    std::string build = "build", script;
    double until = 0, epoch = std::time(nullptr), stateEvery = 0;
    uint64_t seed = 1;
    int port = 0;
    for (int i = 1; i + 1 < argc; i += 2) {
        const std::string k = argv[i], v = argv[i + 1];
        if (k == "--build") build = v;
        else if (k == "--script") script = v;
        else if (k == "--until") until = std::atof(v.c_str());
        else if (k == "--epoch") epoch = std::atof(v.c_str());
        else if (k == "--seed") seed = std::strtoull(v.c_str(), nullptr, 10);
        else if (k == "--port") port = std::atoi(v.c_str());
        else if (k == "--state-every") stateEvery = std::atof(v.c_str());
        else { std::cerr << "unknown option " << k << "\n"; return 2; }
    }
    static char outBuf[1 << 20];
    std::setvbuf(stdout, outBuf, _IOFBF, sizeof(outBuf));
    if (build.find('/') == std::string::npos) build = "./" + build;
    World w(build, seed, epoch);
    w.port = port;

    if (until > 0) { // replay: "<seconds> <command>" per line
        std::ifstream f(script);
        std::string line;
        double at;
        std::vector<std::pair<double, std::string>> cmds;
        while (std::getline(f, line)) {
            std::istringstream in(line);
            std::string rest;
            if (in >> at && std::getline(in >> std::ws, rest)) cmds.emplace_back(at, rest);
        }
        size_t k = 0;
        const auto wall0 = std::chrono::steady_clock::now();
        for (double t = 0, nextState = 0; t < until;) {
            while (k < cmds.size() && cmds[k].first <= t + 1e-6) {
                if (!w.command(cmds[k].second)) std::cerr << "bad command: " << cmds[k].second << "\n";
                w.event("user", "cmd", cmds[k].second);
                ++k;
            }
            if (stateEvery > 0 && t >= nextState) { emit('J', w.state()); nextState += stateEvery; }
            double next = std::min(until, k < cmds.size() ? cmds[k].first : until);
            if (stateEvery > 0) next = std::min(next, nextState);
            w.sched.runUntil(w.t0() + static_cast<uint64_t>(std::llround(next * 1e6)));
            t = next;
            std::fflush(stdout);
        }
        emit('J', w.state());
        emit('S', w.cab->fb.data(), w.cab->fb.size() * 2);
        std::fflush(stdout);
        std::cerr << fmt("%.0f s simulated in %.1f s, %llu task switches\n", until,
                         std::chrono::duration<double>(std::chrono::steady_clock::now() - wall0).count(), static_cast<unsigned long long>(w.sched.switches));
        std::_Exit(0);
    }

    // Live
    ::fcntl(0, F_SETFL, ::fcntl(0, F_GETFL) | O_NONBLOCK);
    using Clock = std::chrono::steady_clock;
    double speed = 1, reached = 0;
    bool paused = false, slowed = false;
    std::string in;
    auto last = Clock::now(), nextOut = last;
    double target = w.t(), simAtOut = 0;
    uint32_t screenSeq = ~0U;
    // Nobody can work a screen that lives ten times faster than their hand. While someone turns the knob or
    // holds a button, time runs as in life, even in a pause; a few seconds later everything goes on as before.
    auto handsUntil = last, nextScreen = last;
    for (;;) {
        pollfd pfd{0, POLLIN, 0};
        const bool hands = w.cab->touched() || Clock::now() < handsUntil;
        ::poll(&pfd, 1, paused && !hands ? 50 : 5);
        char b[4096];
        for (ssize_t n; (n = ::read(0, b, sizeof(b))) >= 0;) {
            if (n == 0) std::_Exit(0); // the server went away
            in.append(b, static_cast<size_t>(n));
        }
        for (size_t nl; (nl = in.find('\n')) != std::string::npos;) {
            const std::string line = in.substr(0, nl);
            in.erase(0, nl + 1);
            if (line.rfind("speed ", 0) == 0) { speed = std::clamp(std::atof(line.c_str() + 6), 0.1, 200.0); handsUntil = Clock::now(); }
            else if (line.rfind("pause ", 0) == 0) { paused = line[6] == '1'; handsUntil = Clock::now(); }
            else if (w.command(line)) {
                w.event("user", "cmd", line);
                for (const char* k : {"cab knob", "cab press", "cab button", "cab hold", "cab release"})
                    if (line.rfind(k, 0) == 0) handsUntil = Clock::now() + std::chrono::seconds(8);
            } else w.event("user", "error", line);
        }
        const auto now = Clock::now();
        const double dt = std::min(0.2, std::chrono::duration<double>(now - last).count());
        last = now;
        const bool slow = (hands || w.cab->touched() || now < handsUntil) && (paused || speed > 1);
        const double pace = slow ? 1 : speed;
        if (slow != slowed) { target = w.t(); slowed = slow; }
        if (!paused || slow) {
            target += dt * pace;
            const auto budget = now + std::chrono::milliseconds(60);
            while (w.t() < target && Clock::now() < budget)
                w.sched.runUntil(w.sched.global() + std::min<uint64_t>(20000, static_cast<uint64_t>((target - w.t()) * 1e6) + 1));
            target = std::min(target, w.t() + 0.05 * pace); // the computer is slower than asked: do not pile up debt
        }
        if (now >= nextScreen && w.cab->frameSeq != screenSeq) { // up to 25 pictures a second, or the knob feels sticky
            nextScreen = now + std::chrono::milliseconds(40);
            screenSeq = w.cab->frameSeq;
            emit('S', w.cab->fb.data(), w.cab->fb.size() * 2);
            std::fflush(stdout);
        }
        if (now >= nextOut) {
            nextOut = now + std::chrono::milliseconds(100);
            reached += 0.2 * ((w.t() - simAtOut) / 0.1 - reached);
            simAtOut = w.t();
            if (w.roadChanged) { emit('R', w.roadJson()); w.roadChanged = false; }
            std::string s = w.state();
            s.back() = ',';
            s += fmt("\"speed\":%.1f,\"reached\":%.1f,\"paused\":%d,\"slow\":%d}", speed, reached, paused, slow);
            emit('J', s);
            std::fflush(stdout);
        }
    }
}
