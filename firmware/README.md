# NEUROSCAN STM32 NUCLEO-F446RE Firmware Architecture

This directory contains **STM32CubeIDE-compatible C/HAL firmware source modules** structured for clean integration with an STM32F446RE project:

```text
firmware/
├── Configuration/       # neuroscan_config.h, acquisition_profiles.h
├── Core/Inc & Core/Src/ # main.h, main.c, stm32f4xx_it.c (DMA double-buffer coordinator)
├── Drivers/             # Place CubeMX-generated STM32F4xx_HAL_Driver & CMSIS here
├── ABR/                 # Independent ABR pipeline (raw preservation, filter, artifact rejection, averaging)
├── OAE/                 # Independent OAE pipeline (mic buffering, Hann window, radix-2 FFT, noise floor)
├── Communication/       # Lock-free TX ring buffer, JSON Lines v1.0 encoder, CRC-16 binary framing
└── SignalProcessing/    # Portable C biquad, RMS/SNR, Hann window, Cooley-Tukey radix-2 FFT
```

> **Important:** Hardware-dependent ADC channels, external AFE gains, reference voltages, and pin assignments are intentionally kept configurable and **unverified**. Complete [`docs/hardware_requirements.md`](../docs/hardware_requirements.md) and [`docs/stm32_firmware_setup.md`](../docs/stm32_firmware_setup.md) before compiling/flashing.

