// Contract between the simulator core and one device's firmware image.
//
// Each device (tractor module, trailer module, cab screen) is the unmodified firmware compiled into
// its own shared library together with shim.cpp. Everything the firmware asks of the hardware goes
// through SimHost; the core answers from the circuit, sensor, radio and modem models.
#pragma once

#include <cstddef>
#include <cstdint>

enum SimBleEvent {
    SIM_BLE_PARAMS_SET = 0,
    SIM_BLE_DATA_SET,
    SIM_BLE_ADV_STARTED,
    SIM_BLE_ADV_STOPPED,
    SIM_BLE_SCAN_SET,
    SIM_BLE_REPORT
};

struct SimHost {
    void* ctx;

    // Time and tasks. All tasks of all devices take turns on one virtual clock.
    uint64_t (*nowUs)(void*);
    void (*sleepUs)(void*, uint64_t us);  // throws SimTaskKilled when the device loses power
    void (*busyUs)(void*, uint32_t us);   // CPU or bus time: advances this task's own clock
    void (*taskCreate)(void*, const char* name, void (*fn)(void*), void* arg, int priority);
    void (*restart)(void*);

    // Serial 0 = USB console, 1 = UART1 (modem)
    void (*serialWrite)(void*, int port, const uint8_t* data, size_t len);
    int (*serialAvailable)(void*, int port);
    int (*serialRead)(void*, int port);

    void (*gpioMode)(void*, int pin, int mode);
    void (*gpioWrite)(void*, int pin, int level);
    int (*gpioRead)(void*, int pin);
    uint32_t (*adcMilliVolts)(void*, int pin);
    void (*isrAttach)(void*, int pin, void (*fn)());
    void (*ledcWrite)(void*, int pin, uint32_t freqHz, float duty01);

    void (*spiTransfer)(void*, const uint8_t* tx, uint8_t* rx, size_t len, uint32_t clockHz);

    int (*i2sInstall)(void*, int port, int bufCount, int bufFrames, int sampleRate, bool master);
    void (*i2sUninstall)(void*, int port);
    size_t (*i2sRead)(void*, int port, int32_t* dst, size_t frames, uint32_t timeoutMs);
    void (*i2sZero)(void*, int port);

    void (*mac)(void*, uint8_t out[6]);

    // Preferences (flash), survives power loss
    int (*nvsGet)(void*, const char* key, void* out, size_t cap); // returns stored length or -1
    void (*nvsSet)(void*, const char* key, const void* data, size_t len);
    void (*nvsDel)(void*, const char* key);
    void (*nvsClear)(void*, const char* prefix);

    // Files. vol 0 = microSD, 1 = LittleFS in flash
    bool (*fsMount)(void*, int vol);
    void (*fsUnmount)(void*, int vol);
    bool (*fsExists)(void*, int vol, const char* path);
    bool (*fsMkdir)(void*, int vol, const char* path);
    bool (*fsRemove)(void*, int vol, const char* path);
    int (*fsOpen)(void*, int vol, const char* path, const char* mode); // handle or -1
    size_t (*fsRead)(void*, int handle, void* dst, size_t len);
    size_t (*fsWrite)(void*, int handle, const void* src, size_t len);
    bool (*fsSeek)(void*, int handle, size_t pos);
    size_t (*fsSize)(void*, int handle);
    size_t (*fsPos)(void*, int handle);
    void (*fsClose)(void*, int handle);
    uint64_t (*fsUsed)(void*, int vol);

    // Bluetooth LE extended advertising on the Coded PHY
    void (*bleAdvParams)(void*, uint32_t intervalMinUs, uint32_t intervalMaxUs, int txDbm);
    void (*bleAdvData)(void*, const uint8_t* data, size_t len);
    void (*bleAdvStart)(void*, int maxEvents, int durationMs);
    void (*bleAdvStop)(void*);
    void (*bleScanParams)(void*, uint32_t intervalUs, uint32_t windowUs);
    void (*bleScan)(void*, bool on);
};

struct SimFirmware {
    void (*setup)();
    void (*loop)();
    void (*bleEvent)(int event, const uint8_t* data, int len, int rssi);
    size_t (*probe)(char* json, size_t cap); // reads the firmware's own variables, changes nothing
};

struct SimTaskKilled {};

extern "C" const SimFirmware* sim_firmware(const SimHost* host);
