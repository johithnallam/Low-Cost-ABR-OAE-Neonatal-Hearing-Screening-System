/**
 * @file    oae_pipeline.c
 * @brief   OAE microphone buffering, Hann windowing, radix-2 FFT, noise-floor & TX enqueue.
 */

#include "oae_pipeline.h"
#include <string.h>

void ns_oae_init(ns_oae_pipeline_t *p, const ns_oae_profile_t *cfg) {
    if (!p) return;
    memset(p, 0, sizeof(*p));
    ns_oae_profile_t def = NS_OAE_PROFILE_DEFAULT;
    p->profile = cfg ? *cfg : def;
    if (p->profile.fft_size > NS_OAE_MAX_FFT_SIZE) {
        p->profile.fft_size = NS_OAE_MAX_FFT_SIZE;
    }
}

void ns_oae_start(ns_oae_pipeline_t *p) {
    if (!p) return;
    p->block_count = 0U;
    p->last_noise_floor = 0.0f;
    p->last_snr_db = 0.0f;
    p->running = 1U;
}

void ns_oae_stop(ns_oae_pipeline_t *p) {
    if (!p) return;
    p->running = 0U;
}

void ns_oae_process_dma_block(
    ns_oae_pipeline_t *p,
    const uint16_t *adc_counts,
    uint16_t count,
    ns_comm_context_t *comm
) {
    if (!p || !p->running || !adc_counts || count == 0U || !comm) return;

    uint16_t n = (count <= p->profile.fft_size) ? count : p->profile.fft_size;
    /* Only report calibrated unit when measured mic sensitivity + preamp gain exist */
    const uint8_t is_cal = (p->profile.mic_sensitivity_mv_pa > 0.0f && p->profile.preamp_gain > 0.0f);
    const char *unit = is_cal ? "mV" : "raw";

    for (uint16_t i = 0; i < n; i++) {
        p->raw_samples[i] = (float)adc_counts[i];
        p->fft_real[i] = (float)adc_counts[i];
        p->fft_imag[i] = 0.0f;
    }
    for (uint16_t i = n; i < p->profile.fft_size; i++) {
        p->fft_real[i] = 0.0f;
        p->fft_imag[i] = 0.0f;
    }

    ns_dsp_remove_mean(p->fft_real, p->profile.fft_size);
    if (p->profile.window_enable) {
        ns_dsp_apply_hann(p->fft_real, p->profile.fft_size);
    }

    ns_dsp_fft_radix2(p->fft_real, p->fft_imag, p->profile.fft_size);
    ns_dsp_fft_magnitude(p->fft_real, p->fft_imag, p->spectrum_mag, (uint16_t)(p->profile.fft_size / 2U));

    float rms = ns_dsp_rms(p->raw_samples, n);
    p->last_noise_floor = ns_dsp_noise_sigma_diff(p->raw_samples, n);
    p->last_snr_db = ns_dsp_snr_db(rms, p->last_noise_floor);
    p->block_count++;

    uint16_t tx_n = (p->profile.tx_block_samples > 0U && p->profile.tx_block_samples < n)
                    ? p->profile.tx_block_samples : n;

    ns_sample_block_t blk = {
        .message_id        = ++comm->message_id,
        .test_type         = NS_TEST_OAE,
        .session_id        = comm->session_id,
        .patient_id        = comm->patient_id,
        .ear               = comm->ear,
        .sample_rate_hz    = p->profile.sample_rate_hz,
        .sample_count      = tx_n,
        .amplitude_unit    = unit,
        .samples           = p->raw_samples,
        .acq_status        = "ACQUIRING",
        .signal_quality    = is_cal ? "MICROPHONE_SIGNAL" : "UNCALIBRATED_MIC",
        .stimulus_count    = p->block_count,
        .avg_count         = 0U,
        .artifact_rejected = 0U,
        .noise_estimate    = p->last_noise_floor,
        .snr_db            = p->last_snr_db
    };

    char json_buf[NEUROSCAN_MAX_JSON_LEN];
    uint16_t len = ns_proto_encode_sample_block_json(&blk, json_buf, sizeof(json_buf));
    if (len > 0U) {
        if (ns_proto_tx_enqueue((const uint8_t *)json_buf, len) == 0U) {
            comm->error_flags |= NS_ERR_TX_OVERFLOW;
        }
    }
}

