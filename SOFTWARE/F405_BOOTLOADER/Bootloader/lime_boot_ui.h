#ifndef __LIME_BOOT_UI_H__
#define __LIME_BOOT_UI_H__

#include <stdint.h>

/* firmware update progress ui, draw by lcd driver directly(no lvgl) */
void boot_ui_init(void);
void boot_ui_stage(const char *stage);
void boot_ui_progress(uint32_t done, uint32_t total);
void boot_ui_percent(uint8_t percent);
void boot_ui_result(uint8_t is_ok);

#endif	//__LIME_BOOT_UI_H__
