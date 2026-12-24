/**
 * @file    abr_pipeline.h
 * @brief   Independent ABR stimulus-synchronized DMA acquisition pipeline.
 */

#ifndef ABR_PIPELINE_H
#define ABR_PIPELINE_H

#include <stdint.h>
#include "../Configuration/acquisition_profiles.h"
#include "../Configuration/neuroscan_config.h"
#include "../Communication/protocol.h"
#include "../SignalProcessing/dsp_core.h"

#define NS_ABR_MAX_EPOCH_SAMPLES 128U

typedef struct {
    ns_abr_profile_t profile;
    ns_biquad_t      hp_filter;
    ns_biquad_t      lp_filter;

    float            raw_epoch[NS_ABR_MAX_EPOCH_SAMPLES];
    float            proc_epoch[NS_ABR_MAX_EPOCH_SAMPLES];
    double           avg_accum[NS_ABR_MAX_EPOCH_SAMPLES];
    float            avg_epoch[NS_ABR_MAX_EPOCH_SAMPLES];

    uint32_t         stimulus_count;
    uint32_t         avg_count;
    uint32_t         artifact_rejected;
    float            last_noise_est;
    float            last_snr_db;
    uint8_t          running;
} ns_abr_pipeline_t;

void ns_abr_init(ns_abr_pipeline_t *p, const ns_abr_profile_t *cfg);
void ns_abr_start(ns_abr_pipeline_t *p);
void ns_abr_stop(ns_abr_pipeline_t *p);
void ns_abr_on_stimulus_trigger(ns_abr_pipeline_t *p);

/* Called from main loop when DMA block completes (NOT inside ISR). */
void ns_abr_process_dma_block(
    ns_abr_pipeline_t *p,
    const uint16_t *adc_counts,
    uint16_t count,
    ns_comm_context_t *comm
);

#endif /* ABR_PIPELINE_H */

