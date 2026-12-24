/**
 * @file    binary_frame.h
 * @brief   Compact binary packet framing with length and CRC-16/CCITT checksum.
 *
 * Frame layout (little-endian):
 *   [0]      0xAA (SYNC0)
 *   [1]      0x55 (SYNC1)
 *   [2]      version (0x01)
 *   [3]      msg_type (0x01=ABR_BLOCK, 0x02=OAE_BLOCK, 0x03=STATUS)
 *   [4..5]   payload_len (uint16)
 *   [6..9]   sequence_id (uint32)
 *   [10..]   payload bytes
 *   [end-2]  CRC-16/CCITT-FALSE over bytes [2 .. 10+payload_len-1]
 */

#ifndef BINARY_FRAME_H
#define BINARY_FRAME_H

#include <stdint.h>

#define NS_FRAME_SYNC0      0xAAU
#define NS_FRAME_SYNC1      0x55U
#define NS_FRAME_VERSION    0x01U

#define NS_MSG_ABR_BLOCK    0x01U
#define NS_MSG_OAE_BLOCK    0x02U
#define NS_MSG_STATUS       0x03U

uint16_t ns_crc16_ccitt(const uint8_t *data, uint16_t len);
uint16_t ns_binary_encode_frame(
    uint8_t msg_type,
    uint32_t seq_id,
    const uint8_t *payload,
    uint16_t payload_len,
    uint8_t *out_buf,
    uint16_t out_cap
);

#endif /* BINARY_FRAME_H */

