# STM32 HAL Drivers Directory

Generate `STM32F4xx_HAL_Driver` and `CMSIS` inside STM32CubeIDE for target **`STM32F446RETx`** (NUCLEO-F446RE) and place them here.

Do not copy unverified third-party drivers manually. Let STM32CubeMX configure:
- `USART2` (`PA2`/`PA3`, ST-Link Virtual COM Port, `115200 8N1`, RX interrupt enabled)
- `TIM2` trigger output (`TRGO` Update Event) set to match your active acquisition sample rate
- `ADC1` (or `SPI`/`I2S` for an external low-noise biopotential/audio ADC) with circular DMA double-buffer
- Optional `USB_OTG_FS` CDC if using an external USB connector instead of ST-Link VCP

