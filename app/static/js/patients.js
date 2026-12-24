/* NEUROSCAN Patient Management Controller */

document.addEventListener('DOMContentLoaded', () => {
  const canEdit = ['admin', 'researcher'].includes(NS.role);
  const isAdmin = NS.role === 'admin';
  let page = 1;
  let searchTimer = null;

  const modalEl = document.getElementById('patientModal');
  const modal = modalEl ? new bootstrap.Modal(modalEl) : null;

  const dobInput = document.getElementById('fDob');
  if (dobInput) {
    dobInput.addEventListener('change', () => {
      if (!dobInput.value) { document.getElementById('fAgeDays').value = '—'; return; }
      const diff = Math.floor((Date.now() - new Date(dobInput.value).getTime()) / 86400000);
      document.getElementById('fAgeDays').value = diff >= 0 ? `${diff} days` : 'Invalid';
    });
  }

  const qParam = new URLSearchParams(location.search).get('q');
  if (qParam) document.getElementById('ptSearch').value = qParam;

  async function loadPatients() {
    const params = new URLSearchParams({
      page: String(page),
      per_page: '15',
      search: document.getElementById('ptSearch').value.trim(),
      sort: document.getElementById('ptSort').value,
      archived: document.getElementById('ptArchived').checked ? '1' : '0',
    });
    const df = document.getElementById('ptDateFrom').value;
    const dt = document.getElementById('ptDateTo').value;
    if (df) params.set('date_from', df);
    if (dt) params.set('date_to', dt);

    try {
      const res = await NS.api('/api/v1/patients?' + params.toString());
      const rows = res.data;
      const pag = res.pagination;
      const tb = document.getElementById('patientsTableBody');
      if (!rows.length) {
        tb.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-5">No matching patient records found.</td></tr>';
      } else {
        tb.innerHTML = rows.map(p => `
          <tr>
            <td class="font-mono fw-semibold"><a href="/patients/${p.id}" class="text-decoration-none">${NS.esc(p.patient_code)}</a> ${p.is_archived ? '<span class="ns-badge ns-badge-muted ms-1">ARCHIVED</span>' : ''}</td>
            <td>${NS.esc(p.patient_name)}</td>
            <td class="font-mono">${p.age_days}</td>
            <td class="font-mono small text-muted">${NS.fmtDate(p.created_at).slice(0, 10)}</td>
            <td class="font-mono">${p.abr_sessions}</td>
            <td class="font-mono">${p.oae_sessions}</td>
            <td class="font-mono small text-muted">${NS.esc(p.latest_session || '—')}</td>
            <td class="text-end text-nowrap">
              <a href="/patients/${p.id}" class="btn-ns-outline btn-ns-sm me-1">View</a>
              ${canEdit ? `<button class="btn-ns-outline btn-ns-sm me-1" onclick="nsEditPatient(${p.id})">Edit</button>` : ''}
              ${canEdit ? `<button class="btn-ns-outline btn-ns-sm me-1" onclick="nsArchivePatient(${p.id}, ${p.is_archived})">${p.is_archived ? 'Restore' : 'Archive'}</button>` : ''}
              ${isAdmin ? `<button class="btn-ns-outline btn-ns-sm text-danger" onclick="nsDeletePatient(${p.id}, '${NS.esc(p.patient_code)}')">Delete</button>` : ''}
            </td>
          </tr>`).join('');
      }
      document.getElementById('ptPaginationInfo').textContent = `Showing ${rows.length} of ${pag.total} records (Page ${pag.page}/${Math.max(1, pag.pages)})`;
      const pb = document.getElementById('ptPaginationBtns');
      pb.innerHTML = '';
      if (pag.pages > 1) {
        const prev = document.createElement('button');
        prev.className = 'btn btn-outline-secondary';
        prev.textContent = 'Prev';
        prev.disabled = pag.page <= 1;
        prev.onclick = () => { page--; loadPatients(); };
        const next = document.createElement('button');
        next.className = 'btn btn-outline-secondary';
        next.textContent = 'Next';
        next.disabled = pag.page >= pag.pages;
        next.onclick = () => { page++; loadPatients(); };
        pb.append(prev, next);
      }
    } catch (err) { NS.toast(err.message, 'error'); }
  }

  function openNewModal() {
    document.getElementById('patientModalTitle').textContent = 'Register Patient';
    document.getElementById('editPatientId').value = '';
    document.getElementById('patientForm').reset();
    document.getElementById('fPatientCode').disabled = false;
    document.getElementById('fCentreId').value = 'NS-LAB-01';
    document.getElementById('fAgeDays').value = '—';
    if (modal) modal.show();
  }

  const newBtn = document.getElementById('newPatientBtn');
  if (newBtn) newBtn.addEventListener('click', openNewModal);

  window.nsEditPatient = async (id) => {
    try {
      const r = await NS.api(`/api/v1/patients/${id}`);
      const p = r.data;
      document.getElementById('patientModalTitle').textContent = `Edit ${p.patient_code}`;
      document.getElementById('editPatientId').value = p.id;
      document.getElementById('fPatientCode').value = p.patient_code;
      document.getElementById('fPatientCode').disabled = true;
      document.getElementById('fPatientName').value = p.patient_name;
      document.getElementById('fDob').value = p.date_of_birth || '';
      document.getElementById('fAgeDays').value = `${p.age_days} days`;
      document.getElementById('fGender').value = p.gender || '';
      document.getElementById('fCentreId').value = p.centre_id || 'NS-LAB-01';
      document.getElementById('fGuardian').value = p.guardian_contact === '*** Restricted ***' ? '' : (p.guardian_contact || '');
      document.getElementById('fNotes').value = p.medical_notes || '';
      if (modal) modal.show();
    } catch (e) { NS.toast(e.message, 'error'); }
  };

  window.nsArchivePatient = async (id, restore) => {
    try {
      await NS.api(`/api/v1/patients/${id}/archive`, { method: 'POST', body: { restore } });
      NS.toast(restore ? 'Patient restored.' : 'Patient archived.', 'success');
      loadPatients();
    } catch (e) { NS.toast(e.message, 'error'); }
  };

  window.nsDeletePatient = (id, code) => {
    NS.confirm('Delete Patient Record', `Permanently delete patient ${code} and all associated screening sessions? This action is audited.`, async () => {
      try {
        await NS.api(`/api/v1/patients/${id}`, { method: 'DELETE' });
        NS.toast(`Patient ${code} deleted.`, 'success');
        loadPatients();
      } catch (e) { NS.toast(e.message, 'error'); }
    });
  };

  const form = document.getElementById('patientForm');
  if (form) {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const editId = document.getElementById('editPatientId').value;
      const payload = {
        patient_name: document.getElementById('fPatientName').value.trim(),
        date_of_birth: document.getElementById('fDob').value,
        gender: document.getElementById('fGender').value,
        centre_id: document.getElementById('fCentreId').value.trim(),
        guardian_contact: document.getElementById('fGuardian').value.trim(),
        medical_notes: document.getElementById('fNotes').value.trim(),
      };
      if (!editId) {
        const customCode = document.getElementById('fPatientCode').value.trim();
        if (customCode) payload.patient_code = customCode;
      }
      try {
        if (editId) {
          await NS.api(`/api/v1/patients/${editId}`, { method: 'PUT', body: payload });
          NS.toast('Patient record updated.', 'success');
        } else {
          await NS.api('/api/v1/patients', { method: 'POST', body: payload });
          NS.toast('Patient registered successfully.', 'success');
        }
        if (modal) modal.hide();
        loadPatients();
      } catch (err) { NS.toast(err.message, 'error'); }
    });
  }

  document.getElementById('ptSearch').addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { page = 1; loadPatients(); }, 220);
  });
  ['ptDateFrom', 'ptDateTo', 'ptSort', 'ptArchived'].forEach(id =>
    document.getElementById(id).addEventListener('change', () => { page = 1; loadPatients(); })
  );

  loadPatients();
  if (window.__OPEN_REGISTER_MODAL && canEdit) openNewModal();
});

