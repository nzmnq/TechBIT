#!/usr/bin/env python3
"""Builds the device simulator: two firmware images (module, cab) as shared libraries and the core.

The firmware sources are compiled as they are in firmware/. Needs a C++17 compiler; LVGL 9 is looked up
in .deps/lvgl or in firmware/.pio/libdeps (PlatformIO puts it there).
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys

HERE = Path(__file__).resolve().parent
FW = HERE.parents[1] / "firmware"
BUILD = HERE / "build"
CXX, CC = os.environ.get("CXX", "c++"), os.environ.get("CC", "cc")
LIB_EXT = "dylib" if platform.system() == "Darwin" else "so"
OPT = ["-O3" if os.environ.get("DEVICE_SIM_O3") else "-O2", "-g1", "-fPIC", "-fvisibility=hidden"]

# LVGL files for other chips, desktop back ends and optional libraries
LVGL_SKIP = ("/draw/nxp/", "/draw/renesas/", "/draw/sdl/", "/draw/vg_lite/", "/draw/dma2d/", "/draw/espressif/", "/draw/nema_gfx/",
             "/draw/opengles/", "/draw/eve/", "/draw/convert/helium/", "/draw/convert/neon/", "/draw/sw/blend/helium/",
             "/draw/sw/blend/neon/", "/draw/sw/blend/arm2d/", "/draw/sw/blend/riscv_v/", "/drivers/", "/libs/", "/osal/lv_freertos.c",
             "/osal/lv_cmsis_rtos2.c", "/osal/lv_mqx.c", "/osal/lv_rtthread.c", "/osal/lv_pthread.c", "/osal/lv_windows.c",
             "/stdlib/rtthread/", "/stdlib/micropython/")


def find_lvgl() -> Path:
    for p in (HERE / ".deps" / "lvgl", FW / ".pio" / "libdeps" / "cab_screen_v2" / "lvgl"):
        if (p / "lvgl.h").is_file():
            return p
    sys.exit("LVGL 9 не знайдено. Встановіть його: cd firmware && pio pkg install -e cab_screen_v2")


def depfile_newer(obj: Path) -> bool:
    """True when obj is up to date with every file listed in its .d file."""
    dep = obj.with_suffix(".d")
    if not obj.is_file() or not dep.is_file():
        return False
    t = obj.stat().st_mtime
    names = dep.read_text().replace("\\\n", " ").split(":", 1)[1].split()
    return all(os.path.exists(n) and os.path.getmtime(n) <= t for n in names)


def compile_all(jobs):
    todo = [(src, obj, cmd) for src, obj, cmd in jobs if not depfile_newer(obj)]
    if not todo:
        return
    print(f"збираю {len(todo)} файлів")

    def one(job):
        src, obj, cmd = job
        obj.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(cmd + ["-MMD", "-MF", str(obj.with_suffix(".d")), "-c", str(src), "-o", str(obj)],
                           capture_output=True, text=True)
        return src, r.returncode, r.stderr

    failed = False
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) - 2)) as ex:
        for src, code, err in ex.map(one, todo):
            if code or (err and str(HERE / ".deps") not in str(src)):
                print(f"--- {src}\n{err}", file=sys.stderr)
            failed |= code != 0
    if failed:
        sys.exit(1)


def image(name, sources, includes, defines, link_flags=()):
    """Compiles sources into build/<name>.<ext>."""
    jobs, objs = [], []
    for src in sources:
        src = Path(src)
        cxx = src.suffix == ".cpp"
        # The firmware's own portable AES is used instead of the ESP32's mbedTLS: same algorithm, same RFC 3610 self-test
        defs = [d for d in defines if not (src.name == "AesCcm128.cpp" and d == "-DARDUINO=10819")]
        obj = BUILD / name.removesuffix("_fixed") / (hashlib.sha1(str(src).encode()).hexdigest()[:10] + "_" + src.stem + ".o")
        cmd = [CXX if cxx else CC, *(["-std=gnu++17", "-Wall"] if cxx else ["-std=gnu11", "-fexceptions"]), *OPT, *defs,
               *(f"-I{i}" for i in includes)]
        jobs.append((src, obj, cmd))
        objs.append(obj)
    compile_all(jobs)
    out = BUILD / f"{name}.{LIB_EXT}" if "-shared" in link_flags else BUILD / name.removesuffix("_bin")
    if not out.is_file() or any(o.stat().st_mtime > out.stat().st_mtime for o in objs):
        rsp = BUILD / f"{name}.objs"
        rsp.write_text("\n".join(f'"{o}"' for o in objs))
        r = subprocess.run([CXX, *link_flags, "-o", str(out), f"@{rsp}"], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stderr)
    return out


def fixed_sources():
    """Copies of the firmware files that have a patch in fixes/, with the patch applied. firmware/ stays untouched."""
    out = {}
    for patch in sorted((HERE / "fixes").glob("*.patch")):
        rel = next(l[6:].strip() for l in patch.read_text().splitlines() if l.startswith("--- a/"))
        src, dst = HERE.parents[1] / rel, BUILD / "fixed_src" / Path(rel).name
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".new")
        tmp.write_bytes(src.read_bytes())
        r = subprocess.run(["patch", "-s", str(tmp), str(patch)], capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"{patch.name} більше не підходить до {rel}: можливо, помилку вже виправили. Видаліть латку.\n{r.stdout}{r.stderr}")
        if not dst.is_file() or dst.read_bytes() != tmp.read_bytes():
            tmp.replace(dst)
        else:
            tmp.unlink()
        out[src] = dst
    for probe in (HERE / "shim").glob("probe_*.cpp"):  # these include the firmware's main file, so they have to follow it
        text = probe.read_text()
        for src, dst in out.items():
            text = text.replace(f'"../../../{src.relative_to(HERE.parents[1]).as_posix()}"', f'"{dst}"')
        if text != probe.read_text():
            copy = BUILD / "fixed_src" / probe.name
            if not copy.is_file() or copy.read_text() != text:
                copy.write_text(text)
            out[probe] = copy
    return out


def main():
    lib, shim = FW / "lib", HERE / "shim"
    common = [shim, FW / "include", *(lib / d for d in ("TechBitRules", "TechBitCrypto", "TechBitBleLr"))]
    shared = [shim / "shim.cpp", lib / "TechBitBleLr/BleLrRadioV2.cpp", lib / "TechBitCrypto/AesCcm128.cpp",
              lib / "TechBitRules/BlackBoxBuffer.cpp"]
    m = FW / "src/main_module_v2"
    fixed = fixed_sources()

    def both(name, sources, includes, defines):  # the firmware as it is in the repository, and with fixes/ applied
        image(name, sources, includes, defines, ["-shared"])
        image(name + "_fixed", [fixed.get(Path(s), s) for s in sources], includes, defines, ["-shared"])

    both("module", [shim / "probe_module.cpp", m / "Ads1118Driver.cpp", m / "Pcm1808DualI2s.cpp", m / "SdMmcLoggerV2.cpp",
                     lib / "TechBitDSP/VibrationDSP.cpp", lib / "TechBitRules/RuleEngine.cpp", *shared],
          [*common, m, lib / "TechBitDSP", lib / "TechBitSensors"],
          ["-DARDUINO=10819", "-DTECHBIT_ROLE_MAIN_V2=1", "-DBOARD_HAS_PSRAM"])

    lvgl, c = find_lvgl(), FW / "src/cab_screen_v2"
    lv = [p for p in sorted((lvgl / "src").rglob("*.c")) if not any(s in p.as_posix() for s in LVGL_SKIP)]
    both("cab", [shim / "probe_cab.cpp", *(c / f"{n}.cpp" for n in ("CabInputBuzzer", "DisplaySt7796", "FlashQueue", "ModemTask")),
                  *sorted((lib / "TechBitCabLogic").glob("*.cpp")), lib / "TechBitCabUi/CabUi.cpp",
                  *sorted((lib / "TechBitCabUi/fonts").glob("*.c")), *shared, *lv],
          [*common, lvgl, lvgl / "src", c, lib / "TechBitCabLogic", lib / "TechBitCabUi"],
          ["-DARDUINO=10819", "-DLV_CONF_INCLUDE_SIMPLE", "-DLV_LVGL_H_INCLUDE_SIMPLE", "-DTECHBIT_ROLE_CAB_SCREEN_V2=1",
           "-DTECHBIT_ENABLE_LTE=1", "-DTECHBIT_ENABLE_BUZZER=1", "-DBOARD_HAS_PSRAM"])

    if (HERE / "core/main.cpp").is_file():
        image("device_sim_bin", sorted((HERE / "core").glob("*.cpp")), [HERE / "core", shim, lib / "TechBitSensors"], [], ["-ldl"])
    print(f"готово: {BUILD}")


if __name__ == "__main__":
    main()
