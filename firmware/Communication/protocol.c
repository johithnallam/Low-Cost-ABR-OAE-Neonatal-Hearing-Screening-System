/**
 * @file    protocol.c
 * @brief   Lock-free SPSC TX ring buffer & JSON Lines v1.0 sample-block serializer.
 *
 * No blocking HAL_UART_Transmit() calls occur inside acquisition interrupts.
 * Acquisition tasks enqueue encoded frames into the ring buffer; main loop drains
 * them via DMA/IT UART or USB CDC.
 */

#include "protocol.h"
#include "binary_frame.h"
#include <stdio.h>
#include <string.h>

static uint8_t  s_tx_ring[NEUROSCAN_TX_RING_SIZE];
static volatile uint32_t s_tx_head = 0U;
static volatile uint32_t s_tx_tail = 0U;
static volatile uint32_t s_tx_overflow_count = 0U;

static char     s_rx_line[NEUROSCAN_RX_RING_SIZE];
static uint16_t s_rx_pos = 0U;

void ns_proto_init(ns_comm_context_t *ctx) {
    s_tx_head = 0U;
    s_tx_tail = 0U;
    s_tx_overflow_count = 0U;
    s_rx_pos = 0U;
    if (ctx) {
        memset(ctx, 0, sizeof(*ctx));
        strcpy(ctx->session_id, "UNBOUND");
        strcpy(ctx->patient_id, "UNBOUND");
        ctx->ear = NS_EAR_LEFT;
        ctx->test_type = NS_TEST_NONE;
        ctx->state = NS_ACQ_IDLE;
        ctx->error_flags = NS_ERR_NOT_CONFIGURED;
    }
}

uint16_t ns_proto_tx_enqueue(const uint8_t *data, uint16_t len) {
    if (!data || len == 0U) return 0U;
    uint32_t head = s_tx_head;
    uint32_t tail = s_tx_tail;
    uint32_t used = head - tail;
    uint32_t free_space = NEUROSCAN_TX_RING_SIZE - used;
    if (len > free_space) {
        s_tx_overflow_count++;
        return 0U;
    }
    for (uint16_t i = 0; i < len; i++) {
        s_tx_ring[(head + i) % NEUROSCAN_TX_RING_SIZE] = data[i];
    }
    s_tx_head = head + len;
    return len;
}

uint16_t ns_proto_tx_dequeue(uint8_t *out, uint16_t max_len) {
    if (!out || max_len == 0U) return 0U;
    uint32_t head = s_tx_head;
    uint32_t tail = s_tx_tail;
    uint32_t avail = head - tail;
    uint16_t n = (avail < max_len) ? (uint16_t)avail : max_len;
    for (uint16_t i = 0; i < n; i++) {
        out[i] = s_tx_ring[(tail + i) % NEUROSCAN_TX_RING_SIZE];
    }
    s_tx_tail = tail + n;
    return n;
}

uint32_t ns_proto_tx_overflows(void) {
    return s_tx_overflow_count;
}

uint16_t ns_proto_encode_sample_block_json(
    const ns_sample_block_t *blk,
    char *out_buf,
    uint16_t out_cap
) {
    if (!blk || !out_buf || out_cap < 192U) return 0U;

    const char *tt = (blk->test_type == NS_TEST_ABR) ? "ABR" : "OAE";
    const char *ear = (blk->ear == NS_EAR_LEFT) ? "LEFT" : "RIGHT";

    int pos = snprintf(
        out_buf, out_cap,
        "{\"protocol_version\":\"%s\",\"device\":\"%s\",\"message_id\":%lu,"
        "\"test_type\":\"%s\",\"session_id\":\"%s\",\"patient_id\":\"%s\","
        "\"ear\":\"%s\",\"sample_rate_hz\":%lu,\"sample_count\":%u,"
        "\"amplitude_unit\":\"%s\",\"acquisition_status\":\"%s\","
        "\"signal_quality\":\"%s\",\"stimulus_count\":%lu,\"avg_count\":%lu,"
        "\"artifact_rejected\":%lu,\"noise_estimate\":%.4f,\"snr_db\":%.2f,"
        "\"samples\":[",
        NEUROSCAN_PROTOCOL_VERSION,
        NEUROSCAN_DEVICE_ID,
        (unsigned long)blk->message_id,
        tt,
        blk->session_id ? blk->session_id : "UNBOUND",
        blk->patient_id ? blk->patient_id : "UNBOUND",
        ear,
        (unsigned long)blk->sample_rate_hz,
        (unsigned)blk->sample_count,
        blk->amplitude_unit ? blk->amplitude_unit : "raw",
        blk->acq_status ? blk->acq_status : "ACQUIRING",
        blk->signal_quality ? blk->signal_quality : "VALID",
        (unsigned long)blk->stimulus_count,
        (unsigned long)blk->avg_count,
        (unsigned long)blk->artifact_rejected,
        blk->noise_estimate,
        blk->snr_db
    );
    if (pos < 0 || (uint16_t)pos >= out_cap) return 0U;

    for (uint16_t i = 0; i < blk->sample_count; i++) {
        int n = snprintf(
            out_buf + pos, out_cap - (uint16_t)pos,
            "%s%.4f", (i > 0U) ? "," : "", blk->samples[i]
        );
        if (n < 0 || (uint16_t)(pos + n + 4) >= out_cap) return 0U;
        pos += n;
    }

    int end = snprintf(out_buf + pos, out_cap - (uint16_t)pos, "]}\n");
    if (end < 0 || (uint16_t)(pos + end) >= out_cap) return 0U;
    return (uint16_t)(pos + end);
}

void ns_proto_rx_feed(uint8_t byte, ns_comm_context_t *ctx, ns_cmd_handler_t handler) {
    if (byte == '\r') return;
    if (byte == '\n') {
        s_rx_line[s_rx_pos] = '\0';
        if (handler && s_rx_pos > 0U) {
            handler(s_rx_line, ctx);
        }
        s_rx_pos = 0U;
        return;
    }
    if (s_rx_pos < (NEUROSCAN_RX_RING_SIZE - 1U)) {
        s_rx_line[s_rx_pos++] = (char)byte;
    } else {
        s_rx_pos = 0U;
        if (ctx) ctx->error_flags |= NS_ERR_RX_OVERFLOW;
    }
}

