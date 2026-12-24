/**
 * @file    binary_frame.c
 * @brief   CRC-16/CCITT-FALSE and binary frame serializer.
 */

#include "binary_frame.h"
#include <string.h>

uint16_t ns_crc16_ccitt(const uint8_t *data, uint16_t len) {
    uint16_t crc = 0xFFFFU;
    for (uint16_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (uint8_t b = 0; b < 8; b++) {
            if (crc & 0x8000U) {
                crc = (uint16_t)((crc << 1) ^ 0x1021U);
            } else {
                crc <<= 1;
            }
        }
    }
    return crc;
}

uint16_t ns_binary_encode_frame(
    uint8_t msg_type,
    uint32_t seq_id,
    const uint8_t *payload,
    uint16_t payload_len,
    uint8_t *out_buf,
    uint16_t out_cap
) {
    uint16_t total = (uint16_t)(10U + payload_len + 2U);
    if (!out_buf || total > out_cap) return 0U;

    out_buf[0] = NS_FRAME_SYNC0;
    out_buf[1] = NS_FRAME_SYNC1;
    out_buf[2] = NS_FRAME_VERSION;
    out_buf[3] = msg_type;
    out_buf[4] = (uint8_t)(payload_len & 0xFFU);
    out_buf[5] = (uint8_t)((payload_len >> 8) & 0xFFU);
    out_buf[6] = (uint8_t)(seq_id & 0xFFU);
    out_buf[7] = (uint8_t)((seq_id >> 8) & 0xFFU);
    out_buf[8] = (uint8_t)((seq_id >> 16) & 0xFFU);
    out_buf[9] = (uint8_t)((seq_id >> 24) & 0xFFU);

    if (payload && payload_len > 0U) {
        memcpy(&out_buf[10], payload, payload_len);
    }

    uint16_t crc = ns_crc16_ccitt(&out_buf[2], (uint16_t)(8U + payload_len));
    out_buf[10U + payload_len] = (uint8_t)(crc & 0xFFU);
    out_buf[11U + payload_len] = (uint8_t)((crc >> 8) & 0xFFU);
    return total;
}

