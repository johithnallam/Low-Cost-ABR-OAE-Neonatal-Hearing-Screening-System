/**
 * @file    main.c
 * @brief   STM32 NUCLEO-F446RE main acquisition coordinator (STM32CubeIDE HAL template).
 *
 * ARCHITECTURE NOTES:
 * - Timer (TIM2) triggers ADC/external ADC acquisition at the active profile rate.
 * - DMA operates in circular double-buffer mode; ISRs ONLY set flags (zero blocking TX).
 * - Host commands arrive on USART2 (ST-Link Virtual COM Port) or USB CDC via RX IT.
 * - Verify pin mapping and external AFE wiring before connecting to real subjects.
 */

#include "main.h"
#include <string.h>

/* HAL handles — generated & configured in STM32CubeMX (.ioc) for your actual PCB */
extern UART_HandleTypeDef huart2;
extern ADC_HandleTypeDef  hadc1;
extern TIM_HandleTypeDef  htim2;

#define DMA_DOUBLE_BUF_LEN 64U
static uint16_t s_dma_buf[DMA_DOUBLE_BUF_LEN];
static uint8_t  s_rx_byte;
static uint8_t  s_tx_drain_buf[256];

volatile uint8_t g_dma_half_ready    = 0U;
volatile uint8_t g_dma_full_ready    = 0U;
volatile uint8_t g_stim_trigger_flag = 0U;

static ns_comm_context_t s_comm;
static ns_abr_pipeline_t s_abr;
static ns_oae_pipeline_t s_oae;

static void _handle_host_command(const char *cmd, ns_comm_context_t *ctx) {
    if (strstr(cmd, "\"START_ABR\"") != NULL) {
        ns_oae_stop(&s_oae);
        ns_abr_start(&s_abr);
        ctx->test_type = NS_TEST_ABR;
        ctx->state = NS_ACQ_ACQUIRING;
        HAL_TIM_Base_Start(&htim2);
        HAL_ADC_Start_DMA(&hadc1, (uint32_t *)s_dma_buf, DMA_DOUBLE_BUF_LEN);
    } else if (strstr(cmd, "\"START_OAE\"") != NULL) {
        ns_abr_stop(&s_abr);
        ns_oae_start(&s_oae);
        ctx->test_type = NS_TEST_OAE;
        ctx->state = NS_ACQ_ACQUIRING;
        HAL_TIM_Base_Start(&htim2);
        HAL_ADC_Start_DMA(&hadc1, (uint32_t *)s_dma_buf, DMA_DOUBLE_BUF_LEN);
    } else if (strstr(cmd, "\"STOP\"") != NULL) {
        ns_abr_stop(&s_abr);
        ns_oae_stop(&s_oae);
        HAL_ADC_Stop_DMA(&hadc1);
        HAL_TIM_Base_Stop(&htim2);
        ctx->state = NS_ACQ_STOPPED;
    } else if (strstr(cmd, "\"PING\"") != NULL) {
        const char *pong = "{\"protocol_version\":\"1.0\",\"device\":\"STM32_NUCLEO_F446RE\",\"status\":\"PONG\",\"fw_version\":\"" NEUROSCAN_FW_VERSION "\"}\n";
        ns_proto_tx_enqueue((const uint8_t *)pong, (uint16_t)strlen(pong));
    } else {
        ctx->error_flags |= NS_ERR_BAD_COMMAND;
    }
}

/* DMA Half/Complete callbacks — flag only, NEVER call UART/USB blocking TX here */
void HAL_ADC_ConvHalfCpltCallback(ADC_HandleTypeDef *hadc) {
    if (hadc->Instance == ADC1) g_dma_half_ready = 1U;
}

void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef *hadc) {
    if (hadc->Instance == ADC1) g_dma_full_ready = 1U;
}

void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart) {
    if (huart->Instance == USART2) {
        ns_proto_rx_feed(s_rx_byte, &s_comm, _handle_host_command);
        HAL_UART_Receive_IT(&huart2, &s_rx_byte, 1U);
    }
}

void neuroscan_app_init(void) {
    ns_proto_init(&s_comm);
    ns_abr_init(&s_abr, NULL);
    ns_oae_init(&s_oae, NULL);
    HAL_UART_Receive_IT(&huart2, &s_rx_byte, 1U);
}

void neuroscan_app_loop_step(void) {
    if (g_stim_trigger_flag) {
        g_stim_trigger_flag = 0U;
        if (s_comm.test_type == NS_TEST_ABR) ns_abr_on_stimulus_trigger(&s_abr);
    }

    if (g_dma_half_ready) {
        g_dma_half_ready = 0U;
        if (s_comm.test_type == NS_TEST_ABR) {
            ns_abr_process_dma_block(&s_abr, &s_dma_buf[0], DMA_DOUBLE_BUF_LEN / 2U, &s_comm);
        } else if (s_comm.test_type == NS_TEST_OAE) {
            ns_oae_process_dma_block(&s_oae, &s_dma_buf[0], DMA_DOUBLE_BUF_LEN / 2U, &s_comm);
        }
    }

    if (g_dma_full_ready) {
        g_dma_full_ready = 0U;
        if (s_comm.test_type == NS_TEST_ABR) {
            ns_abr_process_dma_block(&s_abr, &s_dma_buf[DMA_DOUBLE_BUF_LEN / 2U], DMA_DOUBLE_BUF_LEN / 2U, &s_comm);
        } else if (s_comm.test_type == NS_TEST_OAE) {
            ns_oae_process_dma_block(&s_oae, &s_dma_buf[DMA_DOUBLE_BUF_LEN / 2U], DMA_DOUBLE_BUF_LEN / 2U, &s_comm);
        }
    }

    /* Non-ISR TX drain (safe to transmit chunks via HAL_UART_Transmit_IT or DMA in CubeIDE) */
    uint16_t n = ns_proto_tx_dequeue(s_tx_drain_buf, sizeof(s_tx_drain_buf));
    if (n > 0U) {
        HAL_UART_Transmit(&huart2, s_tx_drain_buf, n, 20U);
    }
}

void Error_Handler(void) {
    __disable_irq();
    while (1) {
    }
}

