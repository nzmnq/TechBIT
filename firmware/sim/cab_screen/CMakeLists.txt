cmake_minimum_required(VERSION 3.16)
project(cab_screen_sim C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_C_STANDARD 11)

set(FW_ROOT "${CMAKE_CURRENT_LIST_DIR}/../..")
set(LVGL_DIR "${FW_ROOT}/.pio/libdeps/cab_screen_v2/lvgl")

if(NOT EXISTS "${LVGL_DIR}/lvgl.h")
    message(FATAL_ERROR "LVGL 9 not found at ${LVGL_DIR}. Run 'pio pkg install -e cab_screen_v2' in firmware/ first.")
endif()

file(GLOB_RECURSE LVGL_SOURCES
    "${LVGL_DIR}/src/*.c"
)
# Exclude assembly / non-software GPU backends for portable PC simulator
list(FILTER LVGL_SOURCES EXCLUDE REGEX ".*/draw/(nxp|renesas|sdl|vg_lite|dma2d|espressif|nema_gfx|opengles|eve)/.*")
list(FILTER LVGL_SOURCES EXCLUDE REGEX ".*/drivers/.*")
list(FILTER LVGL_SOURCES EXCLUDE REGEX ".*/osal/lv_(freertos|cmsis_rtos2|mqx|rtthread|pthread|windows)\\.c$")
list(FILTER LVGL_SOURCES EXCLUDE REGEX ".*/stdlib/(rtthread|micropython)/.*")

add_library(lvgl_sim STATIC ${LVGL_SOURCES})
target_include_directories(lvgl_sim PUBLIC
    "${LVGL_DIR}"
    "${LVGL_DIR}/src"
    "${FW_ROOT}/src/cab_screen_v2"
)
target_compile_definitions(lvgl_sim PUBLIC LV_CONF_INCLUDE_SIMPLE LV_LVGL_H_INCLUDE_SIMPLE)

add_executable(cab_screen_sim
    main_sim.cpp
    "${FW_ROOT}/lib/TechBitCrypto/AesCcm128.cpp"
    "${FW_ROOT}/lib/TechBitRules/BlackBoxBuffer.cpp"
    "${FW_ROOT}/lib/TechBitCabLogic/SunClock.cpp"
    "${FW_ROOT}/lib/TechBitCabLogic/QueueCodec.cpp"
    "${FW_ROOT}/lib/TechBitCabLogic/CabPacket.cpp"
    "${FW_ROOT}/lib/TechBitCabLogic/Pairing.cpp"
    "${FW_ROOT}/lib/TechBitCabLogic/CabState.cpp"
    "${FW_ROOT}/lib/TechBitCabLogic/DemoScript.cpp"
    "${FW_ROOT}/lib/TechBitCabUi/CabUi.cpp"
    "${FW_ROOT}/lib/TechBitCabUi/fonts/tb_font_16.c"
    "${FW_ROOT}/lib/TechBitCabUi/fonts/tb_font_20.c"
    "${FW_ROOT}/lib/TechBitCabUi/fonts/tb_font_28.c"
    "${FW_ROOT}/lib/TechBitCabUi/fonts/tb_font_56.c"
    "${FW_ROOT}/lib/TechBitCabUi/fonts/tb_font_96.c"
)

target_include_directories(cab_screen_sim PRIVATE
    "${FW_ROOT}/include"
    "${FW_ROOT}/src/cab_screen_v2"
    "${FW_ROOT}/lib/TechBitCrypto"
    "${FW_ROOT}/lib/TechBitRules"
    "${FW_ROOT}/lib/TechBitCabLogic"
    "${FW_ROOT}/lib/TechBitCabUi"
)

target_link_libraries(cab_screen_sim PRIVATE lvgl_sim)

if(WIN32)
    target_link_libraries(cab_screen_sim PRIVATE gdi32 user32)
else()
    find_package(SDL2 QUIET)
    if(SDL2_FOUND)
        target_compile_definitions(cab_screen_sim PRIVATE TECHBIT_SIM_SDL2=1)
        target_include_directories(cab_screen_sim PRIVATE ${SDL2_INCLUDE_DIRS})
        target_link_libraries(cab_screen_sim PRIVATE ${SDL2_LIBRARIES})
    endif()
endif()
