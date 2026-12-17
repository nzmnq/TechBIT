# TechBIT

Wheel, brake and bearing monitoring for trucks and trailers. Sensors measure vibration and temperature at each wheel, the module compares the left and right wheel of an axle, and a display in the cab warns the driver.

## Layout

| Folder | What it is | Status | Branch |
|---|---|---|---|
| [`hardware/v2/`](hardware/v2/README.md) | Current boards (`main_module_v2`, `cab_screen_v2`), enclosure, generators, docs, BOM | Rev A, not built yet | `scheme` |
| [`firmware/`](firmware/README.md) | PlatformIO firmware, one environment per device | Builds; v2 not tested on hardware | `esp-code` |
| [`workbench/`](workbench/README.md) | Engineering bench: live charts, event log, dataset recording, ML training | Working | `test-web-interface` |
| [`website/`](website/README.md) | Product website, Next.js static export | Working | `web-development` |
| [`admin/`](admin/README.md) | Admin panel mockup with made-up data | Demo | – |
| `tools/` | [`drive_logger`](tools/drive_logger/README.md) records drives, [`replay`](tools/replay/README.md) runs them through the firmware rules | Working | – |
| [`hardware/archive/v1/`](hardware/archive/v1/README.md) | First MVP boards, road-tested on a Hyundai Santa Fe | Archived | – |
| [`.plans/`](.plans/) | Shared specs and product context | – | – |

## Firmware targets

| Board | PlatformIO environment |
|---|---|
| `main_module_v2` | `main_module_v2` |
| `cab_screen_v2` | None yet: `cab_unit_v2` targets the older round GC9A01 display |
| `Wheel_Sensor_Amplifier` (archived MVP) | `c3_node` |
| `S3_Master_Hub` (archived MVP) | `s3_master` |

## Quick start

Run each block from the repository root. Boards open in KiCad 10.

```bash
# Firmware
cd firmware && pio run -e main_module_v2 && pio test -e native_test
```

```bash
# Workbench, http://localhost:5050
cd workbench && npm ci && npm run build && npm start
```

```bash
# Website, http://localhost:3000
cd website && npm ci && npm run dev
```

## Contributing

Work in the branch that owns the folder, then open a pull request into `main`. The git rules for people and AI agents are in [`AGENTS.md`](AGENTS.md).
