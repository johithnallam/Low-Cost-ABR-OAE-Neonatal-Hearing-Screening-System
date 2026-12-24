/**
 * @file    dsp_core.c
 * @brief   Portable single-precision DSP primitives for STM32F446RE (Cortex-M4F).
 */

#include "dsp_core.h"
#include <math.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846f
#endif

void ns_dsp_remove_mean(float *buf, uint16_t n) {
    if (!buf || n == 0U) return;
    float sum = 0.0f;
    for (uint16_t i = 0; i < n; i++) sum += buf[i];
    float mean = sum / (float)n;
    for (uint16_t i = 0; i < n; i++) buf[i] -= mean;
}

void ns_dsp_biquad_reset(ns_biquad_t *f) {
    if (!f) return;
    f->z1 = 0.0f;
    f->z2 = 0.0f;
}

void ns_dsp_biquad_init_lowpass(ns_biquad_t *f, float fs_hz, float fc_hz, float q) {
    if (!f || fs_hz <= 0.0f || fc_hz <= 0.0f || q <= 0.0f) return;
    float w0 = 2.0f * (float)M_PI * fc_hz / fs_hz;
    float cw = cosf(w0);
    float sw = sinf(w0);
    float alpha = sw / (2.0f * q);
    float a0 = 1.0f + alpha;
    f->b0 = ((1.0f - cw) * 0.5f) / a0;
    f->b1 = (1.0f - cw) / a0;
    f->b2 = f->b0;
    f->a1 = (-2.0f * cw) / a0;
    f->a2 = (1.0f - alpha) / a0;
    ns_dsp_biquad_reset(f);
}

void ns_dsp_biquad_init_highpass(ns_biquad_t *f, float fs_hz, float fc_hz, float q) {
    if (!f || fs_hz <= 0.0f || fc_hz <= 0.0f || q <= 0.0f) return;
    float w0 = 2.0f * (float)M_PI * fc_hz / fs_hz;
    float cw = cosf(w0);
    float sw = sinf(w0);
    float alpha = sw / (2.0f * q);
    float a0 = 1.0f + alpha;
    f->b0 = ((1.0f + cw) * 0.5f) / a0;
    f->b1 = (-(1.0f + cw)) / a0;
    f->b2 = f->b0;
    f->a1 = (-2.0f * cw) / a0;
    f->a2 = (1.0f - alpha) / a0;
    ns_dsp_biquad_reset(f);
}

float ns_dsp_biquad_step(ns_biquad_t *f, float x) {
    float y = f->b0 * x + f->z1;
    f->z1 = f->b1 * x - f->a1 * y + f->z2;
    f->z2 = f->b2 * x - f->a2 * y;
    return y;
}

void ns_dsp_biquad_process(ns_biquad_t *f, float *buf, uint16_t n) {
    if (!f || !buf) return;
    for (uint16_t i = 0; i < n; i++) {
        buf[i] = ns_dsp_biquad_step(f, buf[i]);
    }
}

float ns_dsp_rms(const float *buf, uint16_t n) {
    if (!buf || n == 0U) return 0.0f;
    float acc = 0.0f;
    for (uint16_t i = 0; i < n; i++) acc += buf[i] * buf[i];
    return sqrtf(acc / (float)n);
}

float ns_dsp_peak_abs(const float *buf, uint16_t n) {
    if (!buf || n == 0U) return 0.0f;
    float mx = 0.0f;
    for (uint16_t i = 0; i < n; i++) {
        float a = fabsf(buf[i]);
        if (a > mx) mx = a;
    }
    return mx;
}

float ns_dsp_noise_sigma_diff(const float *buf, uint16_t n) {
    if (!buf || n < 2U) return 0.0f;
    float acc = 0.0f;
    for (uint16_t i = 1; i < n; i++) {
        float d = buf[i] - buf[i - 1];
        acc += d * d;
    }
    return sqrtf(acc / (float)(n - 1U)) * 0.70710678f; /* divide by sqrt(2) */
}

float ns_dsp_snr_db(float signal_rms, float noise_rms) {
    if (noise_rms <= 1e-12f || signal_rms <= 1e-12f) return 0.0f;
    return 20.0f * log10f(signal_rms / noise_rms);
}

void ns_dsp_apply_hann(float *buf, uint16_t n) {
    if (!buf || n < 2U) return;
    float denom = (float)(n - 1U);
    for (uint16_t i = 0; i < n; i++) {
        float w = 0.5f * (1.0f - cosf(2.0f * (float)M_PI * (float)i / denom));
        buf[i] *= w;
    }
}

void ns_dsp_fft_radix2(float *real, float *imag, uint16_t n) {
    if (!real || !imag || n < 2U || (n & (n - 1U)) != 0U) return;

    /* Bit-reversal permutation */
    uint16_t j = 0;
    for (uint16_t i = 0; i < n; i++) {
        if (i < j) {
            float tr = real[i]; real[i] = real[j]; real[j] = tr;
            float ti = imag[i]; imag[i] = imag[j]; imag[j] = ti;
        }
        uint16_t m = n >> 1;
        while (m >= 1U && j >= m) { j -= m; m >>= 1; }
        j += m;
    }

    /* Cooley-Tukey butterfly stages */
    for (uint16_t size = 2; size <= n; size <<= 1) {
        float angle = -2.0f * (float)M_PI / (float)size;
        float wpr = cosf(angle);
        float wpi = sinf(angle);
        uint16_t half = size >> 1;
        for (uint16_t start = 0; start < n; start += size) {
            float wr = 1.0f, wi = 0.0f;
            for (uint16_t k = 0; k < half; k++) {
                uint16_t idx1 = start + k;
                uint16_t idx2 = idx1 + half;
                float tr = wr * real[idx2] - wi * imag[idx2];
                float ti = wr * imag[idx2] + wi * real[idx2];
                real[idx2] = real[idx1] - tr;
                imag[idx2] = imag[idx1] - ti;
                real[idx1] += tr;
                imag[idx1] += ti;
                float tmp = wr * wpr - wi * wpi;
                wi = wr * wpi + wi * wpr;
                wr = tmp;
            }
        }
    }
}

void ns_dsp_fft_magnitude(const float *real, const float *imag, float *mag_out, uint16_t n_half) {
    if (!real || !imag || !mag_out) return;
    float norm = 1.0f / (float)n_half;
    for (uint16_t i = 0; i < n_half; i++) {
        mag_out[i] = sqrtf(real[i] * real[i] + imag[i] * imag[i]) * norm;
    }
}

