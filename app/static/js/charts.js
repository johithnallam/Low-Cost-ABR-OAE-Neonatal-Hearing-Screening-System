/* NEUROSCAN Reusable Chart.js Configuration & Signal Helpers */

(function () {
  if (window.Chart && window.ChartZoom) {
    Chart.register(window.ChartZoom);
  }
  if (window.Chart) {
    Chart.defaults.font.family = '"Inter", -apple-system, BlinkMacSystemFont, sans-serif';
    Chart.defaults.color = '#64748B';
  }

  window.NSCharts = {
    createWaveformChart(canvasId, { label = 'Amplitude (µV)', xTitle = 'Time (ms)', yTitle = 'Amplitude (µV)', color = '#22D3EE', dark = true } = {}) {
      const ctx = document.getElementById(canvasId);
      if (!ctx) return null;
      const gridColor = dark ? 'rgba(148, 163, 184, 0.14)' : '#E2E8F0';
      const tickColor = dark ? '#94A3B8' : '#64748B';
      return new Chart(ctx, {
        type: 'line',
        data: {
          datasets: [{
            label,
            data: [],
            borderColor: color,
            backgroundColor: color + '18',
            borderWidth: 1.9,
            pointRadius: 0,
            tension: 0.12,
            fill: false,
            parsing: false,
            normalized: true,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          interaction: { mode: 'nearest', axis: 'x', intersect: false },
          plugins: {
            legend: { labels: { color: tickColor, boxWidth: 12, font: { size: 11 } } },
            tooltip: { enabled: true },
            zoom: {
              pan: { enabled: true, mode: 'xy' },
              zoom: { wheel: { enabled: true }, pinch: { enabled: true }, mode: 'xy' },
            },
          },
          scales: {
            x: {
              type: 'linear',
              title: { display: true, text: xTitle, color: tickColor, font: { size: 11, weight: '600' } },
              grid: { color: gridColor },
              ticks: { color: tickColor, font: { family: '"IBM Plex Mono", monospace', size: 10 } },
            },
            y: {
              title: { display: true, text: yTitle, color: tickColor, font: { size: 11, weight: '600' } },
              grid: { color: gridColor },
              ticks: { color: tickColor, font: { family: '"IBM Plex Mono", monospace', size: 10 } },
            },
          },
        },
      });
    },

    // Client-side preview transforms matching backend documented DSP formulas
    transformSeries(values, mode) {
      if (!values.length) return [];
      if (mode === 'RAW') return values.slice();
      if (mode === 'BASELINE_CORRECTED') {
        const mean = values.reduce((a, b) => a + b, 0) / values.length;
        return values.map(v => v - mean);
      }
      if (mode === 'AVERAGED' || mode === 'FILTERED') {
        const win = mode === 'AVERAGED' ? 5 : 3;
        const half = Math.floor(win / 2);
        const base = mode === 'FILTERED'
          ? (() => { const m = values.reduce((a, b) => a + b, 0) / values.length; return values.map(v => v - m); })()
          : values;
        return base.map((_, idx) => {
          let sum = 0, cnt = 0;
          for (let k = idx - half; k <= idx + half; k++) {
            if (k >= 0 && k < base.length) { sum += base[k]; cnt++; }
          }
          return sum / (cnt || 1);
        });
      }
      return values.slice();
    },

    computeMetrics(values, sampleRateHz) {
      if (!values || values.length < 2) return null;
      const mean = values.reduce((a, b) => a + b, 0) / values.length;
      const centered = values.map(v => v - mean);
      const rms = Math.sqrt(centered.reduce((a, b) => a + b * b, 0) / centered.length);
      const diffs = [];
      for (let i = 1; i < centered.length; i++) diffs.push(Math.abs(centered[i] - centered[i - 1]));
      diffs.sort((a, b) => a - b);
      const mad = diffs[Math.floor(diffs.length / 2)] || 0;
      const noise = mad / (0.6745 * Math.SQRT2);
      const snr = (noise > 1e-9 && rms > 0) ? (20 * Math.log10(rms / noise)) : null;
      let quality = 'INSUFFICIENT_DATA';
      if (values.length >= 16) {
        if (snr === null) quality = 'UNASSESSED';
        else if (snr >= 12) quality = 'HIGH_SNR';
        else if (snr >= 3) quality = 'MODERATE_SNR';
        else quality = 'LOW_SNR';
      }
      return { rms, noise, snr, quality, count: values.length, sampleRateHz };
    },
  };
})();

