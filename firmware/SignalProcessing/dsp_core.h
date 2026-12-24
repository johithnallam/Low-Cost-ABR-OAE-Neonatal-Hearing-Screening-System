/**
 * @file    dsp_core.h
 * @brief   Lightweight C biomedical DSP utilities for Cortex-M4 (FPU-friendly).
 */

#ifndef DSP_CORE_H
#define DSP_CORE_H

#include <stdint.h>

typedef struct {
    float b0, b1, b2;
    float a1, a2;
    float z1, z2;
} ns_biquad_t;

void  ns_dsp_remove_mean(float *buf, uint16_t n);
void  ns_dsp_biquad_reset(ns_biquad_t *f);
void  ns_dsp_biquad_init_lowpass(ns_biquad_t *f, float fs_hz, float fc_hz, float q);
void  ns_dsp_biquad_init_highpass(ns_biquad_t *f, float fs_hz, float fc_hz, float q);
float ns_dsp_biquad_step(ns_biquad_t *f, float x);
void  ns_dsp_biquad_process(ns_biquad_t *f, float *buf, uint16_t n);

float ns_dsp_rms(const float *buf, uint16_t n);
float ns_dsp_peak_abs(const float *buf, uint16_t n);
float ns_dsp_noise_sigma_diff(const float *buf, uint16_t n);
float ns_dsp_snr_db(float signal_rms, float noise_rms);

void  ns_dsp_apply_hann(float *buf, uint16_t n);
void  ns_dsp_fft_radix2(float *real, float *imag, uint16_t n);
void  ns_dsp_fft_magnitude(const float *real, const float *imag, float *mag_out, uint16_t n_half);

#endif /* DSP_CORE_H */

