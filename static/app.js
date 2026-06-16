let allCustomers = [];
let currentEntries = [];
let editingCustomerId = null;
let editingEntryId = null;

// Navigation
document.querySelectorAll('.sidebar ul li').forEach(li => {
    li.addEventListener('click', () => {
        document.querySelectorAll('.sidebar ul li').forEach(l => l.classList.remove('active'));
        document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));
        li.classList.add('active');
        document.getElementById('section-' + li.dataset.section).classList.add('active');
        if (li.dataset.section === 'overview') loadOverview();
        if (li.dataset.section === 'customers') loadCustomers();
        if (li.dataset.section === 'settings') loadSettings();
    });
});

// API
async function api(method, url, body) {
    const opts = { method, headers: { 'Content-Type': 'application/json' } };
    if (body !== undefined) opts.body = JSON.stringify(body);
    const r = await fetch(url, opts);
    if (!r.ok) {
        const text = await r.text();
        throw new Error(text || r.statusText);
    }
    const ct = r.headers.get('content-type') || '';
    if (ct.includes('application/json')) return r.json();
    return null;
}

// Toast
function toast(msg, isError) {
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.style.background = isError ? '#dc2626' : '#1e293b';
    el.classList.remove('hidden');
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add('hidden'), 3000);
}

// Format helpers
function fmtDate(iso) {
    if (!iso) return '';
    try {
        const d = new Date(iso.includes('T') ? iso : iso + 'T00:00');
        return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
    } catch { return iso; }
}

function fmtTime(iso) {
    if (!iso) return '';
    try {
        const d = new Date(iso.includes('T') ? iso : iso.replace(' ', 'T'));
        return d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
    } catch { return ''; }
}

function fmtMoney(n) {
    return n.toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' €';
}

function fmtHours(h) {
    return h.toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' h';
}

function localNow() {
    const d = new Date();
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// Customer dropdowns
async function refreshCustomers() {
    allCustomers = await api('GET', '/api/customers');
    ['entry-customer', 'filter-customer', 'em-customer'].forEach(id => {
        const sel = document.getElementById(id);
        if (!sel) return;
        const isFilter = id === 'filter-customer';
        const prev = sel.value;
        sel.innerHTML = isFilter
            ? '<option value="">Alle Kunden</option>'
            : '<option value="">Bitte wählen...</option>';
        allCustomers.forEach(c => {
            const opt = document.createElement('option');
            opt.value = c.id;
            opt.textContent = c.company ? `${c.name} (${c.company})` : c.name;
            sel.appendChild(opt);
        });
        if (prev) sel.value = prev;
    });
}

// Live preview
['entry-start', 'entry-end', 'entry-rate'].forEach(id => {
    document.getElementById(id).addEventListener('change', updatePreview);
    document.getElementById(id).addEventListener('input', updatePreview);
});

function updatePreview() {
    const start = document.getElementById('entry-start').value;
    const end = document.getElementById('entry-end').value;
    const rate = parseFloat(document.getElementById('entry-rate').value) || 0;
    const box = document.getElementById('entry-preview');
    if (start && end && rate > 0) {
        const ms = new Date(end) - new Date(start);
        const hours = ms / 3600000;
        if (hours > 0) {
            const amount = hours * rate;
            box.innerHTML = `&#128336; ${fmtHours(hours)} &times; ${fmtMoney(rate)} = <strong>${fmtMoney(amount)}</strong>`;
            box.classList.remove('hidden');
            return;
        }
    }
    box.classList.add('hidden');
}

// Save new entry
async function saveEntry() {
    const customer_id = document.getElementById('entry-customer').value;
    const start_time = document.getElementById('entry-start').value;
    const end_time = document.getElementById('entry-end').value;
    const hourly_rate = document.getElementById('entry-rate').value;
    const description = document.getElementById('entry-desc').value;

    if (!customer_id) { toast('Bitte einen Kunden auswählen.', true); return; }
    if (!start_time || !end_time) { toast('Bitte Start und Ende angeben.', true); return; }
    if (!hourly_rate) { toast('Bitte Stundensatz angeben.', true); return; }
    if (new Date(end_time) <= new Date(start_time)) {
        toast('Ende muss nach dem Start liegen.', true); return;
    }

    try {
        await api('POST', '/api/entries', { customer_id, start_time, end_time, hourly_rate, description });
        toast('Eintrag gespeichert!');
        document.getElementById('entry-desc').value = '';
        document.getElementById('entry-preview').classList.add('hidden');
        const now = localNow();
        document.getElementById('entry-start').value = now;
        document.getElementById('entry-end').value = now;
    } catch (e) { toast('Fehler: ' + e.message, true); }
}

// Overview
async function loadOverview() {
    const cid = document.getElementById('filter-customer').value;
    const from = document.getElementById('filter-from').value;
    const to = document.getElementById('filter-to').value;

    const params = new URLSearchParams();
    if (cid) params.set('customer_id', cid);
    if (from) params.set('from', from);
    if (to) params.set('to', to);

    try {
        currentEntries = await api('GET', '/api/entries?' + params);
    } catch (e) { toast('Fehler beim Laden.', true); return; }

    const tbody = document.getElementById('overview-body');
    tbody.innerHTML = '';

    if (currentEntries.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" class="empty-state">Keine Einträge gefunden.</td></tr>';
        document.getElementById('overview-summary').innerHTML = '';
        return;
    }

    let totalHours = 0, totalAmount = 0;

    currentEntries.forEach(e => {
        totalHours += e.hours || 0;
        totalAmount += e.amount || 0;
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${fmtDate(e.start_time)}</td>
            <td><strong>${esc(e.customer_name)}</strong></td>
            <td>${esc(e.description) || '<span style="color:#94a3b8">—</span>'}</td>
            <td>${fmtTime(e.start_time)}</td>
            <td>${fmtTime(e.end_time)}</td>
            <td>${fmtHours(e.hours || 0)}</td>
            <td>${fmtMoney(e.hourly_rate)}</td>
            <td><strong>${fmtMoney(e.amount || 0)}</strong></td>
            <td>
                <div class="actions">
                    <button class="btn btn-secondary btn-sm" onclick="editEntry(${e.id})">&#9998;</button>
                    <button class="btn btn-danger btn-sm" onclick="deleteEntry(${e.id})">&#10005;</button>
                </div>
            </td>`;
        tbody.appendChild(tr);
    });

    document.getElementById('overview-summary').innerHTML = `
        <div class="sum-item">
            <span class="sum-label">Einträge</span>
            <span class="sum-value">${currentEntries.length}</span>
        </div>
        <div class="sum-item">
            <span class="sum-label">Stunden gesamt</span>
            <span class="sum-value">${fmtHours(totalHours)}</span>
        </div>
        <div class="sum-item">
            <span class="sum-label">Betrag (netto)</span>
            <span class="sum-value green">${fmtMoney(totalAmount)}</span>
        </div>`;
}

// Delete entry
async function deleteEntry(id) {
    if (!confirm('Eintrag wirklich löschen?')) return;
    try {
        await api('DELETE', `/api/entries/${id}`);
        toast('Eintrag gelöscht.');
        loadOverview();
    } catch (e) { toast('Fehler: ' + e.message, true); }
}

// Edit entry
function editEntry(id) {
    const e = currentEntries.find(x => x.id === id);
    if (!e) return;
    editingEntryId = id;
    document.getElementById('em-customer').value = e.customer_id;
    document.getElementById('em-start').value = e.start_time.replace(' ', 'T').slice(0, 16);
    document.getElementById('em-end').value = e.end_time.replace(' ', 'T').slice(0, 16);
    document.getElementById('em-rate').value = e.hourly_rate;
    document.getElementById('em-desc').value = e.description || '';
    document.getElementById('entry-modal').classList.remove('hidden');
}

async function updateEntry() {
    const data = {
        customer_id: document.getElementById('em-customer').value,
        start_time: document.getElementById('em-start').value,
        end_time: document.getElementById('em-end').value,
        hourly_rate: document.getElementById('em-rate').value,
        description: document.getElementById('em-desc').value,
    };
    if (new Date(data.end_time) <= new Date(data.start_time)) {
        toast('Ende muss nach dem Start liegen.', true); return;
    }
    try {
        await api('PUT', `/api/entries/${editingEntryId}`, data);
        closeEntryModal();
        toast('Eintrag aktualisiert.');
        loadOverview();
    } catch (e) { toast('Fehler: ' + e.message, true); }
}

function closeEntryModal() {
    document.getElementById('entry-modal').classList.add('hidden');
    editingEntryId = null;
}

// Invoice export
function exportInvoice() {
    const cid = document.getElementById('filter-customer').value;
    const from = document.getElementById('filter-from').value;
    const to = document.getElementById('filter-to').value;
    if (!cid) { toast('Bitte einen Kunden für die Rechnung auswählen.', true); return; }
    const params = new URLSearchParams();
    if (from) params.set('from', from);
    if (to) params.set('to', to);
    window.open(`/api/invoice/${cid}/pdf?${params}`, '_blank');
}

// Customers
async function loadCustomers() {
    await refreshCustomers();
    const tbody = document.getElementById('customers-body');
    tbody.innerHTML = '';
    if (allCustomers.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-state">Noch keine Kunden angelegt.</td></tr>';
        return;
    }
    allCustomers.forEach(c => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td><strong>${esc(c.name)}</strong></td>
            <td>${esc(c.company) || '<span style="color:#94a3b8">—</span>'}</td>
            <td>${esc(c.email) || '<span style="color:#94a3b8">—</span>'}</td>
            <td>${esc(c.phone) || '<span style="color:#94a3b8">—</span>'}</td>
            <td>
                <div class="actions">
                    <button class="btn btn-secondary btn-sm" onclick="showCustomerModal(${c.id})">&#9998; Bearbeiten</button>
                    <button class="btn btn-danger btn-sm" onclick="deleteCustomer(${c.id})">&#10005;</button>
                </div>
            </td>`;
        tbody.appendChild(tr);
    });
}

function showCustomerModal(id) {
    editingCustomerId = id || null;
    document.getElementById('cm-title').textContent = id ? 'Kunde bearbeiten' : 'Neuer Kunde';
    if (id) {
        const c = allCustomers.find(x => x.id === id);
        if (c) {
            document.getElementById('cm-name').value = c.name;
            document.getElementById('cm-company').value = c.company || '';
            document.getElementById('cm-email').value = c.email || '';
            document.getElementById('cm-phone').value = c.phone || '';
            document.getElementById('cm-address').value = c.address || '';
        }
    } else {
        ['cm-name', 'cm-company', 'cm-email', 'cm-phone', 'cm-address'].forEach(id => {
            document.getElementById(id).value = '';
        });
    }
    document.getElementById('customer-modal').classList.remove('hidden');
}

function closeCustomerModal() {
    document.getElementById('customer-modal').classList.add('hidden');
    editingCustomerId = null;
}

async function saveCustomer() {
    const data = {
        name: document.getElementById('cm-name').value.trim(),
        company: document.getElementById('cm-company').value.trim(),
        email: document.getElementById('cm-email').value.trim(),
        phone: document.getElementById('cm-phone').value.trim(),
        address: document.getElementById('cm-address').value.trim(),
    };
    if (!data.name) { toast('Name ist ein Pflichtfeld.', true); return; }
    try {
        if (editingCustomerId) {
            await api('PUT', `/api/customers/${editingCustomerId}`, data);
            toast('Kunde aktualisiert.');
        } else {
            await api('POST', '/api/customers', data);
            toast('Kunde angelegt.');
        }
        closeCustomerModal();
        loadCustomers();
    } catch (e) { toast('Fehler: ' + e.message, true); }
}

async function deleteCustomer(id) {
    if (!confirm('Kunden und alle Zeiteinträge wirklich löschen?')) return;
    try {
        await api('DELETE', `/api/customers/${id}`);
        toast('Kunde gelöscht.');
        loadCustomers();
    } catch (e) { toast('Fehler: ' + e.message, true); }
}

// Settings
async function loadSettings() {
    const s = await api('GET', '/api/settings');
    ['company_name', 'company_email', 'company_phone', 'company_iban',
     'company_address', 'default_hourly_rate', 'tax_rate', 'payment_days'].forEach(k => {
        const el = document.getElementById('s-' + k);
        if (el) el.value = s[k] || '';
    });
    const rateInput = document.getElementById('entry-rate');
    if (!rateInput.value && s.default_hourly_rate) {
        rateInput.value = s.default_hourly_rate;
    }
}

async function saveSettings() {
    const data = {};
    ['company_name', 'company_email', 'company_phone', 'company_iban',
     'company_address', 'default_hourly_rate', 'tax_rate', 'payment_days'].forEach(k => {
        const el = document.getElementById('s-' + k);
        if (el) data[k] = el.value;
    });
    await api('POST', '/api/settings', data);
    toast('Einstellungen gespeichert!');
}

// XSS protection
function esc(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

// Close modals on overlay click
document.getElementById('customer-modal').addEventListener('click', e => {
    if (e.target === e.currentTarget) closeCustomerModal();
});
document.getElementById('entry-modal').addEventListener('click', e => {
    if (e.target === e.currentTarget) closeEntryModal();
});

// Init
async function init() {
    const now = localNow();
    document.getElementById('entry-start').value = now;
    document.getElementById('entry-end').value = now;
    await refreshCustomers();
    await loadSettings();
}

init();
