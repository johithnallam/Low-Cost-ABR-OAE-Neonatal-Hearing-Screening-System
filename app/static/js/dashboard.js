/* NEUROSCAN Overview Dashboard Controller (100% SQLite-backed) */

document.addEventListener('DOMContentLoaded', () => {
  let dailyChart = null;
  let compChart = null;
  let monthlyChart = null;

  async function loadDashboard() {
    try {
      const [statsRes, actRes] = await Promise.all([
        NS.api('/api/v1/dashboard/statistics'),
        NS.api('/api/v1/dashboard/recent-activity'),
      ]);
      const d = statsRes.data;
      const t = d.totals;

      // KPIs
      document.getElementById('kpiPatients').textContent = t.patients;
      document.getElementById('kpiAbr').textContent = t.abr_sessions;
      document.getElementById('kpiOae').textContent = t.oae_sessions;
      document.getElementById('kpiCompleted').textContent = t.completed_sessions;
      document.getElementById('kpiPending').textContent = t.pending_sessions;
      document.getElementById('kpiWaveforms').textContent = t.waveforms;

      // Hardware Card
      updateHwCard(d.hardware);

      // ABR Card
      if (d.latest_abr) {
        const a = d.latest_abr;
        const badge = document.getElementById('dashAbrStatus');
        badge.className = `ns-badge ns-badge-${a.status.toLowerCase()}`;
        badge.textContent = a.is_simulated ? `${a.status} (SIM)` : a.status;
        document.getElementById('dashAbrPatient').textContent = a.patient_code || '—';
        document.getElementById('dashAbrEar').textContent = a.ear;
        document.getElementById('dashAbrProgress').textContent = a.abr_result ? a.abr_result.response_count : 0;
        document.getElementById('dashAbrQuality').textContent = a.abr_result ? a.abr_result.signal_quality : 'NO_DATA';
      }

      // OAE Card
      if (d.latest_oae) {
        const o = d.latest_oae;
        const badge = document.getElementById('dashOaeStatus');
        badge.className = `ns-badge ns-badge-${o.status.toLowerCase()}`;
        badge.textContent = o.is_simulated ? `${o.status} (SIM)` : o.status;
        document.getElementById('dashOaePatient').textContent = o.patient_code || '—';
        document.getElementById('dashOaeEar').textContent = o.ear;
        document.getElementById('dashOaeMic').textContent = o.oae_result ? o.oae_result.microphone_status : '—';
        document.getElementById('dashOaeQuality').textContent = o.oae_result ? o.oae_result.signal_quality : 'NO_DATA';
      }

      // Daily Activity Chart
      const totalDaily = d.daily.abr.reduce((a, b) => a + b, 0) + d.daily.oae.reduce((a, b) => a + b, 0);
      const dailyCanvas = document.getElementById('dailyActivityChart');
      const dailyEmpty = document.getElementById('dailyEmpty');
      if (totalDaily === 0) {
        dailyCanvas.parentElement.classList.add('d-none');
        dailyEmpty.classList.remove('d-none');
      } else {
        dailyCanvas.parentElement.classList.remove('d-none');
        dailyEmpty.classList.add('d-none');
        if (!dailyChart) {
          dailyChart = new Chart(dailyCanvas, {
            type: 'bar',
            data: {
              labels: d.daily.labels.map(l => l.slice(5)),
              datasets: [
                { label: 'ABR', data: d.daily.abr, backgroundColor: '#2563EB', borderRadius: 4 },
                { label: 'OAE', data: d.daily.oae, backgroundColor: '#06B6D4', borderRadius: 4 },
              ],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { position: 'top', labels: { boxWidth: 12, font: { size: 11 } } } },
              scales: {
                x: { grid: { display: false } },
                y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#E2E8F0' } },
              },
            },
          });
        } else {
          dailyChart.data.labels = d.daily.labels.map(l => l.slice(5));
          dailyChart.data.datasets[0].data = d.daily.abr;
          dailyChart.data.datasets[1].data = d.daily.oae;
          dailyChart.update('none');
        }
      }

      // ABR vs OAE Comparison Doughnut
      const compCanvas = document.getElementById('comparisonChart');
      const compEmpty = document.getElementById('compEmpty');
      if (t.abr_sessions + t.oae_sessions === 0) {
        compCanvas.parentElement.classList.add('d-none');
        compEmpty.classList.remove('d-none');
      } else {
        compCanvas.parentElement.classList.remove('d-none');
        compEmpty.classList.add('d-none');
        if (!compChart) {
          compChart = new Chart(compCanvas, {
            type: 'doughnut',
            data: {
              labels: ['ABR Sessions', 'OAE Sessions'],
              datasets: [{ data: [t.abr_sessions, t.oae_sessions], backgroundColor: ['#2563EB', '#06B6D4'], borderWidth: 2, borderColor: '#FFFFFF' }],
            },
            options: { responsive: true, maintainAspectRatio: false, cutout: '64%', plugins: { legend: { position: 'bottom' } } },
          });
        } else {
          compChart.data.datasets[0].data = [t.abr_sessions, t.oae_sessions];
          compChart.update('none');
        }
      }

      // Monthly Chart
      const mCanvas = document.getElementById('monthlyChart');
      if (!monthlyChart) {
        monthlyChart = new Chart(mCanvas, {
          type: 'line',
          data: {
            labels: d.monthly.labels,
            datasets: [{
              label: 'Total Sessions',
              data: d.monthly.totals,
              borderColor: '#101C32',
              backgroundColor: 'rgba(37, 99, 235, 0.12)',
              fill: true,
              tension: 0.3,
              borderWidth: 2,
              pointRadius: 3,
              pointBackgroundColor: '#2563EB',
            }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
              x: { grid: { display: false } },
              y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#E2E8F0' } },
            },
          },
        });
      } else {
        monthlyChart.data.labels = d.monthly.labels;
        monthlyChart.data.datasets[0].data = d.monthly.totals;
        monthlyChart.update('none');
      }

      // Recent Activity Table
      const tb = document.getElementById('recentActivityBody');
      const sess = actRes.data.sessions || [];
      tb.innerHTML = sess.length ? sess.map(s => `
        <tr>
          <td class="font-mono fw-semibold">${NS.esc(s.session_code)} ${s.is_simulated ? '<span class="ns-badge ns-badge-simulated ms-1">SIM</span>' : ''}</td>
          <td><a href="/patients/${s.patient_id}" class="text-decoration-none font-mono">${NS.esc(s.patient_code)}</a></td>
          <td><span class="ns-badge ${s.test_type === 'ABR' ? 'ns-badge-info' : 'ns-badge-acquiring'}">${NS.esc(s.test_type)}</span></td>
          <td class="font-mono">${NS.esc(s.ear)}</td>
          <td>${NS.statusBadge(s.status)}</td>
          <td class="font-mono small text-muted">${NS.fmtDate(s.created_at)}</td>
        </tr>`).join('') : '<tr><td colspan="6" class="text-center text-muted py-4">No screening activity recorded yet.</td></tr>';
    } catch (err) {
      NS.toast(err.message, 'error');
    }
  }

  function updateHwCard(hw) {
    if (!hw) return;
    const badge = document.getElementById('dashHwStatus');
    const st = hw.status || 'DISCONNECTED';
    badge.className = `ns-badge ns-badge-${st.toLowerCase()}`;
    badge.innerHTML = `<span class="ns-dot${st === 'CONNECTED' || st === 'ACQUIRING' ? ' pulse' : ''}"></span>${hw.demo_mode ? 'SIMULATED' : st}`;
    document.getElementById('dashHwPort').textContent = hw.port || '—';
    document.getElementById('dashHwBaud').textContent = hw.baud_rate || '—';
    document.getElementById('dashHwPackets').textContent = hw.packet_count ?? 0;
    document.getElementById('dashHwErrors').textContent = hw.error_count ?? 0;
    document.getElementById('dashHwLast').textContent = hw.last_received_at
      ? `Last packet: ${NS.fmtDate(hw.last_received_at)}`
      : 'Last packet: None received';
  }

  document.addEventListener('ns:hwstatus', (ev) => updateHwCard(ev.detail));
  loadDashboard();
});

