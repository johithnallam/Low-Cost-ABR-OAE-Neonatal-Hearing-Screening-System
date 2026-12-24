/**
 * @file    acquisition_profiles.h
 * @brief   Separate configurable acquisition profiles for ABR and OAE pipelines.
 *
 * NOTE: Internal STM32F446RE 12-bit ADC alone does NOT provide medical-grade CMRR,
 * microvolt gain, electrical isolation, or low-noise audio dynamic range required for
 * valid neonatal ABR/OAE. These profiles define the firmware buffer/timer architecture
 * to interface with an external biopotential AFE (ABR) and audio ADC/preamp (OAE).
 */

#ifndef ACQUISITION_PROFILES_H
#define ACQUISITION_PROFILES_H

#include <stdint.h>

/* --------------------------------------------------------------------------
 * ABR Acquisition Profile (configurable for external biopotential AFE + ADC)
 * -------------------------------------------------------------------------- */
typedef struct {
    uint32_t sample_rate_hz;        /* Timer-triggered sampling frequency (configure per ADC) */
    uint16_t epoch_samples;         /* Samples per post-stimulus sweep window */
    uint16_t dma_block_samples;     /* Half-buffer size transferred per DMA interrupt */
    uint16_t tx_block_samples;      /* Samples bundled per JSON/binary packet */
    uint32_t target_averages;       /* Target stimulus-synchronized ensemble sweeps */
    float    artifact_threshold;    /* Peak threshold (in raw ADC/calibrated units) */
    float    bp_low_hz;             /* Optional bandpass lower cutoff (Hz) */
    float    bp_high_hz;            /* Optional bandpass upper cutoff (Hz) */
    uint8_t  baseline_enable;       /* 1 = remove epoch DC offset */
    uint8_t  filter_enable;         /* 1 = apply biquad bandpass */
    uint8_t  adc_resolution_bits;   /* Set to actual ADC bits (e.g., 16/24 ext, 12 int) */
    float    adc_ref_voltage_v;     /* Set from measured Vref (0.0f = uncalibrated) */
    float    afe_gain;              /* Set from measured AFE gain (0.0f = uncalibrated) */
} ns_abr_profile_t;

/* --------------------------------------------------------------------------
 * OAE Acquisition Profile (configurable for probe mic preamp + audio ADC)
 * -------------------------------------------------------------------------- */
typedef struct {
    uint32_t sample_rate_hz;        /* Audio sampling frequency (e.g., I2S/external ADC) */
    uint16_t dma_block_samples;     /* Half-buffer DMA block size */
    uint16_t fft_size;              /* Must be power of 2 (e.g., 256, 512, 1024) */
    uint16_t tx_block_samples;      /* Samples bundled per JSON/binary packet */
    float    stim_freq_f1_hz;       /* Optional DPOAE primary f1 (0 if unset) */
    float    stim_freq_f2_hz;       /* Optional DPOAE primary f2 (0 if unset) */
    uint8_t  window_enable;         /* 1 = apply Hann window before FFT */
    uint8_t  adc_resolution_bits;   /* Set to actual audio ADC resolution */
    float    mic_sensitivity_mv_pa; /* Measured mic sensitivity (0.0f = uncalibrated) */
    float    preamp_gain;           /* Measured preamp gain (0.0f = uncalibrated) */
} ns_oae_profile_t;

/* Default UNCALIBRATED firmware profiles (0.0f calibration fields require measurement) */
#define NS_ABR_PROFILE_DEFAULT { \
    .sample_rate_hz      = 1000U, \
    .epoch_samples       = 64U,   \
    .dma_block_samples   = 32U,   \
    .tx_block_samples    = 16U,   \
    .target_averages     = 1000U, \
    .artifact_threshold  = 50.0f, \
    .bp_low_hz           = 30.0f, \
    .bp_high_hz          = 300.0f,\
    .baseline_enable     = 1U,    \
    .filter_enable       = 1U,    \
    .adc_resolution_bits = 12U,   \
    .adc_ref_voltage_v   = 0.0f,  /* UNCALIBRATED: measure Vref */ \
    .afe_gain            = 0.0f   /* UNCALIBRATED: measure AFE gain */ \
}

#define NS_OAE_PROFILE_DEFAULT { \
    .sample_rate_hz        = 8000U,  \
    .dma_block_samples     = 256U,   \
    .fft_size              = 256U,   \
    .tx_block_samples      = 32U,    \
    .stim_freq_f1_hz       = 0.0f,   \
    .stim_freq_f2_hz       = 0.0f,   \
    .window_enable         = 1U,     \
    .adc_resolution_bits   = 12U,    \
    .mic_sensitivity_mv_pa = 0.0f,   /* UNCALIBRATED: acoustic coupler required */ \
    .preamp_gain           = 0.0f    /* UNCALIBRATED: measure preamp gain */ \
}

#endif /* ACQUISITION_PROFILES_H */

