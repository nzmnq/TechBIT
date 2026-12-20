#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>

#include "CabState.h"
#include "CabUi.h"
#include "DemoScript.h"
#include "lvgl.h"

#if defined(TECHBIT_SIM_SDL2)
#include <SDL2/SDL.h>
#elif defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

namespace {

static constexpr int kDispW = 480;
static constexpr int kDispH = 320;
static constexpr int kScale = 2;

uint16_t g_fb565[kDispW * kDispH];
uint16_t g_drawBuf[kDispW * 40]; // Matches hardware partial draw buffer (480 x 40 RGB565)
uint32_t g_simMs = 10000U;

void flushCb(lv_display_t* disp, const lv_area_t* area, uint8_t* pxMap) {
    const uint16_t* src = reinterpret_cast<const uint16_t*>(pxMap);
    const int32_t w = area->x2 - area->x1 + 1;
    for (int32_t y = area->y1; y <= area->y2; ++y) {
        if (y >= 0 && y < kDispH) {
            for (int32_t x = area->x1; x <= area->x2; ++x) {
                if (x >= 0 && x < kDispW) {
                    g_fb565[y * kDispW + x] = src[(y - area->y1) * w + (x - area->x1)];
                }
            }
        }
    }
    lv_display_flush_ready(disp);
}

uint32_t tickCb() {
    return g_simMs;
}

void rgb565ToRgb888(uint16_t c, uint8_t& r, uint8_t& g, uint8_t& b) {
    const uint8_t r5 = static_cast<uint8_t>((c >> 11) & 0x1FU);
    const uint8_t g6 = static_cast<uint8_t>((c >> 5) & 0x3FU);
    const uint8_t b5 = static_cast<uint8_t>(c & 0x1FU);
    r = static_cast<uint8_t>((r5 << 3) | (r5 >> 2));
    g = static_cast<uint8_t>((g6 << 2) | (g6 >> 4));
    b = static_cast<uint8_t>((b5 << 3) | (b5 >> 2));
}

bool saveBmp(const char* path) {
    FILE* f = std::fopen(path, "wb");
    if (!f) return false;
    const uint32_t rowBytes = kDispW * 3U;
    const uint32_t imgBytes = rowBytes * kDispH;
    const uint32_t fileSize = 54U + imgBytes;

    uint8_t hdr[54] = {};
    hdr[0] = 'B'; hdr[1] = 'M';
    hdr[2] = static_cast<uint8_t>(fileSize & 0xFFU);
    hdr[3] = static_cast<uint8_t>((fileSize >> 8) & 0xFFU);
    hdr[4] = static_cast<uint8_t>((fileSize >> 16) & 0xFFU);
    hdr[5] = static_cast<uint8_t>((fileSize >> 24) & 0xFFU);
    hdr[10] = 54U;
    hdr[14] = 40U;
    hdr[18] = static_cast<uint8_t>(kDispW & 0xFFU);
    hdr[19] = static_cast<uint8_t>((kDispW >> 8) & 0xFFU);
    hdr[22] = static_cast<uint8_t>(kDispH & 0xFFU);
    hdr[23] = static_cast<uint8_t>((kDispH >> 8) & 0xFFU);
    hdr[26] = 1U;
    hdr[28] = 24U;

    std::fwrite(hdr, 1, sizeof(hdr), f);
    uint8_t row[kDispW * 3];
    // BMP stores rows bottom-to-top, BGR order
    for (int y = kDispH - 1; y >= 0; --y) {
        for (int x = 0; x < kDispW; ++x) {
            uint8_t r, g, b;
            rgb565ToRgb888(g_fb565[y * kDispW + x], r, g, b);
            row[x * 3 + 0] = b;
            row[x * 3 + 1] = g;
            row[x * 3 + 2] = r;
        }
        std::fwrite(row, 1, sizeof(row), f);
    }
    std::fclose(f);
    return true;
}

void pumpUi(techbit::cab::CabState& state, techbit::ui::CabUi& ui, uint32_t nowMs) {
    techbit::cab::HeardModuleInfo trList[techbit::cab::kMaxHeardModules];
    techbit::cab::HeardModuleInfo tlList[techbit::cab::kMaxHeardModules];
    const size_t trN = state.pairing().listHeardByRole(
        techbit::blelr2::ROLE_TRACTOR, trList, techbit::cab::kMaxHeardModules, nowMs);
    const size_t tlN = state.pairing().listHeardByRole(
        techbit::blelr2::ROLE_TRAILER, tlList, techbit::cab::kMaxHeardModules, nowMs);

    ui.render(state.snapshot(), trList, trN, tlList, tlN, nowMs);
    // Advance LVGL enough ticks to finish any non-blocking layout/entrance anims cleanly
    for (int i = 0; i < 4; ++i) {
        g_simMs += 16U;
        lv_timer_handler();
    }
}

int runDumpAll(const char* outDir, techbit::cab::CabState& state, techbit::ui::CabUi& ui) {
    techbit::cab::DemoScript demo;

    struct Shot {
        const char* name;
        techbit::cab::DemoScenarioId base;
        int action; // 0=none, 1=select wheel, 2=ack+red banner, 3=open menu
    };

    static constexpr Shot kShots[] = {
        {"01_normal",       techbit::cab::DEMO_NORMAL,       0},
        {"02_wheel_select", techbit::cab::DEMO_NORMAL,       1},
        {"03_yellow",       techbit::cab::DEMO_YELLOW,       0},
        {"04_red",          techbit::cab::DEMO_RED,          0},
        {"05_red_banner",   techbit::cab::DEMO_RED,          2},
        {"06_trailer_lost", techbit::cab::DEMO_TRAILER_LOST, 0},
        {"07_low_vbus",     techbit::cab::DEMO_LOW_VBUS,     0},
        {"08_no_gnss",      techbit::cab::DEMO_NO_GNSS,      0},
        {"09_rehook",       techbit::cab::DEMO_REHOOK,       0},
        {"10_menu",         techbit::cab::DEMO_NORMAL,       3},
        {"11_unconfigured", techbit::cab::DEMO_UNCONFIGURED, 0},
    };

    for (int theme = 0; theme < 2; ++theme) {
        const bool isDay = (theme == 0);
        for (const auto& shot : kShots) {
            const uint32_t t0 = 400000U;
            demo.applyScenario(shot.base, state, t0);
            auto s = state.settings();
            s.themeMode = isDay ? techbit::cab::THEME_DAY : techbit::cab::THEME_NIGHT;
            s.animationsEnabled = false; // Instant final frame for deterministic screenshots
            state.setSettings(s);
            state.update(t0 + 100U);

            if (shot.action == 1) {
                state.onKnobRotate(1, t0 + 200U);
                state.onKnobRotate(1, t0 + 300U);
                state.onKnobRotate(1, t0 + 400U);
                state.onKnobRotate(1, t0 + 500U);
                state.onKnobRotate(1, t0 + 600U);
                state.onKnobRotate(1, t0 + 700U);
                state.onKnobRotate(1, t0 + 800U); // Selects P3-L
                state.onKnobPress(t0 + 900U);    // Pin 60s
            } else if (shot.action == 2) {
                state.onKnobPress(t0 + 200U);    // Ack red
                state.onKnobRotate(1, t0 + 300U);// View schematic with red top banner
            } else if (shot.action == 3) {
                state.onButtonShort(t0 + 200U);  // Open driver menu
                state.onKnobRotate(1, t0 + 300U);
            }
            state.update(t0 + 1000U);

            pumpUi(state, ui, t0 + 1000U);
            std::string path = std::string(outDir) + "/" + shot.name + (isDay ? "_day.bmp" : "_night.bmp");
            if (saveBmp(path.c_str())) {
                std::printf("Saved %s\n", path.c_str());
            } else {
                std::fprintf(stderr, "Failed to write %s\n", path.c_str());
                return 1;
            }
        }
    }
    lv_mem_monitor_t mon{};
    lv_mem_monitor(&mon);
    std::printf("LVGL mem: total=%lu used=%lu max_used=%lu frag=%u%%\n",
                static_cast<unsigned long>(mon.total_size),
                static_cast<unsigned long>(mon.total_size - mon.free_size),
                static_cast<unsigned long>(mon.max_used),
                static_cast<unsigned>(mon.frag_pct));
    return 0;
}

#if defined(_WIN32) && !defined(TECHBIT_SIM_SDL2)
static constexpr uint32_t kSimBaseMs = 400000U;
techbit::cab::CabState*  g_winState = nullptr;
techbit::cab::DemoScript* g_winDemo = nullptr;
bool g_winDemoLoop = false;
techbit::cab::DemoScenarioId g_winScenario = techbit::cab::DEMO_NORMAL;
uint32_t g_winNowMs = kSimBaseMs;
uint32_t g_winShotIdx = 0U;

void handleSimKey(WPARAM vk) {
    if (!g_winState || !g_winDemo) return;
    auto& st = *g_winState;
    switch (vk) {
        case VK_RIGHT:
        case VK_DOWN:
            st.onKnobRotate(1, g_winNowMs);
            break;
        case VK_LEFT:
        case VK_UP:
            st.onKnobRotate(-1, g_winNowMs);
            break;
        case VK_SPACE:
        case VK_RETURN:
            st.onKnobPress(g_winNowMs);
            break;
        case 'L':
            st.onKnobLongPress3s(g_winNowMs);
            break;
        case 'B':
        case VK_ESCAPE:
            st.onButtonShort(g_winNowMs);
            break;
        case 'T':
            st.onButtonLong5s(g_winNowMs);
            break;
        case 'D': {
            auto s = st.settings();
            s.themeMode = techbit::cab::THEME_DAY;
            st.setSettings(s);
            break;
        }
        case 'N': {
            auto s = st.settings();
            s.themeMode = techbit::cab::THEME_NIGHT;
            st.setSettings(s);
            break;
        }
        case '0':
        case VK_NUMPAD0:
            g_winDemoLoop = true;
            g_winDemo->resetLoop(st, g_winNowMs);
            break;
        case 'S': {
            char fn[64];
            std::snprintf(fn, sizeof(fn), "cab_sim_shot_%02lu.bmp", static_cast<unsigned long>(++g_winShotIdx));
            if (saveBmp(fn)) std::printf("Saved %s\n", fn);
            break;
        }
        default:
            if (vk >= '1' && vk <= '9') {
                g_winDemoLoop = false;
                g_winScenario = static_cast<techbit::cab::DemoScenarioId>(vk - '0');
                g_winDemo->applyScenario(g_winScenario, st, g_winNowMs);
            } else if (vk >= VK_NUMPAD1 && vk <= VK_NUMPAD9) {
                g_winDemoLoop = false;
                g_winScenario = static_cast<techbit::cab::DemoScenarioId>(vk - VK_NUMPAD0);
                g_winDemo->applyScenario(g_winScenario, st, g_winNowMs);
            }
            break;
    }
}

LRESULT CALLBACK wndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_DESTROY) {
        PostQuitMessage(0);
        return 0;
    }
    if (msg == WM_KEYDOWN) {
        handleSimKey(wp);
        return 0;
    }
    return DefWindowProcA(hwnd, msg, wp, lp);
}
#endif

} // namespace

int main(int argc, char** argv) {
    lv_init();
    lv_tick_set_cb(tickCb);

    lv_display_t* disp = lv_display_create(kDispW, kDispH);
    lv_display_set_color_format(disp, LV_COLOR_FORMAT_RGB565);
    lv_display_set_flush_cb(disp, flushCb);
    lv_display_set_buffers(disp, g_drawBuf, nullptr, sizeof(g_drawBuf), LV_DISPLAY_RENDER_MODE_PARTIAL);

    techbit::cab::CabState state;
    techbit::cab::DemoScript demo;
    techbit::ui::CabUi ui;
    ui.init(lv_screen_active());

    if (argc >= 3 && std::strcmp(argv[1], "--dump-all") == 0) {
        return runDumpAll(argv[2], state, ui);
    }

    const uint32_t kInitMs = 400000U;
    g_simMs = kInitMs;
    demo.applyScenario(techbit::cab::DEMO_NORMAL, state, kInitMs);

#if defined(TECHBIT_SIM_SDL2)
    if (SDL_Init(SDL_INIT_VIDEO) != 0) {
        std::fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
        return 1;
    }
    SDL_Window* win = SDL_CreateWindow("TechBIT cab_screen_v2 Simulator (480x320)",
                                       SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                       kDispW * kScale, kDispH * kScale, SDL_WINDOW_SHOWN);
    SDL_Renderer* ren = SDL_CreateRenderer(win, -1, SDL_RENDERER_ACCELERATED);
    SDL_Texture* tex = SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGB565,
                                         SDL_TEXTUREACCESS_STREAMING, kDispW, kDispH);
    bool running = true;
    bool demoLoop = false;
    techbit::cab::DemoScenarioId curScenario = techbit::cab::DEMO_NORMAL;
    uint32_t shotIdx = 0U;
    const uint32_t sdlStart = SDL_GetTicks();
    while (running) {
        g_simMs = kInitMs + (SDL_GetTicks() - sdlStart);
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
            if (ev.type == SDL_QUIT) running = false;
            else if (ev.type == SDL_KEYDOWN) {
                switch (ev.key.keysym.sym) {
                    case SDLK_RIGHT: case SDLK_DOWN: state.onKnobRotate(1, g_simMs); break;
                    case SDLK_LEFT:  case SDLK_UP:   state.onKnobRotate(-1, g_simMs); break;
                    case SDLK_SPACE: case SDLK_RETURN: state.onKnobPress(g_simMs); break;
                    case SDLK_l: state.onKnobLongPress3s(g_simMs); break;
                    case SDLK_b: case SDLK_ESCAPE: state.onButtonShort(g_simMs); break;
                    case SDLK_t: state.onButtonLong5s(g_simMs); break;
                    case SDLK_d: { auto s = state.settings(); s.themeMode = techbit::cab::THEME_DAY; state.setSettings(s); break; }
                    case SDLK_n: { auto s = state.settings(); s.themeMode = techbit::cab::THEME_NIGHT; state.setSettings(s); break; }
                    case SDLK_0: demoLoop = true; demo.resetLoop(state, g_simMs); break;
                    case SDLK_s: {
                        char fn[64];
                        std::snprintf(fn, sizeof(fn), "cab_sim_shot_%02lu.bmp", static_cast<unsigned long>(++shotIdx));
                        if (saveBmp(fn)) std::printf("Saved %s\n", fn);
                        break;
                    }
                    default:
                        if (ev.key.keysym.sym >= SDLK_1 && ev.key.keysym.sym <= SDLK_9) {
                            demoLoop = false;
                            curScenario = static_cast<techbit::cab::DemoScenarioId>(ev.key.keysym.sym - SDLK_0);
                            demo.applyScenario(curScenario, state, g_simMs);
                        }
                        break;
                }
            }
        }
        if (demoLoop) demo.stepLoop(state, g_simMs);
        else demo.keepScenarioAlive(curScenario, state, g_simMs);

        techbit::cab::HeardModuleInfo trL[16], tlL[16];
        const size_t trN = state.pairing().listHeardByRole(techbit::blelr2::ROLE_TRACTOR, trL, 16, g_simMs);
        const size_t tlN = state.pairing().listHeardByRole(techbit::blelr2::ROLE_TRAILER, tlL, 16, g_simMs);
        const auto snap = state.snapshot();
        ui.render(snap, trL, trN, tlL, tlN, g_simMs);
        lv_timer_handler();

        SDL_RenderClear(ren);
        if (!snap.parkedScreenOff) {
            SDL_UpdateTexture(tex, nullptr, g_fb565, kDispW * sizeof(uint16_t));
            SDL_RenderCopy(ren, tex, nullptr, nullptr);
        }
        SDL_RenderPresent(ren);
        SDL_Delay(16);
    }
    SDL_DestroyTexture(tex);
    SDL_DestroyRenderer(ren);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
#elif defined(_WIN32)
    g_winState    = &state;
    g_winDemo     = &demo;
    g_winScenario = techbit::cab::DEMO_NORMAL;
    g_winNowMs    = kSimBaseMs;
    const DWORD winStartTick = GetTickCount();

    WNDCLASSA wc{};
    wc.lpfnWndProc   = wndProc;
    wc.hInstance     = GetModuleHandleA(nullptr);
    wc.lpszClassName = "TechBitCabSim";
    wc.hCursor       = LoadCursor(nullptr, IDC_ARROW);
    RegisterClassA(&wc);

    RECT rc = {0, 0, kDispW * kScale, kDispH * kScale};
    AdjustWindowRect(&rc, WS_OVERLAPPEDWINDOW & ~WS_THICKFRAME & ~WS_MAXIMIZEBOX, FALSE);
    HWND hwnd = CreateWindowA("TechBitCabSim",
                              "TechBIT cab_screen_v2 Simulator (Arrows=Knob, Space=Press, B=Back, D/N=Theme, 1-9=Scenarios, 0=Demo)",
                              WS_OVERLAPPEDWINDOW & ~WS_THICKFRAME & ~WS_MAXIMIZEBOX,
                              CW_USEDEFAULT, CW_USEDEFAULT,
                              rc.right - rc.left, rc.bottom - rc.top,
                              nullptr, nullptr, wc.hInstance, nullptr);
    ShowWindow(hwnd, SW_SHOW);

    static uint32_t bgraBuf[kDispW * kDispH];
    BITMAPINFO bmi{};
    bmi.bmiHeader.biSize        = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth       = kDispW;
    bmi.bmiHeader.biHeight      = -kDispH; // Top-down
    bmi.bmiHeader.biPlanes      = 1;
    bmi.bmiHeader.biBitCount    = 32;
    bmi.bmiHeader.biCompression = BI_RGB;

    MSG msg{};
    bool running = true;
    while (running) {
        g_winNowMs = kSimBaseMs + static_cast<uint32_t>(GetTickCount() - winStartTick);
        g_simMs    = g_winNowMs;

        while (PeekMessageA(&msg, nullptr, 0, 0, PM_REMOVE)) {
            if (msg.message == WM_QUIT) running = false;
            TranslateMessage(&msg);
            DispatchMessageA(&msg);
        }

        if (g_winDemoLoop) demo.stepLoop(state, g_winNowMs);
        else demo.keepScenarioAlive(g_winScenario, state, g_winNowMs);

        techbit::cab::HeardModuleInfo trL[16], tlL[16];
        const size_t trN = state.pairing().listHeardByRole(techbit::blelr2::ROLE_TRACTOR, trL, 16, g_winNowMs);
        const size_t tlN = state.pairing().listHeardByRole(techbit::blelr2::ROLE_TRAILER, tlL, 16, g_winNowMs);
        const auto snap = state.snapshot();
        ui.render(snap, trL, trN, tlL, tlN, g_winNowMs);
        lv_timer_handler();

        if (snap.parkedScreenOff) {
            std::memset(bgraBuf, 0, sizeof(bgraBuf));
        } else {
            for (int i = 0; i < kDispW * kDispH; ++i) {
                uint8_t r, g, b;
                rgb565ToRgb888(g_fb565[i], r, g, b);
                bgraBuf[i] = (static_cast<uint32_t>(r) << 16) |
                             (static_cast<uint32_t>(g) << 8) |
                             static_cast<uint32_t>(b);
            }
        }

        HDC hdc = GetDC(hwnd);
        StretchDIBits(hdc, 0, 0, kDispW * kScale, kDispH * kScale,
                      0, 0, kDispW, kDispH, bgraBuf, &bmi, DIB_RGB_COLORS, SRCCOPY);
        ReleaseDC(hwnd, hdc);
        Sleep(16);
    }
    return 0;
#else
    std::printf("Run with --dump-all <dir> or compile with -DTECHBIT_SIM_SDL2 for interactive window.\n");
    return 0;
#endif
}
