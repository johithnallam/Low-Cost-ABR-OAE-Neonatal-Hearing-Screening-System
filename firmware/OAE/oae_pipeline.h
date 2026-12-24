/**
 * @file    oae_pipeline.h
 * @brief   Independent OAE probe-microphone DMA acquisition and FFT pipeline.
 *
 * Raw microphone signals are NEVER labeled as confirmed cochlear emissions.
 */

#ifndef OAE_PIPELINE_H
#define OAE_PIPELINE_H

#include <stdint.h>
#include "../Configuration/acquisition_profiles.h"
#include "../Configuration/neuroscan_config.h"
#include "../Communication/protocol.h"
#include "../SignalProcessing/dsp_core.h"

#define NS_OAE_MAX_FFT_SIZE 256U

typedef struct {
    ns_oae_profile_t profile;
    float            raw_samples[NS_OAE_MAX_FFT_SIZE];
    float            fft_real[NS_OAE_MAX_FFT_SIZE];
    float            fft_imag[NS_OAE_MAX_FFT_SIZE];
    float            spectrum_mag[NS_OAE_MAX_FFT_SIZE / 2U];

    uint32_t         block_count;
    float            last_noise_floor;
    float            last_snr_db;
    uint8_t          running;
} ns_oae_pipeline_t;

void ns_oae_init(ns_oae_pipeline_t *p, const ns_oae_profile_t *cfg);
void ns_oae_start(ns_oae_pipeline_t *p);
void ns_oae_stop(ns_oae_pipeline_t *p);

void ns_oae_process_dma_block(
    ns_oae_pipeline_t *p,
    const uint16_t *adc_counts,
    uint16_t count,
    ns_comm_context_t *comm
);

#endif /* OAE_PIPELINE_H */

