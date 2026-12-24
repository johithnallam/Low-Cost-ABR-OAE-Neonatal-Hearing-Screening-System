/**
 * @file    main.h
 * @brief   STM32CubeIDE main header for NEUROSCAN NUCLEO-F446RE firmware skeleton.
 */

#ifndef __MAIN_H
#define __MAIN_H

#include "stm32f4xx_hal.h"
#include "../Configuration/neuroscan_config.h"
#include "../ABR/abr_pipeline.h"
#include "../OAE/oae_pipeline.h"
#include "../Communication/protocol.h"

void Error_Handler(void);

/* DMA half/full completion flags set in ISRs, serviced in main loop */
extern volatile uint8_t g_dma_half_ready;
extern volatile uint8_t g_dma_full_ready;
extern volatile uint8_t g_stim_trigger_flag;

#endif /* __MAIN_H */

