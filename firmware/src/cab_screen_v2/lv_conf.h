#ifndef LV_CONF_H
#define LV_CONF_H

/* TechBIT cab_screen_v2 LVGL 9 Configuration (480x320 RGB565, N8R2 + PC Sim) */

#define LV_COLOR_FORMAT_DEFAULT LV_COLOR_FORMAT_RGB565
#define LV_COLOR_DEPTH 16

/* Memory: 96 KB static pool (simulator peak measured at 64.2 KB -> +50% headroom) */
#define LV_USE_STDLIB_MALLOC    LV_STDLIB_BUILTIN
#define LV_USE_STDLIB_STRING    LV_STDLIB_CLIB
#define LV_USE_STDLIB_SPRINTF   LV_STDLIB_CLIB
#define LV_MEM_SIZE             (96U * 1024U)
#define LV_MEM_ADR              0

/* Refresh & timing */
#define LV_DEF_REFR_PERIOD      16
#define LV_DPI_DEF              160

/* Rendering: software only, disable heavy features not used on 480x320 SPI */
#define LV_USE_DRAW_SW          1
#define LV_DRAW_SW_SUPPORT_RGB565         1
#define LV_DRAW_SW_SUPPORT_RGB565_SWAPPED 1
#define LV_DRAW_SW_SUPPORT_RGB888         1
#define LV_DRAW_SW_SUPPORT_XRGB8888       1
#define LV_DRAW_SW_SUPPORT_ARGB8888       1
#define LV_DRAW_SW_COMPLEX      1
#define LV_DRAW_SW_SHADOW_CACHE_SIZE 0

/* Logging off for production flash savings */
#define LV_USE_LOG              0

/* Asserts */
#define LV_USE_ASSERT_NULL          1
#define LV_USE_ASSERT_MALLOC        1
#define LV_USE_ASSERT_STYLE         0
#define LV_USE_ASSERT_MEM_INTEGRITY 0
#define LV_USE_ASSERT_OBJ           0

/* Built-in fonts: keep only 14px as minimal LVGL default; TechBIT uses IBM Plex Sans tb_font_* */
#define LV_FONT_MONTSERRAT_8    0
#define LV_FONT_MONTSERRAT_10   0
#define LV_FONT_MONTSERRAT_12   0
#define LV_FONT_MONTSERRAT_14   1
#define LV_FONT_MONTSERRAT_16   0
#define LV_FONT_MONTSERRAT_18   0
#define LV_FONT_MONTSERRAT_20   0
#define LV_FONT_MONTSERRAT_22   0
#define LV_FONT_MONTSERRAT_24   0
#define LV_FONT_MONTSERRAT_26   0
#define LV_FONT_MONTSERRAT_28   0
#define LV_FONT_MONTSERRAT_30   0
#define LV_FONT_MONTSERRAT_32   0
#define LV_FONT_MONTSERRAT_34   0
#define LV_FONT_MONTSERRAT_36   0
#define LV_FONT_MONTSERRAT_38   0
#define LV_FONT_MONTSERRAT_40   0
#define LV_FONT_MONTSERRAT_42   0
#define LV_FONT_MONTSERRAT_44   0
#define LV_FONT_MONTSERRAT_46   0
#define LV_FONT_MONTSERRAT_48   0
#define LV_FONT_DEFAULT         &lv_font_montserrat_14
#define LV_FONT_FMT_TXT_LARGE   0
#define LV_USE_FONT_PLACEHOLDER 1

/* Text encoding */
#define LV_TXT_ENC              LV_TXT_ENC_UTF8
#define LV_TXT_BREAK_CHARS      " ,.;:-_)]}"

/* Widgets: enable only what TechBIT Cab UI actually uses to keep flash compact */
#define LV_USE_LABEL            1
#define LV_USE_LINE             1
#define LV_USE_BAR              1
#define LV_USE_BUTTON           1
#define LV_USE_ARC              0
#define LV_USE_ANIMIMG          0
#define LV_USE_BUTTONMATRIX     0
#define LV_USE_CALENDAR         0
#define LV_USE_CANVAS           0
#define LV_USE_CHART            0
#define LV_USE_CHECKBOX         0
#define LV_USE_DROPDOWN         0
#define LV_USE_IMAGE            0
#define LV_USE_IMAGEBUTTON      0
#define LV_USE_KEYBOARD         0
#define LV_USE_LED              0
#define LV_USE_LIST             0
#define LV_USE_LOTTIE           0
#define LV_USE_MENU             0
#define LV_USE_MSGBOX           0
#define LV_USE_ROLLER           0
#define LV_USE_SCALE            0
#define LV_USE_SLIDER           0
#define LV_USE_SPAN             0
#define LV_USE_SPINBOX          0
#define LV_USE_SPINNER          0
#define LV_USE_SWITCH           0
#define LV_USE_TABLE            0
#define LV_USE_TABVIEW          0
#define LV_USE_TEXTAREA         0
#define LV_USE_TILEVIEW         0
#define LV_USE_WIN              0

/* Layouts & Themes */
#define LV_USE_FLEX             1
#define LV_USE_GRID             0
#define LV_USE_THEME_DEFAULT    0
#define LV_USE_THEME_SIMPLE     1
#define LV_USE_THEME_MONO       0

/* Disable unused observers/decoders/demos */
#define LV_USE_OBSERVER         0
#define LV_USE_SNAPSHOT         0
#define LV_USE_SYSMON           0
#define LV_USE_PROFILER         0
#define LV_USE_MONKEY           0
#define LV_BUILD_EXAMPLES       0
#define LV_BUILD_DEMOS          0

#endif /* LV_CONF_H */
