#include "Ads1118Driver.h"

#include <Arduino.h>
#include <SPI.h>
#include "driver/gpio.h"

#include "TypeKThermocouple.h"
#include "board_pins_v2.h"

namespace techbit {

namespace {

// SPI Mode 1 (CPOL = 0, CPHA = 1), conservative 1 MHz clock for low EMI near thermocouples
static constexpr uint32_t kAdsSpiFreqHz = 1000000UL;

// ADS1118 Config Register bits (TI SBAS457F Table 5):
//   Bit 15    : SS = 1 (Start single conversion)
//   Bits 14-12: MUX: 000 = AIN0-AIN1, 011 = AIN2-AIN3
//   Bits 11-9 : PGA: 101 = +/-0.256 V FSR (7.8125 uV/LSB)
//   Bit 8     : MODE = 1 (Single-shot power-down mode)
//   Bits 7-5  : DR = 100 (128 SPS -> ~7.8 ms conversion time)
//   Bit 4     : TS_MODE (0 = ADC, 1 = Internal Temperature Sensor)
//   Bit 3     : PULL_UP_EN = 1 (Enable internal pull-up on DOUT/DRDY)
//   Bits 2-1  : NOP = 01 (Valid data, update config register)
//   Bit 0     : Reserved = 1
static constexpr uint16_t kCfgCommon     = 0x818BU; // SS=1, MODE=1, DR=128SPS, PULLUP=1, NOP=01, RES=1
static constexpr uint16_t kCfgPga0256    = (0x05U << 9);
static constexpr uint16_t kCfgMuxAin01   = (0x00U << 12);
static constexpr uint16_t kCfgMuxAin23   = (0x03U << 12);
static constexpr uint16_t kCfgTempSensor = (0x01U << 4);

static constexpr uint16_t kCfgDiff01     = kCfgCommon | kCfgPga0256 | kCfgMuxAin01;
static constexpr uint16_t kCfgDiff23     = kCfgCommon | kCfgPga0256 | kCfgMuxAin23;
static constexpr uint16_t kCfgCjcTemp    = kCfgCommon | kCfgTempSensor;

static constexpr uint32_t kConvWaitMs    = 10U; // 128 SPS = 7.8 ms + 2.2 ms margin

} // namespace

Ads1118Driver::Ads1118Driver() : spi_(nullptr), ready_(false) {}

Ads1118Driver::~Ads1118Driver() {
    end();
    delete spi_;
    spi_ = nullptr;
}

bool Ads1118Driver::begin() {
    pinMode(pins_v2::PIN_SPI_CS_L, OUTPUT);
    pinMode(pins_v2::PIN_SPI_CS_R, OUTPUT);
    digitalWrite(pins_v2::PIN_SPI_CS_L, HIGH);
    digitalWrite(pins_v2::PIN_SPI_CS_R, HIGH);

    if (!spi_) {
        spi_ = new SPIClass(FSPI);
    }
    if (!spi_) return false;

    spi_->begin(pins_v2::PIN_SPI_SCK, pins_v2::PIN_SPI_MISO, pins_v2::PIN_SPI_MOSI, -1);

    // Minimum GPIO drive strength per spec Section 19 to minimize SPI EMI into thermocouple lines
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_SPI_SCK), GPIO_DRIVE_CAP_0);
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_SPI_MOSI), GPIO_DRIVE_CAP_0);
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_SPI_CS_L), GPIO_DRIVE_CAP_0);
    gpio_set_drive_capability(static_cast<gpio_num_t>(pins_v2::PIN_SPI_CS_R), GPIO_DRIVE_CAP_0);

    ready_ = true;
    return true;
}

void Ads1118Driver::end() {
    if (ready_ && spi_) {
        spi_->end();
    }
    digitalWrite(pins_v2::PIN_SPI_CS_L, HIGH);
    digitalWrite(pins_v2::PIN_SPI_CS_R, HIGH);
    ready_ = false;
}

uint16_t Ads1118Driver::transfer16(int csPin, uint16_t txWord) {
    // 32-bit ADS1118 transaction: first 16 bits read conversion & write config;
    // second 16 bits echo back config register (useful for chip presence check).
    const SPISettings settings(kAdsSpiFreqHz, MSBFIRST, SPI_MODE1);
    spi_->beginTransaction(settings);
    digitalWrite(csPin, LOW);
    delayMicroseconds(2);
    const uint16_t rxData = spi_->transfer16(txWord);
    (void)spi_->transfer16(txWord);
    delayMicroseconds(2);
    digitalWrite(csPin, HIGH);
    spi_->endTransaction();
    return rxData;
}

bool Ads1118Driver::readSingleShot(int csPin, uint16_t configWord, uint16_t& outRaw) {
    if (!ready_ || !spi_) return false;

    // 1. Trigger single-shot conversion
    (void)transfer16(csPin, configWord);

    // 2. Wait for 128 SPS conversion completion (~7.8 ms)
    delay(kConvWaitMs);

    // 3. Read conversion result with SS=0 (do not start an unwanted extra conversion)
    const uint16_t readOnlyCfg = static_cast<uint16_t>(configWord & 0x7FFFU);
    const SPISettings settings(kAdsSpiFreqHz, MSBFIRST, SPI_MODE1);
    spi_->beginTransaction(settings);
    digitalWrite(csPin, LOW);
    delayMicroseconds(2);
    outRaw = spi_->transfer16(readOnlyCfg);
    const uint16_t cfgEcho = spi_->transfer16(readOnlyCfg);
    delayMicroseconds(2);
    digitalWrite(csPin, HIGH);
    spi_->endTransaction();

    // ADS1118 echoes config bits [14:1] back (bit 15 is 0, bit 0 is 1).
    // If chip is absent/unpowered, MISO reads all-0x0000 or all-0xFFFF.
    if (cfgEcho == 0x0000U || cfgEcho == 0xFFFFU) {
        return false;
    }
    return true;
}

bool Ads1118Driver::readAllWheels(FourWheelTempsV2& out) {
    out = FourWheelTempsV2{};
    for (int i = 0; i < 4; ++i) {
        out.tempC[i]       = 25.0f;
        out.openCircuit[i] = true;
    }
    if (!ready_) return false;

    // --- Left chip U106 (CS_L): AIN0/1 = 2L (idx 2), AIN2/3 = 1L (idx 0) ---
    uint16_t rawCjcL = 0, raw2L = 0, raw1L = 0;
    const bool okCjcL = readSingleShot(pins_v2::PIN_SPI_CS_L, kCfgCjcTemp, rawCjcL);
    if (okCjcL) {
        out.cjcLeftC   = sensors::ads1118InternalTempC(rawCjcL);
        out.chipLeftOk = (out.cjcLeftC > -50.0f && out.cjcLeftC < 135.0f);
    }
    if (out.chipLeftOk) {
        if (readSingleShot(pins_v2::PIN_SPI_CS_L, kCfgDiff01, raw2L)) {
            out.tempC[2] = sensors::computeTypeKTemperatureC(
                static_cast<int16_t>(raw2L), out.cjcLeftC, out.openCircuit[2]);
        }
        if (readSingleShot(pins_v2::PIN_SPI_CS_L, kCfgDiff23, raw1L)) {
            out.tempC[0] = sensors::computeTypeKTemperatureC(
                static_cast<int16_t>(raw1L), out.cjcLeftC, out.openCircuit[0]);
        }
    }

    // --- Right chip U108 (CS_R): AIN0/1 = 1R (idx 1), AIN2/3 = 2R (idx 3) ---
    uint16_t rawCjcR = 0, raw1R = 0, raw2R = 0;
    const bool okCjcR = readSingleShot(pins_v2::PIN_SPI_CS_R, kCfgCjcTemp, rawCjcR);
    if (okCjcR) {
        out.cjcRightC   = sensors::ads1118InternalTempC(rawCjcR);
        out.chipRightOk = (out.cjcRightC > -50.0f && out.cjcRightC < 135.0f);
    }
    if (out.chipRightOk) {
        if (readSingleShot(pins_v2::PIN_SPI_CS_R, kCfgDiff01, raw1R)) {
            out.tempC[1] = sensors::computeTypeKTemperatureC(
                static_cast<int16_t>(raw1R), out.cjcRightC, out.openCircuit[1]);
        }
        if (readSingleShot(pins_v2::PIN_SPI_CS_R, kCfgDiff23, raw2R)) {
            out.tempC[3] = sensors::computeTypeKTemperatureC(
                static_cast<int16_t>(raw2R), out.cjcRightC, out.openCircuit[3]);
        }
    }

    return out.chipLeftOk || out.chipRightOk;
}

} // namespace techbit
