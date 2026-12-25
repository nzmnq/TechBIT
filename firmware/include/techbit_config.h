#pragma once

#include <cstdint>

// ============================================================================
// Optional hardware (compile-time). Override with -D in platformio.ini.
// Default 1 keeps the full v2 feature set; the first MVP boards set them to 0
// because the hardware is not fitted (see board_pins.h).
// ============================================================================
// Temperature pipeline switch (0 = vibration-only MVP v1; 1 = full thermal + vibration for v2)
#ifndef TECHBIT_ENABLE_TEMP
#define TECHBIT_ENABLE_TEMP 1
#endif
// Cabin master (S3_Master_Hub rev 1.0 has only CAN + TFT + microSD wired)
#ifndef TECHBIT_ENABLE_LTE
#define TECHBIT_ENABLE_LTE 1          // LTE modem on UART1 + LittleFS offline queue
#endif
#ifndef TECHBIT_ENABLE_STATUS_LEDS
#define TECHBIT_ENABLE_STATUS_LEDS 1  // Green / yellow / red cabin LEDs
#endif
#ifndef TECHBIT_ENABLE_BUZZER
#define TECHBIT_ENABLE_BUZZER 1       // Critical (RED) buzzer
#endif
// Axle node (Wheel_Sensor_Amplifier rev 1.0: single piezo on GPIO2, vibration-only MVP)
#ifndef TECHBIT_NODE_HAS_RIGHT_VIB
#define TECHBIT_NODE_HAS_RIGHT_VIB 1  // Second piezo channel (right wheel)
#endif
#ifndef TECHBIT_NODE_HAS_NTC
#define TECHBIT_NODE_HAS_NTC 1        // Analog NTC temperature inputs (left + right)
#endif
#ifndef ENABLE_SHT40
#define ENABLE_SHT40 TECHBIT_ENABLE_TEMP
#endif

namespace techbit {

// ============================================================================
// ПАНЕЛЬ НАЛАШТУВАНЬ ПОРОГІВ ТА МНОЖНИКІВ ДЛЯ ТЕСТУВАННЯ (TechBIT v2.4)
// ----------------------------------------------------------------------------
// УСІ тригери спрацювання, множники та фільтри винесені сюди — на самий верх!
// Змінюй потрібну цифру тут перед тестуванням (або без перепрошивки через CLI
// `cfg {...}` на S3 Master — зміни автоматично зберігаються в NVS).
// Усі величини в метричних одиницях (°C, мм/с, мс).
// Відкалібровано за реальним дорожнім заїздом Hyundai Santa Fe (06.12.2026).
// ============================================================================

// --- 1. КЛАС АВТО ЗА ЗАМОВЧУВАННЯМ -----------------------------------------
// main_module_v2 (24 В рама тягача/причепа) стартує з порогами фури;
// v1 MVP (s3_master на Hyundai Santa Fe) стартує з порогами кросовера.
#ifndef TECHBIT_DEFAULT_VEHICLE_CROSSOVER
#if defined(TECHBIT_ROLE_MAIN_V2) && TECHBIT_ROLE_MAIN_V2
#define TECHBIT_DEFAULT_VEHICLE_CROSSOVER 0
#else
#define TECHBIT_DEFAULT_VEHICLE_CROSSOVER 1
#endif
#endif
static constexpr bool     kDefaultVehicleIsCrossover   = (TECHBIT_DEFAULT_VEHICLE_CROSSOVER != 0);

// --- 2. ЗАКЛИНИВШІ ГАЛЬМА ТА ПЕРЕГРІВ (ТЕМПЕРАТУРА, °C) --------------------
// Нагріте колесо саме по собі ще не поломка: на довгому спуску гарячі всі. Тому колесо порівнюється
// з парою на осі, а вісь з іншою віссю того самого тягача чи причепа.
static constexpr float    kDefaultTempWarnC            = 70.0f;  // Поріг ЖОВТОГО, коли порівняти нема з чим (працює одна термопара)
static constexpr float    kDefaultTempCritC            = 95.0f;  // ЧЕРВОНИЙ: колесо таке гаряче І помітно гарячіше за інші (або порівняти нема з чим)
static constexpr float    kDefaultAxleTempDeltaWarnC   = 18.0f;  // Різниця ΔT між лівим і правим колесом -> ЖОВТИЙ (15..20°C)
static constexpr float    kDefaultAxleTempDeltaCritC   = 35.0f;  // Критична різниця ΔT ліве vs праве -> ЧЕРВОНИЙ + зумер
static constexpr float    kDefaultCrossAxleDeltaWarnC  = 30.0f;  // Уся вісь гарячіша за іншу вісь -> ЖОВТИЙ (клинять обидва колеса осі)
static constexpr float    kDefaultCrossAxleDeltaCritC  = 50.0f;  // Те саме -> ЧЕРВОНИЙ, якщо вісь ще й гарячіша за kDefaultTempCritC
static constexpr float    kDefaultEvenHeatWarnC        = 120.0f; // Рівно гарячі всі колеса -> ЖОВТИЙ (від ~121°C ризик для підшипника)
static constexpr float    kDefaultEvenHeatCritC        = 140.0f; // Рівно гарячі всі колеса -> ЧЕРВОНИЙ
static constexpr uint32_t kEvenHeatLongMs              = 1800000U; // Усі колеса понад kDefaultTempCritC пів години -> ЖОВТИЙ (на спуск уже не схоже)
static constexpr float    kTempGapGrowth               = 0.35f;  // Що гарячіші колеса, то більша різниця нормальна: +0.35°C на кожен градус...
static constexpr float    kTempGapGrowthStartC         = 40.0f;  // ...понад 40°C холоднішого колеса чи осі
static constexpr float    kTempHoldFactor              = 0.88f;  // Тривога тримається, доки температура не впаде нижче 0.88 порогу
static constexpr float    kTempHotSideWinDeltaC        = 3.0f;   // Якщо ΔT >= 3°C, гарячіше колесо визначається по температурі (інакше по вібрації)
static constexpr float    kShadowTempDeltaFactor       = 0.65f;  // Множник ΔT для тихого Shadow Mode (0.65 * 18°C = 11.7°C)

// --- 3. МНОЖНИКИ ПЕРЕКОСУ ВІБРАЦІЇ (ЛІВЕ VS ПРАВЕ КОЛЕСО, У РАЗАХ) ---------
static constexpr float    kVibRatioCobblestoneMax      = 1.35f;  // Якщо обидва колеса гудуть майже однаково (< 1.35x) -> бруківка
static constexpr float    kVibRatioBearingMin          = 1.45f;  // Мін. перекіс L/R для ранньої ознаки підшипника (ML_BEARING_IMPULSE)
static constexpr float    kVibRatioZDriftMin           = 1.50f;  // Мін. перекіс L/R для тривоги по відхиленню від норми (Z-score)
static constexpr float    kVibRatioBaselineFreeze      = 1.55f;  // Вище 1.55x самонавчання норми (Auto-Baseline) стає на паузу
static constexpr float    kDefaultShadowVibRatio       = 1.65f;  // Перекіс для тихого запису Shadow Mode (без тривоги водію)
static constexpr float    kDefaultVibDeltaRatioWarn    = 2.20f;  // Жорсткий перекіс (у 2.2 раза гучніше за пару/сусідні осі) -> тривога

// --- 4. АБСОЛЮТНА СИЛА ВІБРАЦІЇ (RMS, мм/с) --------------------------------
static constexpr float    kDefaultVibWarnRmsMmS        = 3.50f;  // Класичний поріг вібрації (фура) -> ЖОВТИЙ
static constexpr float    kDefaultVibCritRmsMmS        = 6.50f;  // Критична вібрація -> ЧЕРВОНИЙ + зумер
static constexpr float    kCrossoverRoughRoadCapMmS    = 2.40f;  // Поріг бруківки для тихішої підвіски кросовера (Hyundai Santa Fe)
static constexpr float    kCrossoverVibFloorMmS        = 0.30f;  // Мінімальна «підлога» середньої вібрації кросовера (захист від ділення на 0)
static constexpr float    kTruckVibFloorMmS            = 0.80f;  // Мінімальна «підлога» середньої вібрації 40-тонної фури
static constexpr float    kCrossoverSideVibFloorMmS    = 0.25f;  // Підлога тихого колеса в парі L/R (кросовер)
static constexpr float    kTruckSideVibFloorMmS        = 0.60f;  // Підлога тихого колеса в парі L/R (фура)

// --- 5. АДАПТИВНИЙ ДЕТЕКТОР РУХУ ТА СЛАБКОГО/ВІДКЛЕЄНОГО ДАТЧИКА -----------
// Автоматично вивчає рівень шуму датчика на стоянці (idleFloor) і перевіряє,
// чи колесо реально котиться, а також чи не "глухий" один із п'єзодатчиків.
// Якщо відома швидкість з кабіни (GPS), рух визначається за нею, а не за вібрацією.
static constexpr float    kMovingSpeedKmh              = 5.0f;   // Від цієї швидкості колесо котиться
static constexpr float    kBaselineMinSpeedKmh         = 30.0f;  // Норма вчиться лише від цієї швидкості
static constexpr float    kRollingNormShare            = 0.60f;  // GPS каже «стоїмо», а вібрація >= 60% вивченої норми: колесо котиться, GPS не віримо
static constexpr float    kMotionRatio                 = 1.60f;  // Рух: RMS >= 1.6x від власного шуму стоянки (idleFloor)
static constexpr float    kMotionMarginCrossMmS        = 0.12f;  // Або приріст вище idleFloor на +0.12 мм/с (кросовер)
static constexpr float    kMotionMarginTruckMmS        = 0.30f;  // Або приріст вище idleFloor на +0.30 мм/с (фура)
static constexpr uint32_t kActivityWindowMs            = 120000U;// Вікно перевірки активності датчика (120 с)
static constexpr float    kSilentOwnRangeMax           = 1.50f;  // Якщо свій max/min за вікно <= 1.5x (не реагує на дорогу)
static constexpr float    kSilentPartnerRangeMin       = 3.00f;  // ...поки сусід по осі або інша вісь розгойдується >= 3.0x -> підозра на слабкий датчик
static constexpr uint8_t  kSilentWindowsToFlag         = 2U;     // 2 вікна підряд -> ставимо прапор SENSOR_WEAK_SIGNAL

// --- 6. ML-ОЗНАКИ ПІДШИПНИКА (РІЗКІСТЬ УДАРІВ + ВИСОКОЧАСТОТНИЙ ПИСК) ------
// На реальній Santa Fe з ВАЗ-датчиком детонації у русі:
//   kurtosis p50=2.80, p99=4.60; hf_energy p50=0.64, p95=0.78.
static constexpr float    kDefaultKurtosisWarn         = 5.50f;  // Різкість ударів у русі (норма ~2.8..4.6, раковина підшипника >= 5.5)
static constexpr float    kKurtosisHotSideBonus        = 1.50f;  // Бонус вибору хворого колеса в русі, якщо kurtosis >= порогу
static constexpr float    kDefaultHfEnergyWarn         = 0.80f;  // Частка ВЧ писку 600..4500 Гц (вище p95=0.78 здорового ДД)
static constexpr float    kShadowHfEnergyMin           = 0.74f;  // Поріг ВЧ писку для тихого Shadow Mode (замість старого 0.45)

// --- 7. САМОНАВЧАННЯ НОРМИ КОЛЕСА (AUTO-BASELINE WELFORD Z-SCORE) ----------
static constexpr bool     kDefaultAutoBaselineEnabled  = true;   // Увімкнути самонавчання норми під конкретне авто
static constexpr uint32_t kDefaultBaselineMinSamples   = 120U;   // Скільки секунд РУХУ треба, щоб норма колеса стала готовою (2 хв)
static constexpr uint32_t kBaselineMatureSamples       = 3600U;  // Після години РУХУ норма більше не змінюється: інакше вона звикає до зносу
static constexpr float    kBaselineRoadRiseMaxRatio    = 1.25f;  // Обидва колеса голосніші разом (< 1.25x між ними) -> це дорога чи швидкість, вчимось далі
static constexpr float    kBaselineMinSampleRmsMmS     = 0.08f;  // Абсолютний мінімум RMS (додатково до адаптивного прапора moving)
static constexpr float    kDefaultZScoreWarn           = 3.50f;  // Відхилення +3.5σ вище власної норми (з підтвердженням пари) -> ЖОВТИЙ
static constexpr float    kDefaultZScoreCrit           = 6.00f;  // Критичний стрибок +6.0σ вище норми -> ЧЕРВОНИЙ
static constexpr float    kZScoreShadowSupport         = 2.50f;  // Допоміжний Z-score для раннього Shadow Mode
static constexpr float    kBaselineFreezeZFactor       = 0.75f;  // Якщо Z >= 0.75 * zScoreWarn -> заморозити норму, щоб не звикнути до поломки
static constexpr float    kCrossoverBaselineStdFloor   = 0.14f;  // Мінімальний коридор норми (σ) для тихого кросовера
static constexpr float    kTruckBaselineStdFloor       = 0.30f;  // Мінімальний коридор норми (σ) для 40-тонної фури

// --- 8. ФІЛЬТРИ ЯМ ТА СПОКІЙНОЇ ДОРОГИ -------------------------------------
// На реальній Santa Fe у русі: crest p50=6.10, p95=8.20, реальні ями >= 8.50.
static constexpr float    kPotholeCrestThreshold       = 8.50f;  // Різкий разовий удар (peak/rms >= 8.5 -> POTHOLE_GUARD)
static constexpr float    kPotholeMaxTempDeltaC        = 10.0f;  // Якщо ΔT >= 10°C, удар НЕ списуємо на яму
static constexpr float    kCalmFrameMaxTempDeltaC      = 12.0f;  // Кадр спокійний для навчання норми, лише якщо ΔT < 12°C

// --- 9. ТАЙМЕРИ ПІДТВЕРДЖЕННЯ ТРИВОГ ТА ТИХИЙ РЕЖИМ ------------------------
static constexpr uint32_t kDefaultYellowConfirmMs      = 60000;  // Тривалість аномалії для ЖОВТОГО (60 с; для тестів можна 5000..10000)
static constexpr uint32_t kDefaultRedConfirmMs         = 5000;   // Тривалість критики для ЧЕРВОНОГО + зумера (5 с)
static constexpr uint32_t kAlarmClearMs                = 60000U; // Тривога гасне після стількох мс спокою поспіль, щоб «Стій» не блимало
static constexpr uint32_t kAlarmAckCalmMs              = 10000U; // Після стількох мс спокою тривогу можна зняти кнопкою, не чекаючи решти
static constexpr uint32_t kAlarmClearParkedDiv         = 10U;    // Вібрацію на стоянці не почути: там спокій рахується в 10 разів повільніше
static constexpr bool     kDefaultShadowModeEnabled    = true;   // Тихий режим Shadow Mode (пише події у Чорну скриньку без тривоги водію)

// ============================================================================
// Versioning & Protocol Identity (Software Spec Section 6.4)
// ============================================================================
static constexpr uint8_t     kProtocolVersion    = 1;
static constexpr const char* kFirmwareVersion    = "2.5.0-mvp";
static constexpr const char* kDefaultIngestUrl   = "";  // Порожньо: дані нікуди не йдуть, доки сервер не задано командою `set url`

// ============================================================================
// CAN Bus & ESP-NOW Link Configuration (Hardware Spec Section 2)
// ============================================================================
static constexpr uint32_t kCanBitrateBps          = 500000;
static constexpr uint8_t  kEspNowChannel          = 6;      // Fixed channel (no Wi-Fi router needed)
static constexpr bool     kEspNowUseLongRange     = true;   // 802.11 LR mode for metal truck resilience
static constexpr bool     kEspNowEnableEncryption = true;   // Hardware AES-128 CCMP encryption
static constexpr uint32_t kNodeOfflineTimeoutMs   = 5000;   // Detect cut/unplugged C3 harness on STO

// Shared AES-128 Primary Master Key (PMK) & Local Master Key (LMK) for fleet pairing
// In production, provision per-organization keys during factory/BLE setup.
static constexpr uint8_t kEspNowPmk[16] = {
    'T','e','c','h','B','I','T','_','P','M','K','_','2','0','2','6'
};
static constexpr uint8_t kEspNowLmk[16] = {
    'T','e','c','h','B','I','T','_','A','E','S','1','2','8','K','Y'
};

// ============================================================================
// Edge Acquisition & DSP on ESP32-C3 Axle Nodes
// ============================================================================
static constexpr uint32_t kAdcPerChannelVibHz     = 10000;  // 10 kSPS per L/R vibration channel
static constexpr uint16_t kDspFftSize             = 256;    // 256 pts @ 10 kSPS = 25.6 ms (~39.06 Hz/bin)
static constexpr uint32_t kNodeTelemetryPeriodMs  = 1000;   // 1 Hz normal telemetry over CAN
static constexpr uint32_t kNodeHeartbeatPeriodMs  = 2500;   // 2.5 s node health heartbeat
static constexpr float    kAdcFullScaleMv         = 2550.0f;
static constexpr uint16_t kAdcMaxCounts           = 4095;
static constexpr uint8_t  kC3BurstRingFrames      = 24;     // Short local C3 burst ring buffer

// ============================================================================
// S3 Black Box, Cloud Telemetry & Installer BLE Service Mode
// ============================================================================
static constexpr uint8_t  kMaxTrackedNodes        = 12;     // Up to 12 C3 axle nodes (~24 wheels)
static constexpr uint16_t kBlackBoxRingCapacity   = 180;    // 3 minutes @ 1 snapshot/sec
static constexpr uint32_t kLteHeartbeatPeriodMs   = 60000;  // 1-min lightweight summary (saves SIM traffic)
static constexpr uint32_t kBleServiceTimeoutMs    = 900000; // 15-min installer BLE auto-shutoff

} // namespace techbit
