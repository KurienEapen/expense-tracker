// Who owes whom: the Owed page, and the windows for splitting and settling.
let peopleData = { people: [], unassigned_bills: [] };

const ENTRY_LABELS = { share: 'Their share', friend_paid: 'Paid for you', opening: 'Carried over', payment: 'Bank payment', cash: 'Cash', settle: 'Settled the rest' };

const owedFormat = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });

function money(amount) {
  return owedFormat.format(amount || 0);
}

async function api(path, body, method) {
  const res = await fetch('/api/v1' + path, body === undefined && !method ? undefined : {
    method: method || 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  }).catch(() => {
    refreshIfChanged(); // puts the bar up now, not at the next check
    throw new Error("Can't reach Passbook. Please try again.");
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not save');
  return data;
}

function refreshAfterSplit() {
  loadSummaryStats();
  loadRecentTransactions();
  loadFullTransactions();
  if (document.getElementById('sectionReview').style.display !== 'none') loadUnreviewedQueue();
  if (document.getElementById('sectionPeople').style.display !== 'none') loadPeople();
}

function balanceText(person) {
  if (person.balance_inr > 0) return `owes you ${money(person.balance_inr)}`;
  if (person.balance_inr < 0) return `you owe ${money(-person.balance_inr)}`;
  return 'settled';
}

async function loadPeople() {
  loadWaiting();
  const box = document.getElementById('peopleList');
  try {
    peopleData = await getJson('/people', loadPeople);
  } catch (e) {
    return; // the bar says so, and older balances stay
  }
  document.getElementById('peopleTotals').innerHTML =
    `<span>Owed to you <strong>${money(peopleData.owed_to_me_inr)}</strong></span><span>You owe <strong>${money(peopleData.i_owe_inr)}</strong></span>`;

  const unnamed = peopleData.unassigned_bills.map(b => `
    <div class="list-row">
      <span>${escapeHtml(b.merchant)} <span class="muted">${b.date}</span></span>
      <span>${money(b.unassigned_inr)} <button type="button" class="chip" onclick="openSplitDialog(${b.txn_id})">Add names</button></span>
    </div>`).join('');

  const people = peopleData.people.map(p => `
    <details class="review-row" data-person="${p.id}">
      <summary><span>${escapeHtml(p.name)}</span><span>${balanceText(p)}</span></summary>
      <div class="person-body">
        ${p.aliases.length ? `<div class="muted">Also seen as ${escapeHtml(p.aliases.join(', '))}</div>` : ''}
        <div class="review-actions">
          <button type="button" class="chip" onclick="openPaymentDialog(${p.id})">Record a payment</button>
          ${p.balance_inr ? `<button type="button" class="chip" onclick="settleRest(${p.id})">${p.balance_inr > 0 ? 'Write off the rest' : 'Clear what I owe'}</button>` : ''}
          <button type="button" class="chip" onclick="openNameDialog(${p.id})">Edit name</button>
          <button type="button" class="chip" onclick="openMergeDialog(${p.id})">Merge with…</button>
        </div>
        ${p.entries.map(e => `
          <div class="list-row">
            <span>${e.date} · ${ENTRY_LABELS[e.kind] || e.kind}${e.note ? ` <span class="muted">${escapeHtml(e.note)}</span>` : ''}</span>
            <span>${e.amount_inr > 0 ? '+' : '−'}${money(Math.abs(e.amount_inr))} <button type="button" class="chip" aria-label="Undo this entry" onclick="undoEntry(${e.id})">Undo</button></span>
          </div>`).join('')}
      </div>
    </details>`).join('');

  box.innerHTML =
    (unnamed ? `<h3 class="panel-subtitle">No name yet</h3>${unnamed}` : '') +
    (people || (unnamed ? '' : '<div class="empty" data-loader="loadPeople">Nobody owes anything. Split a payment from Transactions, or add a bill a friend paid.</div>'));
}

function openPeopleDialog(title, html) {
  document.getElementById('peopleDialogTitle').textContent = title;
  document.getElementById('peopleDialogBody').innerHTML = html;
  dressSelects(document.getElementById('peopleDialogBody'));
  document.getElementById('peopleDialog').style.display = 'flex';
}

function closePeopleDialog() {
  document.getElementById('peopleDialog').style.display = 'none';
}

async function saveAnd(action) {
  const error = document.getElementById('peopleDialogError');
  try {
    await action();
    closePeopleDialog();
    refreshAfterSplit();
  } catch (e) {
    if (error) error.textContent = e.message;
    else showToast(e.message, 'danger');
  }
}

async function undoEntry(entryId) {
  try {
    await api(`/people/entries/${entryId}`, undefined, 'DELETE');
    refreshAfterSplit();
  } catch (e) {
    showToast(e.message, 'danger');
  }
}

// ----- names -----
async function knownPeople() {
  peopleData = await api('/people');
  return `<datalist id="peopleNames">${peopleData.people.map(p => `<option value="${escapeHtml(p.name)}">`).join('')}</datalist>`;
}

// A shared first name is only offered; the user ticks it to say it is the same person
async function checkName(input) {
  const row = input.closest('.split-person');
  const hint = row.querySelector('.alias-hint');
  hint.innerHTML = '';
  if (!input.value.trim()) return;
  const match = await api(`/people/match?name=${encodeURIComponent(input.value)}`);
  if (match.person_id && !match.confirmed) {
    hint.innerHTML = `<label class="edit-check"><input type="checkbox" class="same-as" value="${match.person_id}"> Same person as ${escapeHtml(match.name)}?</label>`;
  }
}

// ----- splitting a bill -----
function personRow(name = '', amount = '') {
  return `<div class="split-person">
    <div class="split-line">
      <input class="input-control" list="peopleNames" aria-label="Name" placeholder="Name" value="${escapeHtml(name)}" onchange="checkName(this)">
      <input class="input-control split-amount" type="number" min="0" step="0.01" aria-label="Their share in rupees" placeholder="₹" value="${amount}">
      <button type="button" class="chip" aria-label="Remove this person" onclick="this.closest('.split-person').remove(); splitSummary()">✕</button>
    </div>
    <div class="alias-hint"></div>
  </div>`;
}

let splitBill = null;

async function openSplitDialog(txnId) {
  try {
    const names = await knownPeople();
    splitBill = await api(`/splits/${txnId}`);
    const mine = splitBill.my_share_inr ?? '';
    openPeopleDialog(`Split ${money(splitBill.amount_inr)} · ${splitBill.merchant}`, `${names}
      <label for="splitMine">Your share (₹)</label>
      <input id="splitMine" class="input-control" type="number" min="0" step="0.01" value="${mine}" oninput="splitSummary()">
      <div id="splitPeople" oninput="splitSummary()">${splitBill.people.map(p => personRow(p.name, p.amount_inr)).join('')}</div>
      <div class="review-actions">
        <button type="button" class="chip" onclick="document.getElementById('splitPeople').insertAdjacentHTML('beforeend', personRow())">Add person</button>
        <button type="button" class="chip" onclick="divideEqually()">Divide equally</button>
      </div>
      <div id="splitSummary" class="muted" aria-live="polite"></div>
      <div id="peopleDialogError" class="form-error" role="alert"></div>
      <div class="dialog-actions">
        <button type="button" class="btn btn-secondary" onclick="saveAnd(() => api('/splits/${txnId}/just-me', {}))">Just me</button>
        <button type="button" class="btn btn-primary" onclick="saveSplit(${txnId})">Save split</button>
      </div>`);
    splitSummary();
  } catch (e) {
    showToast(e.message, 'danger');
  }
}

function divideEqually() {
  const rows = [...document.querySelectorAll('#splitPeople .split-amount')];
  if (!rows.length) return;
  const paise = Math.round(splitBill.amount_inr * 100);
  const each = Math.floor(paise / (rows.length + 1));
  rows.forEach(input => { input.value = (each / 100).toFixed(2); });
  // The odd paise stay with you
  document.getElementById('splitMine').value = ((paise - each * rows.length) / 100).toFixed(2);
  splitSummary();
}

function splitSummary() {
  const mine = parseFloat(document.getElementById('splitMine').value) || 0;
  const named = [...document.querySelectorAll('#splitPeople .split-amount')].reduce((sum, i) => sum + (parseFloat(i.value) || 0), 0);
  const left = splitBill.amount_inr - mine - named;
  document.getElementById('splitSummary').textContent = left < -0.05
    ? `${money(-left)} more than the bill`
    : left > 0.05 ? `${money(left)} owed to you with no name yet` : 'The whole bill is covered';
}

function saveSplit(txnId) {
  const mine = document.getElementById('splitMine').value;
  if (mine === '') {
    document.getElementById('peopleDialogError').textContent = 'Enter your share';
    return;
  }
  const people = [...document.querySelectorAll('#splitPeople .split-person')].map(row => ({
    person_id: Number(row.querySelector('.same-as:checked')?.value) || null,
    name: row.querySelector('input[list]').value.trim(),
    amount_inr: parseFloat(row.querySelector('.split-amount').value) || 0
  })).filter(p => p.name || p.amount_inr);
  saveAnd(() => api(`/splits/${txnId}`, { my_share_inr: parseFloat(mine), people }));
}

// ----- a friend paid -----
async function openFriendPaidDialog() {
  const names = await knownPeople();
  const categories = ['Food & Dining', 'Grocery', 'Shopping & E-Commerce', 'Travel & Commute', 'Entertainment & Subscriptions', 'Other'];
  openPeopleDialog('A friend paid', `${names}
    <div class="split-person">
      <label for="paidBy">Who paid</label>
      <input id="paidBy" class="input-control" list="peopleNames" onchange="checkName(this)">
      <div class="alias-hint"></div>
    </div>
    <label for="paidShare">Your share (₹)</label>
    <input id="paidShare" class="input-control" type="number" min="0" step="0.01">
    <label for="paidTitle">What for</label>
    <input id="paidTitle" class="input-control" placeholder="Lunch">
    <label for="paidCategory">Category</label>
    <select id="paidCategory" class="input-control">${categories.map(c => `<option>${escapeHtml(c)}</option>`).join('')}</select>
    <label for="paidDay">Date</label>
    <input id="paidDay" class="input-control" type="date" value="${istToday()}">
    <label for="paidTime">Time (optional)</label>
    <input id="paidTime" class="input-control" type="time">
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-primary" onclick="saveFriendPaid()">Save</button>
    </div>`);
}

function saveFriendPaid() {
  const value = id => document.getElementById(id).value.trim();
  saveAnd(() => api('/splits/friend-paid', {
    person_id: Number(document.querySelector('.same-as:checked')?.value) || null,
    name: value('paidBy'),
    my_share_inr: parseFloat(value('paidShare')) || 0,
    title: value('paidTitle') || 'Paid by a friend',
    category: value('paidCategory'),
    day: value('paidDay') || null,
    at: value('paidTime') || null
  }));
}

// ----- what was already owed -----
async function openOpeningDialog() {
  const names = await knownPeople();
  openPeopleDialog('Opening balance', `${names}
    <div class="split-person">
      <label for="openName">Name</label>
      <input id="openName" class="input-control" list="peopleNames" onchange="checkName(this)">
      <div class="alias-hint"></div>
    </div>
    <label for="openWay">Who owes</label>
    <select id="openWay" class="input-control"><option value="1">They owe you</option><option value="">You owe them</option></select>
    <label for="openAmount">Amount (₹)</label>
    <input id="openAmount" class="input-control" type="number" min="0" step="0.01">
    <label for="openNote">Where this is from</label>
    <input id="openNote" class="input-control" placeholder="Splitwise, GPay…">
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-primary" onclick="saveOpening()">Save</button>
    </div>`);
}

function saveOpening() {
  const value = id => document.getElementById(id).value.trim();
  saveAnd(() => api('/people/opening', {
    person_id: Number(document.querySelector('.same-as:checked')?.value) || null,
    name: value('openName'),
    amount_inr: parseFloat(value('openAmount')) || 0,
    they_owe_me: value('openWay') === '1',
    note: value('openNote')
  }));
}

// ----- settling -----
async function openPaymentDialog(personId) {
  const person = peopleData.people.find(p => p.id === personId);
  const owesMe = person.balance_inr >= 0;
  const recent = await api('/transactions?limit=200');
  const used = new Set(peopleData.people.flatMap(p => p.entries.filter(e => e.kind === 'payment').map(e => e.txn_id)));
  const first = (person.name.split(' ')[0] || '').toLowerCase();
  const choices = recent
    .filter(t => t.transaction_type === (owesMe ? 'credit' : 'debit') && !used.has(t.id))
    // Older repayments are already inside this person's opening balance
    .filter(t => !(t.category === 'Repayments' && person.entries.some(e => e.kind === 'opening' && t.transacted_at_utc.slice(0, 10) <= e.date)))
    // Entries under their name come first
    .sort((a, b) => Number((b.counterparty || '').toLowerCase().includes(first)) - Number((a.counterparty || '').toLowerCase().includes(first)))
    .slice(0, 8);
  openPeopleDialog(`${person.name} ${balanceText(person)}`, `
    <div class="muted">${owesMe ? 'Money received' : 'Money you sent'} by bank or UPI:</div>
    ${choices.map(t => `<div class="list-row">
        <span>${escapeHtml(t.counterparty || t.merchant_clean || 'Unnamed')} <span class="muted">${new Date(t.transacted_at_utc).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span></span>
        <span>${money(t.amount_inr)} <button type="button" class="chip" onclick="saveAnd(() => api('/people/${personId}/payment', { txn_id: ${t.id} }))">This one</button></span>
      </div>`).join('') || '<div class="empty">No matching bank entries.</div>'}
    <label for="cashAmount">Or in cash (₹)</label>
    <input id="cashAmount" class="input-control" type="number" min="0" step="0.01" value="${Math.abs(person.balance_inr) || ''}">
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-primary" onclick="saveAnd(() => api('/people/${personId}/payment', { amount_inr: parseFloat(document.getElementById('cashAmount').value) || 0, received: ${owesMe} }))">Record cash</button>
    </div>`);
}

function settleRest(personId) {
  const person = peopleData.people.find(p => p.id === personId);
  const owed = person.balance_inr;
  openPeopleDialog(owed > 0 ? 'Write off the rest?' : 'Clear what you owe?', `
    <p>${owed > 0
      ? `${money(owed)} from ${escapeHtml(person.name)} will be counted as your own spending.`
      : `The ${money(-owed)} you owe ${escapeHtml(person.name)} will be dropped without a payment.`} You can undo this.</p>
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-secondary" onclick="closePeopleDialog()">Cancel</button>
      <button type="button" class="btn btn-primary" onclick="saveAnd(() => api('/people/${personId}/settle-rest', {}))">Confirm</button>
    </div>`);
}








// ----- accounts that collect a shared payment -----
let potsData = { pots: [], accounts: [] };
async function loadPots() {
  try {
    potsData = await getJson('/pot-accounts', loadPots);
  } catch (e) {
    return;
  }
  document.getElementById('potList').innerHTML = potsData.pots.map(potHtml).join('')
    || '<div class="empty" data-loader="loadPots">None yet. Add one if you put money aside, or several people pay into one account.</div>';
}

const potName = p => `${p.issuer} ··${p.card_last4}`;
const potDay = iso => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });
const potMonth = iso => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-IN', { timeZone: 'UTC', month: 'long', year: 'numeric' });

const payoutHtml = t => `<div class="list-row payout-row"><div>${escapeHtml(t.name)}<div class="muted">${potDay(t.date)} · ${escapeHtml(t.category)}</div></div>${noteHtml(t)}<span class="payout-amount">${money(t.amount_inr)}</span></div>`;

// Two shapes: several people paying in, or money put by
const potIcon = aside => `<span class="trip-banner-icon" aria-hidden="true"><svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24">${aside
  ? '<path d="M4 7h16v13H4zM3 4h18v3H3zM12 11v5M9.5 13.5L12 16l2.5-2.5"/>'
  : '<path d="M9 11a4 4 0 100-8 4 4 0 000 8M2 21v-1a6 6 0 016-6h2a6 6 0 016 6v1M16 3.5a4 4 0 010 7M18 14.5a6 6 0 014 5.5v1"/>'}</svg></span>`;

// A row that opens, like the ones in Auto-filing
const potFold = (label, count, inside) => `<details class="pot-fold"><summary><span>${label}</span>${count ? `<span class="rule-count muted">${count}</span>` : ''}</summary>
        <div class="pot-fold-body">${inside}</div></details>`;

// A shared account: what the bank says is in it, what went in and out, and who paid
function sharedHtml(p, figure) {
  const b = p.balance;
  const months = list => list.map(m => new Date(`${m}-01T00:00:00Z`).toLocaleDateString('en-IN', { timeZone: 'UTC', month: 'short', year: 'numeric' })).join(', ');
  const since = p.ledger_from ? `Paid in and out are since ${potMonth(p.ledger_from)}.` : '';
  const source = !b ? 'The bank has not sent a balance for this account yet.'
    : b.entries_since ? `From the bank's balance on ${potDay(b.on)} and the entries since.` : `The bank's balance on ${potDay(b.on)}.`;
  const missing = b && b.may_be_less ? ' No payment out seen since then, so there may be less in it now.' : '';
  return `<dl class="pot-figures">
        ${b ? figure('In the account', b.amount_inr) : ''}${figure('Paid in', p.in_inr)}${figure('Paid out', p.out_inr)}
      </dl>
      <p class="muted">${source}${missing} ${since}</p>
      ${p.next_payment ? `<p>Next loan payment: ${money(p.next_payment.amount_inr)}, due ${potDay(p.next_payment.on)}</p>` : ''}
      ${p.people.length ? potFold('Who paid in', p.people.length, p.people.map(x => `<div class="list-row"><div>${escapeHtml(x.name)}<div class="muted">${months(x.months)}</div></div><span class="payout-amount">${money(x.amount_inr)}</span></div>`).join('')) : ''}`;
}

// What it is, its figures, and the rare controls folded away
function potHtml(p) {
  const aside = p.kind === 'set_aside';
  const name = escapeHtml(potName(p));
  const tracked = aside && p.expected_inr !== null;
  const figure = (label, amount) => `<div><dt>${label}</dt><dd>${money(amount)}</dd></div>`;
  const before = Math.max(0, p.earlier_inr); // what was in it before the ledger began
  const note = !tracked ? `Counts only from ${p.ledger_from ? potMonth(p.ledger_from) : 'the first entry'}. Add the balance to include what was already in it.`
    : before ? `${money(before)} before ${p.ledger_from ? potMonth(p.ledger_from) : 'the first entry'} + ${money(p.in_inr)} since` : '';
  const payouts = p.payouts.length ? potFold('What it was used for', p.payouts.length, p.payouts.map(payoutHtml).join('')) : '';
  return `
    <section class="panel pot-card" aria-label="${name}">
      <div class="panel-header">
        ${potIcon(aside)}
        <div class="pot-name"><h3>${name}</h3>
          <p class="muted">${aside ? `Set aside, ${money(p.monthly_inr)} a month` : `Shared payment, your share counts as ${escapeHtml(p.category)}`}</p></div>
        ${aside ? `<button type="button" class="chip" aria-label="${tracked ? 'Update' : 'Add'} balance for ${name}" onclick="openBalanceDialog(${p.id})">${tracked ? 'Update' : 'Add'} balance</button>` : ''}
      </div>
      ${aside ? `<dl class="pot-figures">
        ${figure('Left', p.left_inr)}${figure('Set aside', p.in_inr + before)}
        ${p.earlier_inr < 0 ? figure('Missing from entries', -p.earlier_inr) : ''}${figure('Used', p.used_inr)}
        ${p.to_put_back_inr ? figure('Still to put back', p.to_put_back_inr) : ''}
        ${tracked && p.expected_inr !== p.left_inr ? figure('Should be in the bank', p.expected_inr) : ''}
      </dl>
      ${note ? `<p class="muted">${note}</p>` : ''}` : sharedHtml(p, figure)}
      ${payouts}
      ${potFold('Settings', 0, `${tracked ? `<button type="button" class="chip" onclick="stopPotBalance(${p.id})">Stop tracking the balance</button>` : ''}
        <button type="button" class="chip" onclick="removePot(${p.id})">Remove this account</button>`)}
    </section>`;
}

function openPotDialog() {
  const taken = new Set(potsData.pots.map(p => p.issuer + p.card_last4));
  openFormDialog('Add account', 'addPot()', `
    <label for="potAccount">Account</label>
    <select id="potAccount" class="input-control" required><option value="">Choose an account</option>${potsData.accounts
      .filter(a => !taken.has(a.issuer + a.card_last4))
      .map(a => `<option value="${escapeHtml(a.issuer + '|' + a.card_last4)}">${escapeHtml(potName(a))}</option>`).join('')}</select>
    <label for="potKind">What it is for</label>
    <select id="potKind" class="input-control" onchange="showPotKind()" aria-describedby="potKindNote">
      <option value="shared">One payment several people pay into</option><option value="set_aside">Money I set aside for a purpose</option>
    </select>
    <p id="potKindNote" class="muted"></p>
    <div id="potSharedFields" class="stack">
      <div><label for="potCategory">Count your share as</label>
        <select id="potCategory" class="input-control"><option>Loans</option><option>Bills &amp; Utilities</option><option>Other</option></select></div>
    </div>
    <div id="potAsideFields" class="stack">
      <div><label for="potMonthly">Set aside each month (₹)</label>
        <input id="potMonthly" class="input-control" type="number" inputmode="decimal" min="0.01" step="0.01"></div>
      <div><label for="potBalance">How much is in it today? (₹, optional)</label>
        <input id="potBalance" class="input-control" type="number" inputmode="decimal" min="0" step="0.01" aria-describedby="potBalanceNote">
        <p id="potBalanceNote" class="muted">With it, money that was there before your first entry counts too.</p></div>
    </div>`, 'Add');
  showPotKind();
}

function showPotKind() {
  const aside = document.getElementById('potKind').value === 'set_aside';
  document.getElementById('potSharedFields').style.display = aside ? 'none' : '';
  document.getElementById('potAsideFields').style.display = aside ? '' : 'none';
  document.getElementById('potMonthly').required = aside;
  document.getElementById('potKindNote').textContent = aside
    ? 'Your monthly transfer counts as Set aside. Other transfers between this account and your own are money borrowed or put back, and never count.'
    : 'For example a loan EMI. Deposits from other people are not income.';
}

function addPot() {
  return saveDialog(async () => {
    const [issuer, card_last4] = document.getElementById('potAccount').value.split('|');
    const kind = document.getElementById('potKind').value;
    const balance = document.getElementById('potBalance').value;
    const extra = kind !== 'set_aside' ? { category: document.getElementById('potCategory').value }
      : { monthly_inr: Number(document.getElementById('potMonthly').value), balance_inr: balance === '' ? null : Number(balance) };
    const result = await api('/pot-accounts', { issuer, card_last4, kind, ...extra });
    showToast(`Saved. ${result.changed} entries adjusted.`, 'success');
    loadPots();
    loadSummaryStats();
  });
}

function openBalanceDialog(id) {
  const pot = potsData.pots.find(p => p.id === id);
  openFormDialog(`Balance of ${potName(pot)}`, `savePotBalance(${id})`, `
    ${pot.expected_inr === null ? '' : `<p class="muted">Worked out from ${money(pot.balance_inr)} on ${potDay(pot.balance_on)}, it should be ${money(pot.expected_inr)} now.</p>`}
    <label for="balanceAmount">What the bank shows (₹)</label>
    <input id="balanceAmount" class="input-control" type="number" inputmode="decimal" min="0" step="0.01" required>
    <label for="balanceOn">On</label>
    <input id="balanceOn" class="input-control" type="date" value="${istToday()}" max="${istToday()}" required>`, 'Save');
  document.getElementById('balanceAmount').focus();
}

async function savePotBalance(id) {
  let difference;
  await saveDialog(async () => {
    ({ difference_inr: difference } = await api(`/pot-accounts/${id}/balance`,
      { balance_inr: Number(document.getElementById('balanceAmount').value), on: document.getElementById('balanceOn').value }, 'PUT'));
    loadPots();
    if (!difference) showToast('Saved', 'success');
  });
  // Said in a window, not a passing note: it may mean an entry never reached the ledger
  if (difference) openPeopleDialog('Balance saved', `
    <p>The bank has ${money(Math.abs(difference))} ${difference < 0 ? 'less' : 'more'} than expected. ${difference < 0 ? 'A payment' : 'Money that came in'} may be missing from your entries.</p>
    <div class="dialog-actions">
      <a class="btn btn-secondary" href="#transactions" onclick="closePeopleDialog()">See transactions</a>
      <button type="button" class="btn btn-primary" onclick="closePeopleDialog()">Done</button>
    </div>`);
}

async function stopPotBalance(id) {
  try {
    await api(`/pot-accounts/${id}/balance`, {}, 'PUT');
    showToast('Saved', 'success');
    loadPots();
  } catch (e) {
    showToast(e.message, 'danger');
  }
}

async function removePot(id) {
  try {
    await api(`/pot-accounts/${id}`, undefined, 'DELETE');
    loadPots();
    loadSummaryStats();
  } catch (e) {
    showToast(e.message, 'danger');
  }
}

// ----- money waiting to come back -----
async function loadWaiting() {
  let data;
  try {
    data = await getJson('/pass-through', loadWaiting, { method: 'POST' });
  } catch (e) {
    return;
  }
  document.getElementById('passTotal').textContent = data.waiting_inr ? money(data.waiting_inr) : '';
  document.getElementById('passList').innerHTML = data.items.map(i => `
    <div class="list-row">
      <span>${escapeHtml(i.note)} <span class="muted">${i.date}${i.left_inr < i.amount_inr ? ` · ${money(i.amount_inr - i.left_inr)} back so far` : ''}</span></span>
      <span>${money(i.left_inr)}
        <button type="button" class="chip" onclick="openWriteOffDialog(${i.id}, ${i.left_inr})">Won't come back</button>
        ${i.txn_id ? '' : `<button type="button" class="chip" onclick="removeEarlier(${i.id})">Remove</button>`}
      </span>
    </div>`).join('') || '<div class="empty" data-loader="loadWaiting">Nothing is waiting.</div>';
}

function openEarlierDialog() {
  openPeopleDialog('An earlier payment', `
    <label for="earlierAmount">Amount (₹)</label>
    <input id="earlierAmount" class="input-control" type="number" min="0" step="0.01">
    <label for="earlierNote">What it was</label>
    <input id="earlierNote" class="input-control">
    <label for="earlierDay">Roughly when</label>
    <input id="earlierDay" class="input-control" type="date">
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-primary" onclick="saveEarlier()">Save</button>
    </div>`);
}

function saveEarlier() {
  const value = id => document.getElementById(id).value.trim();
  saveAnd(() => api('/pass-through/earlier', {
    amount_inr: parseFloat(value('earlierAmount')) || 0, note: value('earlierNote'), day: value('earlierDay') || null
  }));
}

async function openWriteOffDialog(itemId, left) {
  const options = await api('/categories/types');
  openPeopleDialog("Won't come back?", `
    <p>${money(left)} will count as your own spending.</p>
    <label for="writeOffCategory">Category</label>
    <select id="writeOffCategory" class="input-control">${options.spending.map(c => `<option>${escapeHtml(c)}</option>`).join('')}</select>
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-secondary" onclick="closePeopleDialog()">Cancel</button>
      <button type="button" class="btn btn-primary" onclick="saveAnd(() => api('/pass-through/${itemId}/write-off', { category: document.getElementById('writeOffCategory').value }))">Count it</button>
    </div>`);
}

async function removeEarlier(itemId) {
  await api(`/pass-through/${itemId}`, undefined, 'DELETE');
  loadWaiting();
}

// ----- names: people and businesses -----
let namesData = [];
let namesShown = 'person';
let namesLoaded = false; // until then "No people found" would be a guess

async function fetchNames() {
  namesData = await api('/names');
  return namesData;
}

// Ticked names survive searching, so several spellings can be found one at a time
const ticked = new Set();

async function loadNames() {
  try {
    namesData = await getJson('/names', loadNames);
  } catch (e) {
    return;
  }
  namesLoaded = true;
  [...ticked].filter(id => !namesData.some(n => n.id === id)).forEach(id => ticked.delete(id));
  showNames(namesShown);
  showMerges();
}

function tickName(id, on) {
  if (on) ticked.add(id); else ticked.delete(id);
  showMergeBar();
}

function showMergeBar() {
  const chosen = namesData.filter(n => ticked.has(n.id));
  document.getElementById('mergeBar').hidden = chosen.length === 0;
  document.getElementById('mergeCount').textContent = `${chosen.length} selected: ${chosen.map(n => n.name).join(', ')}`;
  document.getElementById('mergeButton').disabled = chosen.length < 2;
}

function clearTicked() {
  ticked.clear();
  showNames(namesShown);
}

function showNames(kind) {
  // A person and a business can't be merged, so ticks don't cross the tabs
  if (kind !== namesShown) ticked.clear();
  namesShown = kind;
  document.getElementById('tabPeople').setAttribute('aria-pressed', kind === 'person');
  document.getElementById('tabBusinesses').setAttribute('aria-pressed', kind === 'business');
  if (!namesLoaded) return;
  const wanted = document.getElementById('namesSearch').value.trim().toLowerCase();
  const rows = namesData.filter(n => n.kind === kind && [n.name.toLowerCase(), ...n.aliases].some(x => x.includes(wanted)));
  document.getElementById('namesList').innerHTML = rows.map(n => `
    <div class="list-row">
      <input type="checkbox" class="name-tick" aria-label="Select ${escapeHtml(n.name)}" ${ticked.has(n.id) ? 'checked' : ''} onchange="tickName(${n.id}, this.checked)">
      <span class="name-main">${escapeHtml(n.name)}
        <span class="muted">${n.payments} payment${n.payments === 1 ? '' : 's'}${n.default_category ? ` · files as ${escapeHtml(n.default_category)}` : ''}${n.guessed ? ' · guessed' : ''}</span>
        ${n.aliases.length ? `<small class="bank-name alias-name">${escapeHtml(n.aliases.join(', '))}</small>` : ''}</span>
      <span class="name-actions">
        <button type="button" class="chip" aria-label="Edit ${escapeHtml(n.name)}" onclick="openNameDialog(${n.id})">Edit</button>
      </span>
    </div>`).join('') || `<div class="empty" data-loader="loadNames">No ${kind === 'business' ? 'businesses' : 'people'} found.</div>`;
  showMergeBar();
}

// ----- merging several at once, and taking it back -----
function openMergeTicked() {
  const chosen = namesData.filter(n => ticked.has(n.id));
  // Suggest keeping the one with a balance, then the one seen most
  const best = [...chosen].sort((a, b) => Math.abs(b.balance_inr) - Math.abs(a.balance_inr) || b.payments - a.payments)[0];
  const total = Math.round(chosen.reduce((sum, n) => sum + n.balance_inr, 0) * 100) / 100;
  openPeopleDialog(`Merge ${chosen.length} names`, `
    <fieldset class="keep-list"><legend>Which name should stay?</legend>
      ${chosen.map(n => `<label class="edit-check"><input type="radio" name="keepName" value="${n.id}" ${n.id === best.id ? 'checked' : ''}> ${escapeHtml(n.name)}
        <span class="muted">${n.kind === 'person' ? balanceText(n) : `${n.payments} payments`}</span></label>`).join('')}
    </fieldset>
    <div class="muted">The others become other spellings of it.${best.kind === 'person' ? ` Combined balance: ${balanceText({ balance_inr: total })}.` : ''} You can undo this.</div>
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-secondary" onclick="closePeopleDialog()">Cancel</button>
      <button type="button" class="btn btn-primary" onclick="saveMergeTicked()">Merge</button>
    </div>`);
}

function saveMergeTicked() {
  const keep = Number(document.querySelector('input[name="keepName"]:checked').value);
  saveNameAnd(async () => {
    const result = await api(`/people/${keep}/merge`, { other_ids: [...ticked].filter(id => id !== keep) });
    ticked.clear();
    offerUndo(result);
  });
}

function offerUndo(result) {
  showToast(`Merged into ${result.name}`, 'success', { label: 'Undo', ms: 10000, onClick: () => undoMerge(result.batch) });
}

async function undoMerge(batch) {
  try {
    await api(`/names/merges/${batch}/undo`, {});
    showToast('Merge undone', 'success');
    afterNameChange();
  } catch (e) {
    showToast(e.message, 'danger');
  }
}

async function showMerges() {
  let merges;
  try {
    merges = await getJson('/names/merges', showMerges);
  } catch (e) {
    return;
  }
  document.getElementById('mergeHistory').hidden = merges.length === 0;
  document.getElementById('mergeHistoryList').innerHTML = merges.map(m => `
    <div class="list-row">
      <span class="name-main">${escapeHtml(m.removed.join(', '))} into ${escapeHtml(m.into)} <span class="muted">${m.date}</span></span>
      <button type="button" class="chip" aria-label="Undo merging ${escapeHtml(m.removed.join(', '))}" onclick="undoMerge('${m.batch}')">Undo</button>
    </div>`).join('');
}

function afterNameChange() {
  refreshAfterSplit();
  if (document.getElementById('sectionNames').style.display !== 'none') loadNames();
}

async function saveNameAnd(action) {
  try {
    await action();
    closePeopleDialog();
    afterNameChange();
  } catch (e) {
    document.getElementById('peopleDialogError').textContent = e.message;
  }
}

async function openNameDialog(id) {
  const entry = (await fetchNames()).find(n => n.id === id);
  const options = await api('/categories/types');
  openPeopleDialog(`Name for ${entry.name}`, `
    <label for="showAs">Show as</label>
    <input id="showAs" class="input-control" value="${escapeHtml(entry.name)}">
    <label for="nameKind">This is a</label>
    <select id="nameKind" class="input-control" onchange="document.getElementById('defaultField').hidden = this.value !== 'business'">
      <option value="person">Person</option><option value="business">Business</option>
    </select>
    <div id="defaultField" ${entry.kind === 'business' ? '' : 'hidden'}>
      <label for="defaultCategory">File new payments under (optional)</label>
      <select id="defaultCategory" class="input-control"><option value="">No default</option>${options.spending.map(c => `<option>${escapeHtml(c)}</option>`).join('')}</select>
    </div>
    <div class="muted">Also known as: bank, Google Pay and Splitwise names</div>
    <div id="aliasList">${aliasRows(entry)}</div>
    <label for="aliasName">Add another</label>
    <input id="aliasName" class="input-control" placeholder="As it appears in a bank message">
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-primary" onclick="saveName(${id})">Save</button>
    </div>`);
  document.getElementById('nameKind').value = entry.kind;
  document.getElementById('defaultCategory').value = entry.default_category || '';
}

function aliasRows(entry) {
  return entry.aliases.map(alias => `<div class="list-row"><span class="alias-name">${escapeHtml(alias)}</span>
    <button type="button" class="chip" aria-label="Remove the name ${escapeHtml(alias)}" onclick="removeAlias(${entry.id}, ${jsArg(alias)}, this)">Remove</button></div>`).join('')
    || '<div class="muted">None yet</div>';
}

async function removeAlias(id, alias, button) {
  try {
    await api(`/people/${id}/aliases?alias=${encodeURIComponent(alias)}`, undefined, 'DELETE');
    button.closest('.list-row').remove();
    afterNameChange();
  } catch (e) {
    document.getElementById('peopleDialogError').textContent = e.message;
  }
}

function saveName(id) {
  const value = field => document.getElementById(field).value.trim();
  saveNameAnd(async () => {
    await api(`/names/${id}`, { name: value('showAs'), kind: value('nameKind'), default_category: value('defaultCategory') });
    if (value('aliasName')) await api(`/people/${id}/aliases`, { name: value('aliasName') });
  });
}

async function openMergeDialog(id) {
  const entry = (await fetchNames()).find(n => n.id === id);
  const others = namesData.filter(n => n.id !== id && n.kind === entry.kind);
  openPeopleDialog(`Merge with ${entry.name}`, `
    <label for="mergeWith">The same ${entry.kind}, added as</label>
    <select id="mergeWith" class="input-control" onchange="previewMerge(${id})">
      <option value="">Choose</option>${others.map(n => `<option value="${n.id}">${escapeHtml(n.name)}${n.kind === 'person' ? ` (${balanceText(n)})` : ''}</option>`).join('')}
    </select>
    <div id="mergePreview" class="muted" aria-live="polite"></div>
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">
      <button type="button" class="btn btn-secondary" onclick="closePeopleDialog()">Cancel</button>
      <button type="button" class="btn btn-primary" onclick="saveMerge(${id})">Merge</button>
    </div>`);
}

function previewMerge(id) {
  const entry = namesData.find(n => n.id === id);
  const other = namesData.find(n => n.id === Number(document.getElementById('mergeWith').value));
  const total = other && Math.round((entry.balance_inr + other.balance_inr) * 100) / 100;
  document.getElementById('mergePreview').textContent = other
    ? `${entry.name} keeps the name; ${other.name} becomes another spelling.${entry.kind === 'person' ? ` Balance: ${balanceText({ balance_inr: total })}.` : ''} You can undo this on the Names page.`
    : '';
}

function saveMerge(id) {
  const other = Number(document.getElementById('mergeWith').value);
  if (!other) {
    document.getElementById('peopleDialogError').textContent = 'Choose a name';
    return;
  }
  saveNameAnd(async () => offerUndo(await api(`/people/${id}/merge`, { other_id: other })));
}
