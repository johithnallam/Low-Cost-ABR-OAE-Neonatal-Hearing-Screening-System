/**
 * @file    abr_pipeline.c
 * @brief   ABR signal acquisition: raw preservation, baseline removal, biquad filtering,
 *          artifact rejection, stimulus-synchronized ensemble averaging, and packet enqueue.
 */

#include "abr_pipeline.h"
#include <string.h>

static float _adc_to_unit(const ns_abr_profile_t *cfg, uint16_t code, const char **unit_out) {
    /* Only output calibrated uV if BOTH Vref and AFE gain are measured (> 0). */
    if (cfg->adc_ref_voltage_v > 0.0f && cfg->afe_gain > 0.0f && cfg->adc_resolution_bits > 0U) {
        float full_scale = (float)((1UL << cfg->adc_resolution_bits) - 1UL);
        float volts = ((float)code / full_scale) * cfg->adc_ref_voltage_v;
        if (unit_out) *unit_out = "uV";
        return (volts / cfg->afe_gain) * 1.0e6f;
    }
    if (unit_out) *unit_out = "raw";
    return (float)code;
}

void ns_abr_init(ns_abr_pipeline_t *p, const ns_abr_profile_t *cfg) {
    if (!p) return;
    memset(p, 0, sizeof(*p));
    ns_abr_profile_t def = NS_ABR_PROFILE_DEFAULT;
    p->profile = cfg ? *cfg : def;
    if (p->profile.epoch_samples > NS_ABR_MAX_EPOCH_SAMPLES) {
        p->profile.epoch_samples = NS_ABR_MAX_EPOCH_SAMPLES;
    }
    ns_dsp_biquad_init_highpass(&p->hp_filter, (float)p->profile.sample_rate_hz, p->profile.bp_low_hz, 0.7071f);
    ns_dsp_biquad_init_lowpass(&p->lp_filter, (float)p->profile.sample_rate_hz, p->profile.bp_high_hz, 0.7071f);
}

void ns_abr_start(ns_abr_pipeline_t *p) {
    if (!p) return;
    memset(p->avg_accum, 0, sizeof(p->avg_accum));
    memset(p->avg_epoch, 0, sizeof(p->avg_epoch));
    p->stimulus_count = 0U;
    p->avg_count = 0U;
    p->artifact_rejected = 0U;
    p->last_noise_est = 0.0f;
    p->last_snr_db = 0.0f;
    ns_dsp_biquad_reset(&p->hp_filter);
    ns_dsp_biquad_reset(&p->lp_filter);
    p->running = 1U;
}

void ns_abr_stop(ns_abr_pipeline_t *p) {
    if (!p) return;
    p->running = 0U;
}

void ns_abr_on_stimulus_trigger(ns_abr_pipeline_t *p) {
    if (!p || !p->running) return;
    p->stimulus_count++;
}

void ns_abr_process_dma_block(
    ns_abr_pipeline_t *p,
    const uint16_t *adc_counts,
    uint16_t count,
    ns_comm_context_t *comm
) {
    if (!p || !p->running || !adc_counts || count == 0U || !comm) return;

    uint16_t n = (count <= NS_ABR_MAX_EPOCH_SAMPLES) ? count : NS_ABR_MAX_EPOCH_SAMPLES;
    const char *unit = "raw";

    /* 1. Preserve original unmodified waveform before any digital processing */
    for (uint16_t i = 0; i < n; i++) {
        float val = _adc_to_unit(&p->profile, adc_counts[i], &unit);
        p->raw_epoch[i] = val;
        p->proc_epoch[i] = val;
    }

    /* 2. Baseline correction */
    if (p->profile.baseline_enable) {
        ns_dsp_remove_mean(p->proc_epoch, n);
    }

    /* 3. Configurable digital bandpass filtering */
    if (p->profile.filter_enable) {
        ns_dsp_biquad_process(&p->hp_filter, p->proc_epoch, n);
        ns_dsp_biquad_process(&p->lp_filter, p->proc_epoch, n);
    }

    /* 4. Artifact rejection */
    float peak = ns_dsp_peak_abs(p->proc_epoch, n);
    uint8_t rejected = 0U;
    if (p->profile.artifact_threshold > 0.0f && peak > p->profile.artifact_threshold) {
        p->artifact_rejected++;
        rejected = 1U;
        comm->error_flags |= NS_ERR_ARTIFACT_BURST;
    } else {
        /* 5. Stimulus-synchronized ensemble averaging */
        p->avg_count++;
        for (uint16_t i = 0; i < n; i++) {
            p->avg_accum[i] += (double)p->proc_epoch[i];
            p->avg_epoch[i] = (float)(p->avg_accum[i] / (double)p->avg_count);
        }
    }

    /* 6. Noise and SNR estimation */
    float rms = ns_dsp_rms(p->proc_epoch, n);
    p->last_noise_est = ns_dsp_noise_sigma_diff(p->proc_epoch, n);
    p->last_snr_db = ns_dsp_snr_db(rms, p->last_noise_est);

    /* 7. Enqueue sample block (NON-BLOCKING — never transmits inside ISR) */
    uint16_t tx_n = (p->profile.tx_block_samples > 0U && p->profile.tx_block_samples < n)
                    ? p->profile.tx_block_samples : n;
    ns_sample_block_t blk = {
        .message_id        = ++comm->message_id,
        .test_type         = NS_TEST_ABR,
        .session_id        = comm->session_id,
        .patient_id        = comm->patient_id,
        .ear               = comm->ear,
        .sample_rate_hz    = p->profile.sample_rate_hz,
        .sample_count      = tx_n,
        .amplitude_unit    = unit,
        .samples           = p->raw_epoch, /* Preserve raw stream on wire */
        .acq_status        = "ACQUIRING",
        .signal_quality    = rejected ? "ARTIFACT_REJECTED" : "VALID",
        .stimulus_count    = p->stimulus_count,
        .avg_count         = p->avg_count,
        .artifact_rejected = p->artifact_rejected,
        .noise_estimate    = p->last_noise_est,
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

