/* NEUROSCAN Global Frontend Utilities & Hardware Status Bridge */

(function () {
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';

  const NS = {
    csrfToken,
    role: document.body.dataset.userRole || '',
    notifications: [],

    esc(str) {
      return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    },

    fmtDate(iso) {
      if (!iso) return '—';
      const d = new Date(iso.endsWith('Z') ? iso : iso + 'Z');
      if (isNaN(d.getTime())) return iso.slice(0, 16).replace('T', ' ');
      return d.toISOString().slice(0, 16).replace('T', ' ');
    },

    async api(url, opts = {}) {
      const headers = Object.assign({ 'Accept': 'application/json' }, opts.headers || {});
      let body = opts.body;
      if (body && typeof body === 'object' && !(body instanceof FormData)) {
        headers['Content-Type'] = 'application/json';
        body = JSON.stringify(body);
      }
      if (opts.method && opts.method.toUpperCase() !== 'GET') {
        headers['X-CSRFToken'] = csrfToken;
      }
      const res = await fetch(url, { ...opts, headers, body, credentials: 'same-origin' });
      const text = await res.text();
      let json = null;
      try { json = JSON.parse(text); } catch { json = null; }
      if (!res.ok) {
        const msg = (json && json.error && json.error.message) || `Request failed (HTTP ${res.status})`;
        const err = new Error(msg);
        err.status = res.status;
        err.payload = json;
        throw err;
      }
      return json;
    },

    toast(message, type = 'info') {
      const stack = document.getElementById('nsToastStack');
      if (!stack) return;
      const el = document.createElement('div');
      el.className = `ns-toast ${type}`;
      el.innerHTML = `<span class="flex-fill">${NS.esc(message)}</span>`;
      stack.appendChild(el);
      NS.pushNotif(message, type);
      setTimeout(() => {
        el.style.opacity = '0';
        el.style.transition = 'opacity 0.25s ease';
        setTimeout(() => el.remove(), 260);
      }, 3800);
    },

    pushNotif(message, type = 'info') {
      const list = document.getElementById('nsNotifList');
      if (!list) return;
      NS.notifications.unshift({ message, type, time: new Date().toLocaleTimeString() });
      NS.notifications = NS.notifications.slice(0, 8);
      list.innerHTML = NS.notifications.map(n => `
        <div class="ns-notif-item">
          <div class="d-flex justify-content-between small">
            <strong class="text-uppercase" style="font-size:10px">${NS.esc(n.type)}</strong>
            <span class="font-mono text-muted" style="font-size:10px">${NS.esc(n.time)}</span>
          </div>
          <div>${NS.esc(n.message)}</div>
        </div>`).join('');
    },

    confirm(title, message, onConfirm) {
      const modalEl = document.getElementById('nsConfirmModal');
      if (!modalEl) return;
      document.getElementById('nsConfirmTitle').textContent = title;
      document.getElementById('nsConfirmBody').textContent = message;
      const okBtn = document.getElementById('nsConfirmOkBtn');
      const clone = okBtn.cloneNode(true);
      okBtn.parentNode.replaceChild(clone, okBtn);
      const modal = new bootstrap.Modal(modalEl);
      clone.addEventListener('click', () => {
        modal.hide();
        onConfirm();
      });
      modal.show();
    },

    statusBadge(status) {
      const st = String(status || 'UNKNOWN').toUpperCase();
      const cls = `ns-badge-${st.toLowerCase()}`;
      const known = ['CONNECTED', 'SUCCESS', 'COMPLETED', 'APPROVED', 'PASS', 'ACQUIRING', 'IDLE', 'CREATED', 'INFO',
        'WARNING', 'PAUSED', 'PENDING', 'PENDING_REVIEW', 'SIMULATED', 'ERROR', 'DISCONNECTED', 'CANCELLED', 'REJECTED',
        'REFER', 'MUTED', 'UNCLASSIFIED', 'NOT_PERFORMED', 'INCONCLUSIVE'];
      const finalCls = known.includes(st) ? cls : 'ns-badge-muted';
      const pulse = (st === 'CONNECTED' || st === 'ACQUIRING') ? ' pulse' : '';
      return `<span class="ns-badge ${finalCls}"><span class="ns-dot${pulse}"></span>${NS.esc(st.replace(/_/g, ' '))}</span>`;
    },

    applyHwStatus(hw) {
      if (!hw) return;
      const st = hw.status || 'DISCONNECTED';
      const badge = document.getElementById('globalHwBadge');
      const text = document.getElementById('globalHwText');
      if (badge && text) {
        badge.className = `ns-badge ns-badge-${st.toLowerCase()} text-decoration-none`;
        text.textContent = hw.demo_mode ? 'SIMULATED DEMO' : st;
        const dot = badge.querySelector('.ns-dot');
        if (dot) dot.classList.toggle('pulse', st === 'CONNECTED' || st === 'ACQUIRING' || hw.demo_mode);
      }
      const banner = document.getElementById('globalDemoBanner');
      if (banner) {
        banner.classList.toggle('d-none', !hw.demo_mode);
      }
      document.dispatchEvent(new CustomEvent('ns:hwstatus', { detail: hw }));
    },
  };

  window.NS = NS;

  document.addEventListener('DOMContentLoaded', () => {
    if (window.lucide) lucide.createIcons();

    // Sidebar toggle (desktop collapse + mobile drawer)
    const toggleBtn = document.getElementById('sidebarToggleBtn');
    const backdrop = document.getElementById('nsBackdrop');
    if (localStorage.getItem('ns_sidebar_collapsed') === '1' && window.innerWidth >= 992) {
      document.body.classList.add('sidebar-collapsed');
    }
    if (toggleBtn) {
      toggleBtn.addEventListener('click', () => {
        if (window.innerWidth < 992) {
          document.body.classList.toggle('mobile-sidebar-open');
        } else {
          document.body.classList.toggle('sidebar-collapsed');
          localStorage.setItem('ns_sidebar_collapsed', document.body.classList.contains('sidebar-collapsed') ? '1' : '0');
        }
      });
    }
    if (backdrop) {
      backdrop.addEventListener('click', () => document.body.classList.remove('mobile-sidebar-open'));
    }

    // Live clock
    const clock = document.getElementById('globalClock');
    if (clock) {
      const tick = () => {
        const now = new Date();
        clock.textContent = now.toLocaleDateString('en-CA') + ' ' + now.toLocaleTimeString('en-GB');
      };
      tick();
      setInterval(tick, 1000);
    }

    // Stop demo banner button
    const stopDemoBtn = document.getElementById('globalStopDemoBtn');
    if (stopDemoBtn) {
      stopDemoBtn.addEventListener('click', async () => {
        try {
          const r = await NS.api('/api/v1/hardware/demo/stop', { method: 'POST' });
          NS.applyHwStatus(r.data);
          NS.toast('Software demonstration mode stopped.', 'info');
        } catch (e) { NS.toast(e.message, 'error'); }
      });
    }

    // Global Hardware Status SSE stream
    if (document.getElementById('globalHwBadge')) {
      NS.api('/api/v1/hardware/status').then(r => NS.applyHwStatus(r.data)).catch(() => {});
      let hwEs = null;
      const connectHwSse = () => {
        try {
          hwEs = new EventSource('/api/v1/hardware/status/stream');
          hwEs.addEventListener('status', (ev) => {
            try { NS.applyHwStatus(JSON.parse(ev.data)); } catch {}
          });
          hwEs.onerror = () => {
            if (hwEs) hwEs.close();
            setTimeout(connectHwSse, 5000);
          };
        } catch {}
      };
      connectHwSse();
    }
  });
})();

