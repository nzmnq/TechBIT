#include "boards.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <ctime>

namespace {
// Type K thermocouple, ITS-90 reference function (NIST), millivolts from deg C. Written out here on
// purpose: the firmware has its own inverse, and the two must not share a mistake.
double typeKmv(double t) {
    static constexpr double p[10] = {-0.176004136860e-01, 0.389212049750e-01, 0.185587700320e-04, -0.994575928740e-07, 0.318409457190e-09,
                                     -0.560728448890e-12, 0.560750590590e-15, -0.320207200030e-18, 0.971511471520e-22, -0.121047212750e-25};
    static constexpr double n[11] = {0, 0.394501280250e-01, 0.236223735980e-04, -0.328589067840e-06, -0.499048287770e-08, -0.675090591730e-10,
                                     -0.574103274280e-12, -0.310888728940e-14, -0.104516093650e-16, -0.198892668780e-19, -0.163226974860e-22};
    double e = 0;
    if (t >= 0) {
        for (int i = 9; i >= 0; --i) e = e * t + p[i];
        return e + 0.118597600000 * std::exp(-0.118343200000e-03 * (t - 126.9686) * (t - 126.9686));
    }
    for (int i = 10; i >= 0; --i) e = e * t + n[i];
    return e;
}
} // namespace

// --- Module ---------------------------------------------------------------------------------------
MainModuleBoard::MainModuleBoard(Sched& s, Radio& r, const Truck& t, Battery& bat, std::string n, std::string image, uint32_t id,
                                 uint64_t seed, std::array<int, 4> w)
    : Device(s, r, std::move(n), std::move(image), id, seed), wheelIdx(w), truck_(t), bat_(&bat) {
    for (int i = 0; i < 4; ++i) vib_[i].init(seed * 10 + static_cast<uint64_t>(i));
    ads_[0].cjcErr = 0.20f * rng_.gauss(); // +-0.5 deg C max at 0..70 deg C per datasheet
    ads_[1].cjcErr = 0.20f * rng_.gauss();
}

void MainModuleBoard::onBoot() {
    for (Port& p : port_) p = Port{};
    ++dmaGen_;
    diagHz_ = 0;
}

void MainModuleBoard::supplyStep() {
    const float in = connected && !bat_->cut ? std::max(0.0f, bat_->volts - bat_->sagV - bp.dropV) : 0.0f;
    if (in >= vin_) {
        vin_ = in;
        stepping_ = false;
        if (!running() && vin_ > 6.5f) powerOn(); // TPS54360B starts at 4.3 V, 5 V needs a little more
        return;
    }
    if (!running()) { // nothing draws current any more: bleeds off through the dividers
        vin_ = std::max(in, vin_ - 2.0f);
        return;
    }
    if (stepping_) return;
    stepping_ = true;
    sched_.after(500, [this] {
        if (!stepping_) return;
        stepping_ = false;
        const float target = connected && !bat_->cut ? std::max(0.0f, bat_->volts - bat_->sagV - bp.dropV) : 0.0f;
        const bool quiet = !port_[0].on;
        const float p = quiet ? bp.loadPfailW : bp.loadW;
        const float e = 0.5f * bp.cInF * vin_ * vin_ - p / 0.85f * 0.0005f;
        vin_ = std::max(target, e > 0 ? std::sqrt(2.0f * e / bp.cInF) : 0.0f);
        if (vin_ < 5.2f) powerOff(); // the converter drops out, 3V3 follows, the ESP32 browns out
        supplyStep();
    });
}

int MainModuleBoard::gpioRead(int pin) {
    switch (pin) {
        case 7: return vin_ * bp.r55 / (bp.r54 + bp.r55) < bp.vTlv ? 0 : 1; // PFAIL_N
        case 21: return truck().ignition && connected && !bat_->cut ? 0 : 1; // KL15_N
        default: return 1;
    }
}

uint32_t MainModuleBoard::adcMilliVolts(int pin) {
    if (pin != 1) return 0;
    const float mv = vin_ * bp.r58 / (bp.r57 + bp.r58) * 1000.0f;
    return static_cast<uint32_t>(std::max(0.0f, mv + 2.0f * rng_.gauss()));
}

void MainModuleBoard::ledcWrite(int pin, uint32_t hz, float duty) {
    if (pin == 6) diagHz_ = duty > 0.0f ? static_cast<float>(hz) : 0.0f;
}

void MainModuleBoard::gpioWrite(int pin, int v) {
    if ((pin == 10 || pin == 14) && v == 0) ads_[pin == 10 ? 0 : 1].word = 0;
}

uint16_t MainModuleBoard::convert(Ads& a, int chip) {
    const Truck& t = truck();
    const float board = t.ambientC + bp.selfHeatC + (chip == 0 ? bp.buckSideC : 0.0f);
    if (a.config & 0x0010) { // internal sensor, 0.03125 deg C, 14 bits left-justified
        const int code = static_cast<int>(std::lround((board + a.cjcErr) / 0.03125f));
        return static_cast<uint16_t>(code << 2);
    }
    const int mux = (a.config >> 12) & 7;
    // Left chip: AIN0/1 = 2L, AIN2/3 = 1L. Right chip: AIN0/1 = 1R, AIN2/3 = 2R
    const int ch = chip == 0 ? (mux == 0 ? 2 : 0) : (mux == 0 ? 1 : 3);
    const Wheel& w = t.wheels[static_cast<size_t>(wheelIdx[static_cast<size_t>(ch)])];
    double uv, pin;
    if (w.tcCut) { // the bias resistors pull the pair apart: 3.3 V * 2M / 3M on P, 0 V on N
        uv = 0;
        pin = 2.2e6;
    } else {
        uv = (typeKmv(static_cast<double>(w.tc + w.tcOffsetC)) - typeKmv(static_cast<double>(board))) * 1000.0;
        pin = uv + 0.82 * static_cast<double>(bp.tcWireOhm); // bias current through the wire
        pin *= static_cast<double>(bp.adsInputOhm / (bp.adsInputOhm + bp.tcFilterOhm));
    }
    scope[ch].tcUv = static_cast<float>(uv);
    scope[ch].pinUv = static_cast<float>(pin);
    const double code = std::round(pin / 7.8125 + 0.45 * static_cast<double>(rng_.gauss()));
    scope[ch].adcCode = static_cast<int>(std::clamp(code, -32768.0, 32767.0));
    return static_cast<uint16_t>(static_cast<int16_t>(scope[ch].adcCode));
}

void MainModuleBoard::spiTransfer(const uint8_t* tx, uint8_t* rx, size_t n) {
    const int chip = pinOut_[10] == 0 ? 0 : pinOut_[14] == 0 ? 1 : -1;
    if (chip < 0 || n != 2) {
        if (rx) std::fill(rx, rx + n, uint8_t(0xFF));
        return;
    }
    Ads& a = ads_[chip];
    const auto cmd = static_cast<uint16_t>((tx[0] << 8) | tx[1]);
    uint16_t out;
    if (a.word++ == 0) {
        if (a.pending && sched_.now() >= a.doneAt) {
            a.result = convert(a, chip);
            a.pending = false;
        }
        out = a.result;
        if ((cmd & 0x0006) == 0x0002) { // NOP bits 01: valid configuration
            a.config = cmd;
            if (cmd & 0x8000) {
                a.pending = true;
                a.doneAt = sched_.now() + 7813; // 128 samples per second
            }
        }
    } else {
        out = static_cast<uint16_t>((a.config & 0x7FFE) | 0x0001);
    }
    if (rx) {
        rx[0] = static_cast<uint8_t>(out >> 8);
        rx[1] = static_cast<uint8_t>(out);
    }
}

int MainModuleBoard::i2sInstall(int port, int bufCount, int bufFrames, int, bool master) {
    port_[port] = Port{};
    port_[port].on = true;
    bufCount_ = bufCount;
    bufFrames_ = bufFrames;
    if (master) { // the slave port only gets clocks from here on
        port_[1].queue.clear();
        const unsigned gen = ++dmaGen_;
        dmaStart_ = sched_.now();
        synthBlock_ = ~0ULL;
        sched_.at(dmaStart_ + static_cast<uint64_t>(bufFrames_) * 1000000ULL / 32000ULL, [this, gen] { dmaDone(gen); });
    }
    return 0;
}

void MainModuleBoard::i2sUninstall(int port) {
    port_[port] = Port{};
    if (port == 0) ++dmaGen_;
}

void MainModuleBoard::dmaDone(unsigned gen) {
    if (gen != dmaGen_ || !running()) return;
    const uint64_t len = static_cast<uint64_t>(bufFrames_) * 1000000ULL / 32000ULL;
    for (Port& p : port_) {
        if (!p.on) continue;
        if (static_cast<int>(p.queue.size()) >= bufCount_ - 1) p.queue.pop_front(); // full: the driver drops the oldest
        DmaBuf b{sched_.now() - len, 0};
        if (p.filling.start == b.start) b.zeroTo = p.filling.zeroTo; // wiped while it was being filled
        p.queue.push_back(b);
    }
    sched_.at(sched_.now() + len, [this, gen] { dmaDone(gen); });
}

void MainModuleBoard::i2sZero(int port) {
    sched_.sync();
    Port& p = port_[port];
    if (!p.on) return;
    for (DmaBuf& b : p.queue) b.zeroTo = bufFrames_; // memset only: finished buffers stay in the queue, now empty
    const uint64_t len = static_cast<uint64_t>(bufFrames_) * 1000000ULL / 32000ULL;
    const uint64_t now = sched_.now();
    const uint64_t start = now - (now - dmaStart_) % len;
    p.filling = {start, static_cast<int>((now - start) * 32 / 1000)};
    sched_.busy(60);
}

void MainModuleBoard::synth(uint64_t start) {
    if (synthBlock_ == start) return;
    synthBlock_ = start;
    const Truck& t = truck();
    const float hp = std::exp(-1.0f / (bp.rfOhm * bp.cfF * 32000.0f)); // 1/(2 pi Rf Cf) = 34 Hz
    const float inPf = bp.knockPf + bp.cablePfPerM * bp.cableM;
    for (int c = 0; c < 4; ++c) {
        const Wheel& w = t.wheels[static_cast<size_t>(wheelIdx[static_cast<size_t>(c)])];
        gBuf_[c].resize(static_cast<size_t>(bufFrames_));
        mvBuf_[c].resize(static_cast<size_t>(bufFrames_));
        vib_[c].block(t, wheelIdx[static_cast<size_t>(c)], gBuf_[c].data(), bufFrames_);
        const float mvPerG = w.knockCut ? 0.0f : bp.knockPcPerG * w.sensitivity / (bp.cfF * 1e12f) * 1000.0f;
        const float noise = w.knockCut ? 0.05f : bp.pickupMv;
        const float diagGain = 33.0f * (1.0f + (w.knockCut ? 0.3f : inPf / (bp.cfF * 1e12f)));
        Afe f = afe_[c];
        Rng rng = rng_;
        const float swing = bp.ampSwingMv, full = bp.adcFullMv;
        const float* g = gBuf_[c].data();
        float* mv = mvBuf_[c].data();
        for (int i = 0; i < bufFrames_; ++i) {
            const float x = -mvPerG * g[i];
            f.y1 = hp * (f.y1 + x - f.x1);
            f.x1 = x;
            float y = std::min(std::max(f.y1, -swing), swing) + noise * rng.gauss();
            if (diagHz_ > 0) {
                const double ph = (static_cast<double>(start) * 1e-6 + i / 32000.0) * static_cast<double>(diagHz_);
                y += (ph - std::floor(ph) < 0.5 ? 0.5f : -0.5f) * diagGain;
            }
            mv[i] = std::min(std::max(y, -full), full);
        }
        afe_[c] = f;
        rng_ = rng;
    }
}

size_t MainModuleBoard::i2sRead(int port, int32_t* dst, size_t frames, uint32_t ms) {
    sched_.sync();
    Port& p = port_[port];
    if (!p.on) return 0;
    size_t got = 0;
    const bool flush = ms == 0; // the firmware throws old buffers away before it starts a window
    if (flush) scopeFill_[port] = 0;
    while (got < frames) {
        if (!p.have) {
            const uint64_t limit = sched_.now() + static_cast<uint64_t>(ms) * 1000ULL;
            while (p.queue.empty()) {
                if (!p.on || sched_.now() >= limit) return got;
                const uint64_t len = static_cast<uint64_t>(bufFrames_) * 1000000ULL / 32000ULL;
                const uint64_t next = dmaStart_ + ((sched_.now() - dmaStart_) / len + 1) * len;
                sched_.sleep(std::min(next, limit) - sched_.now() + 5);
            }
            p.cur = p.queue.front();
            p.queue.pop_front();
            p.have = true;
            p.pos = 0;
        }
        const size_t n = std::min(frames - got, static_cast<size_t>(bufFrames_ - p.pos));
        const int l = port * 2, r = l + 1;
        if (p.cur.zeroTo < bufFrames_) synth(p.cur.start);
        for (size_t i = 0; i < n; ++i) {
            const int k = p.pos + static_cast<int>(i);
            const bool wiped = k < p.cur.zeroTo;
            for (int c = l; c <= r; ++c) {
                const float mv = wiped ? 0.0f : mvBuf_[c][static_cast<size_t>(k)];
                const float full = std::min(8388607.0f, mv / bp.adcFullMv * 8388608.0f);
                dst[(got + i) * 2 + static_cast<size_t>(c - l)] = static_cast<int32_t>(full) * 256;
                const int at = scopeFill_[port];
                if (!flush && at % 3 == 0 && at / 3 < 256) {
                    WheelScope& s = filling_[c];
                    s.mv[at / 3] = mv;
                    s.g[at / 3] = p.cur.zeroTo >= bufFrames_ ? NAN : gBuf_[c][static_cast<size_t>(k)];
                    if (at == 0) s.zeroed = 0;
                    s.zeroed += wiped ? 1 : 0;
                }
            }
            if (!flush && ++scopeFill_[port] == 768)
                for (int c = l; c <= r; ++c) { // a whole window: show it
                    std::copy(std::begin(filling_[c].g), std::end(filling_[c].g), scope[c].g);
                    std::copy(std::begin(filling_[c].mv), std::end(filling_[c].mv), scope[c].mv);
                    scope[c].zeroed = filling_[c].zeroed;
                }
            if (port == 0) { ++samples; zeroSamples += wiped ? 1 : 0; }
        }
        got += n;
        p.pos += static_cast<int>(n);
        if (p.pos >= bufFrames_) p.have = false;
    }
    if (port == 1 && scopeFill_[1] >= 768) {
        scopeFill_[0] = scopeFill_[1] = 0;
        ++windows;
        sched_.busy(3500); // four 256-point FFTs and statistics on the ESP32-S3 (assumed, not measured)
    }
    return got;
}

// --- Modem ----------------------------------------------------------------------------------------
void Modem::boot() {
    ++gen_;
    const uint64_t t = sched_.now();
    up_ = true;
    echo_ = true;
    gnssOn_ = false;
    statusAt_ = t + 5000000;
    uartAt_ = t + 7500000 + rng_.next() % 2000000U;
    regAt_ = uartAt_ + 6000000 + rng_.next() % 9000000U;
    fixAt_ = 0;
    in_.clear();
    out_.clear();
    want_ = 0;
}

void Modem::pins(int en, int key, int rst) {
    const uint64_t t = sched_.now();
    if (en_ && !en) { up_ = false; ++gen_; out_.clear(); }
    if (en && !key_ && key) keyAt_ = t;
    if (en && key_ && !key && t - keyAt_ >= 50000 && !up_) boot(); // PWRKEY held 50 ms or longer
    if (en && rst_ && !rst && up_) boot();
    en_ = en;
    key_ = key;
    rst_ = rst;
}

bool Modem::registered() const { return up_ && sched_.now() >= regAt_ && !cov_.lteOff && cov_.rsrpDbm() > -122.0f; }
bool Modem::fix() const { return up_ && gnssOn_ && fixAt_ != 0 && sched_.now() >= fixAt_ && !cov_.gnssOff; }
int Modem::satellites() { return fix() ? 11 + static_cast<int>(rng_.next() % 8U) : 0; }

int Modem::available() const {
    const uint64_t t = sched_.now();
    int n = 0;
    for (const auto& b : out_) {
        if (b.first > t) break;
        ++n;
    }
    return n;
}
int Modem::read() {
    if (out_.empty() || out_.front().first > sched_.now()) return -1;
    const int v = out_.front().second;
    out_.pop_front();
    return v;
}

void Modem::reply(const std::string& s, uint32_t delayUs) {
    std::string flat = "<";
    for (char c : s)
        if (c != '\r') flat += c == '\n' ? ' ' : c;
    talk.emplace_back(sched_.now(), flat);
    if (talk.size() > 60) talk.pop_front();
    outAt_ = std::max(outAt_, sched_.now() + delayUs);
    for (char c : s) {
        out_.emplace_back(outAt_, static_cast<uint8_t>(c));
        outAt_ += 87; // 115200 baud
    }
}

void Modem::write(const uint8_t* p, size_t n) {
    if (!up_ || sched_.now() < uartAt_) return;
    for (size_t i = 0; i < n; ++i) {
        const char c = static_cast<char>(p[i]);
        if (want_ > 0 && body_.empty() && c == '\n' && in_.empty() && skipLf_) { // end of the AT+HTTPDATA line itself
            skipLf_ = false;
            continue;
        }
        if (want_ > 0) {
            body_.push_back(c);
            if (--want_ == 0) reply("\r\nOK\r\n", 20000);
            continue;
        }
        if (c == '\r') {
            if (echo_ && !in_.empty()) reply(in_ + "\r", 500);
            const std::string cmd = in_;
            in_.clear();
            if (!cmd.empty()) line(cmd);
        } else if (c != '\n') {
            in_.push_back(c);
        }
    }
}

void Modem::line(const std::string& cmd) {
    talk.emplace_back(sched_.now(), ">" + cmd);
    const auto starts = [&](const char* s) { return cmd.rfind(s, 0) == 0; };
    char b[256];
    const std::time_t utc = static_cast<std::time_t>(cov_.utc());
    std::tm tm{};
    gmtime_r(&utc, &tm);
    if (cmd == "ATE0") {
        echo_ = false;
        reply("\r\nOK\r\n", 3000);
    } else if (cmd == "AT+CPIN?") {
        reply("\r\n+CPIN: READY\r\n\r\nOK\r\n", 15000);
    } else if (cmd == "AT+CGNSSPWR=1") {
        gnssOn_ = true;
        fixAt_ = sched_.now() + 24000000 + rng_.next() % 16000000U; // cold start under open sky
        reply("\r\nOK\r\n", 40000);
    } else if (cmd == "AT+CEREG?") {
        reply(registered() ? "\r\n+CEREG: 0,1\r\n\r\nOK\r\n" : "\r\n+CEREG: 0,2\r\n\r\nOK\r\n", 8000);
    } else if (cmd == "AT+CSQ") {
        const float rsrp = cov_.rsrpDbm();
        const int csq = cov_.lteOff || rsrp < -124.0f || sched_.now() < regAt_ ? 99 : std::clamp(static_cast<int>((rsrp + 27.0f + 113.0f) / 2.0f), 0, 31);
        std::snprintf(b, sizeof(b), "\r\n+CSQ: %d,99\r\n\r\nOK\r\n", csq);
        reply(b, 8000);
    } else if (cmd == "AT+CCLK?") {
        if (registered()) std::strftime(b, sizeof(b), "\r\n+CCLK: \"%y/%m/%d,%H:%M:%S+00\"\r\n\r\nOK\r\n", &tm);
        else std::snprintf(b, sizeof(b), "\r\n+CCLK: \"70/01/01,00:00:12+00\"\r\n\r\nOK\r\n");
        reply(b, 8000);
    } else if (cmd == "AT+CGNSSINFO") {
        if (!fix()) {
            reply("\r\n+CGNSSINFO: ,,,,,,,,,,,,,,,\r\n\r\nOK\r\n", 12000);
            return;
        }
        double lat = 0, lon = 0;
        cov_.position(lat, lon);
        lat += 2.2e-5 * static_cast<double>(rng_.gauss()); // about 2.5 m
        lon += 3.4e-5 * static_cast<double>(rng_.gauss());
        const float kmh = std::max(0.0f, cov_.kmh() + 0.25f * rng_.gauss());
        const int sv = satellites();
        std::snprintf(b, sizeof(b), "\r\n+CGNSSINFO: 3,%02d,%02d,%02d,%02d%07.4f,N,%03d%07.4f,E,%02d%02d%02d,%02d%02d%02d.0,312.4,%.1f,,1.4,0.9,1.1\r\n\r\nOK\r\n",
                      sv / 2, sv / 4, sv - sv / 2 - sv / 4, static_cast<int>(lat), (lat - std::floor(lat)) * 60.0, static_cast<int>(lon),
                      (lon - std::floor(lon)) * 60.0, tm.tm_mday, tm.tm_mon + 1, tm.tm_year % 100, tm.tm_hour, tm.tm_min, tm.tm_sec,
                      static_cast<double>(kmh / 1.852f));
        reply(b, 12000);
    } else if (starts("AT+HTTPINIT")) {
        userData_.clear();
        body_.clear();
        response_.clear();
        reply("\r\nOK\r\n", 30000);
    } else if (starts("AT+HTTPPARA=\"USERDATA\"")) {
        const size_t k = cmd.find("X-Device-Key: ");
        if (k != std::string::npos) userData_ = cmd.substr(k + 14, cmd.rfind('"') - k - 14);
        reply("\r\nOK\r\n", 6000);
    } else if (starts("AT+HTTPDATA=")) {
        want_ = static_cast<size_t>(std::atoi(cmd.c_str() + 12));
        skipLf_ = true;
        body_.clear();
        reply("\r\nDOWNLOAD\r\n", 15000);
    } else if (starts("AT+HTTPACTION=")) {
        reply("\r\nOK\r\n", 10000);
        const bool net = registered();
        const float q = std::clamp((cov_.rsrpDbm() + 122.0f) / 30.0f, 0.0f, 1.0f);
        const float delayS = net ? 0.45f + 0.5f * rng_.expo() + (1.0f - q) * 2.0f * rng_.expo() : 9.0f; // TLS set-up and one round trip on Cat 1
        txUntil_ = sched_.now() + static_cast<uint64_t>(delayS * 1e6f);
        const bool lost = !net || rng_.uni() > 0.25f + q * 6.0f;
        const unsigned gen = gen_;
        sched_.after(static_cast<uint64_t>(delayS * 1e6f), [this, gen, lost] {
            if (gen != gen_ || !up_) return;
            HttpReply r;
            if (!lost && registered()) r = cov_.post(body_, userData_);
            ++posts;
            if (r.status != 200) ++failures;
            response_ = r.body;
            reply("\r\n+HTTPACTION: 1," + std::to_string(r.status ? r.status : 706) + "," + std::to_string(r.body.size()) + "\r\n", 1000);
        });
    } else if (starts("AT+HTTPREAD=")) {
        int off = 0, len = 0;
        std::sscanf(cmd.c_str(), "AT+HTTPREAD=%d,%d", &off, &len);
        const std::string part = off < static_cast<int>(response_.size()) ? response_.substr(static_cast<size_t>(off), static_cast<size_t>(len)) : "";
        reply("\r\nOK\r\n\r\n", 5000);
        if (!part.empty()) reply("+HTTPREAD: DATA," + std::to_string(part.size()) + "\r\n" + part + "\r\n", 4000);
        reply("+HTTPREAD: 0\r\n", 1000);
    } else if (cmd == "AT+CPOF") {
        reply("\r\nOK\r\n", 5000);
        const unsigned gen = gen_;
        sched_.after(1500000, [this, gen] { if (gen == gen_) { up_ = false; ++gen_; } });
    } else {
        reply("\r\nOK\r\n", 6000); // CNMP, CGDCONT, CSSLCFG, CCERTLIST, HTTPPARA, HTTPTERM: accepted
    }
}

// --- Cab ------------------------------------------------------------------------------------------
CabBoard::CabBoard(Sched& s, Radio& r, Coverage& c, std::string n, std::string image, uint32_t id, uint64_t seed)
    : Device(s, r, std::move(n), std::move(image), id, seed), fb(kW * kH, 0), modem(s, c, seed + 5) {}

void CabBoard::onBoot() {
    std::fill(fb.begin(), fb.end(), uint16_t(0));
    ++frameSeq;
    displayOn = buzzer = false;
    backlight = 0;
    half_ = -1;
    modem.pins(0, 0, 0);
}

void CabBoard::onPowerOff() { // the panel goes dark at once and forgets its picture
    std::fill(fb.begin(), fb.end(), uint16_t(0));
    ++frameSeq;
    if (buzzer) buzzerOnUs += sched_.now() - buzzerSince_;
    displayOn = buzzer = false;
    backlight = 0;
}

float CabBoard::vbus() const {
    if (!plugged) return 0;
    float amps = 0.12f + 0.16f * backlight + (modem.powered() ? 0.10f : 0.0f) + (modem.transmitting() ? 0.75f : 0.0f) + (buzzer ? 0.03f : 0.0f);
    return adapterV - amps * cableOhm;
}

int CabBoard::gpioRead(int pin) {
    if (pin == 7) return modem.statusLow() ? 0 : 1;
    if (pin == 38) return (enc_ >> 1) & 1;
    if (pin == 39) return enc_ & 1;
    if (pin == 40 || pin == 41) return down_[pin] || held_[pin - 40] ? 0 : 1;
    return 1;
}

void CabBoard::gpioWrite(int pin, int v) {
    if (pin == 6 || pin == 15 || pin == 16) modem.pins(pinOut_[6], pinOut_[15], pinOut_[16]);
    if (pin == 5 && buzzer != (v != 0)) {
        buzzer = v != 0;
        if (buzzer) buzzerSince_ = sched_.now();
        else buzzerOnUs += sched_.now() - buzzerSince_;
    }
}

uint32_t CabBoard::adcMilliVolts(int pin) {
    return pin == 4 ? static_cast<uint32_t>(std::max(0.0f, vbus() * 500.0f + 2.0f * rng_.gauss())) : 0U;
}

void CabBoard::ledcWrite(int pin, uint32_t, float duty) {
    if (pin == 21) backlight = duty;
}

void CabBoard::spiTransfer(const uint8_t* tx, uint8_t* rx, size_t n) { // ST7796S, 16 bits per pixel, landscape
    if (rx) std::fill(rx, rx + n, uint8_t(0));
    if (pinOut_[14] == 0) {
        cmd_ = tx[n - 1];
        args_.clear();
        half_ = -1;
        if (cmd_ == 0x29) displayOn = true;
        if (cmd_ == 0x28 || cmd_ == 0x01) displayOn = false;
        if (cmd_ == 0x2C) { cx_ = x0_; cy_ = y0_; ++frameSeq; }
        return;
    }
    if (cmd_ == 0x2A || cmd_ == 0x2B) {
        args_.insert(args_.end(), tx, tx + n);
        if (args_.size() >= 4) {
            const int a = args_[0] << 8 | args_[1], b = args_[2] << 8 | args_[3];
            if (cmd_ == 0x2A) { x0_ = a; x1_ = b; } else { y0_ = a; y1_ = b; }
        }
    } else if (cmd_ == 0x2C) {
        for (size_t i = 0; i < n; ++i) {
            if (half_ < 0) { half_ = tx[i]; continue; }
            if (cx_ < kW && cy_ < kH) fb[static_cast<size_t>(cy_ * kW + cx_)] = static_cast<uint16_t>(half_ << 8 | tx[i]);
            half_ = -1;
            if (++cx_ > x1_) { cx_ = x0_; if (++cy_ > y1_) cy_ = y0_; }
        }
    }
}

void CabBoard::knob(int clicks) { // EC11: two quadrature steps per click, about 4 ms apart
    static constexpr int seq[4] = {0, 2, 3, 1}; // turning right: 00 10 11 01
    encAt_ = std::max(encAt_, sched_.global());
    for (int i = 0; i < std::abs(clicks) * 2; ++i) {
        encAt_ += 4000;
        const int dir = clicks > 0 ? 1 : 3;
        sched_.at(encAt_, [this, dir] {
            int k = 0;
            while (seq[k] != enc_) ++k;
            const int next = seq[(k + dir) & 3];
            const int changed = (next ^ enc_) & 2 ? 38 : 39;
            enc_ = next;
            if (isr_[changed]) isr_[changed]();
        });
    }
}

void CabBoard::hold(int pin, bool down) {
    bool& h = held_[pin - 40];
    if (h && !down) { // a tap quicker than one look at the pin is still a tap: a real finger stays about 80 ms
        const uint64_t until = heldAt_[pin - 40] + 80000, now = sched_.global();
        if (now < until) press(pin, static_cast<uint32_t>((until - now) / 1000 + 1));
    }
    if (!h && down) heldAt_[pin - 40] = sched_.global();
    h = down;
}

void CabBoard::press(int pin, uint32_t ms) {
    ++down_[pin];
    sched_.after(static_cast<uint64_t>(ms) * 1000ULL, [this, pin] { --down_[pin]; });
}
