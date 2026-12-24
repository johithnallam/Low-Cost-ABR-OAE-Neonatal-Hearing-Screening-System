/* NEUROSCAN OAE Monitoring Module (Waveform + FFT Spectrum + Calibration-Aware Display) */

document.addEventListener('DOMContentLoaded', () => {
  const MAX_BUF = 1024;
  let ring = [];
  let sampleIdx = 0;
  let paused = false;
  let fftBusy = false;
  let eventSource = null;

  const waveChart = NSCharts.createWaveformChart('oaeWaveChart', {
    label: 'Microphone Signal (mV)',
    xTitle: 'Time (ms)',
    yTitle: 'Amplitude (mV)',
    color: '#06B6D4',
    dark: true,
  });

  const fftChart = new Chart(document.getElementById('oaeFftChart'), {
    type: 'line',
    data: {
      datasets: [
        { label: 'Spectrum', data: [], borderColor: '#2563EB', borderWidth: 1.8, pointRadius: 0, parsing: false },
        { label: 'Noise Floor', data: [], borderColor: '#94A3B8', borderWidth: 1.2, borderDash: [4, 4], pointRadius: 0, parsing: false },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      scales: {
        x: { type: 'linear', title: { display: true, text: 'Frequency (Hz)', font: { size: 11, weight: '600' } }, grid: { color: '#E2E8F0' } },
        y: { title: { display: true, text: 'Magnitude (dB rel.)', font: { size: 11, weight: '600' } }, grid: { color: '#E2E8F0' } },
      },
    },
  });

  const freqRespChart = new Chart(document.getElementById('oaeFreqRespChart'), {
    type: 'bar',
    data: {
      labels: ['1000 Hz', '2000 Hz', '3000 Hz', '4000 Hz'],
      datasets: [
        { label: 'Response', data: [0, 0, 0, 0], backgroundColor: '#06B6D4', borderRadius: 4 },
        { label: 'Noise Floor', data: [0, 0, 0, 0], backgroundColor: '#CBD5E1', borderRadius: 4 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      scales: { y: { title: { display: true, text: 'dB (rel.)', font: { size: 10 } } } },
    },
  });

  function pushPacket(pkt) {
    if (paused || pkt.test_type !== 'OAE') return;
    const sr = Number(pkt.sample_rate_hz) || 8000;
    const x = sampleIdx * (1000.0 / sr);
    sampleIdx++;
    ring.push({ x, y: Number(pkt.sample_value), simulated: Boolean(pkt.is_simulated), sr });
    if (ring.length > MAX_BUF) ring.shift();
  }

  function renderWave() {
    if (!ring.length) {
      document.getElementById('oaeNoDataOverlay').classList.remove('d-none');
      document.getElementById('oaeSimBadge').classList.add('d-none');
      return;
    }
    const isSim = ring.some(p => p.simulated);
    document.getElementById('oaeNoDataOverlay').classList.add('d-none');
    document.getElementById('oaeSimBadge').classList.toggle('d-none', !isSim);

    waveChart.data.datasets[0].data = ring.slice(-240).map(p => ({ x: p.x, y: p.y }));
    waveChart.data.datasets[0].borderColor = isSim ? '#FBBF24' : '#06B6D4';
    waveChart.update('none');

    const sr = ring[ring.length - 1].sr;
    const m = NSCharts.computeMetrics(ring.map(p => p.y), sr);
    if (m) {
      document.getElementById('oaeRms').textContent = m.rms.toFixed(3);
      document.getElementById('oaeNoise').textContent = m.noise.toFixed(3);
      document.getElementById('oaeSnr').textContent = m.snr !== null ? `${m.snr.toFixed(2)} dB` : '—';
      document.getElementById('oaeValidity').textContent = isSim ? 'SIMULATED' : m.quality;
    }
    document.getElementById('oaeBufferInfo').textContent = `Samples in buffer: ${ring.length} · Source: ${isSim ? 'SIMULATED DEMO' : 'STM32 SERIAL'}`;
  }

  async function refreshFft() {
    if (fftBusy || ring.length < 16 || paused) return;
    fftBusy = true;
    try {
      const vals = ring.slice(-256).map(p => p.y);
      const sr = ring[ring.length - 1].sr;
      const targetFreqs = (document.getElementById('oaeFreqs').value || '1000,2000,3000,4000')
        .split(',').map(v => Number(v.trim())).filter(n => n > 0);
      const r = await NS.api('/api/v1/oae/fft', {
        method: 'POST',
        body: { samples: vals, sample_rate_hz: sr, stimulus_frequencies_hz: targetFreqs },
      });
      const sp = r.data;
      document.getElementById('oaeSpecUnit').textContent = sp.unit;
      document.getElementById('oaeCalState').textContent = sp.calibrated ? 'CALIBRATED' : 'NOT_CALIBRATED';
      document.getElementById('oaePeakFreq').textContent = sp.peak_frequency_hz ? `${sp.peak_frequency_hz} Hz` : '—';
      if (sp.quality && sp.quality.stimulus_contamination) {
        const scEl = document.getElementById('oaeStimContam');
        if (scEl) scEl.textContent = sp.quality.stimulus_contamination + (sp.quality.stimulus_energy_ratio !== null ? ` (${Math.round(sp.quality.stimulus_energy_ratio * 100)}%)` : '');
      }
      fftChart.options.scales.y.title.text = `Magnitude (${sp.unit})`;
      fftChart.data.datasets[0].data = sp.frequencies_hz.map((f, i) => ({ x: f, y: sp.magnitudes[i] }));
      fftChart.data.datasets[1].data = sp.frequencies_hz.map((f, i) => ({ x: f, y: sp.noise_floor[i] }));
      fftChart.update('none');

      // Update frequency-wise bar chart near target frequencies
      if (targetFreqs.length && sp.frequencies_hz.length) {
        const resp = [], nf = [];
        targetFreqs.forEach(tf => {
          let best = 0, minDist = Infinity;
          sp.frequencies_hz.forEach((f, idx) => { const d = Math.abs(f - tf); if (d < minDist) { minDist = d; best = idx; } });
          resp.push(sp.magnitudes[best] ?? 0);
          nf.push(sp.noise_floor[best] ?? 0);
        });
        freqRespChart.data.labels = targetFreqs.map(f => `${f} Hz`);
        freqRespChart.data.datasets[0].data = resp;
        freqRespChart.data.datasets[1].data = nf;
        freqRespChart.update('none');
      }
    } catch {} finally { fftBusy = false; }
  }

  setInterval(() => { if (!paused && ring.length) renderWave(); }, 100);
  setInterval(refreshFft, 1200);

  function connectSse() {
    if (eventSource) eventSource.close();
    eventSource = new EventSource('/api/v1/oae/stream');
    eventSource.addEventListener('sample', (ev) => {
      try { pushPacket(JSON.parse(ev.data)); } catch {}
    });
    eventSource.onerror = () => {
      eventSource.close();
      setTimeout(connectSse, 4000);
    };
  }

  function updateHwBadge(hw) {
    if (!hw) return;
    const badge = document.getElementById('oaeHwBadge');
    const cst = hw.connection_status || hw.status || 'DISCONNECTED';
    badge.className = `ns-badge ns-badge-${cst.toLowerCase()}`;
    badge.innerHTML = `<span class="ns-dot${cst === 'CONNECTED' ? ' pulse' : ''}"></span>${cst}`;
    const acq = document.getElementById('oaeAcqBadge');
    if (acq) {
      const ast = hw.demo_mode ? 'SIMULATED' : (hw.acquisition_status || 'IDLE');
      acq.className = `ns-badge ns-badge-${ast.toLowerCase()}`;
      acq.textContent = ast.replace(/_/g, ' ');
    }
  }
  document.addEventListener('ns:hwstatus', (ev) => updateHwBadge(ev.detail));

  document.getElementById('oaeClassification').addEventListener('change', (e) => {
    document.getElementById('oaeResponseTypeBadge').textContent = e.target.value.replace(/_/g, ' ');
  });

  document.getElementById('oaePauseBtn').addEventListener('click', (e) => {
    paused = !paused;
    e.currentTarget.innerHTML = paused
      ? '<i data-lucide="play" style="width:14px;height:14px"></i>Resume'
      : '<i data-lucide="pause" style="width:14px;height:14px"></i>Pause';
    lucide.createIcons();
  });

  const createBtn = document.getElementById('oaeCreateSessionBtn');
  if (createBtn) createBtn.addEventListener('click', async () => {
    const pid = document.getElementById('oaePatientSelect').value;
    if (!pid) return NS.toast('Select a patient first.', 'warning');
    try {
      const r = await NS.api('/api/v1/sessions', {
        method: 'POST',
        body: {
          patient_id: pid,
          test_type: 'OAE',
          ear: document.getElementById('oaeEar').value,
          stimulus_type: document.getElementById('oaeStimType').value,
          stimulus_frequency: document.getElementById('oaeFreqs').value,
          stimulus_intensity: document.getElementById('oaeIntensity').value || null,
          test_duration_s: document.getElementById('oaeDuration').value || null,
          microphone_status: document.getElementById('oaeMicStatus').value,
        },
      });
      const ss = document.getElementById('oaeSessionSelect');
      const opt = document.createElement('option');
      opt.value = r.data.id;
      opt.textContent = `${r.data.session_code} (${r.data.ear} · ${r.data.status})`;
      ss.prepend(opt);
      ss.value = r.data.id;
      NS.toast(`Created OAE session ${r.data.session_code}`, 'success');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  const startBtn = document.getElementById('oaeStartBtn');
  if (startBtn) startBtn.addEventListener('click', async () => {
    const sid = document.getElementById('oaeSessionSelect').value;
    if (!sid) return NS.toast('Select or create an OAE session first.', 'warning');
    try { await NS.api(`/api/v1/sessions/${sid}/start`, { method: 'POST' }); NS.toast('OAE session started.', 'success'); }
    catch (e) { NS.toast(e.message, 'error'); }
  });

  const stopBtn = document.getElementById('oaeStopBtn');
  if (stopBtn) stopBtn.addEventListener('click', async () => {
    const sid = document.getElementById('oaeSessionSelect').value;
    if (!sid) return NS.toast('Select an OAE session.', 'warning');
    try { await NS.api(`/api/v1/sessions/${sid}/stop`, { method: 'POST', body: { status: 'COMPLETED' } }); NS.toast('OAE session completed.', 'info'); }
    catch (e) { NS.toast(e.message, 'error'); }
  });

  const saveBtn = document.getElementById('oaeSaveWfBtn');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    const sid = document.getElementById('oaeSessionSelect').value;
    if (!sid) return NS.toast('Select an OAE session first.', 'warning');
    try {
      const r = await NS.api('/api/v1/oae/save-waveform', { method: 'POST', body: { session_id: sid } });
      NS.toast(`Saved OAE waveform #${r.data.waveform.id}`, 'success');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  async function init() {
    try {
      const [patRes, sesRes, liveRes] = await Promise.all([
        NS.api('/api/v1/patients?per_page=100'),
        NS.api('/api/v1/sessions?test_type=OAE'),
        NS.api('/api/v1/oae/live?limit=256'),
      ]);
      document.getElementById('oaePatientSelect').innerHTML = '<option value="">Select patient...</option>' +
        patRes.data.map(p => `<option value="${p.id}">${NS.esc(p.patient_code)} — ${NS.esc(p.patient_name)}</option>`).join('');
      document.getElementById('oaeSessionSelect').innerHTML = '<option value="">Select or create session...</option>' +
        sesRes.data.map(s => `<option value="${s.id}">${NS.esc(s.session_code)} (${s.ear} · ${s.status})</option>`).join('');
      if (liveRes.data.samples && liveRes.data.samples.length) {
        liveRes.data.samples.forEach(pushPacket);
        renderWave();
        refreshFft();
      }
      updateHwBadge(liveRes.data.hardware);
      if (liveRes.data.calibration) {
        const cb = document.getElementById('oaeCalBadge');
        if (cb) {
          cb.textContent = liveRes.data.calibration.status.replace(/_/g, ' ');
          cb.className = liveRes.data.calibration.is_valid ? 'ns-badge ns-badge-success' : 'ns-badge ns-badge-warning';
        }
        document.getElementById('oaeCalState').textContent = liveRes.data.calibration.status;
      }
    } catch (e) { NS.toast(e.message, 'error'); }
    connectSse();
  }

  init();
});
