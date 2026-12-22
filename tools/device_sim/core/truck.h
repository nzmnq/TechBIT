// The truck and the road: driving, brake heat, wheel-end temperatures, vibration at each sensor bolt.
//
// Everything in TruckParams is an engineering estimate for a loaded 40 t combination, not a
// measurement. It is the part of the simulator to correct first when a real trip is recorded.
#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <vector>

struct Rng { // xoshiro-like small generator, one per consumer so that runs repeat exactly
    explicit Rng(uint64_t seed = 1) : s(seed * 0x9E3779B97F4A7C15ULL + 1) {}
    uint64_t s;
    static float table_[4096]; // normal distribution, filled at start-up
    uint32_t next() {
        s ^= s << 13; s ^= s >> 7; s ^= s << 17;
        return static_cast<uint32_t>(s >> 32);
    }
    float uni() { return static_cast<float>(next()) * 2.3283064e-10f; }
    float gauss() { return table_[next() & 4095U]; }
    float expo();  // mean 1
};

enum RoadKind { ROAD_ASPHALT = 0, ROAD_COBBLE = 1, ROAD_JAM = 2, ROAD_TOWN = 3 };
struct RoadSeg {
    double fromM, lenM;
    float grade;    // + uphill
    float limitKmh;
    RoadKind kind;
};

class Road {
public:
    explicit Road(uint64_t seed);
    const RoadSeg& at(double m) const;
    double elevation(double m) const;
    void insert(double atM, double lenM, float grade, float limitKmh, RoadKind kind); // pushes the rest further
    float targetKmh(double m) const; // limit here, already slowing down for what is ahead
    const std::vector<RoadSeg>& segs() const { return segs_; }

private:
    void refresh();
    std::vector<RoadSeg> segs_;
    std::vector<double> elev_; // at segment starts
};

constexpr int kWheels = 10; // tractor 1L 1R 2L 2R, trailer 1L 1R 2L 2R 3L 3R

struct Wheel {
    // Faults, set by the user
    float stuck = 0;       // 0..1 of maxStuckN residual drag at the tyre
    float bearing = 0;     // 0..1 wear
    bool knockCut = false; // knock-sensor wire broken
    bool tcCut = false;    // thermocouple broken
    float sensorPos = 0.45f; // 0 = on the brake caliper carrier, 0.5 = knuckle / dust shield, 1 = axle beam
    bool lifted = false;

    // State, deg C
    float disc = 15, carrier = 15, hub = 15, beam = 15, tc = 15;
    float brakeW = 0, dragW = 0;

    // Fixed spread of this wheel and its sensors
    float brakeShare = 1, vibGain = 1, tcOffsetC = 0, sensitivity = 1;
};

#define TRUCK_PARAMS(X) \
    /* Driving */ \
    X(mass_kg, 40000) X(mass_solo_kg, 8500) X(roll_coef, 0.006f) X(cda_m2, 5.6f) X(engine_kw, 330) X(retarder_kw, 220) \
    /* Brakes and wheel ends. A 430 mm disc weighs about 35 kg, the caliper with its carrier about 40 kg */ \
    X(disc_j_k, 20000) X(carrier_j_k, 21000) X(hub_j_k, 27000) X(beam_j_k, 45000) \
    /* disc to air, standing and per m/s; radiation */ X(disc_w_k, 6) X(disc_w_k_ms, 1.0f) X(disc_rad_m2, 0.40f) \
    X(disc_carrier_w_k, 2.2f) X(disc_hub_w_k, 3.0f) X(carrier_hub_w_k, 6.0f) X(hub_beam_w_k, 5.0f) \
    X(carrier_w_k, 4) X(carrier_w_k_ms, 0.45f) X(hub_w_k, 4) X(hub_w_k_ms, 0.32f) X(beam_w_k, 8) X(beam_w_k_ms, 0.8f) \
    /* bearing and seal drag at the tyre, new and worn out */ X(bearing_n, 12) X(bearing_worn_n, 90) \
    /* pads always touch a little; a seized caliper drags hard */ X(pad_drag_n, 9) X(stuck_max_n, 1500) \
    /* braking heat into the disc, the rest into pads and caliper */ X(disc_part, 0.88f) \
    /* washer thermocouple under the bolt head */ X(tc_j_k, 60) X(tc_seat_w_k, 1.6f) X(tc_air_w_k_ms, 0.0035f) \
    /* Vibration at the bolt, g rms above 34 Hz at 80 km/h on asphalt */ \
    X(vib_g_80, 0.95f) X(vib_low, 0.46f) X(vib_mid, 0.72f) X(vib_high, 0.48f) X(stones_per_s, 2.0f) \
    X(potholes_per_km, 1.2f) X(rub_g, 0.35f) X(idle_g, 0.03f) \
    /* Sett paving against asphalt at the same speed: IRI about 9 against 2 m/km */ \
    X(cobble_low, 7.0f) X(cobble_mid, 4.0f) X(cobble_high, 3.0f) X(cobble_pitch_m, 0.12f) \
    /* Worn hub bearing at 80 km/h. A pitted race hits once per roller: peak in g, grows with wear^1.5. */ \
    /* Near the end the pits run together: the hits drown in broadband noise and the play rumbles. */ \
    /* Taken so that a dead bearing is 7..8 times louder than a healthy wheel end */ \
    X(bearing_hit_g, 30.0f) X(bearing_noise_g, 6.0f) X(bearing_play_g, 1.5f) \
    /* what reaches the wheel on the other end of the axle */ X(axle_cross, 0.12f)

struct TruckParams {
#define X(field, value) float field = value;
    TRUCK_PARAMS(X)
#undef X
    float* find(const std::string& name);
};

class Truck {
public:
    Truck(uint64_t seed, TruckParams params);
    void step(float dt);

    // Driver
    bool ignition = false, engine = false, wantDrive = false;
    float cruiseKmh = 82;
    bool trailerHitched = true;

    double pos = 0; // m from the start
    float v = 0;    // m/s
    float accel = 0, brakeKw = 0, retarderKw = 0, engineKw = 0, crank = 0;
    float ambientC = 15;
    Road road;
    std::array<Wheel, kWheels> wheels;
    TruckParams P;

    float kmh() const { return v * 3.6f; }
    float seatTemp(const Wheel& w) const; // metal under the sensor bolt
    float roughness() const { return rough_; }
    void heat(Wheel& w, float dt);

private:
    Rng rng_;
    float rough_ = 1;
    float jamT_ = 0;
};

// Acceleration at one sensor bolt, 32 kHz.
class WheelVibration {
public:
    void init(uint64_t seed) { rng_ = Rng(seed); }
    // Fills n samples in g.
    void block(const Truck& t, int wheel, float* g, int n);

private:
    struct Hits { // one bearing heard at this bolt
        float a = 0, ph = 0, next = 0, turn = 0;
    };
    Rng rng_{1};
    float lp1_ = 0, lp2_ = 0, mb1_ = 0, mb2_ = 0, hp_ = 0;
    float ringA_ = 0, ringPh_ = 0, thumpA_ = 0, thumpPh_ = 0;
    float env_ = 0;
    Hits own_, other_; // this wheel's bearing and the one across the axle
};
