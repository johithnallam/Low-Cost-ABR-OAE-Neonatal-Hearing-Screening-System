/**
 * @file    neuroscan_config.h
 * @brief   Global hardware-independent & board-configurable settings for NEUROSCAN STM32F446RE firmware.
 *
 * IMPORTANT: Pin assignments, ADC channels, external AFE gains, and reference voltages
 * MUST be updated to match the actual populated schematic before connecting to electrodes
 * or acoustic probes. No unverified defaults here represent measured calibration values.
 */

#ifndef NEUROSCAN_CONFIG_H
#define NEUROSCAN_CONFIG_H

#include <stdint.h>

#define NEUROSCAN_FW_VERSION        "2.0.0-alpha"
#define NEUROSCAN_PROTOCOL_VERSION  "1.0"
#define NEUROSCAN_DEVICE_ID         "STM32_NUCLEO_F446RE"

/* Communication mode: 1 = JSON Lines development mode, 0 = Compact Binary Frame mode */
#ifndef NEUROSCAN_COMM_JSON_MODE
#define NEUROSCAN_COMM_JSON_MODE    1
#endif

/* UART / ST-Link Virtual COM Port baud rate (configurable to match host SerialManager) */
#ifndef NEUROSCAN_UART_BAUDRATE
#define NEUROSCAN_UART_BAUDRATE     115200U
#endif

/* Non-blocking TX ring buffer size (power of 2 recommended). ISRs enqueue only. */
#define NEUROSCAN_TX_RING_SIZE      8192U
#define NEUROSCAN_RX_RING_SIZE      1024U
#define NEUROSCAN_MAX_JSON_LEN      1024U

/* Hardware calibration status flags (never report calibrated=1 without instrument verification) */
#define NEUROSCAN_CAL_VERIFIED_FLAG 0U

/* Compile-time placeholder flags reminding integrators to verify PCB wiring */
#define NEUROSCAN_PINMAP_VERIFIED   0U

/* Acquisition state enumeration */
typedef enum {
    NS_ACQ_IDLE             = 0,
    NS_ACQ_WAITING_FOR_DATA = 1,
    NS_ACQ_ACQUIRING        = 2,
    NS_ACQ_PAUSED           = 3,
    NS_ACQ_STOPPED          = 4,
    NS_ACQ_ERROR            = 5
} ns_acq_state_t;

typedef enum {
    NS_TEST_NONE = 0,
    NS_TEST_ABR  = 1,
    NS_TEST_OAE  = 2
} ns_test_type_t;

typedef enum {
    NS_EAR_LEFT  = 0,
    NS_EAR_RIGHT = 1
} ns_ear_t;

/* Error bitmask reported to host */
#define NS_ERR_NONE             0x0000U
#define NS_ERR_DMA_OVERRUN      0x0001U
#define NS_ERR_TX_OVERFLOW      0x0002U
#define NS_ERR_RX_OVERFLOW      0x0004U
#define NS_ERR_BAD_COMMAND      0x0008U
#define NS_ERR_ADC_FAULT        0x0010U
#define NS_ERR_NOT_CONFIGURED   0x0020U
#define NS_ERR_ARTIFACT_BURST   0x0040U

#endif /* NEUROSCAN_CONFIG_H */

