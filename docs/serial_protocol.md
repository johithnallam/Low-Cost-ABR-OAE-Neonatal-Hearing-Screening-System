# STM32 NUCLEO-F446RE Serial Protocol Specification (v1.0)

NEUROSCAN supports **two** complementary framing modes:

1. **JSON Lines Sample-Block Development Mode** (default, human-readable, `\n`-terminated UTF-8).
2. **Compact Binary Frame Mode** (high-throughput, fixed header + CRC-16/CCITT-FALSE).

## 1. JSON Lines v1.0 Sample-Block Packet

Backward-compatible with Stage 1 single-sample packets (`amplitude_uv` / `microphone_response`), and upgraded to carry sample blocks:

```json
{
  "protocol_version": "1.0",
  "device": "STM32_NUCLEO_F446RE",
  "message_id": 1001,
  "test_type": "ABR",
  "session_id": "NS-ABR-261223-A1B2",
  "patient_id": "NS-2612-0001",
  "ear": "LEFT",
  "sample_rate_hz": 1000,
  "sample_count": 4,
  "amplitude_unit": "uV",
  "acquisition_status": "ACQUIRING",
  "stimulus_count": 100,
  "avg_count": 96,
  "artifact_rejected": 4,
  "noise_estimate": 0.142,
  "snr_db": 8.4,
  "checksum_crc16": "3A9F",
  "samples": [0.2, 0.4, 0.3, -0.1],
  "signal_quality": "VALID"
}
```

### Mandatory Validation Rules (`app/services/serial_manager.py`)
- Rejects malformed JSON, non-object roots, and oversized packets (`> 4096` bytes).
- Verifies `protocol_version == "1.0"`, `test_type in {"ABR","OAE"}`, `ear in {"LEFT","RIGHT"}`, and finite positive `sample_rate_hz <= 250000`.
- Verifies `sample_count == len(samples)` and rejects empty or non-numeric/NaN/Inf entries.
- Verifies `checksum_crc16` when supplied (CRC-16/CCITT-FALSE over compact JSON array).
- Rejects invalid units and mismatches against the bound `session_id` / `patient_id` / `test_type`.
- Tracks `(session_id, message_id)` for **deduplication**, **missing packets** (`missing_packet_count`), and **out-of-order packets** (`out_of_order_count`).

## 2. Compact Binary Frame Layout (Little-Endian)

Implemented identically in `firmware/Communication/binary_frame.c` and `app/services/serial_manager.py`:

| Offset | Size | Field | Value |
|---|---|---|---|
| `0` | 1 | `SYNC0` | `0xAA` |
| `1` | 1 | `SYNC1` | `0x55` |
| `2` | 1 | `version` | `0x01` |
| `3` | 1 | `msg_type` | `0x01` (ABR_BLOCK), `0x02` (OAE_BLOCK), `0x03` (STATUS) |
| `4..5` | 2 | `payload_len` | `uint16` byte length |
| `6..9` | 4 | `sequence_id` | `uint32` packet sequence counter |
| `10..` | `N` | `payload` | Packed samples / status |
| `10+N` | 2 | `crc16` | CRC-16/CCITT-FALSE over bytes `[2 .. 10+N-1]` |

## 3. Host-to-STM32 Commands (JSON Lines)

- `{"protocol_version":"1.0","command":"START_ABR"}`
- `{"protocol_version":"1.0","command":"START_OAE"}`
- `{"protocol_version":"1.0","command":"STOP"}`
- `{"protocol_version":"1.0","command":"PING"}`

## 4. Disconnected / Demo Integrity

When disconnected, no synthetic samples are emitted and the UI displays **`WAITING FOR HARDWARE DATA`**. Only explicitly enabled Software Demonstration Mode emits packets, permanently tagged `is_simulated: true`.
