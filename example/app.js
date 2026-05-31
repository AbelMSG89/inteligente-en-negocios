const API = '';

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const els = {
    statusPill: $('#status-pill'),
    statusText: $('#status-text'),
    modelPill: $('#model-pill'),
    samples: $('#samples'),
    schema: $('#schema'),
    question: $('#question'),
    askBtn: $('#ask-btn'),
    clearBtn: $('#clear-btn'),
    loading: $('#loading'),
    loadingTitle: $('#loading-title'),
    loadingSub: $('#loading-sub'),
    error: $('#error'),
    results: $('#results'),
    kpiRow: $('#kpi-row'),
    chartTitle: $('#chart-title'),
    chartTypeSelect: $('#chart-type-select'),
    chartCanvas: $('#chart'),
    sqlCode: $('#sql-code'),
    copySql: $('#copy-sql'),
    attempts: $('#attempts'),
    rowCount: $('#row-count'),
    resultTable: $('#result-table'),
    downloadCsv: $('#download-csv'),
};

const CHART_TYPES = [
    { value: 'bar', label: 'Barras' },
    { value: 'line', label: 'Líneas' },
    { value: 'pie', label: 'Pastel' },
    { value: 'doughnut', label: 'Dona' },
    { value: 'scatter', label: 'Dispersión' },
    { value: 'table', label: 'Solo tabla' },
];

const PALETTE = ['#7c9cff', '#b07cff', '#46d9c5', '#f0c674', '#ff6b8b', '#6bd99a', '#5eb3ff', '#d18cff'];

let chartInstance = null;
let currentResult = null;

CHART_TYPES.forEach(({ value, label }) => {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = label;
    els.chartTypeSelect.appendChild(opt);
});

async function fetchJSON(path, init) {
    const res = await fetch(API + path, init);
    if (!res.ok) {
        let detail = res.statusText;
        try {
            const body = await res.json();
            detail = body.detail || JSON.stringify(body);
        } catch (_) {}
        throw new Error(`${res.status} · ${detail}`);
    }
    return res.json();
}

async function loadHealth() {
    try {
        const data = await fetchJSON('/api/health');
        els.statusPill.classList.toggle('online', data.ollama_reachable);
        els.statusPill.classList.toggle('offline', !data.ollama_reachable);
        els.statusText.textContent = data.ollama_reachable ? 'Ollama conectado' : 'Ollama no disponible';
        els.modelPill.textContent = `modelo: ${data.ollama_model}`;
    } catch (err) {
        els.statusPill.classList.add('offline');
        els.statusText.textContent = 'API no disponible';
    }
}

async function loadSamples() {
    try {
        const data = await fetchJSON('/api/samples');
        els.samples.innerHTML = '';
        data.questions.forEach((q) => {
            const li = document.createElement('li');
            li.textContent = q;
            li.addEventListener('click', () => {
                els.question.value = q;
                els.question.focus();
            });
            els.samples.appendChild(li);
        });
    } catch (err) {
        els.samples.innerHTML = `<li class="muted">No se pudieron cargar sugerencias.</li>`;
    }
}

async function loadSchema() {
    try {
        const data = await fetchJSON('/api/schema');
        els.schema.innerHTML = '';
        data.tables.forEach((tbl) => {
            const det = document.createElement('details');
            det.className = 'schema-table';
            const sum = document.createElement('summary');
            sum.textContent = tbl.name;
            det.appendChild(sum);
            const ul = document.createElement('ul');
            tbl.columns.forEach((c) => {
                const li = document.createElement('li');
                const type = c.type || '';
                const fk = c.references ? ` <span class="col-fk">→ ${c.references}</span>` : '';
                li.innerHTML = `${c.name} <span class="col-type">${type}</span>${fk}`;
                ul.appendChild(li);
            });
            det.appendChild(ul);
            els.schema.appendChild(det);
        });
    } catch (err) {
        els.schema.innerHTML = `<span class="muted">No se pudo cargar el esquema.</span>`;
    }
}

function setLoading(active, title, sub) {
    els.loading.classList.toggle('hidden', !active);
    els.askBtn.disabled = active;
    if (title) els.loadingTitle.textContent = title;
    if (sub) els.loadingSub.textContent = sub;
}

function showError(message) {
    els.error.textContent = message;
    els.error.classList.remove('hidden');
}

function clearError() {
    els.error.textContent = '';
    els.error.classList.add('hidden');
}

function clearResults() {
    els.results.classList.add('hidden');
    if (chartInstance) {
        chartInstance.destroy();
        chartInstance = null;
    }
    currentResult = null;
}

function isNumeric(value) {
    return typeof value === 'number' && Number.isFinite(value);
}

function formatNumber(n) {
    if (n === null || n === undefined) return '—';
    if (typeof n !== 'number') return n;
    if (Math.abs(n) >= 1_000_000) return (n / 1_000_000).toFixed(2) + 'M';
    if (Math.abs(n) >= 1_000) return (n / 1_000).toFixed(2) + 'K';
    return n.toLocaleString('es-MX', { maximumFractionDigits: 2 });
}

function renderKPIs(result) {
    els.kpiRow.innerHTML = '';
    const cards = [];
    cards.push({ label: 'Filas', value: result.row_count.toLocaleString('es-MX'), accent: true });
    cards.push({ label: 'Columnas', value: result.columns.length });
    cards.push({ label: 'Intentos del agente', value: result.attempts.length });

    const numericCols = result.columns.filter((c) => result.rows.some((r) => isNumeric(r[c])));
    if (numericCols.length && result.rows.length) {
        const firstNumeric = numericCols[0];
        const values = result.rows.map((r) => Number(r[firstNumeric])).filter(Number.isFinite);
        if (values.length) {
            const sum = values.reduce((a, b) => a + b, 0);
            const avg = sum / values.length;
            cards.push({ label: `Σ ${firstNumeric}`, value: formatNumber(sum) });
            cards.push({ label: `μ ${firstNumeric}`, value: formatNumber(avg) });
        }
    }

    cards.forEach((c) => {
        const el = document.createElement('div');
        el.className = 'kpi' + (c.accent ? ' accent' : '');
        el.innerHTML = `<div class="label">${c.label}</div><div class="value">${c.value}</div>`;
        els.kpiRow.appendChild(el);
    });
}

function renderTable(result) {
    els.rowCount.textContent = `${result.row_count.toLocaleString('es-MX')} fila(s)`;
    const thead = document.createElement('thead');
    const headRow = document.createElement('tr');

    const numericByCol = {};
    result.columns.forEach((c) => {
        numericByCol[c] = result.rows.some((r) => isNumeric(r[c]));
    });

    result.columns.forEach((c) => {
        const th = document.createElement('th');
        th.textContent = c;
        if (numericByCol[c]) th.classList.add('numeric');
        headRow.appendChild(th);
    });
    thead.appendChild(headRow);

    const tbody = document.createElement('tbody');
    result.rows.slice(0, 500).forEach((row) => {
        const tr = document.createElement('tr');
        result.columns.forEach((c) => {
            const td = document.createElement('td');
            const v = row[c];
            if (v === null || v === undefined) {
                td.textContent = '—';
                td.classList.add('muted');
            } else if (isNumeric(v)) {
                td.textContent = formatNumber(v);
                td.classList.add('numeric');
            } else {
                td.textContent = String(v);
            }
            tr.appendChild(td);
        });
        tbody.appendChild(tr);
    });

    els.resultTable.innerHTML = '';
    els.resultTable.appendChild(thead);
    els.resultTable.appendChild(tbody);
}

function renderAttempts(attempts) {
    els.attempts.innerHTML = '';
    attempts.forEach((a) => {
        const wrap = document.createElement('div');
        wrap.className = 'attempt';
        const ok = !a.error;
        wrap.innerHTML = `
            <div class="attempt-head">
                <span class="num">Intento #${a.attempt}</span>
                <span class="badge ${ok ? 'ok' : 'fail'}">${ok ? 'ok' : 'error'}</span>
            </div>
            <pre>${escapeHtml(a.sql || '(sin SQL)')}</pre>
            ${a.error ? `<div class="err">${escapeHtml(a.error)}</div>` : ''}
        `;
        els.attempts.appendChild(wrap);
    });
}

function escapeHtml(s) {
    return String(s)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

function pickColors(n) {
    const out = [];
    for (let i = 0; i < n; i++) out.push(PALETTE[i % PALETTE.length]);
    return out;
}

function buildChart(result, chartType) {
    if (chartInstance) {
        chartInstance.destroy();
        chartInstance = null;
    }
    if (chartType === 'table' || !result.rows.length) {
        els.chartCanvas.parentElement.style.display = chartType === 'table' ? 'none' : '';
        return;
    }
    els.chartCanvas.parentElement.style.display = '';

    const hint = result.chart || {};
    const xCol = hint.x_column && result.columns.includes(hint.x_column)
        ? hint.x_column
        : result.columns.find((c) => !result.rows.some((r) => isNumeric(r[c]))) || result.columns[0];
    let yCols = (hint.y_columns || []).filter((c) => result.columns.includes(c) && c !== xCol);
    if (!yCols.length) {
        yCols = result.columns.filter((c) => c !== xCol && result.rows.some((r) => isNumeric(r[c])));
    }
    if (!yCols.length) {
        return;
    }

    const labels = result.rows.map((r) => String(r[xCol] ?? ''));
    const colors = pickColors(yCols.length);

    let cfg;
    const commonOptions = {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
            legend: {
                labels: { color: '#9aa3c4', font: { family: 'Inter', size: 12 } },
            },
            tooltip: {
                backgroundColor: 'rgba(12, 16, 32, 0.95)',
                borderColor: 'rgba(120, 140, 220, 0.3)',
                borderWidth: 1,
                titleColor: '#e6e9f5',
                bodyColor: '#e6e9f5',
                padding: 12,
            },
        },
        scales: {
            x: {
                ticks: { color: '#9aa3c4' },
                grid: { color: 'rgba(120, 140, 220, 0.08)' },
            },
            y: {
                ticks: { color: '#9aa3c4', callback: (v) => formatNumber(v) },
                grid: { color: 'rgba(120, 140, 220, 0.08)' },
            },
        },
    };

    if (chartType === 'pie' || chartType === 'doughnut') {
        const data = result.rows.map((r) => Number(r[yCols[0]]) || 0);
        cfg = {
            type: chartType,
            data: {
                labels,
                datasets: [
                    {
                        data,
                        backgroundColor: pickColors(labels.length),
                        borderColor: 'rgba(6,7,13,0.8)',
                        borderWidth: 2,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: commonOptions.plugins,
            },
        };
    } else if (chartType === 'scatter') {
        const xNumeric = result.rows.every((r) => isNumeric(r[xCol]));
        const datasets = yCols.map((c, i) => ({
            label: c,
            data: result.rows.map((r) => ({
                x: xNumeric ? Number(r[xCol]) : labels[result.rows.indexOf(r)],
                y: Number(r[c]),
            })),
            backgroundColor: colors[i],
            borderColor: colors[i],
        }));
        cfg = { type: 'scatter', data: { datasets }, options: commonOptions };
    } else {
        const datasets = yCols.map((c, i) => ({
            label: c,
            data: result.rows.map((r) => Number(r[c]) || 0),
            backgroundColor: chartType === 'line' ? colors[i] + '33' : colors[i],
            borderColor: colors[i],
            borderWidth: 2,
            tension: 0.35,
            fill: chartType === 'line',
            pointRadius: chartType === 'line' ? 3 : 0,
            pointBackgroundColor: colors[i],
        }));
        cfg = { type: chartType, data: { labels, datasets }, options: commonOptions };
    }

    chartInstance = new Chart(els.chartCanvas, cfg);
}

function renderResult(result) {
    currentResult = result;
    els.results.classList.remove('hidden');
    clearError();

    els.chartTitle.textContent = (result.chart && result.chart.title) || 'Resultado';
    const initialType = result.chart && result.chart.chart_type ? result.chart.chart_type : 'bar';
    els.chartTypeSelect.value = initialType;

    renderKPIs(result);
    renderTable(result);
    renderAttempts(result.attempts);
    els.sqlCode.textContent = result.sql;
    buildChart(result, initialType);
}

async function askAgent() {
    const question = els.question.value.trim();
    if (!question) {
        els.question.focus();
        return;
    }
    clearError();
    clearResults();
    setLoading(true, 'El agente está pensando…', 'Generando SQL desde tu pregunta');

    const minSpin = new Promise((r) => setTimeout(r, 300));
    try {
        const data = await fetchJSON('/api/ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question }),
        });
        await minSpin;
        renderResult(data);
    } catch (err) {
        showError(err.message || String(err));
    } finally {
        setLoading(false);
    }
}

function downloadCSV() {
    if (!currentResult || !currentResult.rows.length) return;
    const cols = currentResult.columns;
    const escape = (v) => {
        if (v === null || v === undefined) return '';
        const s = String(v);
        if (s.includes(',') || s.includes('"') || s.includes('\n')) {
            return '"' + s.replace(/"/g, '""') + '"';
        }
        return s;
    };
    const lines = [cols.join(',')];
    currentResult.rows.forEach((r) => {
        lines.push(cols.map((c) => escape(r[c])).join(','));
    });
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bi-agent-${Date.now()}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

els.askBtn.addEventListener('click', askAgent);
els.clearBtn.addEventListener('click', () => {
    els.question.value = '';
    clearError();
    clearResults();
});
els.question.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        askAgent();
    }
});
els.chartTypeSelect.addEventListener('change', (e) => {
    if (currentResult) buildChart(currentResult, e.target.value);
});
els.copySql.addEventListener('click', async () => {
    if (!currentResult) return;
    try {
        await navigator.clipboard.writeText(currentResult.sql);
        els.copySql.textContent = '¡Copiado!';
        setTimeout(() => (els.copySql.textContent = 'Copiar'), 1200);
    } catch (_) {}
});
els.downloadCsv.addEventListener('click', downloadCSV);

(async function init() {
    await Promise.all([loadHealth(), loadSamples(), loadSchema()]);
    setInterval(loadHealth, 30000);
})();
