# TechBIT `cab_screen_v2` PC Simulator (480 × 320, LVGL 9)

Compiles the exact same `TechBitCabLogic` and `TechBitCabUi` libraries as the ESP32-S3 firmware.

- **Windows (MinGW):** native Win32 2× scaled window (zero external GUI dependencies).
- **macOS / Linux:** SDL2 window when `sdl2` is installed (`brew install sdl2`).
- **Headless screenshot dump:** `--dump-all <dir>` renders all screens in both Day and Night themes to `.bmp` files. It also checks the texts: a sign that the font does not have, a line below the edge of its box or «Усе добре» in a scene with a fault is printed as `BAD TEXT`, and the exit code is 1.

## Build & Run

First ensure LVGL 9 is fetched by PlatformIO (`cd firmware && pio pkg install -e cab_screen_v2`).

This simulator shows only the cab screen. For the whole system (modules, radio, server) use [`tools/device_sim`](../../../tools/device_sim/README.md).

### macOS / Linux
```bash
python3 firmware/sim/cab_screen/build_sim.py
firmware/sim/cab_screen/build/cab_screen_sim
```

### Windows
```powershell
python firmware/sim/cab_screen/build_sim.py
.\firmware\sim\cab_screen\build\cab_screen_sim.exe
```

### Dump all Day & Night screenshots
```bash
firmware/sim/cab_screen/build/cab_screen_sim --dump-all screenshots
```

## Controls
- `←` / `→` (or `↑` / `↓`): rotate encoder knob
- `Space` / `Enter`: press knob (`почув` / select / pin 60 s)
- `L`: hold knob 3 s (enter Service menu)
- `B` / `Esc`: tactile button (open menu / back / clear selection)
- `T`: hold button 5 s (self-test)
- `D` / `N`: force Day / Night theme
- `1`..`9`: jump to scenario (1 normal, 2 yellow, 3 red, 4 trailer lost, 5 weak charger, 6 no GNSS, 7 parked, 8 re-hitch prompt, 9 unconfigured)
- `0`: 60 s live looping demo mode
- `S`: save current frame as `.bmp`
