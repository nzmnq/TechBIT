#ifdef ARDUINO

#include "ModemTask.h"

#include <Arduino.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "board_pins_cab_screen_v2.h"
#include "ble_lr_protocol_v2.h"

namespace techbit {
namespace cabhw {

namespace {

static constexpr uint32_t kModemSilenceResetMs = 30000U;  // Spec 9.1: 30 s silent -> reset
static constexpr uint32_t kModemDischargeMs    = 5000U;   // Spec 9.1 & R23: 5 s discharge
static constexpr uint32_t kModemBootWaitMs     = 15000U;  // Wait MODEM_STATUS_N = 0 up to 15 s
static constexpr uint32_t kMaxBackoffMs        = 300000U; // Max retry pause 5 min
static constexpr const char* kCaCertName       = "techbit_ca.pem";

// Convert civil UTC date/time to Unix epoch seconds (Howard Hinnant algorithm)
uint32_t utcDateTimeToEpoch(int y, int m, int d, int hh, int mm, int ss) {
    if (y < 2020 || m < 1 || m > 12 || d < 1 || d > 31) return 0U;
    y -= (m <= 2) ? 1 : 0;
    const int64_t era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = (153U * static_cast<unsigned>(m + (m > 2 ? -3 : 9)) + 2U) / 5U +
                         static_cast<unsigned>(d) - 1U;
    const unsigned doe = yoe * 365U + yoe / 4U - yoe / 100U + doy;
    const int64_t days = era * 146097LL + static_cast<int64_t>(doe) - 719468LL;
    if (days < 0) return 0U;
    return static_cast<uint32_t>(days * 86400LL + hh * 3600LL + mm * 60LL + ss);
}

// Convert NMEA DDMM.MMMM to signed decimal degrees
double nmeaToDeg(double ddmm, char hemi) {
    const int deg = static_cast<int>(ddmm / 100.0);
    const double min = ddmm - static_cast<double>(deg * 100);
    double val = static_cast<double>(deg) + (min / 60.0);
    if (hemi == 'S' || hemi == 'W') val = -val;
    return val;
}

} // namespace

SimcomA7670Uplink::SimcomA7670Uplink()
    : cfg_{},
      phase_(PHASE_OFF),
      phaseStartMs_(0U),
      lastAtOkMs_(0U),
      lastGnssPollMs_(0U),
      lastNetPollMs_(0U),
      backoffMs_(5000U),
      resetAttempts_(0U),
      certLoaded_(false),
      gnss_{},
      status_{} {
    std::snprintf(cfg_.ingestUrl, sizeof(cfg_.ingestUrl), "https://api.techbit.ua/api/ingest");
    gnss_.speedKmhX10 = blelr2::kSpeedUnknown;
}

void SimcomA7670Uplink::configure(const UplinkConfig& cfg) {
    cfg_ = cfg;
}

bool SimcomA7670Uplink::begin() {
    using namespace pins_cab_screen_v2;
    pinMode(PIN_MODEM_PWR_EN, OUTPUT);
    pinMode(PIN_MODEM_PWRKEY, OUTPUT);
    pinMode(PIN_MODEM_RESET, OUTPUT);
    pinMode(PIN_MODEM_STATUS_N, INPUT_PULLUP);

    digitalWrite(PIN_MODEM_PWR_EN, LOW);
    digitalWrite(PIN_MODEM_PWRKEY, LOW);
    digitalWrite(PIN_MODEM_RESET, LOW);

    Serial1.setRxBufferSize(2048);
    Serial1.begin(115200, SERIAL_8N1, PIN_MODEM_UART_RX, PIN_MODEM_UART_TX);

    phase_        = PHASE_OFF;
    phaseStartMs_ = millis();
    backoffMs_    = 5000U;
    return true;
}

bool SimcomA7670Uplink::isStatusPinActive() const {
    return digitalRead(pins_cab_screen_v2::PIN_MODEM_STATUS_N) == LOW;
}

void SimcomA7670Uplink::pulsePwrKey(uint32_t ms) {
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_PWRKEY, HIGH);
    vTaskDelay(pdMS_TO_TICKS(ms));
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_PWRKEY, LOW);
}

void SimcomA7670Uplink::pulseReset(uint32_t ms) {
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_RESET, HIGH);
    vTaskDelay(pdMS_TO_TICKS(ms));
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_RESET, LOW);
}

void SimcomA7670Uplink::powerDown() {
    if (status_.poweredOn) {
        sendAt("AT+CPOF", "OK", 1000U);
        vTaskDelay(pdMS_TO_TICKS(500));
    }
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_PWR_EN, LOW);
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_PWRKEY, LOW);
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_RESET, LOW);
    status_.poweredOn  = false;
    status_.registered = false;
    phase_             = PHASE_OFF;
    phaseStartMs_      = millis();
}

bool SimcomA7670Uplink::sendAt(const char* cmd,
                               const char* expect,
                               uint32_t timeoutMs,
                               char* respBuf,
                               size_t respCap) {
    while (Serial1.available() > 0) Serial1.read();
    if (cmd && cmd[0] != '\0') {
        Serial1.println(cmd);
    }

    char localBuf[512];
    char* out = (respBuf && respCap > 0U) ? respBuf : localBuf;
    const size_t cap = (respBuf && respCap > 0U) ? respCap : sizeof(localBuf);
    size_t pos = 0U;
    out[0] = '\0';

    const uint32_t t0 = millis();
    while (millis() - t0 < timeoutMs) {
        while (Serial1.available() > 0 && pos + 1U < cap) {
            out[pos++] = static_cast<char>(Serial1.read());
            out[pos]   = '\0';
        }
        if (expect && std::strstr(out, expect) != nullptr) {
            lastAtOkMs_ = millis();
            return true;
        }
        if (std::strstr(out, "\r\nERROR") != nullptr) {
            return false;
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
    return false;
}

bool SimcomA7670Uplink::loadRootCaCert(const char* pemData, size_t pemLen) {
    if (!pemData || pemLen == 0U || phase_ != PHASE_RUNNING) return false;
    char cmd[80];
    std::snprintf(cmd, sizeof(cmd), "AT+CCERTDOWN=\"%s\",%lu",
                  kCaCertName, static_cast<unsigned long>(pemLen));
    if (!sendAt(cmd, ">", 1000U)) {
        return false;
    }
    Serial1.write(reinterpret_cast<const uint8_t*>(pemData), pemLen);
    if (!sendAt("", "OK", 2000U)) {
        return false;
    }
    char sslCmd[96];
    std::snprintf(sslCmd, sizeof(sslCmd), "AT+CSSLCFG=\"cacert\",0,\"%s\"", kCaCertName);
    sendAt(sslCmd, "OK", 500U);
    sendAt("AT+CSSLCFG=\"authmode\",0,1", "OK", 500U);
    certLoaded_     = true;
    status_.tlsReady = true;
    return true;
}

void SimcomA7670Uplink::triggerRecovery(uint32_t nowMs) {
    status_.registered = false;
    if (resetAttempts_ == 0U) {
        // Spec 9.1 step 7: First try MODEM_RESET pulse (2.5 s)
        ++resetAttempts_;
        pulseReset(2500U);
        phase_        = PHASE_BOOTING;
        phaseStartMs_ = nowMs;
    } else {
        // Spec 9.1 step 7: Hard power-cycle with 5 s discharge and exponential backoff up to 5 min
        digitalWrite(pins_cab_screen_v2::PIN_MODEM_PWR_EN, LOW);
        status_.poweredOn = false;
        phase_            = PHASE_BACKOFF;
        phaseStartMs_     = nowMs;
        backoffMs_        = (backoffMs_ * 2U > kMaxBackoffMs) ? kMaxBackoffMs : (backoffMs_ * 2U);
        resetAttempts_    = 0U;
    }
}

void SimcomA7670Uplink::step(uint32_t nowMs, bool allowPower) {
    if (!allowPower) {
        if (phase_ != PHASE_OFF) {
            powerDown();
        }
        return;
    }

    switch (phase_) {
        case PHASE_OFF:
            // Spec 9.1 step 1: MODEM_PWR_EN = 1, wait 100 ms, pulse PWRKEY 80 ms
            digitalWrite(pins_cab_screen_v2::PIN_MODEM_PWR_EN, HIGH);
            vTaskDelay(pdMS_TO_TICKS(100));
            pulsePwrKey(80U);
            phase_        = PHASE_BOOTING;
            phaseStartMs_ = nowMs;
            break;

        case PHASE_POWER_DISCHARGE:
            if (nowMs - phaseStartMs_ >= kModemDischargeMs) {
                phase_ = PHASE_OFF;
            }
            break;

        case PHASE_BACKOFF:
            if (nowMs - phaseStartMs_ >= backoffMs_) {
                phase_ = PHASE_OFF;
            }
            break;

        case PHASE_BOOTING:
            if (isStatusPinActive()) {
                status_.poweredOn = true;
                phase_            = PHASE_INIT_AT;
                phaseStartMs_     = nowMs;
                vTaskDelay(pdMS_TO_TICKS(400));
            } else if (nowMs - phaseStartMs_ >= kModemBootWaitMs) {
                triggerRecovery(nowMs);
            }
            break;

        case PHASE_INIT_AT:
            if (!sendAt("AT", "OK", 500U)) {
                if (nowMs - phaseStartMs_ >= 10000U) {
                    triggerRecovery(nowMs);
                }
                return;
            }
            sendAt("ATE0", "OK", 300U);
            status_.simPresent = sendAt("AT+CPIN?", "READY", 800U);
            // Spec 9.1 step 3: CRITICAL — LTE-only mode (`AT+CNMP=38`) to prevent 2G 2 A spikes!
            sendAt("AT+CNMP=38", "OK", 500U);

            if (cfg_.apn[0] != '\0') {
                char apnCmd[96];
                std::snprintf(apnCmd, sizeof(apnCmd), "AT+CGDCONT=1,\"IP\",\"%s\"", cfg_.apn);
                sendAt(apnCmd, "OK", 500U);
            }

            // Enable GNSS receiver (A7670E-FASE built-in GNSS)
            sendAt("AT+CGNSSPWR=1", "OK", 1000U);

            // Configure TLS context 0 (TLS 1.2 + CA verification if cert present)
            sendAt("AT+CSSLCFG=\"sslversion\",0,3", "OK", 500U);
            if (certLoaded_) {
                char sslCmd[96];
                std::snprintf(sslCmd, sizeof(sslCmd), "AT+CSSLCFG=\"cacert\",0,\"%s\"", kCaCertName);
                sendAt(sslCmd, "OK", 500U);
                sendAt("AT+CSSLCFG=\"authmode\",0,1", "OK", 500U);
                status_.tlsReady = true;
            }

            backoffMs_     = 5000U;
            resetAttempts_ = 0U;
            lastAtOkMs_    = nowMs;
            phase_         = PHASE_RUNNING;
            break;

        case PHASE_RUNNING:
            if (nowMs - lastGnssPollMs_ >= 1000U) {
                lastGnssPollMs_ = nowMs;
                pollGnss(nowMs);
            }
            if (nowMs - lastNetPollMs_ >= 10000U) {
                lastNetPollMs_ = nowMs;
                pollNetworkStatus(nowMs);
                if (gnss_.quality == 0U) {
                    pollNetworkClock(nowMs);
                }
            }
            if (nowMs - lastAtOkMs_ >= kModemSilenceResetMs) {
                triggerRecovery(nowMs);
            }
            break;
    }
}

void SimcomA7670Uplink::pollNetworkStatus(uint32_t nowMs) {
    (void)nowMs;
    char resp[160] = {};
    if (sendAt("AT+CEREG?", "+CEREG:", 500U, resp, sizeof(resp))) {
        const char* p = std::strstr(resp, "+CEREG:");
        int n = 0, stat = 0;
        if (p && std::sscanf(p, "+CEREG: %d,%d", &n, &stat) == 2) {
            status_.registered = (stat == 1 || stat == 5);
        }
    }
    if (sendAt("AT+CSQ", "+CSQ:", 400U, resp, sizeof(resp))) {
        const char* p = std::strstr(resp, "+CSQ:");
        int rssi = 99, ber = 99;
        if (p && std::sscanf(p, "+CSQ: %d,%d", &rssi, &ber) == 2 && rssi >= 0 && rssi <= 31) {
            status_.lteRssiDbm = static_cast<int8_t>(-113 + rssi * 2);
        }
    }
}

void SimcomA7670Uplink::pollNetworkClock(uint32_t nowMs) {
    char resp[128] = {};
    if (sendAt("AT+CCLK?", "+CCLK:", 500U, resp, sizeof(resp))) {
        parseCclk(resp, nowMs);
    }
}

bool SimcomA7670Uplink::parseCclk(const char* resp, uint32_t nowMs) {
    const char* p = std::strstr(resp, "+CCLK: \"");
    if (!p) return false;
    int yy = 0, mo = 0, dd = 0, hh = 0, mm = 0, ss = 0;
    if (std::sscanf(p + 8, "%2d/%2d/%2d,%2d:%2d:%2d", &yy, &mo, &dd, &hh, &mm, &ss) == 6) {
        const uint32_t ep = utcDateTimeToEpoch(2000 + yy, mo, dd, hh, mm, ss);
        if (ep >= 1700000000UL && gnss_.quality == 0U) {
            gnss_.utcSec       = ep;
            gnss_.utcMs        = 0U;
            gnss_.lastUpdateMs = nowMs;
            return true;
        }
    }
    return false;
}

void SimcomA7670Uplink::pollGnss(uint32_t nowMs) {
    char resp[256] = {};
    if (sendAt("AT+CGNSSINFO", "+CGNSSINFO:", 500U, resp, sizeof(resp))) {
        parseCgnssInfo(resp, nowMs);
    }
}

bool SimcomA7670Uplink::parseCgnssInfo(const char* resp, uint32_t nowMs) {
    // SIMCom A76XX format:
    // +CGNSSINFO: <mode>,<GPS-SVs>,<GLONASS-SVs>,<BEIDOU-SVs>,<lat>,<N/S>,<lon>,<E/W>,<DDMMYY>,<HHMMSS.S>,<alt>,<speed_knots>,...
    const char* p = std::strstr(resp, "+CGNSSINFO:");
    if (!p) return false;
    p += 11;
    while (*p == ' ') ++p;

    // Empty commas mean no fix yet
    if (*p == ',' || *p == '\r' || *p == '\n') {
        gnss_.quality     = 0U;
        gnss_.satellites  = 0U;
        gnss_.speedKmhX10 = blelr2::kSpeedUnknown;
        return false;
    }

    int mode = 0, gpsSv = 0, gloSv = 0, bdsSv = 0;
    double latRaw = 0.0, lonRaw = 0.0, alt = 0.0, speedKnots = 0.0;
    char ns = 'N', ew = 'E';
    int dd = 0, mo = 0, yy = 0, hh = 0, mm = 0, ss = 0, tenth = 0;

    // Split by commas cleanly
    char copy[220];
    std::snprintf(copy, sizeof(copy), "%.219s", p);
    char* endLine = std::strpbrk(copy, "\r\n");
    if (endLine) *endLine = '\0';

    char* fields[16] = {};
    int nf = 0;
    char* cur = copy;
    while (nf < 16) {
        fields[nf++] = cur;
        char* comma = std::strchr(cur, ',');
        if (!comma) break;
        *comma = '\0';
        cur = comma + 1;
    }

    if (nf < 12 || fields[0][0] == '\0' || fields[4][0] == '\0' || fields[6][0] == '\0') {
        gnss_.quality     = 0U;
        gnss_.speedKmhX10 = blelr2::kSpeedUnknown;
        return false;
    }

    mode   = std::atoi(fields[0]);
    gpsSv  = std::atoi(fields[1]);
    gloSv  = std::atoi(fields[2]);
    bdsSv  = std::atoi(fields[3]);
    latRaw = std::atof(fields[4]);
    ns     = fields[5][0] ? fields[5][0] : 'N';
    lonRaw = std::atof(fields[6]);
    ew     = fields[7][0] ? fields[7][0] : 'E';
    alt    = std::atof(fields[10]);
    (void)alt;
    speedKnots = std::atof(fields[11]);

    gnss_.quality    = (mode >= 3) ? 2U : (mode == 2 ? 1U : 0U);
    gnss_.satellites = static_cast<uint8_t>(gpsSv + gloSv + bdsSv);
    gnss_.latDeg     = nmeaToDeg(latRaw, ns);
    gnss_.lonDeg     = nmeaToDeg(lonRaw, ew);

    // 1 knot = 1.852 km/h
    const double kmh = (speedKnots >= 0.0) ? (speedKnots * 1.852) : 0.0;
    gnss_.speedKmhX10 = static_cast<uint16_t>(kmh * 10.0 + 0.5);

    if (std::sscanf(fields[8], "%2d%2d%2d", &dd, &mo, &yy) == 3 &&
        std::sscanf(fields[9], "%2d%2d%2d.%1d", &hh, &mm, &ss, &tenth) >= 3) {
        const uint32_t ep = utcDateTimeToEpoch(2000 + yy, mo, dd, hh, mm, ss);
        if (ep >= 1700000000UL) {
            gnss_.utcSec = ep;
            gnss_.utcMs  = static_cast<uint16_t>(tenth * 100);
        }
    }
    gnss_.lastUpdateMs = nowMs;
    return gnss_.quality >= 1U;
}

bool SimcomA7670Uplink::postIngestJson(const char* jsonBody,
                                       size_t bodyLen,
                                       char* respOut,
                                       size_t respCap) {
    if (phase_ != PHASE_RUNNING || !status_.registered || !jsonBody || bodyLen == 0U) {
        return false;
    }
    if (respOut && respCap > 0U) respOut[0] = '\0';

    if (!sendAt("AT+HTTPINIT", "OK", 1000U)) {
        sendAt("AT+HTTPTERM", "OK", 400U);
        if (!sendAt("AT+HTTPINIT", "OK", 1000U)) {
            ++status_.txFailCount;
            return false;
        }
    }

    // Bind SSL context 0 for HTTPS URLs
    if (std::strncmp(cfg_.ingestUrl, "https://", 8) == 0) {
        sendAt("AT+HTTPPARA=\"SSLCFG\",0", "OK", 400U);
    }

    char cmd[200];
    std::snprintf(cmd, sizeof(cmd), "AT+HTTPPARA=\"URL\",\"%s\"", cfg_.ingestUrl);
    sendAt(cmd, "OK", 500U);
    sendAt("AT+HTTPPARA=\"CONTENT\",\"application/json\"", "OK", 400U);

    if (cfg_.deviceKey[0] != '\0') {
        std::snprintf(cmd, sizeof(cmd), "AT+HTTPPARA=\"USERDATA\",\"X-Device-Key: %s\"", cfg_.deviceKey);
        sendAt(cmd, "OK", 400U);
    }

    std::snprintf(cmd, sizeof(cmd), "AT+HTTPDATA=%lu,5000", static_cast<unsigned long>(bodyLen));
    bool ok = false;
    if (sendAt(cmd, "DOWNLOAD", 1500U)) {
        Serial1.write(reinterpret_cast<const uint8_t*>(jsonBody), bodyLen);
        if (sendAt("", "OK", 2000U)) {
            char actResp[128] = {};
            if (sendAt("AT+HTTPACTION=1", "+HTTPACTION:", 12000U, actResp, sizeof(actResp))) {
                const char* p = std::strstr(actResp, "+HTTPACTION:");
                int method = 0, httpCode = 0, respLen = 0;
                if (p && std::sscanf(p, "+HTTPACTION: %d,%d,%d", &method, &httpCode, &respLen) == 3 &&
                    httpCode == 200) {
                    if (respLen > 0 && respOut && respCap > 1U) {
                        const int toRead = (respLen < static_cast<int>(respCap - 1U))
                                               ? respLen
                                               : static_cast<int>(respCap - 1U);
                        std::snprintf(cmd, sizeof(cmd), "AT+HTTPREAD=0,%d", toRead);
                        sendAt(cmd, "OK", 2000U, respOut, respCap);
                    }
                    ok = true;
                }
            }
        }
    }

    sendAt("AT+HTTPTERM", "OK", 500U);
    if (ok) ++status_.txSuccessCount;
    else ++status_.txFailCount;
    return ok;
}

} // namespace cabhw
} // namespace techbit

#endif // ARDUINO
