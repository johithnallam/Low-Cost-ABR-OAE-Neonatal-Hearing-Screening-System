# Hardware & Software Testing Report (Stage 2)

## 1. Automated Verification Summary

Run with:
```powershell
cd c:\Users\JOHITH\project\neuroscan
.\.venv\Scripts\python.exe -m pytest tests -v
```

### Verified Using Software / Automated Tests
- Sample-block JSON Lines v1.0 validation (`sample_count`, numeric integrity, optional `checksum_crc16`).
- Compact Binary Frame encode/decode round-trip and bit-flip/sync/truncation rejection.
- Packet sequence validation (`missing_packet_count`, `out_of_order_count`, deduplication).
- Separate `connection_status` vs `acquisition_status` state machine.
- Calibration lifecycle (`NOT_CALIBRATED` default, rejects fake `CALIBRATED`, enforces `CALIBRATION_EXPIRED`, gates OAE FFT `dB SPL` vs `dB (rel.)`).
- ABR artifact rejection counting & validity flags (`assess_abr_quality`).
- OAE stimulus contamination spectral ratio (`assess_oae_quality`).
- Explicit `SIMULATED` ABR and OAE demo streams (every sample tagged `is_simulated: true`).
- All Stage 1 tests: auth/RBAC, offline zero-CDN check, patient CRUD & masking, session lifecycle, waveform immutability & SHA-256, Wave I/III/V manual annotations, ReportLab PDF generation & review workflow.

## 2. Features Verified Using Actual Physical Hardware
- **None in this environment.** No physical STM32 NUCLEO-F446RE board, biopotential AFE, acoustic probe, or calibration coupler was connected during automated testing.

## 3. Manual Bench Tests Required Once Hardware Is Assembled
1. Confirm ST-Link VCP enumeration and `PING` → `PONG` handshake at `115200 8N1`.
2. Disconnect USB mid-stream and verify `connection_status` transitions to `ERROR` and reconnects safely.
3. Inject calibrated bench test waveform and verify DMA stability, sample-rate accuracy, and zero TX overflows.
4. Perform acoustic coupler calibration before enabling OAE `dB SPL` units.
5. Verify electrical isolation & safety compliance before any approved human research study.

