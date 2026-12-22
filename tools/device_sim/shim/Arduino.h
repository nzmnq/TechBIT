// Arduino-ESP32 2.0.x surface used by the TechBIT firmware, backed by SimHost.
#pragma once

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#include "sim_abi.h"

extern const SimHost* g_sim;

#define HIGH 1
#define LOW 0
#define INPUT 0x01
#define OUTPUT 0x03
#define INPUT_PULLUP 0x05
#define INPUT_PULLDOWN 0x09
#define CHANGE 0x03
#define SERIAL_8N1 0x800001c
#define IRAM_ATTR
#define DRAM_ATTR
#define F(x) x

inline uint32_t millis() { return static_cast<uint32_t>(g_sim->nowUs(g_sim->ctx) / 1000ULL); }
inline uint32_t micros() { return static_cast<uint32_t>(g_sim->nowUs(g_sim->ctx)); }
inline void delay(uint32_t ms) { g_sim->sleepUs(g_sim->ctx, static_cast<uint64_t>(ms) * 1000ULL); }
inline void delayMicroseconds(uint32_t us) { g_sim->busyUs(g_sim->ctx, us); }
inline void yield() { g_sim->sleepUs(g_sim->ctx, 0); }

inline void pinMode(int pin, int mode) { g_sim->gpioMode(g_sim->ctx, pin, mode); }
inline void digitalWrite(int pin, int level) { g_sim->gpioWrite(g_sim->ctx, pin, level ? 1 : 0); }
inline int digitalRead(int pin) { return g_sim->gpioRead(g_sim->ctx, pin); }
inline void analogReadResolution(int) {}
inline uint32_t analogReadMilliVolts(int pin) { return g_sim->adcMilliVolts(g_sim->ctx, pin); }
inline int digitalPinToInterrupt(int pin) { return pin; }
inline void attachInterrupt(int pin, void (*fn)(), int) { g_sim->isrAttach(g_sim->ctx, pin, fn); }
inline void noInterrupts() {}
inline void interrupts() {}

class String {
public:
    String(const char* s = "") : s_(s ? s : "") {}
    String(const std::string& s) : s_(s) {}
    const char* c_str() const { return s_.c_str(); }
    size_t length() const { return s_.size(); }
    bool operator==(const char* o) const { return s_ == o; }

private:
    std::string s_;
};

class HardwareSerial {
public:
    explicit HardwareSerial(int port) : port_(port) {}
    void begin(unsigned long, uint32_t = SERIAL_8N1, int = -1, int = -1) {}
    void setTxBufferSize(size_t) {}
    void setRxBufferSize(size_t) {}
    int available() { return g_sim->serialAvailable(g_sim->ctx, port_); }
    int read() { return g_sim->serialRead(g_sim->ctx, port_); }
    size_t readBytes(uint8_t* dst, size_t len) {
        size_t n = 0;
        while (n < len && available() > 0) dst[n++] = static_cast<uint8_t>(read());
        return n;
    }
    size_t write(const uint8_t* data, size_t len) {
        g_sim->serialWrite(g_sim->ctx, port_, data, len);
        return len;
    }
    size_t print(const char* s) { return write(reinterpret_cast<const uint8_t*>(s), std::strlen(s)); }
    size_t println(const char* s = "") {
        const std::string line = std::string(s) + "\r\n";
        return write(reinterpret_cast<const uint8_t*>(line.data()), line.size());
    }
    int printf(const char* fmt, ...) __attribute__((format(printf, 2, 3))) {
        static char buf[8192];
        va_list ap;
        va_start(ap, fmt);
        const int n = std::vsnprintf(buf, sizeof(buf), fmt, ap);
        va_end(ap);
        if (n > 0) write(reinterpret_cast<const uint8_t*>(buf), std::min<size_t>(static_cast<size_t>(n), sizeof(buf) - 1));
        return n;
    }

private:
    int port_;
};
extern HardwareSerial Serial;
extern HardwareSerial Serial1;

struct EspClass {
    void restart() { g_sim->restart(g_sim->ctx); }
};
extern EspClass ESP;

typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL (-1)
enum esp_mac_type_t { ESP_MAC_WIFI_STA };
inline esp_err_t esp_read_mac(uint8_t* mac, esp_mac_type_t) {
    g_sim->mac(g_sim->ctx, mac);
    return ESP_OK;
}

// Arduino.h of the ESP32 core pulls in FreeRTOS as well
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
