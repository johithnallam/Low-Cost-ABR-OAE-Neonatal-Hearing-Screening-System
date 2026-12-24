/* NEUROSCAN Waveform Analysis Workstation */

document.addEventListener('DOMContentLoaded', () => {
  const PALETTE = ['#22D3EE', '#60A5FA', '#FBBF24', '#34D399', '#F472B6', '#A78BFA'];
  let activeWaveformId = null;

  const chart = NSCharts.createWaveformChart('waChart', {
    label: 'Waveform',
    xTitle: 'Time (ms)',
    yTitle: 'Amplitude',
    color: '#22D3EE',
    dark: true,
  });

  async function loadList() {
    const p = new URLSearchParams();
    const tt = document.getElementById('waFilterType').value;
    const ear = document.getElementById('waFilterEar').value;
    if (tt) p.set('test_type', tt);
    if (ear) p.set('ear', ear);
    const listEl = document.getElementById('waWaveformList');
    try {
      const r = await NS.api('/api/v1/waveforms?' + p.toString());
      if (!r.data.length) {
        listEl.innerHTML = '<div class="text-muted small text-center py-4">No saved waveforms match filter.</div>';
        return;
      }
      listEl.innerHTML = r.data.map(w => `
        <label class="border rounded-2 p-2 d-flex align-items-start gap-2 cursor-pointer bg-light">
          <input type="checkbox" class="form-check-input mt-1 wa-wf-check" value="${w.id}">
          <div class="flex-fill small lh-sm">
            <div class="font-mono fw-semibold">${NS.esc(w.session_code)} ${w.is_simulated ? '<span class="ns-badge ns-badge-simulated ms-1">SIM</span>' : ''}</div>
            <div class="text-muted">${NS.esc(w.test_type)} · ${NS.esc(w.ear)} · ${NS.esc(w.waveform_type)} (${w.sample_count} pts)</div>
          </div>
          <button type="button" class="btn btn-link btn-sm p-0 text-primary" onclick="event.preventDefault();nsLoadSingleWf(${w.id})">Open</button>
        </label>`).join('');
    } catch (e) { NS.toast(e.message, 'error'); }
  }

  function showSeries(seriesList, titleText) {
    document.getElementById('waEmptyOverlay').classList.toggle('d-none', seriesList.length > 0);
    chart.data.datasets = seriesList.map((s, idx) => ({
      label: s.label,
      data: s.points,
      borderColor: PALETTE[idx % PALETTE.length],
      borderWidth: 1.8,
      pointRadius: 0,
      parsing: false,
      tension: 0.1,
    }));
    chart.update('none');
    document.getElementById('waMetaBadge').textContent = titleText;
  }

  window.nsLoadSingleWf = async (id) => {
    try {
      const r = await NS.api(`/api/v1/waveforms/${id}`);
      const d = r.data;
      activeWaveformId = id;
      showSeries([{
        label: `${d.metadata.session_code} (${d.metadata.waveform_type}, ${d.metadata.amplitude_unit})`,
        points: d.samples.map((y, i) => ({ x: d.times_ms[i] ?? i, y })),
      }], `#${id} · ${d.metadata.sample_rate} Hz · ${d.metadata.amplitude_unit}`);
      document.getElementById('waProvenanceBox').innerHTML = `
        <div><strong>File:</strong> ${NS.esc(d.metadata.file_path)} &middot; <strong>Checksum valid:</strong> ${d.checksum_valid ? '<span class="text-success">YES</span>' : '<span class="text-danger">MISMATCH</span>'}</div>
        <div><strong>SHA-256:</strong> ${NS.esc(d.metadata.checksum)}</div>
        <div><strong>Parent Raw ID:</strong> ${d.metadata.parent_waveform_id || 'Original Raw Recording'} &middot; <strong>Simulated:</strong> ${d.metadata.is_simulated ? 'YES' : 'NO'}</div>
        <div><strong>Parameters:</strong> ${NS.esc(JSON.stringify(d.metadata.processing_parameters))}</div>
        <div><strong>Metrics:</strong> RMS=${d.metrics.rms}, Noise=${d.metrics.noise_level}, SNR=${d.metrics.snr_db ?? '—'} dB (${d.metrics.signal_quality})</div>`;
    } catch (e) { NS.toast(e.message, 'error'); }
  };

  document.getElementById('waCompareBtn').addEventListener('click', async () => {
    const ids = Array.from(document.querySelectorAll('.wa-wf-check:checked')).map(el => Number(el.value)).slice(0, 6);
    if (!ids.length) return NS.toast('Select at least one waveform checkbox.', 'warning');
    try {
      const r = await NS.api('/api/v1/waveforms/compare', { method: 'POST', body: { ids } });
      const series = r.data.series.map(d => ({
        label: `${d.metadata.session_code} [${d.metadata.ear}/${d.metadata.waveform_type}]`,
        points: d.samples.map((y, i) => ({ x: d.times_ms[i] ?? i, y })),
      }));
      activeWaveformId = ids[0];
      showSeries(series, `Overlay: ${series.length} waveform(s)`);
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  async function runProc(save) {
    if (!activeWaveformId) return NS.toast('Load a single waveform first.', 'warning');
    try {
      const r = await NS.api(`/api/v1/waveforms/${activeWaveformId}/process`, {
        method: 'POST',
        body: {
          mode: document.getElementById('waProcMode').value,
          low_hz: Number(document.getElementById('waLowHz').value),
          high_hz: Number(document.getElementById('waHighHz').value),
          window_size: Number(document.getElementById('waWindow').value),
          save,
        },
      });
      const d = r.data;
      showSeries([{
        label: `${d.parent_waveform.session_code} [${d.mode}]`,
        points: d.samples.map((y, i) => ({ x: d.times_ms[i] ?? i, y })),
      }], `${d.mode} preview (raw preserved)`);
      if (save && d.saved_waveform) {
        NS.toast(`Saved derived waveform #${d.saved_waveform.id} without overwriting raw.`, 'success');
        loadList();
      } else {
        NS.toast('Processing preview applied (raw unchanged).', 'info');
      }
    } catch (e) { NS.toast(e.message, 'error'); }
  }

  document.getElementById('waPreviewProcBtn').addEventListener('click', () => runProc(false));
  const saveProc = document.getElementById('waSaveProcBtn');
  if (saveProc) saveProc.addEventListener('click', () => runProc(true));

  document.getElementById('waResetZoomBtn').addEventListener('click', () => {
    if (chart && chart.resetZoom) chart.resetZoom();
  });
  document.getElementById('waExportBtn').addEventListener('click', () => {
    if (!activeWaveformId) return NS.toast('Load a waveform first.', 'warning');
    window.location.href = `/api/v1/waveforms/${activeWaveformId}/export`;
  });

  ['waFilterType', 'waFilterEar'].forEach(id => document.getElementById(id).addEventListener('change', loadList));
  loadList();
});

