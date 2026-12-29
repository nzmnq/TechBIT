# Інструменти

Допоміжні програми навколо прошивки.

| Тека | Коли потрібна | Що треба мати |
|---|---|---|
| [`device_sim/`](device_sim/README.md) | Подивитися, як система поводиться без заліза: віртуальна фура зі справжньою прошивкою модулів і кабіни | macOS, `clang`, Python 3.11+, LVGL з PlatformIO |
| [`drive_logger/`](drive_logger/README.md) | Записати поїздку: усе, що плата віддає по USB, у файли на ноутбуці | Python із `pyserial` (є в PlatformIO) |
| [`replay/`](replay/README.md) | Прогнати записану поїздку через правила тривог, зокрема з новими порогами | `c++` з C++17, `python3` |
| [`cab_ingest/`](cab_ingest/README.md) | Приймати телеметрію від `cab_screen_v2`: сервер, сторінка диспетчера, Telegram, OTA | Python 3.11+, на сервері Docker |

## Як вони пов'язані

- Пороги підбирають так: записати поїздку `drive_logger`, прогнати її через `replay` з `--cfg`, а підібране надіслати в блок командою `cfg <json>`. Ключі описано в [README прошивки](../firmware/README.md#пороги-cfg-json).
- `drive_logger` віддає живий потік у [`workbench/`](../workbench/README.md), тому графіки видно й під час запису.
- `device_sim` запускає `cab_ingest` поруч із собою: сторінка диспетчера відкривається на порту 8791.
- [`backend/`](../backend/README.md) до телеметрії не стосується: він зараз публікує статті на сайт.

## Перевірки

З кореня репозиторію:

```bash
python3 -m unittest discover -s tools/drive_logger
```

```bash
python3 -m unittest discover -s tools/cab_ingest -p "test_*.py"
```

```bash
(cd tools/device_sim && python3 build.py && python3 tests/test_sim.py)
```

```bash
python3 -m unittest discover -s tools/replay -v
```
