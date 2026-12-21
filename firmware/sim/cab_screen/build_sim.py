#!/usr/bin/env python3
"""Portable parallel build script for TechBIT cab_screen_v2 PC Simulator.
Works cleanly on Windows (even under non-ASCII user paths where mingw32-make fails),
macOS (with SDL2), and Linux.
"""
import concurrent.futures
import glob
import os
import platform
import subprocess
import sys

SIM_DIR = os.path.dirname(os.path.abspath(__file__))
FW_ROOT = os.path.abspath(os.path.join(SIM_DIR, "..", ".."))
LVGL_DIR = os.path.join(FW_ROOT, ".pio", "libdeps", "cab_screen_v2", "lvgl")
BUILD_DIR = os.path.join(SIM_DIR, "build")
OBJ_DIR = os.path.join(BUILD_DIR, "obj")

EXCLUDE_SUBSTRS = (
    "/draw/nxp/", "/draw/renesas/", "/draw/sdl/", "/draw/vg_lite/",
    "/draw/dma2d/", "/draw/espressif/", "/draw/nema_gfx/", "/draw/opengles/",
    "/draw/eve/", "/draw/convert/helium/", "/draw/convert/neon/",
    "/draw/sw/blend/helium/", "/draw/sw/blend/neon/", "/draw/sw/blend/arm2d/",
    "/draw/sw/blend/riscv_v/",
    "/drivers/", "/libs/",
    "/osal/lv_freertos.c", "/osal/lv_cmsis_rtos2.c", "/osal/lv_mqx.c",
    "/osal/lv_rtthread.c", "/osal/lv_pthread.c", "/osal/lv_windows.c",
    "/stdlib/rtthread/", "/stdlib/micropython/",
)


def rel(p: str) -> str:
    return os.path.relpath(p, FW_ROOT).replace("\\", "/")


def is_excluded(path: str) -> bool:
    norm = "/" + path.replace("\\", "/")
    return any(s in norm for s in EXCLUDE_SUBSTRS)


def main() -> int:
    if not os.path.isfile(os.path.join(LVGL_DIR, "lvgl.h")):
        print(f"ERROR: LVGL 9 not found at {LVGL_DIR}. Run 'pio pkg install -e cab_screen_v2' in firmware/ first.")
        return 1

    os.makedirs(OBJ_DIR, exist_ok=True)
    is_win = platform.system() == "Windows"
    cc = "gcc" if is_win else "cc"
    cxx = "g++" if is_win else "c++"
    exe_path = os.path.join(BUILD_DIR, "cab_screen_sim.exe" if is_win else "cab_screen_sim")

    inc_dirs = [
        LVGL_DIR,
        os.path.join(LVGL_DIR, "src"),
        os.path.join(FW_ROOT, "include"),
        os.path.join(FW_ROOT, "src", "cab_screen_v2"),
        os.path.join(FW_ROOT, "lib", "TechBitCrypto"),
        os.path.join(FW_ROOT, "lib", "TechBitRules"),
        os.path.join(FW_ROOT, "lib", "TechBitCabLogic"),
        os.path.join(FW_ROOT, "lib", "TechBitCabUi"),
    ]
    inc_flags = [f"-I{rel(d)}" for d in inc_dirs]
    defs = ["-DLV_CONF_INCLUDE_SIMPLE", "-DLV_LVGL_H_INCLUDE_SIMPLE"]
    link_libs = ["-lgdi32", "-luser32", "-lwinhttp"] if is_win else []

    if not is_win:
        try:
            sdl_c = subprocess.check_output(["sdl2-config", "--cflags"], text=True).split()
            sdl_l = subprocess.check_output(["sdl2-config", "--libs"], text=True).split()
            inc_flags.extend(sdl_c)
            defs.append("-DTECHBIT_SIM_SDL2=1")
            link_libs.extend(sdl_l)
        except Exception:
            pass

    lvgl_c = [
        p for p in glob.glob(os.path.join(LVGL_DIR, "src", "**", "*.c"), recursive=True)
        if not is_excluded(p)
    ]
    app_c = [
        os.path.join(FW_ROOT, "lib", "TechBitCabUi", "fonts", f"tb_font_{sz}.c")
        for sz in (16, 20, 28, 56, 96)
    ]
    app_cpp = [
        os.path.join(SIM_DIR, "main_sim.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCrypto", "AesCcm128.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitRules", "BlackBoxBuffer.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCabLogic", "SunClock.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCabLogic", "QueueCodec.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCabLogic", "CabPacket.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCabLogic", "Pairing.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCabLogic", "CabState.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCabLogic", "DemoScript.cpp"),
        os.path.join(FW_ROOT, "lib", "TechBitCabUi", "CabUi.cpp"),
    ]

    lv_conf_mtime = os.path.getmtime(os.path.join(FW_ROOT, "src", "cab_screen_v2", "lv_conf.h"))

    jobs = []
    objs = []
    for src in lvgl_c + app_c + app_cpp:
        is_cpp = src.endswith(".cpp")
        rel_src = rel(src)
        safe_name = rel_src.replace("/", "_").replace(".", "_") + ".o"
        obj = os.path.join(OBJ_DIR, safe_name)
        objs.append(rel(obj))
        # Skip up-to-date objects for fast incremental rebuilds (always rebuild app files or if lv_conf.h changed)
        if src in lvgl_c and os.path.isfile(obj):
            obj_m = os.path.getmtime(obj)
            if obj_m >= os.path.getmtime(src) and obj_m >= lv_conf_mtime:
                continue
        cmd = [cxx if is_cpp else cc, "-O2", "-c", rel_src, "-o", rel(obj)]
        if is_cpp:
            cmd.extend(["-std=gnu++17", "-Wall"])
        cmd.extend(defs)
        cmd.extend(inc_flags)
        jobs.append((rel_src, cmd))

    print(f"Compiling {len(jobs)} files ({len(objs)} total objects)...")
    errors = []

    def run_one(item):
        name, cmd = item
        res = subprocess.run(cmd, cwd=FW_ROOT, capture_output=True, text=True)
        if res.returncode != 0:
            return (name, res.stderr or res.stdout)
        return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
        for err in ex.map(run_one, jobs):
            if err:
                errors.append(err)

    if errors:
        for name, msg in errors[:5]:
            print(f"FAILED {name}:\n{msg}", file=sys.stderr)
        return 1

    print(f"Linking {rel(exe_path)}...")
    link_cmd = [cxx, "-O2", "-o", rel(exe_path)] + objs + link_libs
    res = subprocess.run(link_cmd, cwd=FW_ROOT, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr or res.stdout, file=sys.stderr)
        return 1

    print(f"SUCCESS: {exe_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
