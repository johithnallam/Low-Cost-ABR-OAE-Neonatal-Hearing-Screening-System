/* NEUROSCAN ABR Monitoring Module (Live SSE + Ring Buffer + Manual Annotations) */

document.addEventListener('DOMContentLoaded', () => {
  const MAX_BUF = 2000;
  let ring = []; // { x: ms, y: uV, simulated: bool, sr: hz }
  let sampleIdx = 0;
  let currentMode = 'RAW';
  let paused = false;
  let playbackMode = false;
  let eventSource = null;

  const chart = NSCharts.createWaveformChart('abrLiveChart', {
    label: 'ABR Waveform (µV)',
    xTitle: 'Time (ms)',
    yTitle: 'Amplitude (µV)',
    color: '#22D3EE',
    dark: true,
  });

  function updateOverlayAndBadges(hasData, isSim) {
    document.getElementById('abrNoDataOverlay').classList.toggle('d-none', hasData);
    document.getElementById('abrSimBadge').classList.toggle('d-none', !isSim);
    document.getElementById('abrScopeSimTag').classList.toggle('d-none', !(hasData && isSim));
  }

  function renderRing() {
    if (!chart) return;
    if (!ring.length) {
      chart.data.datasets[0].data = [];
      chart.update('none');
      updateOverlayAndBadges(false, false);
      return;
    }
    const rawVals = ring.map(p => p.y);
    const transformed = NSCharts.transformSeries(rawVals, currentMode);
    const winMs = Number(document.getElementById('abrTimeWindow').value) || 20;
    const isSim = ring.some(p => p.simulated);

    const points = ring.map((p, i) => ({ x: p.x, y: transformed[i] }));
    // Show trailing window cleanly unless zoomed/playback
    const displayPts = playbackMode ? points : (() => {
      const lastX = points[points.length - 1].x;
      const startX = Math.max(0, lastX - winMs * (points.length > 50 ? 2 : 1));
      return points.filter(pt => pt.x >= startX);
    })();

    chart.data.datasets[0].data = displayPts;
    chart.data.datasets[0].label = `ABR ${currentMode.replace(/_/g, ' ')} (µV)`;
    chart.data.datasets[0].borderColor = isSim ? '#FBBF24' : '#22D3EE';
    chart.update('none');
    updateOverlayAndBadges(true, isSim);

    // Metrics
    const sr = ring[ring.length - 1].sr || 1000;
    const m = NSCharts.computeMetrics(transformed, sr);
    if (m) {
      document.getElementById('abrMetricNoise').textContent = `${m.noise.toFixed(3)} µV`;
      document.getElementById('abrMetricSnr').textContent = m.snr !== null ? `${m.snr.toFixed(2)} dB` : '—';
      document.getElementById('abrMetricCount').textContent = m.count;
      const targetAvg = Number(document.getElementById('abrAvgCount').value) || 1000;
      document.getElementById('abrMetricAvg').textContent = `${Math.min(100, Math.round((m.count / targetAvg) * 100))}%`;
      document.getElementById('abrMetricQual').textContent = isSim ? 'SIMULATED' : m.quality;
      document.getElementById('abrMetricSr').textContent = `${sr.toFixed(0)} Hz`;
    }
    document.getElementById('abrProcState').textContent = `${currentMode.replace(/_/g, ' ')} · µV${isSim ? ' (SIM)' : ''}`;
    document.getElementById('abrPacketMeta').textContent = `Samples in buffer: ${ring.length} · Source: ${isSim ? 'SIMULATED DEMO' : (playbackMode ? 'SAVED CSV' : 'STM32 SERIAL')}`;
  }

  function pushPacket(pkt) {
    if (paused || playbackMode) return;
    if (pkt.test_type !== 'ABR') return;
    const sr = Number(pkt.sample_rate_hz) || 1000;
    const dtMs = 1000.0 / sr;
    const x = sampleIdx * dtMs;
    sampleIdx++;
    ring.push({ x, y: Number(pkt.sample_value), simulated: Boolean(pkt.is_simulated), sr });
    if (ring.length > MAX_BUF) ring.shift();
  }

  // Throttle chart rendering to ~15 FPS so browser stays ultra-responsive
  setInterval(() => {
    if (!paused && !playbackMode && ring.length > 0) renderRing();
  }, 66);

  function connectSse() {
    if (eventSource) eventSource.close();
    eventSource = new EventSource('/api/v1/abr/stream');
    eventSource.addEventListener('sample', (ev) => {
      try { pushPacket(JSON.parse(ev.data)); } catch {}
    });
    eventSource.onerror = () => {
      eventSource.close();
      setTimeout(connectSse, 4000);
    };
  }

  async function initData() {
    try {
      const [patRes, sesRes, liveRes] = await Promise.all([
        NS.api('/api/v1/patients?per_page=100'),
        NS.api('/api/v1/sessions?test_type=ABR'),
        NS.api('/api/v1/abr/live?limit=400'),
      ]);
      const ps = document.getElementById('abrPatientSelect');
      ps.innerHTML = '<option value="">Select patient...</option>' + patRes.data.map(p => `<option value="${p.id}">${NS.esc(p.patient_code)} — ${NS.esc(p.patient_name)}</option>`).join('');
      const ss = document.getElementById('abrSessionSelect');
      ss.innerHTML = '<option value="">Select or create session...</option>' + sesRes.data.map(s => `<option value="${s.id}">${NS.esc(s.session_code)} (${s.ear} · ${s.status})</option>`).join('');

      if (liveRes.data.samples && liveRes.data.samples.length) {
        liveRes.data.samples.forEach(pushPacket);
        renderRing();
      }
      updateHwBadge(liveRes.data.hardware);
      if (liveRes.data.calibration) {
        const cb = document.getElementById('abrCalBadge');
        if (cb) {
          cb.textContent = liveRes.data.calibration.status.replace(/_/g, ' ');
          cb.className = liveRes.data.calibration.is_valid ? 'ns-badge ns-badge-success' : 'ns-badge ns-badge-warning';
        }
      }
    } catch (e) { NS.toast(e.message, 'error'); }
    connectSse();
  }

  function updateHwBadge(hw) {
    if (!hw) return;
    const badge = document.getElementById('abrHwBadge');
    const cst = hw.connection_status || hw.status || 'DISCONNECTED';
    badge.className = `ns-badge ns-badge-${cst.toLowerCase()}`;
    badge.innerHTML = `<span class="ns-dot${cst === 'CONNECTED' ? ' pulse' : ''}"></span>${cst}`;
    const acq = document.getElementById('abrAcqBadge');
    if (acq) {
      const ast = hw.demo_mode ? 'SIMULATED' : (hw.acquisition_status || 'IDLE');
      acq.className = `ns-badge ns-badge-${ast.toLowerCase()}`;
      acq.textContent = ast.replace(/_/g, ' ');
    }
    const st = hw.abr_stats;
    if (st) {
      const stimEl = document.getElementById('abrMetricStim');
      const artEl = document.getElementById('abrMetricArtifact');
      const swEl = document.getElementById('abrMetricSweeps');
      if (stimEl) stimEl.textContent = st.stimulus_count ?? 0;
      if (artEl) artEl.textContent = st.artifact_rejected ?? 0;
      if (swEl) swEl.textContent = st.avg_count ?? 0;
    }
  }
  document.addEventListener('ns:hwstatus', (ev) => updateHwBadge(ev.detail));

  // Mode Tabs
  document.querySelectorAll('#abrModeTabs .ns-mode-tab').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#abrModeTabs .ns-mode-tab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentMode = btn.dataset.mode;
      renderRing();
    });
  });

  document.getElementById('abrPauseBtn').addEventListener('click', (e) => {
    paused = !paused;
    e.currentTarget.innerHTML = paused
      ? '<i data-lucide="play" style="width:14px;height:14px"></i>Resume'
      : '<i data-lucide="pause" style="width:14px;height:14px"></i>Pause';
    lucide.createIcons();
  });

  document.getElementById('abrResetZoomBtn').addEventListener('click', () => {
    if (chart && chart.resetZoom) chart.resetZoom();
  });

  document.getElementById('abrTimeWindow').addEventListener('change', renderRing);

  // Session actions
  const createBtn = document.getElementById('abrCreateSessionBtn');
  if (createBtn) {
    createBtn.addEventListener('click', async () => {
      const pid = document.getElementById('abrPatientSelect').value;
      if (!pid) return NS.toast('Select a patient first.', 'warning');
      try {
        const r = await NS.api('/api/v1/sessions', {
          method: 'POST',
          body: {
            patient_id: pid,
            test_type: 'ABR',
            ear: document.getElementById('abrEar').value,
            stimulus_type: document.getElementById('abrStimType').value,
            stimulus_intensity: document.getElementById('abrIntensity').value || null,
            stimulus_unit: document.getElementById('abrUnit').value,
            repetition_rate: document.getElementById('abrRepRate').value || null,
            sample_rate: document.getElementById('abrSampleRate').value || 1000,
            averaging_count: document.getElementById('abrAvgCount').value || 0,
            test_duration_s: document.getElementById('abrDuration').value || null,
          },
        });
        const ss = document.getElementById('abrSessionSelect');
        const opt = document.createElement('option');
        opt.value = r.data.id;
        opt.textContent = `${r.data.session_code} (${r.data.ear} · ${r.data.status})`;
        ss.prepend(opt);
        ss.value = r.data.id;
        NS.toast(`Created ABR session ${r.data.session_code}`, 'success');
        loadAnnotations();
      } catch (e) { NS.toast(e.message, 'error'); }
    });
  }

  const startBtn = document.getElementById('abrStartBtn');
  if (startBtn) startBtn.addEventListener('click', async () => {
    const sid = document.getElementById('abrSessionSelect').value;
    if (!sid) return NS.toast('Select or create an ABR session first.', 'warning');
    playbackMode = false;
    paused = false;
    try {
      await NS.api(`/api/v1/sessions/${sid}/start`, { method: 'POST' });
      NS.toast('ABR session started & bound to hardware bridge.', 'success');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  const stopBtn = document.getElementById('abrStopBtn');
  if (stopBtn) stopBtn.addEventListener('click', async () => {
    const sid = document.getElementById('abrSessionSelect').value;
    if (!sid) return NS.toast('Select an ABR session.', 'warning');
    try {
      await NS.api(`/api/v1/sessions/${sid}/stop`, { method: 'POST', body: { status: 'COMPLETED' } });
      NS.toast('ABR session completed.', 'info');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  const saveWfBtn = document.getElementById('abrSaveWfBtn');
  if (saveWfBtn) saveWfBtn.addEventListener('click', async () => {
    const sid = document.getElementById('abrSessionSelect').value;
    if (!sid) return NS.toast('Select or create an ABR session first.', 'warning');
    try {
      const r = await NS.api('/api/v1/abr/save-waveform', { method: 'POST', body: { session_id: sid, mode: currentMode } });
      NS.toast(`Saved raw waveform #${r.data.raw_waveform.id} (${r.data.raw_waveform.sample_count} samples).`, 'success');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  // Saved Waveform Playback
  document.getElementById('abrPlaybackBtn').addEventListener('click', async () => {
    const modal = new bootstrap.Modal(document.getElementById('abrPlaybackModal'));
    modal.show();
    const list = document.getElementById('abrSavedList');
    try {
      const r = await NS.api('/api/v1/waveforms?test_type=ABR');
      list.innerHTML = r.data.length ? r.data.map(w => `
        <button type="button" class="btn btn-light border w-100 text-start mb-2 d-flex justify-content-between align-items-center" onclick="nsPlayAbr(${w.id})">
          <span class="font-mono small fw-semibold">${NS.esc(w.session_code)} · ${NS.esc(w.waveform_type)} ${w.is_simulated ? '<span class="ns-badge ns-badge-simulated ms-1">SIM</span>' : ''}</span>
          <span class="small text-muted font-mono">${w.sample_count} pts</span>
        </button>`).join('') : '<div class="text-muted small text-center py-3">No saved ABR waveforms yet.</div>';
    } catch (e) { list.textContent = e.message; }
  });

  window.nsPlayAbr = async (wid) => {
    try {
      const r = await NS.api(`/api/v1/waveforms/${wid}`);
      const d = r.data;
      playbackMode = true;
      ring = d.samples.map((y, i) => ({ x: d.times_ms[i] ?? i, y, simulated: d.metadata.is_simulated, sr: d.metadata.sample_rate }));
      bootstrap.Modal.getInstance(document.getElementById('abrPlaybackModal')).hide();
      renderRing();
      NS.toast(`Loaded saved waveform #${wid} for playback.`, 'info');
    } catch (e) { NS.toast(e.message, 'error'); }
  };

  // Manual Wave I/III/V Annotations
  async function loadAnnotations() {
    const sid = document.getElementById('abrSessionSelect').value;
    const tb = document.getElementById('abrAnnotationsBody');
    if (!sid) {
      tb.innerHTML = '<tr><td colspan="5" class="text-center text-muted py-3 small">Select a session to view/add manual wave annotations.</td></tr>';
      return;
    }
    try {
      const r = await NS.api(`/api/v1/abr/results/${sid}`);
      const anns = r.data.annotations || [];
      tb.innerHTML = anns.length ? anns.map(a => `
        <tr>
          <td class="fw-bold">Wave ${NS.esc(a.wave_label)}</td>
          <td class="font-mono">${Number(a.latency_ms).toFixed(2)}</td>
          <td class="font-mono">${Number(a.amplitude_uv).toFixed(2)}</td>
          <td class="small text-muted">${NS.esc(a.reviewer)}</td>
          <td class="text-end"><button class="btn btn-link btn-sm text-danger p-0" onclick="nsDelAnn(${a.id})">&times;</button></td>
        </tr>`).join('') : '<tr><td colspan="5" class="text-center text-muted py-3 small">No manual annotations recorded.</td></tr>';
    } catch {}
  }
  window.nsDelAnn = async (id) => {
    try { await NS.api(`/api/v1/abr/annotations/${id}`, { method: 'DELETE' }); loadAnnotations(); }
    catch (e) { NS.toast(e.message, 'error'); }
  };
  document.getElementById('abrSessionSelect').addEventListener('change', loadAnnotations);

  document.getElementById('abrAnnotationForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const sid = document.getElementById('abrSessionSelect').value;
    if (!sid) return NS.toast('Select an ABR session first.', 'warning');
    try {
      await NS.api('/api/v1/abr/annotations', {
        method: 'POST',
        body: {
          session_id: sid,
          wave_label: document.getElementById('annWave').value,
          latency_ms: document.getElementById('annLatency').value,
          amplitude_uv: document.getElementById('annAmp').value,
        },
      });
      NS.toast('Manual wave peak annotation recorded.', 'success');
      e.target.reset();
      loadAnnotations();
    } catch (err) { NS.toast(err.message, 'error'); }
  });

  initData();
});
