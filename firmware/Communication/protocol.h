/**
 * @file    protocol.h
 * @brief   Non-blocking TX ring buffer, JSON Lines v1.0 sample-block encoder, and host command parser.
 */

#ifndef NEUROSCAN_PROTOCOL_H
#define NEUROSCAN_PROTOCOL_H

#include <stdint.h>
#include "../Configuration/neuroscan_config.h"

typedef struct {
    char     session_id[40];
    char     patient_id[32];
    ns_ear_t ear;
    ns_test_type_t test_type;
    ns_acq_state_t state;
    uint32_t error_flags;
    uint32_t message_id;
} ns_comm_context_t;

typedef struct {
    uint32_t message_id;
    ns_test_type_t test_type;
    const char *session_id;
    const char *patient_id;
    ns_ear_t ear;
    uint32_t sample_rate_hz;
    uint16_t sample_count;
    const char *amplitude_unit;
    const float *samples;
    const char *acq_status;
    const char *signal_quality;
    uint32_t stimulus_count;
    uint32_t avg_count;
    uint32_t artifact_rejected;
    float noise_estimate;
    float snr_db;
} ns_sample_block_t;

void     ns_proto_init(ns_comm_context_t *ctx);
uint16_t ns_proto_tx_enqueue(const uint8_t *data, uint16_t len);
uint16_t ns_proto_tx_dequeue(uint8_t *out, uint16_t max_len);
uint32_t ns_proto_tx_overflows(void);

uint16_t ns_proto_encode_sample_block_json(
    const ns_sample_block_t *blk,
    char *out_buf,
    uint16_t out_cap
);

/* Host command callbacks invoked from main loop (never ISR) */
typedef void (*ns_cmd_handler_t)(const char *cmd, ns_comm_context_t *ctx);
void ns_proto_rx_feed(uint8_t byte, ns_comm_context_t *ctx, ns_cmd_handler_t handler);

#endif /* NEUROSCAN_PROTOCOL_H */

