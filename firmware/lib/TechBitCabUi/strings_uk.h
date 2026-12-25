#pragma once

#include <cstdint>
#include <cstdio>
#include "ble_lr_protocol_v2.h"

// ============================================================================
// TechBIT cab_screen_v2 Ukrainian String Table (Spec Section 8.2)
// Every visible label is referenced strictly by key so translations are trivial.
// ============================================================================

namespace techbit {
namespace ui {

enum StrKey : uint8_t {
    STR_BRAND = 0,
    STR_DEMO_BADGE,
    STR_ALL_OK,
    STR_HOTTEST_WHEEL,
    STR_MAX_DELTA,
    STR_AXLE_DELTA,
    STR_VIBRATION,
    STR_VIB_NORM,
    STR_VIB_ELEVATED,
    STR_VIB_HIGH,
    STR_VIB_SILENT,
    STR_PINNED_60S,
    STR_STOP_BIG,
    STR_PRESS_ACK,
    STR_ACKED_HINT,
    STR_UNCONFIGURED_TITLE,
    STR_UNCONFIGURED_HINT,
    STR_TRACTOR,
    STR_TRAILER,
    STR_AXLE_WORD,
    STR_LEFT_WHEEL,
    STR_RIGHT_WHEEL,
    STR_NO_TRAILER,
    STR_NEW_TRAILER_FMT,
    STR_YES,
    STR_NO,
    STR_LOW_VBUS_TITLE,
    STR_LOW_VBUS_HINT,
    STR_NO_KEY_TITLE,
    STR_NO_KEY_HINT,
    STR_TRAILER_LOST_TITLE,
    STR_TRAILER_LOST_HINT,
    STR_MENU_TITLE,
    STR_MENU_TRAILER,
    STR_MENU_THEME,
    STR_MENU_BRIGHT_DAY,
    STR_MENU_BRIGHT_NIGHT,
    STR_MENU_ANIMATIONS,
    STR_MENU_ABOUT,
    STR_MENU_SERVICE,
    STR_THEME_AUTO,
    STR_THEME_DAY,
    STR_THEME_NIGHT,
    STR_SVC_TITLE,
    STR_SVC_TRACTOR,
    STR_SVC_AXLES,
    STR_SVC_RADIO,
    STR_SVC_MODEM,
    STR_SVC_VIB,
    STR_SVC_SELFTEST,
    STR_SVC_HOLD_HINT,
    STR_SELFTEST_TITLE,
    STR_SELFTEST_OK,
    STR_WARN_BADGE,
    STR_NO_DATA_DASH,
    STR_SENSOR_OPEN_SHORT,
    STR_BACK_HINT,
    STR_TRACTOR_LOST_TITLE,
    STR_BOTH_LOST_TITLE,
    STR_BOTH_LOST_HINT,
    STR_YELLOW_LOST_HINT,
    STR_TEMP_SENSOR_FAULT,
    STR_TEMP_SENSOR_AND_LOST,
    STR_RED_METRICS_LOST_FMT,
    STR_RED_TEMP_LOST_FMT,
    STR_RED_METRICS_FMT,
    STR_MUTED_TITLE,
    STR_MUTED_HINT,
    STR_CHECK_BEARING,
    STR_WAITING,
    STR_COUNT
};

inline const char* tr(StrKey key) {
    static constexpr const char* kStrings[STR_COUNT] = {
        "TechBIT",                                // STR_BRAND
        "ДЕМО",                                   // STR_DEMO_BADGE
        "Усе добре",                              // STR_ALL_OK
        "Найгарячіше колесо",                     // STR_HOTTEST_WHEEL
        "Найбільша різниця на осі",               // STR_MAX_DELTA
        "Різниця на осі",                         // STR_AXLE_DELTA
        "Вібрація",                               // STR_VIBRATION
        "норма",                                  // STR_VIB_NORM
        "підвищена",                              // STR_VIB_ELEVATED
        "висока",                                 // STR_VIB_HIGH
        "датчик не чути",                         // STR_VIB_SILENT
        "Закріплено (60 с)",                      // STR_PINNED_60S
        "СТІЙ",                                   // STR_STOP_BIG
        "Натисни ручку — почув",                  // STR_PRESS_ACK
        "Почув · Крути ручку для схеми",          // STR_ACKED_HINT
        "Прилад не налаштовано",                  // STR_UNCONFIGURED_TITLE
        "Натисни ручку, щоб прив'язати тягач",    // STR_UNCONFIGURED_HINT
        "Тягач",                                  // STR_TRACTOR
        "Причіп",                                 // STR_TRAILER
        "вісь",                                   // STR_AXLE_WORD
        "ліве",                                   // STR_LEFT_WHEEL
        "праве",                                  // STR_RIGHT_WHEEL
        "Без причепа",                            // STR_NO_TRAILER
        "Новий причіп %s?",                       // STR_NEW_TRAILER_FMT
        "Так",                                    // STR_YES
        "Ні",                                     // STR_NO
        "Слабка зарядка або кабель",              // STR_LOW_VBUS_TITLE
        "Перевір живлення USB-C (нижче 4,6 В)",   // STR_LOW_VBUS_HINT
        "Немає ключа парку",                      // STR_NO_KEY_TITLE
        "Потрібне налаштування через USB",        // STR_NO_KEY_HINT
        "Немає зв'язку з причепом",               // STR_TRAILER_LOST_TITLE
        "Модуль мовчить понад 2 хв",              // STR_TRAILER_LOST_HINT
        "Меню",                                   // STR_MENU_TITLE
        "Причіп",                                 // STR_MENU_TRAILER
        "Тема",                                   // STR_MENU_THEME
        "Яскравість дня",                         // STR_MENU_BRIGHT_DAY
        "Яскравість ночі",                        // STR_MENU_BRIGHT_NIGHT
        "Анімації",                               // STR_MENU_ANIMATIONS
        "Про прилад",                             // STR_MENU_ABOUT
        "Сервіс",                                 // STR_MENU_SERVICE
        "Авто",                                   // STR_THEME_AUTO
        "День",                                   // STR_THEME_DAY
        "Ніч",                                    // STR_THEME_NIGHT
        "Сервіс",                                 // STR_SVC_TITLE
        "Тягач",                                  // STR_SVC_TRACTOR
        "Осі причепа",                            // STR_SVC_AXLES
        "Сигнал модулів",                         // STR_SVC_RADIO
        "Модем і GNSS",                           // STR_SVC_MODEM
        "Числа вібрації",                         // STR_SVC_VIB
        "Самоперевірка",                          // STR_SVC_SELFTEST
        "Тримай ручку 3 с",                       // STR_SVC_HOLD_HINT
        "Самоперевірка",                          // STR_SELFTEST_TITLE
        "Екран · Базер · Шифрування OK",          // STR_SELFTEST_OK
        "УВАГА",                                  // STR_WARN_BADGE
        "—",                                      // STR_NO_DATA_DASH
        "Датчик!",                                // STR_SENSOR_OPEN_SHORT
        "Кнопка — назад",                         // STR_BACK_HINT
        "Немає зв'язку з тягачем",                // STR_TRACTOR_LOST_TITLE
        "Немає зв'язку з модулями",               // STR_BOTH_LOST_TITLE
        "Модулі мовчать понад 2 хв",              // STR_BOTH_LOST_HINT
        "Немає зв'язку · Натисни ручку",          // STR_YELLOW_LOST_HINT
        "Датчик температури!",                    // STR_TEMP_SENSOR_FAULT
        "Датчик! · Немає зв'язку",                // STR_TEMP_SENSOR_AND_LOST
        "%.0f°C  ·  Δ +%.0f°C  ·  Немає зв'язку", // STR_RED_METRICS_LOST_FMT
        "%.0f°C  ·  Немає зв'язку",               // STR_RED_TEMP_LOST_FMT
        "%.0f°C  ·  різниця +%.0f°C",             // STR_RED_METRICS_FMT
        "Тривоги вимкнено",                       // STR_MUTED_TITLE
        "Пробний режим: лише запис",              // STR_MUTED_HINT
        "Перевір підшипник",                      // STR_CHECK_BEARING
        "Очікування даних..."                     // STR_WAITING
    };
    const uint8_t idx = static_cast<uint8_t>(key);
    return (idx < static_cast<uint8_t>(STR_COUNT)) ? kStrings[idx] : "";
}

// Spec Section 8.2: Driver-friendly Ukrainian reason translation
inline const char* trReason(uint8_t reasonCode) {
    switch (static_cast<blelr2::ReasonCode>(reasonCode)) {
        case blelr2::REASON_TEMP_CRITICAL_BRAKE:
            return "Колесо перегріте. Можливо, заклинило гальмо";
        case blelr2::REASON_TEMP_DELTA_HIGH:
            return "Колесо гарячіше за сусіднє";
        case blelr2::REASON_ML_BEARING_IMPULSE:
            return "Удари в підшипнику";
        case blelr2::REASON_BASELINE_ZSCORE:
            return "Вібрація вища, ніж зазвичай";
        case blelr2::REASON_VIB_SPIKE:
            return "Сильна вібрація";
        case blelr2::REASON_SENSOR_WEAK_SIGNAL:
            return "Датчик не чути. Перевір кабель";
        case blelr2::REASON_AXLE_TEMP_HIGH:
            return "Уся вісь гарячіша за іншу. Перевір гальма";
        case blelr2::REASON_ALL_WHEELS_HOT:
            return "Усі колеса гарячі. Дай гальмам охолонути";
        default:
            return "";
    }
}

// The vibration alarm that is over, for the page "check the bearing"
inline const char* trPastReason(uint8_t reasonCode) {
    switch (static_cast<blelr2::ReasonCode>(reasonCode)) {
        case blelr2::REASON_ML_BEARING_IMPULSE:
            return "Були удари в підшипнику";
        case blelr2::REASON_BASELINE_ZSCORE:
            return "Була підвищена вібрація";
        case blelr2::REASON_VIB_SPIKE:
            return "Була сильна вібрація";
        default:
            return "";
    }
}

inline void formatWheelLocationUk(bool isTrailer, uint8_t axleNum, bool isRight, char* out, size_t cap) {
    std::snprintf(out, cap, "%s · %s %u · %s",
                  tr(isTrailer ? STR_TRAILER : STR_TRACTOR),
                  tr(STR_AXLE_WORD),
                  static_cast<unsigned>(axleNum),
                  tr(isRight ? STR_RIGHT_WHEEL : STR_LEFT_WHEEL));
}

} // namespace ui
} // namespace techbit
