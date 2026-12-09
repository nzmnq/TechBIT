#pragma once

#include <cstdint>

namespace techbit {

// ============================================================================
// ПАНЕЛЬ НАЛАШТУВАНЬ ПОРОГІВ ТА МНОЖНИКІВ ДЛЯ ТЕСТУВАННЯ (TechBIT v2.3)
// ----------------------------------------------------------------------------
// УСІ тригери спрацювання, множники та фільтри винесені сюди — на самий верх!
// Змінюй потрібну цифру тут перед тестуванням (або без перепрошивки через CLI
// `cfg {...}` на S3 Master). Усі величини в метричних одиницях (°C, мм/с, мс).
// ============================================================================

// --- 1. КЛАС АВТО ЗА ЗАМОВЧУВАННЯМ -----------------------------------------
static constexpr bool     kDefaultVehicleIsCrossover   = true;   // true = Hyundai Santa Fe (кросовер MVP), false = Фура 40 т

// --- 2. ЗАКЛИНИВШІ ГАЛЬМА ТА ПЕРЕГРІВ (ТЕМПЕРАТУРА, °C) --------------------
static constexpr float    kDefaultTempWarnC            = 70.0f;  // Абсолютна температура колеса -> ЖОВТИЙ (попередження)
static constexpr float    kDefaultTempCritC            = 95.0f;  // Критична температура колеса -> ЧЕРВОНИЙ + зумер
static constexpr float    kDefaultAxleTempDeltaWarnC   = 18.0f;  // Різниця ΔT між лівим і правим колесом -> ЖОВТИЙ (15..20°C)
static constexpr float    kDefaultAxleTempDeltaCritC   = 35.0f;  // Критична різниця ΔT ліве vs праве -> ЧЕРВОНИЙ + зумер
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
static constexpr float    kBaselineMinMovingRmsMmS     = 0.40f;  // Нижче 0.40 мм/с — стоянка / фон АЦП (реальний заїзд Santa Fe: 0.24..0.32 мм/с)
static constexpr float    kMinActiveVibForMlMmS        = 0.42f;  // Нижче 0.42 мм/с ігноруємо kurtosis/HF/crest (захист від шуму АЦП і відклеєного датчика)

// --- 5. ФОРМА СИГНАЛУ / ML-ОЗНАКИ (НЕ ЗАЛЕЖАТЬ ВІД ВАГИ АВТО) --------------
static constexpr float    kDefaultKurtosisWarn         = 5.50f;  // Різкість мікроударів підшипника (у русі норма ~2.7..3.0, скол >= 5.5)
static constexpr float    kKurtosisZDriftSupport       = 4.50f;  // Допоміжний поріг різкості ударів у парі з Z-score
static constexpr float    kKurtosisHotSideBonusMmS     = 1.50f;  // Пріоритет вибору хворого колеса в парі L/R (лише якщо rms >= kMinActiveVibForMlMmS!)
static constexpr float    kDefaultHfEnergyWarn         = 0.78f;  // Частка ВЧ 600..4500 Гц (заїзд Santa Fe: здорова їзда ~0.64, писк підшипника >= 78%)
static constexpr float    kShadowHfEnergyMin           = 0.72f;  // Частка високих частот для раннього тихого Shadow Mode (72%)

// --- 6. САМОНАВЧАННЯ НОРМІ АВТО (AUTO-BASELINE + Z-SCORE) ------------------
static constexpr bool     kDefaultAutoBaselineEnabled  = true;   // Автоматично вивчати здорову норму кожного колеса
static constexpr uint32_t kDefaultBaselineMinSamples   = 25U;    // Скільки спокійних кадрів руху (~25 с) треба, щоб норма вважалася вивченою
static constexpr uint32_t kBaselineWarmupSamples       = 600U;   // Перші 600 кадрів — точне накопичення (Welford), далі плавна адаптація
static constexpr float    kBaselineSlowAlpha           = 0.002f; // Швидкість плавного підлаштування після прогріву (0.2% за кадр)
static constexpr float    kDefaultZScoreWarn           = 3.50f;  // Стрибок на +3.5σ вище власної норми колеса -> ЖОВТИЙ
static constexpr float    kDefaultZScoreCrit           = 6.00f;  // Критичний стрибок +6.0σ вище власної норми -> ЧЕРВОНИЙ
static constexpr float    kZScoreBearingSupport        = 2.50f;  // Допоміжний Z-score у парі з ударами/писком та для Shadow Mode
static constexpr float    kBaselineFreezeZFactor       = 0.75f;  // Якщо Z >= 0.75 * zScoreWarn -> заморозити норму, щоб не звикнути до поломки
static constexpr float    kCrossoverBaselineStdFloor   = 0.14f;  // Мінімальний коридор норми (σ) для тихого кросовера
static constexpr float    kTruckBaselineStdFloor       = 0.30f;  // Мінімальний коридор норми (σ) для 40-тонної фури

// --- 7. ФІЛЬТРИ ЯМ ТА СПОКІЙНОЇ ДОРОГИ -------------------------------------
static constexpr float    kPotholeCrestThreshold       = 8.50f;  // Різкий разовий удар (peak/rms >= 8.5, заїзд Santa Fe: рівна дорога ~5.8, яма >= 8.5)
static constexpr float    kPotholeMaxTempDeltaC        = 10.0f;  // Якщо ΔT >= 10°C, удар НЕ списуємо на яму
static constexpr float    kCalmFrameMaxTempDeltaC      = 12.0f;  // Кадр вважається спокійним для навчання норми, лише якщо ΔT < 12°C

// --- 8. ТАЙМЕРИ ПІДТВЕРДЖЕННЯ ТРИВОГ ТА ТИХИЙ РЕЖИМ ------------------------
static constexpr uint32_t kDefaultYellowConfirmMs      = 60000;  // Тривалість аномалії для ЖОВТОГО (60 с; для швидких тестів можна 5000..10000)
static constexpr uint32_t kDefaultRedConfirmMs         = 5000;   // Тривалість критики для ЧЕРВОНОГО + зумера (5 с)
static constexpr bool     kDefaultShadowModeEnabled    = true;   // Тихий режим Shadow Mode (пише події у Чорну скриньку без тривоги водію)

// ============================================================================
// Versioning & Protocol Identity (Software Spec Section 6.4)
// ============================================================================
static constexpr uint8_t     kProtocolVersion    = 1;
static constexpr const char* kFirmwareVersion    = "2.3.1-sf-cal";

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
