#include "device.h"

#include <dlfcn.h>
#include <unistd.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iostream>

struct HostFns { // C callbacks into a Device
    static Device& d(void* c) { return *static_cast<Device*>(c); }
    static uint64_t nowUs(void* c) { return static_cast<uint64_t>(static_cast<double>(d(c).sched_.now() - d(c).bootEpoch_) / d(c).clock_); }
    // vTaskDelay(n) wakes on the n-th tick of this board's own 1 kHz tick, not n ms from now
    static void sleepUs(void* c, uint64_t us) {
        Device& dev = d(c);
        const uint64_t now = dev.sched_.now();
        if (us < 1000) { dev.sched_.sleep(us); return; }
        const double tick = 1000.0 * dev.clock_;
        const double target = (std::floor(static_cast<double>(now - dev.bootEpoch_) / tick) + static_cast<double>(us / 1000)) * tick;
        const uint64_t wake = dev.bootEpoch_ + static_cast<uint64_t>(target) + 3;
        dev.sched_.sleep(wake > now ? wake - now : 0);
    }
    static void busyUs(void* c, uint32_t us) { d(c).sched_.busy(us); }
    static void taskCreate(void* c, const char*, void (*fn)(void*), void* arg, int prio) { d(c).sched_.spawn(c, fn, arg, prio); }
    static void restart(void* c) {
        Device* dev = &d(c);
        dev->sched_.after(1000, [dev] { dev->powerOff(); dev->powerOn(); });
        throw SimTaskKilled{};
    }
    static void serialWrite(void* c, int port, const uint8_t* p, size_t n) {
        Device& dev = d(c);
        if (port == 1) { dev.uartWrite(p, n); return; }
        for (size_t i = 0; i < n; ++i) {
            if (p[i] == '\n') {
                if (dev.onConsole) dev.onConsole(dev.consoleOut_);
                dev.consoleOut_.clear();
            } else if (p[i] != '\r') {
                dev.consoleOut_.push_back(static_cast<char>(p[i]));
            }
        }
    }
    static int serialAvailable(void* c, int port) { return port == 1 ? d(c).uartAvailable() : static_cast<int>(d(c).consoleIn_.size()); }
    static int serialRead(void* c, int port) {
        Device& dev = d(c);
        if (port == 1) return dev.uartRead();
        if (dev.consoleIn_.empty()) return -1;
        const int v = dev.consoleIn_.front();
        dev.consoleIn_.pop_front();
        return v;
    }
    static void gpioMode(void*, int, int) {}
    static void gpioWrite(void* c, int pin, int v) {
        if (pin >= 0 && pin < 64) d(c).pinOut_[pin] = v;
        d(c).gpioWrite(pin, v);
    }
    static int gpioRead(void* c, int pin) { return d(c).gpioRead(pin); }
    static uint32_t adc(void* c, int pin) { d(c).sched_.busy(40); return d(c).adcMilliVolts(pin); }
    static void isrAttach(void* c, int pin, void (*fn)()) { d(c).isr_[pin] = fn; }
    static void ledcWrite(void* c, int pin, uint32_t hz, float duty) { d(c).ledcWrite(pin, hz, duty); }
    static void spi(void* c, const uint8_t* tx, uint8_t* rx, size_t n, uint32_t hz) {
        d(c).sched_.busy(static_cast<uint32_t>(n * 8ULL * 1000000ULL / hz) + 1U);
        d(c).spiTransfer(tx, rx, n);
    }
    static int i2sInstall(void* c, int p, int cnt, int len, int rate, bool m) { return d(c).i2sInstall(p, cnt, len, rate, m); }
    static void i2sUninstall(void* c, int p) { d(c).i2sUninstall(p); }
    static size_t i2sRead(void* c, int p, int32_t* dst, size_t frames, uint32_t ms) { return d(c).i2sRead(p, dst, frames, ms); }
    static void i2sZero(void* c, int p) { d(c).i2sZero(p); }
    static void mac(void* c, uint8_t* m) {
        const uint32_t id = d(c).id24;
        const uint8_t v[6] = {0x02, 0x57, 0x47, static_cast<uint8_t>(id >> 16), static_cast<uint8_t>(id >> 8), static_cast<uint8_t>(id)};
        std::memcpy(m, v, 6);
    }
    static int nvsGet(void* c, const char* k, void* out, size_t cap) {
        const auto it = d(c).nvs.find(k);
        if (it == d(c).nvs.end()) return -1;
        if (out) std::memcpy(out, it->second.data(), std::min(cap, it->second.size()));
        return static_cast<int>(it->second.size());
    }
    static void nvsSet(void* c, const char* k, const void* p, size_t n) {
        const auto* b = static_cast<const uint8_t*>(p);
        d(c).nvs[k].assign(b, b + n);
        d(c).sched_.busy(300);
    }
    static void nvsDel(void* c, const char* k) { d(c).nvs.erase(k); }
    static void nvsClear(void* c, const char* prefix) {
        auto& m = d(c).nvs;
        for (auto it = m.begin(); it != m.end();) it = it->first.rfind(prefix, 0) == 0 ? m.erase(it) : std::next(it);
    }
    static bool fsMount(void* c, int v) { return d(c).vol[v].present; }
    static void fsUnmount(void*, int) {}
    static bool fsExists(void* c, int v, const char* p) { return d(c).vol[v].files.count(p) || d(c).vol[v].dirs.count(p); }
    static bool fsMkdir(void* c, int v, const char* p) { return d(c).vol[v].present && (d(c).vol[v].dirs[p] = true); }
    static bool fsRemove(void* c, int v, const char* p) { return d(c).vol[v].files.erase(p) != 0; }
    static int fsOpen(void* c, int v, const char* p, const char* mode) {
        Device& dev = d(c);
        Volume& vol = dev.vol[v];
        dev.sched_.busy(v == 0 ? 2500 : 800); // directory lookup on a card / in flash (assumed)
        const bool have = vol.files.count(p) != 0, rd = mode[0] == 'r', plus = std::strchr(mode, '+') != nullptr;
        if (!vol.present || (rd && !have)) return -1;
        if (mode[0] == 'w') vol.files[p].clear();
        else if (!have) vol.files[p];
        const int h = dev.nextHandle_++;
        dev.open_[h] = {v, p, 0, !rd || plus, mode[0] == 'a'};
        return h;
    }
    static size_t fsRead(void* c, int h, void* dst, size_t n) {
        auto& o = d(c).open_[h];
        const auto& f = d(c).vol[o.vol].files[o.path];
        n = std::min(n, f.size() - std::min(o.pos, f.size()));
        std::memcpy(dst, f.data() + o.pos, n);
        o.pos += n;
        return n;
    }
    static size_t fsWrite(void* c, int h, const void* src, size_t n) {
        auto& o = d(c).open_[h];
        if (!o.write || !d(c).vol[o.vol].present) return 0;
        auto& f = d(c).vol[o.vol].files[o.path];
        if (o.append) o.pos = f.size();
        if (f.size() < o.pos + n) f.resize(o.pos + n);
        std::memcpy(f.data() + o.pos, src, n);
        o.pos += n;
        return n;
    }
    static bool fsSeek(void* c, int h, size_t pos) { d(c).open_[h].pos = pos; return true; }
    static size_t fsSize(void* c, int h) { auto& o = d(c).open_[h]; return d(c).vol[o.vol].files[o.path].size(); }
    static size_t fsPos(void* c, int h) { return d(c).open_[h].pos; }
    static void fsClose(void* c, int h) {
        if (d(c).open_[h].write) d(c).sched_.busy(d(c).open_[h].vol == 0 ? 4000 : 1500); // flush to the medium (assumed)
        d(c).open_.erase(h);
    }
    static uint64_t fsUsed(void* c, int v) {
        uint64_t n = 0;
        for (const auto& f : d(c).vol[v].files) n += f.second.size();
        return n;
    }
    static void bleAdvParams(void* c, uint32_t a, uint32_t b, int dbm) { d(c).radio_.advParams(d(c).radioNode_, a, b, static_cast<float>(dbm)); }
    static void bleAdvData(void* c, const uint8_t* p, size_t n) { d(c).radio_.advData(d(c).radioNode_, p, n); }
    static void bleAdvStart(void* c, int ev, int ms) { d(c).radio_.advStart(d(c).radioNode_, ev, ms); }
    static void bleAdvStop(void* c) { d(c).radio_.advStop(d(c).radioNode_); }
    static void bleScanParams(void* c, uint32_t i, uint32_t w) { d(c).radio_.scanParams(d(c).radioNode_, i, w); }
    static void bleScan(void* c, bool on) { d(c).radio_.scan(d(c).radioNode_, on); }
};

Device::Device(Sched& s, Radio& r, std::string n, std::string image, uint32_t id, uint64_t seed)
    : name(std::move(n)), id24(id), sched_(s), radio_(r), rng_(seed), radioNode_(r.addNode(name)), image_(std::move(image)) {
    clock_ = 1.0 + 8e-6 * static_cast<double>(rng_.gauss()); // 40 MHz crystal, +-20 ppm over temperature
    r.node(radioNode_).clock = clock_;
    using H = HostFns;
    host_ = {this, H::nowUs, H::sleepUs, H::busyUs, H::taskCreate, H::restart, H::serialWrite, H::serialAvailable, H::serialRead,
             H::gpioMode, H::gpioWrite, H::gpioRead, H::adc, H::isrAttach, H::ledcWrite, H::spi, H::i2sInstall, H::i2sUninstall,
             H::i2sRead, H::i2sZero, H::mac, H::nvsGet, H::nvsSet, H::nvsDel, H::nvsClear, H::fsMount, H::fsUnmount, H::fsExists,
             H::fsMkdir, H::fsRemove, H::fsOpen, H::fsRead, H::fsWrite, H::fsSeek, H::fsSize, H::fsPos, H::fsClose, H::fsUsed,
             H::bleAdvParams, H::bleAdvData, H::bleAdvStart, H::bleAdvStop, H::bleScanParams, H::bleScan};
}

Device::~Device() { powerOff(); }

void Device::bleEvent(int ev, const uint8_t* p, int n, int rssi) {
    if (fw_) fw_->bleEvent(ev, p, n, rssi);
}

void Device::powerOn() {
    if (fw_) return;
    // Every boot gets its own copy of the image, so the firmware's globals start from scratch as after a reset
    const std::string copy = image_ + "." + std::to_string(::getpid()) + "." + name + std::to_string(boots);
    {
        std::ifstream in(image_, std::ios::binary);
        std::ofstream out(copy, std::ios::binary);
        out << in.rdbuf();
    }
    handle_ = dlopen(copy.c_str(), RTLD_NOW | RTLD_LOCAL);
    ::unlink(copy.c_str());
    if (!handle_) {
        std::cerr << dlerror() << "\n";
        std::exit(1);
    }
    using Entry = const SimFirmware* (*)(const SimHost*);
    fw_ = reinterpret_cast<Entry>(dlsym(handle_, "sim_firmware"))(&host_);
    ++boots;
    const unsigned life = ++life_;
    consoleIn_.clear();
    consoleOut_.clear();
    std::fill(std::begin(pinOut_), std::end(pinOut_), 0);
    std::fill(std::begin(isr_), std::end(isr_), nullptr);
    Radio::Node& n = radio_.node(radioNode_);
    n.on = true;
    n.event = [this](int ev, const uint8_t* p, int len, int rssi) { bleEvent(ev, p, len, rssi); };
    onBoot();
    sched_.after(300000, [this, life] { // ROM and second-stage bootloader
        if (life_ != life || !fw_) return;
        bootEpoch_ = sched_.now();
        sched_.spawn(this, [](void* p) {
            const SimFirmware* fw = static_cast<const SimFirmware*>(p);
            fw->setup();
            for (;;) fw->loop();
        }, const_cast<SimFirmware*>(fw_), 1);
    });
}

void Device::powerOff() {
    if (!fw_) return;
    ++life_;
    radio_.reset(radioNode_);
    radio_.node(radioNode_).on = false;
    radio_.node(radioNode_).event = nullptr;
    sched_.kill(this);
    fw_ = nullptr;
    open_.clear();
    dlclose(handle_);
    handle_ = nullptr;
    onPowerOff();
}

std::string Device::probe() {
    if (!fw_) return "null";
    static char buf[8192];
    const size_t n = fw_->probe(buf, sizeof(buf));
    return std::string(buf, n);
}

void Device::type(const std::string& line) {
    for (char c : line) consoleIn_.push_back(static_cast<uint8_t>(c));
    consoleIn_.push_back('\n');
}
