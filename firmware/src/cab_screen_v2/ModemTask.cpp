#ifdef ARDUINO

#include "ModemTask.h"

#include <Arduino.h>
#include <Update.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "esp_task_wdt.h"
#include "mbedtls/sha256.h"
#include "mbedtls/version.h"

#include "AesCcm128.h"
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
static constexpr size_t   kOtaChunkBytes       = 1024U;
static constexpr uint8_t  kEsp32ImageMagic     = 0xE9U;

inline void feedWdtSafe() {
    if (esp_task_wdt_status(nullptr) == ESP_OK) {
        esp_task_wdt_reset();
    }
}

// Guarantees real hardware timestamps never collide with sentinel 0U on 49.7-day millis() wraparound
inline uint32_t nonZeroMillis() {
    const uint32_t m = millis();
    return (m != 0U) ? m : 1U;
}

void delayFeedingWdt(uint32_t ms) {
    uint32_t rem = ms;
    while (rem > 0U) {
        const uint32_t step = (rem > 250U) ? 250U : rem;
        vTaskDelay(pdMS_TO_TICKS(step));
        feedWdtSafe();
        rem -= step;
    }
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

const char* otaResultName(OtaDownloadResult r) {
    switch (r) {
        case OTA_OK:          return "OK";
        case OTA_ERR_NET:     return "NET_ERR";
        case OTA_ERR_URL:     return "BAD_URL";
        case OTA_ERR_HTTP:    return "HTTP_ERR";
        case OTA_ERR_SIZE:    return "SIZE_MISMATCH";
        case OTA_ERR_MAGIC:   return "BAD_MAGIC";
        case OTA_ERR_FLASH:   return "FLASH_ERR";
        case OTA_ERR_SHA256:  return "SHA256_MISMATCH";
        case OTA_ERR_ABORTED: return "ABORTED_UNSAFE";
        default:              return "UNKNOWN";
    }
}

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
    delayFeedingWdt(ms);
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_PWRKEY, LOW);
}

void SimcomA7670Uplink::pulseReset(uint32_t ms) {
    digitalWrite(pins_cab_screen_v2::PIN_MODEM_RESET, HIGH);
    delayFeedingWdt(ms);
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
    gnss_.quality      = 0U;
    gnss_.satellites   = 0U;
    gnss_.speedKmhX10  = blelr2::kSpeedUnknown;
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

    // modemTask is the sole owner of SimcomA7670Uplink; keep large AT scratch buffers off task stack
    static char localBuf[512];
    char* out = (respBuf && respCap > 0U) ? respBuf : localBuf;
    const size_t cap = (respBuf && respCap > 0U) ? respCap : sizeof(localBuf);
    size_t pos = 0U;
    out[0] = '\0';

    const size_t expLen = expect ? std::strlen(expect) : 0U;
    const bool waitLineEnd = (expLen > 0U && expect[expLen - 1U] == ':');

    const uint32_t t0 = millis();
    while (millis() - t0 < timeoutMs) {
        feedWdtSafe();
        while (Serial1.available() > 0 && pos + 1U < cap) {
            out[pos++] = static_cast<char>(Serial1.read());
            out[pos]   = '\0';
        }
        if (expect) {
            const char* hit = std::strstr(out, expect);
            if (hit != nullptr) {
                // For URC prefixes ending with ':' (e.g. "+HTTPACTION:", "+CEREG:", "+CGNSSINFO:"),
                // wait until the full line terminator '\n' arrives so payload digits are never truncated.
                if (!waitLineEnd || std::strchr(hit, '\n') != nullptr || pos + 1U >= cap) {
                    lastAtOkMs_ = millis();
                    return true;
                }
            }
        }
        if (std::strstr(out, "\r\nERROR") != nullptr) {
            return false;
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
    return false;
}

// Binary-safe SIMCom A7670E HTTPREAD parser:
// A7670E replies: `\r\nOK\r\n\r\n+HTTPREAD: DATA,<n>\r\n<n raw bytes>\r\n+HTTPREAD: 0\r\n`.
// Reading line-by-line until `+HTTPREAD: DATA,<n>\n` ensures we never stop early on `OK`
// and never corrupt binary firmware bytes containing `0x00`.
bool SimcomA7670Uplink::readHttpBodyChunk(size_t offset,
                                          size_t len,
                                          uint8_t* outBuf,
                                          size_t& outRead) {
    outRead = 0U;
    if (!outBuf || len == 0U) return false;

    while (Serial1.available() > 0) Serial1.read();
    char cmd[48];
    std::snprintf(cmd, sizeof(cmd), "AT+HTTPREAD=%lu,%lu",
                  static_cast<unsigned long>(offset),
                  static_cast<unsigned long>(len));
    Serial1.println(cmd);

    // Phase 1: locate `+HTTPREAD: DATA,<actualLen>\n` line
    char line[128] = {};
    size_t linePos = 0U;
    unsigned long actualLen = 0UL;
    bool gotHeader = false;
    const uint32_t tHdr = millis();

    while (millis() - tHdr < 4000U) {
        feedWdtSafe();
        if (Serial1.available() <= 0) {
            vTaskDelay(pdMS_TO_TICKS(2));
            continue;
        }
        const char ch = static_cast<char>(Serial1.read());
        if (ch == '\r') continue;
        if (ch == '\n') {
            line[linePos] = '\0';
            if (std::strcmp(line, "ERROR") == 0) {
                return false;
            }
            const char* pData = std::strstr(line, "+HTTPREAD: DATA,");
            if (pData != nullptr) {
                if (std::sscanf(pData, "+HTTPREAD: DATA,%lu", &actualLen) == 1) {
                    gotHeader = true;
                    break;
                }
            } else if (std::strstr(line, "+HTTPREAD: 0") != nullptr) {
                // Zero-byte chunk / EOF
                lastAtOkMs_ = millis();
                outRead = 0U;
                return true;
            } else {
                const char* pPlain = std::strstr(line, "+HTTPREAD:");
                if (pPlain != nullptr && std::sscanf(pPlain, "+HTTPREAD: %lu", &actualLen) == 1 && actualLen > 0UL) {
                    gotHeader = true;
                    break;
                }
            }
            linePos = 0U;
        } else if (linePos + 1U < sizeof(line)) {
            line[linePos++] = ch;
        }
    }
    if (!gotHeader || actualLen > len) {
        return false;
    }

    // Phase 2: read exact `actualLen` raw bytes
    size_t got = 0U;
    const uint32_t tBody = millis();
    while (got < actualLen && (millis() - tBody < 5000U)) {
        feedWdtSafe();
        const int avail = Serial1.available();
        if (avail > 0) {
            const size_t want = std::min<size_t>(static_cast<size_t>(avail), actualLen - got);
            const size_t n = Serial1.readBytes(outBuf + got, want);
            got += n;
        } else {
            vTaskDelay(pdMS_TO_TICKS(2));
        }
    }
    if (got != actualLen) {
        return false;
    }

    // Phase 3: drain trailing `\r\n+HTTPREAD: 0\r\n` or `\r\nOK\r\n` cleanly without stalling
    char tail[96] = {};
    size_t tailPos = 0U;
    const uint32_t tTail = millis();
    while (millis() - tTail < 300U) {
        feedWdtSafe();
        while (Serial1.available() > 0 && tailPos + 1U < sizeof(tail)) {
            tail[tailPos++] = static_cast<char>(Serial1.read());
            tail[tailPos]   = '\0';
        }
        if (std::strstr(tail, "+HTTPREAD: 0") != nullptr ||
            std::strstr(tail, "\r\nOK\r\n") != nullptr ||
            tailPos + 1U >= sizeof(tail)) {
            break;
        }
        vTaskDelay(pdMS_TO_TICKS(5));
    }

    lastAtOkMs_ = millis();
    outRead = got;
    return true;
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
    const bool caOk   = sendAt(sslCmd, "OK", 500U);
    const bool authOk = sendAt("AT+CSSLCFG=\"authmode\",0,1", "OK", 500U);
    certLoaded_       = (caOk && authOk);
    status_.tlsReady  = certLoaded_;
    return certLoaded_;
}

void SimcomA7670Uplink::triggerRecovery(uint32_t nowMs) {
    status_.registered = false;
    gnss_.quality      = 0U;
    gnss_.satellites   = 0U;
    gnss_.speedKmhX10  = blelr2::kSpeedUnknown;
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

            // Configure TLS context 0 (TLS 1.2 + mandatory CA verification if cert is stored in modem FS)
            sendAt("AT+CSSLCFG=\"sslversion\",0,3", "OK", 500U);
            {
                char certList[256] = {};
                if (sendAt("AT+CCERTLIST", "OK", 800U, certList, sizeof(certList)) &&
                    std::strstr(certList, kCaCertName) != nullptr) {
                    certLoaded_ = true;
                }
            }
            if (certLoaded_) {
                char sslCmd[96];
                std::snprintf(sslCmd, sizeof(sslCmd), "AT+CSSLCFG=\"cacert\",0,\"%s\"", kCaCertName);
                const bool caOk   = sendAt(sslCmd, "OK", 500U);
                const bool authOk = sendAt("AT+CSSLCFG=\"authmode\",0,1", "OK", 500U);
                status_.tlsReady  = (caOk && authOk);
            } else {
                status_.tlsReady = false;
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
            // sendAt() above stores a later millis() than nowMs, so nowMs - lastAtOkMs_ would wrap around
            if (millis() - lastAtOkMs_ >= kModemSilenceResetMs) {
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
    (void)nowMs;
    uint32_t ep = 0U;
    if (cab::parseModemCclkUtc(resp, ep) && gnss_.quality == 0U) {
        gnss_.utcSec       = ep;
        gnss_.utcMs        = 0U;
        gnss_.lastUpdateMs = nonZeroMillis();
        return true;
    }
    return false;
}

void SimcomA7670Uplink::pollGnss(uint32_t nowMs) {
    char resp[256] = {};
    if (sendAt("AT+CGNSSINFO", "+CGNSSINFO:", 500U, resp, sizeof(resp))) {
        parseCgnssInfo(resp, nowMs);
    } else if (gnss_.quality >= 1U && !cab::gnssIsRecent(nonZeroMillis(), gnss_.lastUpdateMs)) {
        // GNSS engine stopped answering while LTE AT stays alive: drop stale fix so +CCLK fallback resumes
        gnss_.quality     = 0U;
        gnss_.satellites  = 0U;
        gnss_.speedKmhX10 = blelr2::kSpeedUnknown;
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
        const uint32_t ep = cab::utcDateTimeToEpoch(2000 + yy, mo, dd, hh, mm, ss);
        if (ep >= 1700000000UL) {
            gnss_.utcSec = ep;
            gnss_.utcMs  = static_cast<uint16_t>(tenth * 100);
        }
    }
    if (gnss_.quality >= 1U) {
        gnss_.lastUpdateMs = nonZeroMillis();
        return true;
    }
    gnss_.speedKmhX10 = blelr2::kSpeedUnknown;
    return false;
}

bool SimcomA7670Uplink::postIngestJson(const char* jsonBody,
                                       size_t bodyLen,
                                       char* respOut,
                                       size_t respCap) {
    if (phase_ != PHASE_RUNNING || !status_.registered || !jsonBody || bodyLen == 0U) {
        return false;
    }
    // Security: never transmit ingest telemetry/deviceKey over HTTPS before Root CA cert is loaded
    if (!cab::canSendIngestWithTls(cfg_.ingestUrl, status_.tlsReady)) {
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

    // Bind verified SSL context 0 for HTTPS URLs
    if (cab::isHttpsUrl(cfg_.ingestUrl)) {
        if (!sendAt("AT+HTTPPARA=\"SSLCFG\",0", "OK", 400U)) {
            sendAt("AT+HTTPTERM", "OK", 500U);
            ++status_.txFailCount;
            return false;
        }
    }

    static char cmd[200];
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
            static char actResp[128];
            actResp[0] = '\0';
            if (sendAt("AT+HTTPACTION=1", "+HTTPACTION:", 12000U, actResp, sizeof(actResp))) {
                const char* p = std::strstr(actResp, "+HTTPACTION:");
                int method = 0, httpCode = 0, respLen = 0;
                if (p && std::sscanf(p, "+HTTPACTION: %d,%d,%d", &method, &httpCode, &respLen) == 3 &&
                    httpCode == 200) {
                    if (respLen > 0 && respOut && respCap > 1U) {
                        const size_t toRead = std::min<size_t>(
                            static_cast<size_t>(respLen), respCap - 1U);
                        size_t got = 0U;
                        if (readHttpBodyChunk(0U, toRead, reinterpret_cast<uint8_t*>(respOut), got)) {
                            respOut[got] = '\0';
                            ok = true;
                        }
                    } else {
                        ok = true;
                    }
                }
            }
        }
    }

    sendAt("AT+HTTPTERM", "OK", 500U);
    if (ok) ++status_.txSuccessCount;
    else ++status_.txFailCount;
    return ok;
}

OtaDownloadResult SimcomA7670Uplink::downloadAndFlashOta(const char* devId,
                                                         const cab::OtaOffer& offer,
                                                         bool (*abortCheckFn)()) {
    if (phase_ != PHASE_RUNNING || !status_.registered || !devId || devId[0] == '\0' || !offer.valid) {
        return OTA_ERR_NET;
    }
    if (offer.sizeBytes < cab::kOtaMinImageBytes || offer.sizeBytes > cab::kOtaMaxImageBytes) {
        return OTA_ERR_SIZE;
    }
    uint8_t expectedHash[32] = {};
    if (!cab::parseHexSha256(offer.sha256Hex, expectedHash)) {
        return OTA_ERR_SHA256;
    }

    static char fullUrl[256];
    fullUrl[0] = '\0';
    if (!cab::resolveOtaUrl(cfg_.ingestUrl, offer.url, fullUrl, sizeof(fullUrl))) {
        return OTA_ERR_URL;
    }

    if (!sendAt("AT+HTTPINIT", "OK", 1000U)) {
        sendAt("AT+HTTPTERM", "OK", 400U);
        if (!sendAt("AT+HTTPINIT", "OK", 1000U)) {
            return OTA_ERR_NET;
        }
    }

    OtaDownloadResult result = OTA_ERR_NET;
    bool updateStarted = false;
    bool shaInit = false;
    static mbedtls_sha256_context shaCtx;
    std::memset(&shaCtx, 0, sizeof(shaCtx));

    do {
        if (cab::isHttpsUrl(fullUrl)) {
            // Refuse HTTPS OTA without verified Root CA certificate (prevents cellular MITM flash!)
            if (!status_.tlsReady || !sendAt("AT+HTTPPARA=\"SSLCFG\",0", "OK", 500U)) {
                result = OTA_ERR_NET;
                break;
            }
        }

        // Enable offset-based chunk reads & generous receive timeout for 1..3 MB images over Cat-1 LTE
        sendAt("AT+HTTPPARA=\"READMODE\",1", "OK", 400U);
        sendAt("AT+HTTPPARA=\"RECVTO\",60", "OK", 400U);

        static char cmd[320];
        std::snprintf(cmd, sizeof(cmd), "AT+HTTPPARA=\"URL\",\"%s\"", fullUrl);
        if (!sendAt(cmd, "OK", 600U)) {
            result = OTA_ERR_URL;
            break;
        }

        // Send both X-Device-Id and X-Device-Key: try single combined USERDATA header block first
        // (avoids second USERDATA overwriting the first on A7670E), fall back to paired calls if rejected.
        bool hdrOk = false;
        if (cfg_.deviceKey[0] != '\0') {
            std::snprintf(cmd, sizeof(cmd),
                          "AT+HTTPPARA=\"USERDATA\",\"X-Device-Id: %.24s\\r\\nX-Device-Key: %.63s\"",
                          devId, cfg_.deviceKey);
            hdrOk = sendAt(cmd, "OK", 500U);
            if (!hdrOk) {
                std::snprintf(cmd, sizeof(cmd), "AT+HTTPPARA=\"USERDATA\",\"X-Device-Id: %.24s\"", devId);
                const bool idOk = sendAt(cmd, "OK", 400U);
                std::snprintf(cmd, sizeof(cmd), "AT+HTTPPARA=\"USERDATA\",\"X-Device-Key: %.63s\"", cfg_.deviceKey);
                const bool keyOk = sendAt(cmd, "OK", 400U);
                hdrOk = (idOk && keyOk);
            }
        } else {
            std::snprintf(cmd, sizeof(cmd), "AT+HTTPPARA=\"USERDATA\",\"X-Device-Id: %.24s\"", devId);
            hdrOk = sendAt(cmd, "OK", 400U);
        }
        if (!hdrOk) {
            result = OTA_ERR_HTTP;
            break;
        }

        if (abortCheckFn && abortCheckFn()) {
            result = OTA_ERR_ABORTED;
            break;
        }

        static char actResp[128];
        actResp[0] = '\0';
        if (!sendAt("AT+HTTPACTION=0", "+HTTPACTION:", 60000U, actResp, sizeof(actResp))) {
            result = OTA_ERR_NET;
            break;
        }
        const char* p = std::strstr(actResp, "+HTTPACTION:");
        int method = 0, httpCode = 0, respLen = 0;
        if (!p || std::sscanf(p, "+HTTPACTION: %d,%d,%d", &method, &httpCode, &respLen) != 3) {
            result = OTA_ERR_HTTP;
            break;
        }
        if (httpCode != 200) {
            result = OTA_ERR_HTTP;
            break;
        }
        if (respLen != static_cast<int>(offer.sizeBytes)) {
            result = OTA_ERR_SIZE;
            break;
        }

        mbedtls_sha256_init(&shaCtx);
        shaInit = true;
#if MBEDTLS_VERSION_MAJOR >= 3
        if (mbedtls_sha256_starts(&shaCtx, 0) != 0) {
#else
        if (mbedtls_sha256_starts_ret(&shaCtx, 0) != 0) {
#endif
            result = OTA_ERR_SHA256;
            break;
        }

        // Static chunk buffer keeps FreeRTOS modem task stack usage minimal (modemTask is sole owner)
        static uint8_t chunkBuf[kOtaChunkBytes];
        size_t offset = 0U;
        result = OTA_OK;

        while (offset < offer.sizeBytes) {
            feedWdtSafe();
            if (abortCheckFn && abortCheckFn()) {
                result = OTA_ERR_ABORTED;
                break;
            }
            const size_t want = std::min<size_t>(kOtaChunkBytes, offer.sizeBytes - offset);
            size_t got = 0U;
            if (!readHttpBodyChunk(offset, want, chunkBuf, got) || got == 0U) {
                result = OTA_ERR_NET;
                break;
            }

            if (offset == 0U) {
                if (chunkBuf[0] != kEsp32ImageMagic) {
                    result = OTA_ERR_MAGIC;
                    break;
                }
                if (!Update.begin(offer.sizeBytes, U_FLASH)) {
                    result = OTA_ERR_FLASH;
                    break;
                }
                updateStarted = true;
            }

#if MBEDTLS_VERSION_MAJOR >= 3
            mbedtls_sha256_update(&shaCtx, chunkBuf, got);
#else
            mbedtls_sha256_update_ret(&shaCtx, chunkBuf, got);
#endif
            if (Update.write(chunkBuf, got) != got) {
                result = OTA_ERR_FLASH;
                break;
            }
            offset += got;
        }

        if (result != OTA_OK) break;

        uint8_t computedHash[32] = {};
#if MBEDTLS_VERSION_MAJOR >= 3
        mbedtls_sha256_finish(&shaCtx, computedHash);
#else
        mbedtls_sha256_finish_ret(&shaCtx, computedHash);
#endif
        if (!crypto::constantTimeEqual(computedHash, expectedHash, 32U)) {
            result = OTA_ERR_SHA256;
            break;
        }

        if (!Update.end(true)) {
            result = OTA_ERR_FLASH;
            break;
        }
        updateStarted = false; // Successfully finalized
    } while (false);

    if (updateStarted) {
        Update.abort();
    }
    if (shaInit) {
        mbedtls_sha256_free(&shaCtx);
    }
    sendAt("AT+HTTPTERM", "OK", 500U);
    return result;
}

} // namespace cabhw
} // namespace techbit

#endif // ARDUINO
