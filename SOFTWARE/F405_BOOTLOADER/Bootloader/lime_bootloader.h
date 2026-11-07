#ifndef __LIME_BOOTLOADER__
#define __LIME_BOOTLOADER__

#include "main.h"

typedef enum
{
	lime_boot_status_no_file_system,
	lime_boot_status_has_new_app,
	lime_boot_status_no_need_update,
}lime_boot_status_e;

/* progress report stage */
#define LIME_BOOT_STAGE_VERIFY_FATFS	0
#define LIME_BOOT_STAGE_ERASE			1
#define LIME_BOOT_STAGE_WRITE			2
#define LIME_BOOT_STAGE_VERIFY_FLASH	3

typedef void (*lime_boot_progress_cb_t)(uint8_t stage, uint32_t done, uint32_t total);

/* set ui progress callback, pass NULL to disable */
void lime_boot_set_progress_cb(lime_boot_progress_cb_t cb);

lime_boot_status_e lime_detech_new_app(void);

HAL_StatusTypeDef lime_copy_app(void);

HAL_StatusTypeDef lime_confirm_flash_app(uint32_t address);

HAL_StatusTypeDef lime_confirm_fatfs_app(void);

HAL_StatusTypeDef lime_del_fatfs_app(void);

HAL_StatusTypeDef lime_confirm_flash_signature(void);

HAL_StatusTypeDef lime_jump_app(uint32_t address);

HAL_StatusTypeDef lime_re_create_filesystem(void);

#endif	//__LIME_BOOTLOADER__
