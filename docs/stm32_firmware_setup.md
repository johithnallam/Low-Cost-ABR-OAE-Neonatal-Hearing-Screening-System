# STM32CubeIDE Firmware Setup Guide (NUCLEO-F446RE)

## 1. Create CubeIDE Project
1. Open **STM32CubeIDE** → **File → New → STM32 Project**.
2. Select Board **`NUCLEO-F446RE`** (MCU `STM32F446RETx`).
3. Configure peripherals in `.ioc`:
   - **`USART2`** (ST-Link Virtual COM Port on `PA2`/`PA3`): Asynchronous, `115200 8N1`, enable global interrupt (`RX IT`).
   - **`TIM2`**: Internal clock, configure prescaler/period so `TRGO` Update Event matches your verified sampling rate.
   - **`ADC1`** (or `SPI`/`I2S` for external ADC): External trigger conversion source = `TIM2 TRGO`, DMA circular mode (`Half Word`), enable DMA interrupt.
   - **`EXTI`** (optional stimulus trigger input pin): Rising edge interrupt for `HAL_GPIO_EXTI_Callback`.

## 2. Import NEUROSCAN Firmware Modules
Copy the following folders from `neuroscan/firmware/` into your CubeIDE project source tree:
- `Configuration/`
- `SignalProcessing/`
- `Communication/`
- `ABR/`
- `OAE/`

Merge `Core/Inc/main.h`, `Core/Src/main.c` (`neuroscan_app_init()`, `neuroscan_app_loop_step()`), and `Core/Src/stm32f4xx_it.c` into CubeMX `USER CODE` sections so regenerating `.ioc` preserves your logic.

## 3. Build & Flash
1. Update `firmware/Configuration/acquisition_profiles.h` with your **actual** ADC resolution, measured Vref, and AFE/mic gain. Keep calibration fields at `0.0f` until measured.
2. Build (`Project → Build Project`) with `ARM GCC` (C11, `-lm` linked for `math.h`).
3. Flash via onboard ST-Link (`Run → Debug`).
4. Confirm COM port appears in Device Manager (Windows) or `/dev/ttyACM0` (Linux), then connect from NEUROSCAN **Hardware Connection**.

