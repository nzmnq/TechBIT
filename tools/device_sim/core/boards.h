// The two boards of hardware/v2: main_module_v2 (four wheels) and cab_screen_v2 (screen, LTE modem).
#pragma once

#include <array>
#include <functional>
#include <string>

#include "device.h"

// 24 V rail of the vehicle as a function of time and engine state
struct Battery {
    float volts = 25.3f;
    float sagV = 0; // extra drop from a bad contact, set by the user
    bool cut = false;
};

struct BoardParams { // from hardware/v2/scripts/gen_main_module_v2.py and gen_axle_node_v2.py
    float r57 = 100e3f, r58 = 6.8e3f;          // VIN_SENSE divider
    float r54 = 1e6f, r55 = 27e3f, vTlv = 0.4f; // PFAIL comparator
    float cInF = 200e-6f, dropV = 0.5f;        // C40 + C42 behind F1 and D1 (SS310)
    float cfF = 470e-12f, rfOhm = 10e6f;       // charge amplifier: Cf, Rf
    float ampSwingMv = 2400, adcFullMv = 1500; // MCP6022 around VREF 2.5 V; PCM1808 3.0 Vpp
    float knockPcPerG = 30.0f, knockPf = 1150.0f; // wideband knock sensor: about 26 mV/g into 1150 pF
    float cablePfPerM = 100.0f, cableM = 3.0f;
    float loadW = 0.95f, loadPfailW = 0.30f;   // module power, radio and I2S running / stopped
    float tcFilterOhm = 2000.0f, adsInputOhm = 710e3f, tcWireOhm = 12.0f;
    float selfHeatC = 9.0f, buckSideC = 1.5f;  // board above ambient; left ADS1118 sits nearer the converter
    float pickupMv = 0.35f;                    // noise the sensor cable picks up on a truck
};

struct WheelScope { // what the last vibration window looked like, for the signal view
    float g[256] = {}, mv[256] = {}; // true bolt acceleration and what the firmware read, 10.67 kHz
    int zeroed = 0;                  // samples of the window the driver had wiped
    float tcUv = 0, pinUv = 0;       // thermocouple voltage and voltage at the ADC pins
    int adcCode = 0;
};

class MainModuleBoard : public Device {
public:
    // wheelBase: index of this module's first wheel in Truck::wheels; map gives 1L 1R 2L 2R
    MainModuleBoard(Sched& s, Radio& r, const Truck& t, Battery& bat, std::string name, std::string image, uint32_t id, uint64_t seed,
                    std::array<int, 4> wheels);

    void setSupply(Battery& b) { bat_ = &b; }
    void supplyStep();      // called every 20 ms, and every 0.5 ms while the input capacitors discharge
    float vin() const { return vin_; }
    bool connected = true;  // plugged into the vehicle
    BoardParams bp;
    std::array<int, 4> wheelIdx;
    WheelScope scope[4];
    std::function<const Truck&()> source; // other truck for a foreign module
    uint64_t windows = 0, zeroSamples = 0, samples = 0;

    void onBoot() override;
    int gpioRead(int pin) override;
    uint32_t adcMilliVolts(int pin) override;
    void ledcWrite(int pin, uint32_t hz, float duty) override;
    void spiTransfer(const uint8_t* tx, uint8_t* rx, size_t n) override;
    void gpioWrite(int pin, int v) override;
    int i2sInstall(int port, int bufCount, int bufFrames, int rate, bool master) override;
    void i2sUninstall(int port) override;
    size_t i2sRead(int port, int32_t* dst, size_t frames, uint32_t ms) override;
    void i2sZero(int port) override;

private:
    struct Ads {
        uint16_t config = 0x058B, result = 0;
        uint64_t doneAt = 0;
        bool pending = false;
        int word = 0;
        float cjcErr = 0;
        uint16_t rx = 0;
    };
    struct DmaBuf { uint64_t start; int zeroTo; }; // frames before zeroTo were wiped after they had been filled
    struct Port { bool on = false; std::deque<DmaBuf> queue; DmaBuf cur{}, filling{~0ULL, 0}; int pos = 0; bool have = false; };

    uint16_t convert(Ads& a, int chip);
    void synth(uint64_t block);
    void dmaDone(unsigned gen);
    const Truck& truck() const { return source ? source() : truck_; }

    const Truck& truck_;
    Battery* bat_;
    float vin_ = 0;
    bool stepping_ = false;
    Ads ads_[2];
    Port port_[2];
    unsigned dmaGen_ = 0;
    uint64_t dmaStart_ = 0;
    int bufFrames_ = 256, bufCount_ = 4;
    float diagHz_ = 0;
    WheelVibration vib_[4];
    struct Afe { float x1 = 0, y1 = 0; } afe_[4];
    std::vector<float> gBuf_[4], mvBuf_[4]; // current synthesised block, 32 kHz
    uint64_t synthBlock_ = ~0ULL;
    int scopeFill_[2] = {0, 0}; // frames of the window the firmware is reading now
    WheelScope filling_[4];
};

struct HttpReply { int status = 0; std::string body; };

struct Coverage { // LTE and satellites along the road
    bool lteOff = false, gnssOff = false;
    std::function<float()> rsrpDbm;
    std::function<void(double& lat, double& lon)> position;
    std::function<float()> kmh;
    std::function<double()> utc;
    std::function<HttpReply(const std::string& body, const std::string& deviceKey)> post;
};

class Modem { // SIMCom A7670E-FASE as the AT interpreter the firmware talks to
public:
    Modem(Sched& s, Coverage& c, uint64_t seed) : sched_(s), cov_(c), rng_(seed) {}
    void pins(int pwrEn, int pwrKey, int reset);
    bool statusLow() const { return up_ && sched_.now() >= statusAt_; }
    void write(const uint8_t* p, size_t n);
    int available() const;
    int read();
    bool powered() const { return up_; }
    bool registered() const;
    bool transmitting() const { return sched_.now() < txUntil_; }
    bool fix() const;
    int satellites();
    uint64_t posts = 0, failures = 0;
    std::deque<std::pair<uint64_t, std::string>> talk; // last AT lines, '>' from the firmware, '<' from the modem

private:
    void boot();
    void line(const std::string& cmd);
    void reply(const std::string& s, uint32_t delayUs);
    Sched& sched_;
    Coverage& cov_;
    Rng rng_;
    int en_ = 0, key_ = 0, rst_ = 0;
    uint64_t keyAt_ = 0;
    bool up_ = false, echo_ = true, skipLf_ = false;
    uint64_t statusAt_ = 0, uartAt_ = 0, regAt_ = 0, fixAt_ = 0, txUntil_ = 0;
    bool gnssOn_ = false;
    std::string in_, userData_, body_, response_;
    size_t want_ = 0;
    std::deque<std::pair<uint64_t, uint8_t>> out_;
    uint64_t outAt_ = 0;
    unsigned gen_ = 0;
};

class CabBoard : public Device {
public:
    CabBoard(Sched& s, Radio& r, Coverage& c, std::string name, std::string image, uint32_t id, uint64_t seed);

    static constexpr int kW = 480, kH = 320;
    std::vector<uint16_t> fb; // what the ST7796 panel shows, RGB565
    bool displayOn = false;
    float backlight = 0;
    bool buzzer = false;
    uint64_t buzzerOnUs = 0;
    uint32_t frameSeq = 0;
    Modem modem;
    float cableOhm = 0.18f, adapterV = 5.1f; // cigarette-lighter adapter and its USB-C cable
    bool plugged = true;
    float vbus() const;

    void knob(int clicks);
    void press(int pin, uint32_t ms); // 40 = knob, 41 = side button
    void hold(int pin, bool down);    // a finger on it for as long as the person likes
    bool touched() const { return held_[0] || held_[1]; }
    void pressKnob(uint32_t ms) { press(40, ms); }
    void pressButton(uint32_t ms) { press(41, ms); }

    void onBoot() override;
    void onPowerOff() override;
    int gpioRead(int pin) override;
    void gpioWrite(int pin, int v) override;
    uint32_t adcMilliVolts(int pin) override;
    void ledcWrite(int pin, uint32_t hz, float duty) override;
    void spiTransfer(const uint8_t* tx, uint8_t* rx, size_t n) override;
    void uartWrite(const uint8_t* p, size_t n) override { modem.write(p, n); }
    int uartAvailable() override { return modem.available(); }
    int uartRead() override { return modem.read(); }

private:
    int enc_ = 3; // A<<1 | B, contacts open at rest
    int down_[64] = {};
    bool held_[2] = {}; // knob, side button
    uint64_t heldAt_[2] = {};
    uint8_t cmd_ = 0;
    std::vector<uint8_t> args_;
    int x0_ = 0, x1_ = 0, y0_ = 0, y1_ = 0, cx_ = 0, cy_ = 0, half_ = -1;
    uint64_t encAt_ = 0, buzzerSince_ = 0;
};
