// One powered board running one firmware image.
#pragma once

#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "radio.h"
#include "vclock.h"
#include "sim_abi.h"
#include "truck.h"

struct Volume { // microSD or LittleFS
    bool present = true;
    std::map<std::string, std::vector<uint8_t>> files;
    std::map<std::string, bool> dirs;
};

class Device {
public:
    Device(Sched& s, Radio& r, std::string name, std::string image, uint32_t id24, uint64_t seed);
    virtual ~Device();
    Device(const Device&) = delete;

    const std::string name;
    const uint32_t id24;
    bool running() const { return fw_ != nullptr; }
    void powerOn();  // loads a fresh copy of the firmware image and starts it
    void powerOff(); // tasks die where they stand; flash and card keep their contents
    std::string probe();
    void setImage(const std::string& path) { image_ = path; } // takes effect at the next power-on

    void type(const std::string& line); // a person types a command into the USB console
    std::function<void(const std::string&)> onConsole;

    std::map<std::string, std::vector<uint8_t>> nvs;
    Volume vol[2];
    int boots = 0;

    // Hardware seen by the firmware; boards override what they have
    virtual void onBoot() {}
    virtual void gpioWrite(int, int) {}
    virtual int gpioRead(int) { return 1; }
    virtual uint32_t adcMilliVolts(int) { return 0; }
    virtual void ledcWrite(int, uint32_t, float) {}
    virtual void spiTransfer(const uint8_t*, uint8_t* rx, size_t n) { if (rx) std::fill(rx, rx + n, uint8_t(0xFF)); }
    virtual int i2sInstall(int, int, int, int, bool) { return -1; }
    virtual void i2sUninstall(int) {}
    virtual size_t i2sRead(int, int32_t*, size_t, uint32_t) { return 0; }
    virtual void i2sZero(int) {}
    virtual void uartWrite(const uint8_t*, size_t) {}
    virtual int uartAvailable() { return 0; }
    virtual int uartRead() { return -1; }

protected:
    Sched& sched_;
    Radio& radio_;
    Rng rng_;
    int pinOut_[64] = {};
    void (*isr_[64])() = {};
    int radioNode_;

private:
    friend struct HostFns;
    void bleEvent(int ev, const uint8_t* d, int n, int rssi);
    std::string image_;
    SimHost host_{};
    const SimFirmware* fw_ = nullptr;
    void* handle_ = nullptr;
    double clock_ = 1.0;     // how long this board's microsecond really is
    uint64_t bootEpoch_ = 0; // power-on time: millis() starts from here
    std::deque<uint8_t> consoleIn_;
    std::string consoleOut_;
    struct Open { int vol; std::string path; size_t pos; bool write, append; };
    std::map<int, Open> open_;
    int nextHandle_ = 1;
    unsigned life_ = 0;
};
