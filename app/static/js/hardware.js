/* NEUROSCAN STM32 Hardware Connection Manager */

document.addEventListener('DOMContentLoaded', () => {
  async function refreshPorts() {
    const sel = document.getElementById('hwPortSelect');
    try {
      const r = await NS.api('/api/v1/hardware/ports');
      if (!r.data.ports.length) {
        sel.innerHTML = '<option value="">No USB serial / COM ports detected</option>';
      } else {
        sel.innerHTML = r.data.ports.map(p => `<option value="${NS.esc(p.device)}">${NS.esc(p.device)} — ${NS.esc(p.description)}</option>`).join('');
      }
    } catch (e) { NS.toast(e.message, 'error'); }
  }

  function renderStatus(hw) {
    if (!hw) return;
    const st = hw.status || 'DISCONNECTED';
    const badge = document.getElementById('hwPageBadge');
    badge.className = `ns-badge ns-badge-${st.toLowerCase()}`;
    badge.innerHTML = `<span class="ns-dot${st === 'CONNECTED' || st === 'ACQUIRING' ? ' pulse' : ''}"></span>${hw.demo_mode ? 'SIMULATED DEMO' : st}`;

    document.getElementById('hwDeviceId').textContent = hw.device_id || 'NONE';
    const acqEl = document.getElementById('hwAcqStatus');
    if (acqEl) acqEl.textContent = hw.demo_mode ? 'SIMULATED' : (hw.acquisition_status || 'IDLE');
    document.getElementById('hwSelectedPort').textContent = hw.port || '—';
    document.getElementById('hwPacketCount').textContent = hw.packet_count ?? 0;
    document.getElementById('hwErrorCount').textContent = hw.error_count ?? 0;
    document.getElementById('hwDupCount').textContent = hw.duplicate_count ?? 0;
    const seqEl = document.getElementById('hwSeqCount');
    if (seqEl) seqEl.textContent = `${hw.missing_packet_count ?? 0} / ${hw.out_of_order_count ?? 0}`;
    document.getElementById('hwLastTs').textContent = hw.last_received_at ? NS.fmtDate(hw.last_received_at) : 'Never';
    document.getElementById('hwBoundSession').textContent = hw.bound_session
      ? `${hw.bound_session.session_id} (${hw.bound_session.test_type} · ${hw.bound_session.ear})`
      : 'None';

    const errBox = document.getElementById('hwLastError');
    if (hw.last_error) {
      errBox.textContent = hw.last_error;
      errBox.classList.remove('d-none');
    } else {
      errBox.classList.add('d-none');
    }

    const demoBadge = document.getElementById('demoStateBadge');
    if (demoBadge) {
      demoBadge.textContent = hw.demo_mode ? 'ACTIVE (SIMULATED)' : 'OFF';
      demoBadge.className = hw.demo_mode ? 'ns-badge ns-badge-simulated' : 'ns-badge ns-badge-muted';
    }

    document.getElementById('hwLastPacketPre').textContent = hw.last_packet
      ? JSON.stringify(hw.last_packet, null, 2)
      : 'NO HARDWARE DATA AVAILABLE';
  }

  document.addEventListener('ns:hwstatus', (ev) => renderStatus(ev.detail));
  document.getElementById('hwRefreshPortsBtn').addEventListener('click', refreshPorts);

  const connBtn = document.getElementById('hwConnectBtn');
  if (connBtn) connBtn.addEventListener('click', async () => {
    const port = document.getElementById('hwPortSelect').value;
    if (!port) return NS.toast('No serial port selected. Connect STM32 via USB and click Refresh.', 'warning');
    try {
      const r = await NS.api('/api/v1/hardware/connect', {
        method: 'POST',
        body: {
          port,
          baud_rate: Number(document.getElementById('hwBaudSelect').value),
          auto_reconnect: document.getElementById('hwAutoReconnect').checked,
        },
      });
      NS.applyHwStatus(r.data);
      NS.toast(`Connected to ${port}`, 'success');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  const discBtn = document.getElementById('hwDisconnectBtn');
  if (discBtn) discBtn.addEventListener('click', async () => {
    try {
      const r = await NS.api('/api/v1/hardware/disconnect', { method: 'POST' });
      NS.applyHwStatus(r.data);
      NS.toast('Hardware disconnected.', 'info');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  const pingBtn = document.getElementById('hwPingBtn');
  if (pingBtn) pingBtn.addEventListener('click', async () => {
    try {
      await NS.api('/api/v1/hardware/ping', { method: 'POST' });
      NS.toast('PING command sent to STM32.', 'success');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  const startDemoBtn = document.getElementById('startDemoBtn');
  if (startDemoBtn) startDemoBtn.addEventListener('click', async () => {
    try {
      const r = await NS.api('/api/v1/hardware/demo/start', {
        method: 'POST',
        body: {
          test_type: document.getElementById('demoTestType').value,
          ear: document.getElementById('demoEar').value,
          sample_rate_hz: document.getElementById('demoTestType').value === 'ABR' ? 50 : 120,
        },
      });
      NS.applyHwStatus(r.data);
      NS.toast('Software demonstration mode started (SIMULATED DATA).', 'warning');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  const stopDemoBtn = document.getElementById('stopDemoBtn');
  if (stopDemoBtn) stopDemoBtn.addEventListener('click', async () => {
    try {
      const r = await NS.api('/api/v1/hardware/demo/stop', { method: 'POST' });
      NS.applyHwStatus(r.data);
      NS.toast('Software demonstration mode stopped.', 'info');
    } catch (e) { NS.toast(e.message, 'error'); }
  });

  refreshPorts();
  NS.api('/api/v1/hardware/status').then(r => renderStatus(r.data)).catch(() => {});
  NS.api('/api/v1/calibration').then(r => {
    const abr = r.data.ABR, oae = r.data.OAE;
    const as = document.getElementById('calAbrStatus');
    const os = document.getElementById('calOaeStatus');
    if (as && abr) {
      as.textContent = abr.status;
      document.getElementById('calAbrDetails').textContent = abr.is_valid
        ? `Vref: ${abr.adc_ref_voltage_v}V · ${abr.adc_resolution_bits}-bit · Gain: ${abr.afe_gain}x (${abr.instrument_id})`
        : 'Measure Vref, ADC bits, and AFE gain before marking calibrated.';
    }
    if (os && oae) {
      os.textContent = oae.status;
      document.getElementById('calOaeDetails').textContent = oae.is_valid
        ? `Mic: ${oae.mic_sensitivity_mv_pa} mV/Pa · Ref: ${oae.reference_spl_db} dB SPL (${oae.instrument_id})`
        : 'Measure mic sensitivity and reference SPL with acoustic coupler.';
    }
  }).catch(() => {});
});
