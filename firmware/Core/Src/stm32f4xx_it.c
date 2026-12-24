/**
 * @file    stm32f4xx_it.c
 * @brief   Minimal external stimulus trigger EXTI hook (integrate with CubeMX-generated file).
 */

#include "main.h"

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin) {
    /* Replace GPIO_PIN_0 with actual stimulus trigger sync pin from your schematic. */
    (void)GPIO_Pin;
    g_stim_trigger_flag = 1U;
}

