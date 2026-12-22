#include "truck.h"

#include <algorithm>
#include <cmath>

namespace {
constexpr float kPi = 3.14159265f;
constexpr float kG = 9.81f;
constexpr float kFs = 32000.0f;

} // namespace

float Rng::table_[4096];
static const bool g_tableReady = [] {
    Rng r(77);
    double sum2 = 0;
    for (float& x : Rng::table_) {
        const float u = std::max(1e-7f, r.uni());
        x = std::sqrt(-2.0f * std::log(u)) * std::cos(2.0f * kPi * r.uni());
        sum2 += static_cast<double>(x) * static_cast<double>(x);
    }
    const auto k = static_cast<float>(1.0 / std::sqrt(sum2 / 4096.0));
    for (float& x : Rng::table_) x *= k;
    return true;
}();
float Rng::expo() { return -std::log(std::max(1e-7f, uni())); }

// --- Road -----------------------------------------------------------------------------------------
Road::Road(uint64_t seed) {
    // A made-up route: plain, a climb from km 38, a 6 % descent of 6 km from km 52, then plain again.
    Rng r(seed + 500);
    double km = 0;
    auto add = [&](double lenKm, float grade, float limit, RoadKind kind = ROAD_ASPHALT) {
        segs_.push_back({km * 1000, lenKm * 1000, grade, limit, kind});
        km += lenKm;
    };
    auto rolling = [&](double toKm) {
        while (km < toKm - 0.4) {
            const double len = std::min(toKm - km, 0.8 + 1.6 * static_cast<double>(r.uni()));
            add(len, 0.018f * (r.uni() - 0.5f), 82);
        }
        if (toKm > km) add(toKm - km, 0, 82);
    };
    add(0.6, 0, 50, ROAD_TOWN);
    rolling(14);
    add(1.6, 0, 50, ROAD_TOWN);
    rolling(30);
    add(1.2, 0.002f, 50, ROAD_TOWN);
    rolling(38);
    add(5, 0.018f, 82);
    add(1.2, 0.004f, 50, ROAD_TOWN);
    add(7.8, 0.026f, 82);
    add(6, -0.06f, 58);
    add(1.4, -0.01f, 50, ROAD_TOWN);
    rolling(90);
    while (km < 400) {
        add(1.4, 0, 50, ROAD_TOWN);
        rolling(km + 16);
    }
    refresh();
}

void Road::refresh() {
    elev_.assign(segs_.size(), 0.0);
    double e = 300;
    for (size_t i = 0; i < segs_.size(); ++i) {
        elev_[i] = e;
        e += segs_[i].lenM * static_cast<double>(segs_[i].grade);
    }
}

const RoadSeg& Road::at(double m) const {
    const auto it = std::upper_bound(segs_.begin(), segs_.end(), m, [](double x, const RoadSeg& s) { return x < s.fromM; });
    return it == segs_.begin() ? segs_.front() : *(it - 1);
}

double Road::elevation(double m) const {
    const RoadSeg& s = at(m);
    return elev_[static_cast<size_t>(&s - segs_.data())] + (std::min(m, s.fromM + s.lenM) - s.fromM) * static_cast<double>(s.grade);
}

void Road::insert(double atM, double lenM, float grade, float limitKmh, RoadKind kind) {
    std::vector<RoadSeg> out;
    for (const RoadSeg& s : segs_) {
        if (s.fromM + s.lenM <= atM || s.fromM > atM) {
            out.push_back(s);
            continue;
        }
        const double a = atM - s.fromM;
        if (a > 1) out.push_back({s.fromM, a, s.grade, s.limitKmh, s.kind});
        out.push_back({0, lenM, grade, limitKmh, kind});
        if (s.lenM - a > 1) out.push_back({0, s.lenM - a, s.grade, s.limitKmh, s.kind});
    }
    double pos = 0;
    for (RoadSeg& s : out) {
        s.fromM = pos;
        pos += s.lenM;
    }
    segs_ = std::move(out);
    refresh();
}

float Road::targetKmh(double m) const {
    float lim = at(m).limitKmh;
    for (double ahead = 25; ahead <= 500; ahead += 25) { // comfortable 0.6 m/s2 into a lower limit
        const float l = at(m + ahead).limitKmh / 3.6f;
        lim = std::min(lim, 3.6f * std::sqrt(l * l + 2.0f * 0.6f * static_cast<float>(ahead)));
    }
    return lim;
}

// --- Truck ----------------------------------------------------------------------------------------
float* TruckParams::find(const std::string& name) {
#define X(field, value) if (name == #field) return &field;
    TRUCK_PARAMS(X)
#undef X
    return nullptr;
}

Truck::Truck(uint64_t seed, TruckParams params) : road(seed), P(params), rng_(seed) {
    for (Wheel& w : wheels) {
        w.brakeShare = 1.0f + 0.04f * rng_.gauss();
        w.vibGain = 1.0f + 0.10f * rng_.gauss();
        w.sensitivity = 1.0f + 0.10f * rng_.gauss();   // knock sensor charge per g
        w.tcOffsetC = 0.5f * rng_.gauss();             // K class 1 pairs from one batch
    }
}

float Truck::seatTemp(const Wheel& w) const {
    const float p = std::clamp(w.sensorPos, 0.0f, 1.0f);
    return p < 0.5f ? w.carrier + (w.hub - w.carrier) * p * 2.0f : w.hub + (w.beam - w.hub) * (p - 0.5f) * 2.0f;
}

void Truck::heat(Wheel& w, float dt) {
    const float vw = w.lifted ? 0.0f : v, a = ambientC;
    const float kd = w.disc + 273.15f, ka = a + 273.15f;
    w.dragW = (P.pad_drag_n + w.stuck * P.stuck_max_n) * vw;
    const float q = w.brakeW + w.dragW;
    const float rad = 0.6f * 5.67e-8f * P.disc_rad_m2 * (kd * kd * kd * kd - ka * ka * ka * ka);
    const float dc = (P.disc_carrier_w_k + 0.004f * std::max(0.0f, w.disc - 100.0f)) * (w.disc - w.carrier); // radiation grows
    const float dh = P.disc_hub_w_k * (w.disc - w.hub);
    const float ch = P.carrier_hub_w_k * (w.carrier - w.hub);
    const float hb = P.hub_beam_w_k * (w.hub - w.beam);
    const float qb = (P.bearing_n + w.bearing * w.bearing * P.bearing_worn_n) * vw;
    w.disc += dt * (q * P.disc_part - (P.disc_w_k + P.disc_w_k_ms * vw) * (w.disc - a) - rad - dc - dh) / P.disc_j_k;
    w.carrier += dt * (q * (1.0f - P.disc_part) + dc - ch - (P.carrier_w_k + P.carrier_w_k_ms * v) * (w.carrier - a)) / P.carrier_j_k;
    w.hub += dt * (qb + dh + ch - hb - (P.hub_w_k + P.hub_w_k_ms * v) * (w.hub - a)) / P.hub_j_k;
    w.beam += dt * (hb - (P.beam_w_k + P.beam_w_k_ms * v) * (w.beam - a)) / P.beam_j_k;
    const float gs = P.tc_seat_w_k, ga = P.tc_air_w_k_ms * v + 0.01f;
    const float target = (gs * seatTemp(w) + ga * a) / (gs + ga);
    w.tc += (target - w.tc) * (1.0f - std::exp(-dt * (gs + ga) / P.tc_j_k));
}

void Truck::step(float dt) {
    const RoadSeg& s = road.at(pos);
    float target = 0;
    if (engine && wantDrive) {
        target = std::min(road.targetKmh(pos), cruiseKmh) / 3.6f;
        if (s.kind == ROAD_JAM) { // stop and go: 25 s rolling, 20 s standing
            jamT_ += dt;
            target = std::fmod(jamT_, 45.0f) < 25.0f ? std::min(target, 4.0f) : 0.0f;
        }
    }
    const float m = trailerHitched ? P.mass_kg : P.mass_solo_kg;
    const float resist = v > 0.02f ? m * kG * P.roll_coef + 0.6f * P.cda_m2 * v * v : 0.0f;
    float dragN = 0;
    for (int i = 0; i < kWheels; ++i)
        if ((i < 4 || trailerHitched) && !wheels[static_cast<size_t>(i)].lifted) dragN += wheels[static_cast<size_t>(i)].stuck * P.stuck_max_n;
    const float slope = m * kG * s.grade;
    const float wantA = std::clamp((target - v) * 0.6f, target <= 0.0f ? -1.3f : -0.8f, 0.45f);
    const float need = m * wantA + resist + slope + dragN;
    float force = 0;
    engineKw = retarderKw = 0;
    if (need > 0) {
        force = std::min(need, P.engine_kw * 1000.0f * 0.85f / std::max(v, 2.5f));
        engineKw = force * v / 850.0f;
        brakeKw = 0;
    } else {
        const float w = -need * v;
        const float ret = v > 6.0f && engine ? std::min(w, P.retarder_kw * 1000.0f) : 0.0f;
        retarderKw = ret / 1000.0f;
        brakeKw = (w - ret) / 1000.0f;
        force = need;
    }
    accel = (force - resist - slope - dragN) / m;
    if (v <= 0.02f && target <= 0) accel = 0;
    v = std::max(0.0f, v + accel * dt);
    pos += static_cast<double>(v * dt);
    rough_ = std::clamp(rough_ + 0.05f * dt * (1.0f - rough_) + 0.10f * std::sqrt(dt) * rng_.gauss() * (v > 0.5f ? 1.0f : 0.0f), 0.6f, 1.7f);

    // Brake force follows axle load: steer 7.5 t, drive 11.5 t, trailer axles 7 t each
    static constexpr float share[5] = {0.1875f, 0.2875f, 0.175f, 0.175f, 0.175f};
    float sum = 0;
    for (int i = 0; i < kWheels; ++i) {
        const Wheel& w = wheels[static_cast<size_t>(i)];
        if ((i < 4 || trailerHitched) && !w.lifted) sum += share[i / 2] * 0.5f * w.brakeShare;
    }
    for (int i = 0; i < kWheels; ++i) {
        Wheel& w = wheels[static_cast<size_t>(i)];
        const bool here = (i < 4 || trailerHitched) && !w.lifted;
        w.brakeW = here ? brakeKw * 1000.0f * share[i / 2] * 0.5f * w.brakeShare / sum : 0.0f;
        if (i < 4 || trailerHitched) heat(w, dt);
    }
}

// --- Vibration --------------------------------------------------------------------------------------
void WheelVibration::block(const Truck& t, int wi, float* g, int n) {
    const Wheel& w = t.wheels[static_cast<size_t>(wi)];
    const auto& P = t.P;
    const bool rolling = !w.lifted && t.v > 0.3f && (wi < 4 || t.trailerHitched);
    const float vr = t.kmh() / 80.0f;
    const RoadKind kind = t.road.at(t.pos).kind;
    const bool cobble = kind == ROAD_COBBLE;
    // Level grows a little faster than speed. A lifted wheel still feels the frame.
    const float base = P.vib_g_80 * t.roughness() * w.vibGain * std::pow(std::max(vr, 0.0f), 1.25f) * (w.lifted ? 0.12f : 1.0f);
    env_ += 0.08f * (rng_.gauss() * 0.22f - env_);                    // slow level changes within a second
    const float level = base * std::exp(env_ * 1.6f) + (t.engine && wi < 4 ? 0.006f : 0.0f);
    const float aLow = level * P.vib_low * (cobble ? 3.2f : 1.0f);
    const float aMid = level * P.vib_mid * (cobble ? 1.7f : 1.0f);
    const float aHigh = level * P.vib_high + (rolling ? w.stuck * P.rub_g * vr : 0.0f);
    const float rub = rolling ? w.stuck * P.rub_g * vr : 0.0f;

    const float dtB = static_cast<float>(n) / kFs;
    // Small stones and tread hits: short rings, exponential amplitudes
    if (rolling && rng_.uni() < P.stones_per_s * dtB) ringA_ += level * 2.4f * rng_.expo();
    const float perKm = cobble ? 0.0f : P.potholes_per_km;
    if (rolling && rng_.uni() < perKm * t.v / 1000.0f * dtB) {
        const float hit = (6.0f + 9.0f * rng_.uni()) * vr;
        thumpA_ += hit;
        ringA_ += hit * 0.6f;
    }
    if (rolling && cobble && rng_.uni() < t.v / 0.35f * dtB * 0.4f) ringA_ += level * 1.4f * rng_.expo();

    const float fRot = t.v / (2.0f * kPi * 0.52f);                     // 315/80 R22.5 rolling radius
    const float brgHz = std::max(0.1f, 7.6f * fRot);                   // outer race pass rate of a truck hub bearing
    const float brgG = rolling ? w.bearing * w.bearing * P.bearing_g * std::min(1.2f, vr) : 0.0f;

    // One-pole coefficients at 32 kHz
    constexpr float kLp = 0.0550f;  // 290 Hz
    constexpr float kM1 = 0.36f;    // 2300 Hz
    constexpr float kM2 = 0.105f;   // 560 Hz
    constexpr float kLowGain = 7.2f, kMidGain = 3.1f, kHighGain = 1.35f;
    static const float dRing = std::exp(-1.0f / (0.0040f * kFs)), dThump = std::exp(-1.0f / (0.045f * kFs)), dBrg = std::exp(-1.0f / (0.0011f * kFs));
    static const float wRing = 2.0f * kPi * 950.0f / kFs, wThump = 2.0f * kPi * 62.0f / kFs, wBrg = 2.0f * kPi * 3150.0f / kFs;
    // Locals: otherwise every step waits for the previous one to pass through memory
    float lp1 = lp1_, lp2 = lp2_, mb1 = mb1_, mb2 = mb2_, hp = hp_, ringA = ringA_, ringPh = ringPh_, thumpA = thumpA_, thumpPh = thumpPh_, brgA = brgA_, brgPh = brgPh_, brgNext = brgNext_;
    Rng rng = rng_;
    constexpr float gl = kLowGain, gm = kMidGain * 0.5f, gh = kHighGain * 0.7071f * 0.55f;
    const float cl = aLow * gl, cm = (aMid + rub) * gm, ch = aHigh * gh;
    for (int i = 0; i < n; ++i) {
        const uint32_t r = rng.next(); // two table entries from one draw
        const float x = Rng::table_[r & 4095U], y = Rng::table_[(r >> 12) & 4095U];
        lp1 += kLp * (x - lp1);
        lp2 += kLp * (lp1 - lp2);
        mb1 += kM1 * (y - mb1);
        mb2 += kM2 * (mb1 - mb2);
        const float mid = mb1 - mb2;
        const float high = y - hp;
        hp = y;
        float a = cl * lp2 + cm * mid + ch * high;
        if (ringA > 1e-4f) { ringPh += wRing; a += ringA * std::sin(ringPh); ringA *= dRing; }
        if (thumpA > 1e-3f) { thumpPh += wThump; a += thumpA * std::sin(thumpPh); thumpA *= dThump; }
        if (brgG > 0.0f) {
            brgNext -= 1.0f;
            if (brgNext <= 0.0f) {
                brgNext = kFs / brgHz * (1.0f + 0.015f * rng.gauss());
                brgA += brgG * (0.75f + 0.25f * rng.gauss());
                brgPh = 0;
            }
            brgPh += wBrg;
            a += brgA * std::sin(brgPh);
            brgA *= dBrg;
        }
        g[i] = a;
    }
    lp1_ = lp1; lp2_ = lp2; mb1_ = mb1; mb2_ = mb2; hp_ = hp; ringA_ = ringA; ringPh_ = ringPh; thumpA_ = thumpA; thumpPh_ = thumpPh; brgA_ = brgA; brgPh_ = brgPh; brgNext_ = brgNext;
    rng_ = rng;
}
