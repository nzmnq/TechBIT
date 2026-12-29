// Replays a recorded drive through the firmware's own RuleEngine on the computer.
//
//   replay rows.csv ['{"z_score_warn":4.0, ...}']
//
// rows.csv comes from export_rows.py. The optional JSON is the same text the cabin unit accepts in
// its "cfg <json>" command, so thresholds tried here can be sent to the unit unchanged.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include "RuleEngine.h"

using namespace techbit;

static const char* sevName(rules::AlertSeverity s) {
    switch (s) {
        case rules::SEV_RED:    return "RED";
        case rules::SEV_YELLOW: return "YELLOW";
        case rules::SEV_SHADOW: return "SHADOW";
        default:                return "GREEN";
    }
}

static std::vector<std::string> splitCsvLine(const char* raw) {
    std::vector<std::string> out;
    if (!raw) return out;
    std::string line(raw);
    while (!line.empty() && (line.back() == '\n' || line.back() == '\r')) {
        line.pop_back();
    }
    size_t start = 0;
    while (start <= line.size()) {
        const size_t comma = line.find(',', start);
        if (comma == std::string::npos) {
            out.emplace_back(line.substr(start));
            break;
        }
        out.emplace_back(line.substr(start, comma - start));
        start = comma + 1;
    }
    return out;
}

int main(int argc, char** argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: replay rows.csv [cfg-json]\n");
        return 2;
    }
    FILE* f = std::fopen(argv[1], "r");
    if (!f) {
        std::perror(argv[1]);
        return 2;
    }

    rules::RuleEngine engine;
    engine.init();
    if (argc >= 3 && argv[2][0] != '\0' && !rules::applyJsonConfigUpdate(argv[2], engine.config())) {
        std::fprintf(stderr, "config JSON changed nothing: %s\n", argv[2]);
    }

    char line[1024];
    if (!std::fgets(line, sizeof(line), f)) {
        std::fclose(f);
        std::printf("---\nevents: 0 | seconds by driver state:\n");
        return 0;
    }
    std::map<uint32_t, bool> mapped;
    uint32_t curMs = 0;
    bool have = false;
    std::string curWall;
    rules::AlertSeverity lastSev = rules::SEV_GREEN;
    std::map<std::string, uint32_t> secondsIn;
    uint32_t events = 0;

    auto step = [&]() {
        const rules::BurstTriggerEvent evt = engine.update(curMs);
        const auto& ind = engine.indicator();
        ++secondsIn[sevName(ind.driverSeverity)];
        if (evt.triggered) {
            ++events;
            std::printf("%s  event   %-6s %-5s %s\n", curWall.c_str(), sevName(evt.severity), evt.wheelCode, evt.reason);
        }
        if (ind.driverSeverity != lastSev) {
            std::printf("%s  driver  %-6s %s\n", curWall.c_str(), sevName(ind.driverSeverity), ind.wheelCode);
            lastSev = ind.driverSeverity;
        }
    };

    while (std::fgets(line, sizeof(line), f)) {
        const std::vector<std::string> c = splitCsvLine(line);
        if (c.size() < 24) continue;
        const uint32_t tMs = static_cast<uint32_t>(std::strtoul(c[0].c_str(), nullptr, 10));
        if (have && tMs != curMs) step();
        curMs = tMs;
        curWall = c[1];
        have = true;

        can2::AxleTelemetry t{};
        t.nodeId = static_cast<uint32_t>(std::strtoul(c[2].c_str(), nullptr, 16));
        const int slot = std::atoi(c[3].c_str());
        if (!mapped[t.nodeId] && slot >= 1 && slot <= 5) {
            const rules::WheelSide side = (c[4] == "L") ? rules::SIDE_LEFT
                                          : (c[4] == "R") ? rules::SIDE_RIGHT : rules::SIDE_BOTH;
            engine.assignNodeSlot(t.nodeId, static_cast<rules::WheelSlot>(slot), side);
            mapped[t.nodeId] = true;
        }
        t.statusFlags = static_cast<uint8_t>(std::atoi(c[5].c_str()));
        auto fl = [&](size_t i) { return std::strtof(c[i].c_str(), nullptr); };
        t.tempLeftC = fl(6);      t.tempRightC = fl(7);
        t.vibRmsLeft = fl(8);     t.vibRmsRight = fl(9);
        t.vibPeakLeft = fl(10);   t.vibPeakRight = fl(11);
        t.crestLeft = fl(12);     t.crestRight = fl(13);
        t.domFreqLeftHz = static_cast<uint16_t>(fl(14));
        t.domFreqRightHz = static_cast<uint16_t>(fl(15));
        t.kurtosisLeft = fl(16);  t.kurtosisRight = fl(17);
        t.hfEnergyLeft = fl(18);  t.hfEnergyRight = fl(19);
        t.tonalityLeft = fl(20);  t.tonalityRight = fl(21);
        t.bandLowLeft = fl(22);   t.bandLowRight = fl(23);
        const bool fromTrailer = (slot >= 3);
        engine.onAxleTelemetry(t, fromTrailer, tMs);
    }
    if (have) step();
    std::fclose(f);

    std::printf("---\nevents: %u | seconds by driver state:", events);
    for (const auto& kv : secondsIn) std::printf(" %s=%u", kv.first.c_str(), kv.second);
    std::printf("\n");
    return 0;
}
