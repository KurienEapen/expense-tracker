// Statement import: choose an account and a file, look, add, take back. The file stays in the
// browser between looking and adding, and the server reads it again both times.
let importFile = null;
let importData = null;
let importRun = 0;  // a slow answer about an earlier choice is dropped

const IMPORT_GROUPS = [
  { id: 'check', title: 'Check these', open: true, hint: 'These are not added unless you tick them.', has: r => r.status === 'new' && !r.ticked },
  { id: 'new', title: 'New', open: true, has: r => r.status === 'new' && r.ticked },
  { id: 'unreadable', title: 'Cannot be read', open: true, has: r => r.status === 'unreadable' },
  { id: 'recorded', title: 'Already recorded', has: r => r.status === 'recorded' },
  { id: 'left_out', title: 'Left out', has: r => r.status === 'left_out' }
];
const IMPORT_PILLS = {
  check: ['Check', 'status-pending'], new: ['New', 'status-cleared'], unreadable: ['Cannot read', 'status-pending'],
  recorded: ['Recorded', ''], left_out: ['Left out', '']
};

const importEl = id => document.getElementById(id);
const entries = n => `${n} ${n === 1 ? 'entry' : 'entries'}`;
const importDay = iso => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });

// The three steps share the panel: 1 choose, 2 check, 3 added
function showImportStep(step) {
  importEl('importStep').textContent = `Step ${step} of 3`;
  ['importChoose', 'importPreview', 'importDone'].forEach((id, i) => { importEl(id).hidden = i !== step - 1; });
}

async function loadImportAccounts() {
  const select = importEl('importAccount');
  const chosen = select.value;
  try {
    const accounts = await getJson('/statement/accounts', loadImportAccounts);
    select.innerHTML = '<option value="">Choose an account</option>' + accounts.map(a =>
      `<option value="${escapeHtml(a.value)}">${escapeHtml(a.label)}</option>`).join('');
    select.value = accounts.some(a => a.value === chosen) ? chosen : '';
    importEl('importAccountError').textContent = accounts.length ? '' :
      'There are no accounts yet. One appears after its first bank message arrives.';
  } catch (err) {
    importEl('importAccountError').textContent = 'The accounts could not be loaded.';
  }
}

// `unknown` is what to say when no clear answer came back
async function sendStatement(path, unknown, extra = {}) {
  const form = new FormData();
  form.append('account', importEl('importAccount').value);
  form.append('file', importFile);
  Object.entries(extra).forEach(([key, value]) => form.append(key, value));
  let res;
  try {
    res = await fetch('/api/v1/statement/' + path, { method: 'POST', body: form });
  } catch (err) {
    throw new Error(`Passbook did not answer. ${unknown}`);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Something went wrong. ${unknown}`);
  return data;
}

function chooseStatement(file) {
  if (!file) return;
  importFile = file;
  importEl('statementFileInput').value = '';  // so that choosing the same file again counts
  importEl('importFileName').textContent = file.name;
  checkStatement();
}

async function checkStatement() {
  const run = ++importRun;
  const account = importEl('importAccount').value;
  importEl('importFileError').textContent = '';
  importEl('importAccountError').textContent = importFile && !account ? 'Choose the account this statement is for' : '';
  importEl('uploadStatus').textContent = '';
  if (!importFile) return;
  if (!account) {
    importEl('importAccount').focus();
    return;
  }
  importEl('uploadStatus').textContent = `Reading ${importFile.name}…`;
  try {
    const data = await sendStatement('preview', 'Nothing was added. Check that Passbook is running, then choose the file again.');
    if (run !== importRun) return;
    importData = data;
    renderImportPreview();
  } catch (err) {
    if (run === importRun) importEl('importFileError').textContent = err.message;
  } finally {
    if (run === importRun) importEl('uploadStatus').textContent = '';
  }
}

function importRowHtml(row, group) {
  const [word, look] = IMPORT_PILLS[group];
  const credit = row.direction === 'credit';
  // The bank's own words help where a row needs a decision, unless the name already says the same
  const bankText = ['check', 'unreadable'].includes(group) && row.bank_text.toLowerCase() !== row.name.toLowerCase() ? row.bank_text : '';
  const main = `
    <span class="other-main">
      <span>${escapeHtml(row.name)}</span>
      <small>${row.date ? importDay(row.date) : `Line ${row.line}`} <span class="status-pill ${look}">${word}</span></small>
      ${row.note ? `<small>${escapeHtml(row.note)}</small>` : ''}
      ${bankText ? `<small>Bank text: ${escapeHtml(bankText)}</small>` : ''}
    </span>
    ${row.amount_inr === null ? '' : `<span class="other-amount ${credit ? 'credit' : ''}">${credit ? '+' : ''}${money(row.amount_inr)}
      <small>${credit ? 'Received' : row.direction ? 'Paid' : ''}</small></span>`}`;
  return row.status === 'new'
    ? `<label class="other-row"><input type="checkbox" value="${escapeHtml(row.key)}" ${row.ticked ? 'checked' : ''} onchange="countImportTicks()">${main}</label>`
    : `<div class="other-row">${main}</div>`;
}

function renderImportPreview() {
  const { counts, rows, unsure, other_lines, account, total } = importData;
  const summary = [
    `${counts.new} new${unsure ? ` (${unsure} to check)` : ''}`,
    `${counts.recorded} already recorded`,
    counts.left_out ? `${counts.left_out} left out` : '',
    counts.unreadable ? `${counts.unreadable} cannot be read` : ''
  ].filter(Boolean).map(part => `<span class="nowrap">${part}</span>`).join(' · ');
  const groups = IMPORT_GROUPS.map(group => ({ ...group, rows: rows.filter(group.has) })).filter(g => g.rows.length);
  importEl('importPreview').innerHTML = `
    <div>
      <p class="import-summary" id="importSummary" tabindex="-1">${summary}</p>
      <p class="muted">${total} ${total === 1 ? 'row' : 'rows'} in ${escapeHtml(importFile.name)} for ${escapeHtml(account)}.${other_lines ? `
        ${other_lines} other ${other_lines === 1 ? 'line has' : 'lines have'} no date or amount, such as notes under the table.` : ''}</p>
      <button type="button" class="link" onclick="restartImport()">Choose another file or account</button>
    </div>
    ${groups.map(g => `
      <details class="import-group" id="import-${g.id}" ${g.open ? 'open' : ''}>
        <summary>${g.title} <span class="muted">${g.rows.length}</span></summary>
        ${g.hint ? `<p class="muted">${g.hint}</p>` : ''}
        ${g.id === 'new' && g.rows.length > 1 ? `<label class="other-row"><input type="checkbox" id="importAll" checked onchange="tickAllImports(this.checked)"><span class="other-main strong">All new entries</span></label>` : ''}
        <div class="import-rows">${g.rows.map(r => importRowHtml(r, g.id)).join('')}</div>
      </details>`).join('')}
    ${counts.new ? `
      <div class="merge-bar import-bar">
        <span><span id="importCount" role="status"></span> <span class="form-error" id="importAddError" role="alert"></span></span>
        <button type="button" class="btn btn-primary" id="importAdd" onclick="addImport()"></button>
      </div>` : `<p class="empty">Nothing to add from this file.</p>`}`;
  showImportStep(2);
  if (counts.new) countImportTicks();
  window.scrollTo(0, 0);
  importEl('importSummary').focus({ preventScroll: true });
}

const importBoxes = where => [...document.querySelectorAll(`${where} .import-rows input`)];

function countImportTicks() {
  const boxes = importBoxes('#importPreview');
  const ticked = boxes.filter(b => b.checked).length;
  importEl('importCount').textContent = `${ticked} of ${boxes.length} ticked`;
  importEl('importAdd').textContent = ticked ? `Add ${entries(ticked)}` : 'Add entries';
  importEl('importAddError').textContent = '';
  const all = importEl('importAll');
  if (all) {
    const fresh = importBoxes('#import-new');
    all.checked = fresh.every(b => b.checked);
    all.indeterminate = !all.checked && fresh.some(b => b.checked);
  }
}

function tickAllImports(on) {
  importBoxes('#import-new').forEach(b => { b.checked = on; });
  countImportTicks();
}

async function addImport() {
  const button = importEl('importAdd');
  const keys = importBoxes('#importPreview').filter(b => b.checked).map(b => b.value);
  if (!keys.length) {
    importEl('importAddError').textContent = 'Tick at least one entry to add.';
    return;
  }
  button.disabled = true;
  button.setAttribute('aria-busy', 'true');
  button.textContent = 'Adding…';
  try {
    const done = await sendStatement('import',
      'Some entries may have been added. Choose the file again: the ones that were added show as already recorded.',
      { rows: JSON.stringify(keys) });
    if (done.import_id) localStorage.setItem('passbook_last_import', JSON.stringify(done));
    showImported(done);
  } catch (err) {
    countImportTicks();
    importEl('importAddError').textContent = err.message;
  } finally {
    button.disabled = false;
    button.removeAttribute('aria-busy');
  }
}

function showImported(done) {
  importFile = importData = null;
  importEl('importDone').innerHTML = `
    <div>
      <p class="import-summary" id="importResult" tabindex="-1">${done.added ? `Added ${entries(done.added)} to ${escapeHtml(done.account)}`
        : 'Nothing was added: these entries are already recorded'}</p>
      ${done.finished ? '' : `<p class="form-error">They are saved, but finding own transfers and new names among them stopped halfway. Check their types in Transactions.</p>`}
      ${done.needs_review ? `<p class="muted">${done.needs_review} of them ${done.needs_review === 1 ? 'needs' : 'need'} a category from you.</p>` : ''}
    </div>
    <div class="review-actions">
      ${done.needs_review ? `<a class="btn btn-primary" href="#review">Open Review</a>` : ''}
      <button type="button" class="btn btn-secondary" onclick="restartImport()">Import another statement</button>
      ${done.import_id ? `<button type="button" class="btn btn-secondary" onclick="undoImport(${Number(done.import_id)}, this)">Undo this import</button>` : ''}
    </div>
    <p class="form-error" role="alert"></p>`;
  finishImportStep();
}

function finishImportStep() {
  showImportStep(3);
  window.scrollTo(0, 0);
  importEl('importResult').focus({ preventScroll: true });
  refreshAfterSplit();
  loadUnreviewedQueue();
  loadAccountOptions();
}

async function undoImport(id, button) {
  const error = button.closest('#importDone, #importLast').querySelector('.form-error');
  button.disabled = true;
  button.setAttribute('aria-busy', 'true');
  error.textContent = '';
  try {
    const { removed, kept } = await api(`/statement/imports/${id}/undo`, undefined, 'POST');
    localStorage.removeItem('passbook_last_import');
    importEl('importDone').innerHTML = `
      <p class="import-summary" id="importResult" tabindex="-1">Removed ${entries(removed)}${kept.length ? `, kept ${kept.length}` : ''}</p>
      ${kept.map(k => `<div class="list-row"><span>${escapeHtml(k.name)}, ${importDay(k.date)}: ${escapeHtml(k.reason)}</span><span class="nowrap">${money(k.amount_inr)}</span></div>`).join('')}
      <div class="review-actions"><button type="button" class="btn btn-secondary" onclick="restartImport()">Import a statement</button></div>`;
    finishImportStep();
  } catch (err) {
    error.textContent = err.message;
  } finally {
    button.disabled = false;
    button.removeAttribute('aria-busy');
  }
}

// Undo stays within reach after the page is closed
function showLastImport() {
  let last = null;
  try { last = JSON.parse(localStorage.getItem('passbook_last_import')); } catch (err) { /* nothing kept */ }
  importEl('importLast').hidden = !last;
  importEl('importLast').innerHTML = last ? `
    <div class="list-row"><span class="muted">Last import: ${entries(Number(last.added))} to ${escapeHtml(last.account)}</span>
      <button type="button" class="link" onclick="undoImport(${Number(last.import_id)}, this)">Undo</button></div>
    <p class="form-error" role="alert"></p>` : '';
}

function restartImport() {
  importRun++;
  importFile = importData = null;
  importEl('importFileName').textContent = 'Choose a CSV file';
  importEl('importFileError').textContent = importEl('uploadStatus').textContent = '';
  showLastImport();
  showImportStep(1);
  window.scrollTo(0, 0);
  importEl('importAccount').focus({ preventScroll: true });
}

document.addEventListener('DOMContentLoaded', () => {
  const dropzone = importEl('fileDropzone');
  ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(name => dropzone.addEventListener(name, event => {
    event.preventDefault();
    dropzone.classList.toggle('dragging', name === 'dragenter' || name === 'dragover');
  }));
  dropzone.addEventListener('drop', event => chooseStatement(event.dataTransfer.files[0]));
  showLastImport();
  showImportStep(1);
});
