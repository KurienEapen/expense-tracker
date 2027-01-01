// Passbook dashboard logic

// Icons
const SVG_ICONS = {
  trip: `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M9 6V4a2 2 0 012-2h2a2 2 0 012 2v2m4 0H5a2 2 0 00-2 2v11a2 2 0 002 2h14a2 2 0 002-2V8a2 2 0 00-2-2zM9 12v4m6-4v4"/></svg>`,
  tag: `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M7 7h.01M7 3h5c.512 0 1.024.195 1.414.586l7 7a2 2 0 010 2.828l-7 7a2 2 0 01-2.828 0l-7-7A1.994 1.994 0 013 12V7a4 4 0 014-4z"/></svg>`,
  flight: `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8"/></svg>`,
  drive: `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M5 17h14M5 17a2 2 0 01-2-2V9a2 2 0 012-2h14a2 2 0 012 2v6a2 2 0 01-2 2M5 17l1 3h12l1-3M7 13h.01M17 13h.01"/></svg>`,
  briefcase: `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><rect x="2" y="7" width="20" height="14" rx="2" ry="2"/><path d="M16 21V5a2 2 0 00-2-2h-4a2 2 0 00-2 2v16"/></svg>`,
  home: `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M3 12l9-9 9 9M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6"/></svg>`,
  calendar: `<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>`,
  plus: `<svg width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>`,
  close: `<svg width="10" height="10" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path d="M18 6L6 18M6 6l12 12"/></svg>`,
  trash: `<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>`,
  edit: `<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>`,
  split: `<svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.12" y2="15.88"/><line x1="14.47" y1="14.48" x2="20" y2="20"/><line x1="8.12" y1="8.12" x2="12" y2="12"/></svg>`,
  location: `<svg width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z"/><circle cx="12" cy="9" r="2.5"/></svg>`
};

function getTagSvg(iconKey, size = 13) {
  if (!iconKey || !SVG_ICONS[iconKey]) {
    const map = {
      '🏖️': 'trip',
      '✈️': 'flight',
      '🚗': 'drive',
      '💼': 'briefcase',
      '🏷️': 'tag'
    };
    iconKey = map[iconKey] || 'tag';
  }
  const svg = SVG_ICONS[iconKey] || SVG_ICONS.tag;
  if (size === 14) return svg;
  return svg.replace(/width="\d+" height="\d+"/, `width="${size}" height="${size}"`);
}

// Calendar days are always India's, whatever zone the browser is in
const istToday = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());

function monthRange(offset) {
  const [y, m] = istToday().split('-').map(Number);
  const first = new Date(Date.UTC(y, m - 1 + offset, 1));
  const last = new Date(Date.UTC(y, m + offset, 0));
  return [first.toISOString().slice(0, 10), last.toISOString().slice(0, 10)];
}

function periodRange() {
  const choice = document.getElementById('periodSelect').value;
  if (choice === 'this') return monthRange(0);
  if (choice === 'last') return monthRange(-1);
  if (choice === 'custom') return [document.getElementById('periodFrom').value, document.getElementById('periodTo').value];
  return ['', ''];
}

function periodQuery() {
  const [from, to] = periodRange();
  return new URLSearchParams(Object.entries({ from, to }).filter(([, v]) => v)).toString();
}

function onPeriodChange() {
  const custom = document.getElementById('periodSelect').value === 'custom';
  document.getElementById('customRange').style.display = custom ? 'inline-flex' : 'none';
  loadSummaryStats();
}

// The transaction list has its own date filter, kept in the address so a reload keeps it
let txDates = { range: 'month', from: '', to: '' };

function shiftDay(iso, days) {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function txDateRange() {
  const today = istToday();
  const [y, m] = today.split('-').map(Number);
  const fyStart = m >= 4 ? y : y - 1; // India's financial year runs April to March
  switch (txDates.range) {
    case 'today': return [today, today];
    case 'yesterday': return [shiftDay(today, -1), shiftDay(today, -1)];
    case '7d': return [shiftDay(today, -6), today];
    case '30d': return [shiftDay(today, -29), today];
    case 'month': return monthRange(0);
    case 'lastmonth': return monthRange(-1);
    case 'fy': return [`${fyStart}-04-01`, `${fyStart + 1}-03-31`];
    case 'custom': return [txDates.from, txDates.to];
    default: return ['', ''];
  }
}

function monthBounds(value) {
  const [y, m] = value.split('-').map(Number);
  return [`${value}-01`, new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10)];
}

function readDatesFromHash(query) {
  const params = new URLSearchParams(query);
  const from = params.get('from') || '';
  const to = params.get('to') || '';
  const day = /^\d{4}-\d{2}-\d{2}$/;
  if (day.test(from) || day.test(to)) {
    txDates = { range: 'custom', from: day.test(from) ? from : '', to: day.test(to) ? to : '' };
  } else if (['today', 'yesterday', '7d', '30d', 'month', 'lastmonth', 'fy', 'all'].includes(params.get('range'))) {
    txDates = { range: params.get('range'), from: '', to: '' };
  }
}

function writeDatesToHash() {
  const params = new URLSearchParams(txDates.range === 'custom'
    ? Object.entries({ from: txDates.from, to: txDates.to }).filter(([, v]) => v)
    : [['range', txDates.range]]);
  history.replaceState(history.state, '', `#transactions?${params}`);
}

function showDateControls() {
  document.querySelectorAll('#dateChips .chip').forEach(chip => {
    const on = chip.dataset.range === txDates.range;
    chip.classList.toggle('selected', on);
    chip.setAttribute('aria-pressed', on);
    // On a phone the chips scroll sideways: keep the chosen one in view
    if (on) chip.parentElement.scrollLeft = chip.offsetLeft - chip.parentElement.offsetLeft - 48;
  });
  document.getElementById('datePick').style.display = txDates.range === 'custom' ? 'flex' : 'none';
  const { from, to } = txDates;
  document.getElementById('txFrom').value = from;
  document.getElementById('txTo').value = to;
  document.getElementById('txDate').value = from && from === to ? from : '';
  const month = from.slice(0, 7);
  const wholeMonth = from && monthBounds(month)[0] === from && monthBounds(month)[1] === to;
  document.getElementById('txMonth').value = wholeMonth ? month : '';
  showChoice('txMonth');
}

function applyDates() {
  showDateControls();
  writeDatesToHash();
  loadFullTransactions();
}

function setDateRange(range) {
  // "Pick dates" starts from the dates already on screen
  const [from, to] = range === 'custom' ? txDateRange() : ['', ''];
  txDates = { range, from, to };
  applyDates();
}

function pickMonth() {
  const value = document.getElementById('txMonth').value;
  if (!value) return;
  const [from, to] = monthBounds(value);
  txDates = { range: 'custom', from, to };
  applyDates();
}

function pickDate() {
  const value = document.getElementById('txDate').value;
  txDates = { range: 'custom', from: value, to: value };
  applyDates();
}

function pickDates() {
  let from = document.getElementById('txFrom').value;
  let to = document.getElementById('txTo').value;
  if (from && to && from > to) [from, to] = [to, from];
  txDates = { range: 'custom', from, to };
  applyDates();
}

function fillMonthOptions(firstDate) {
  const select = document.getElementById('txMonth');
  const months = [];
  let month = istToday().slice(0, 7);
  const first = (firstDate || month).slice(0, 7);
  while (month >= first && months.length < 60) {
    months.push(month);
    month = shiftDay(`${month}-01`, -1).slice(0, 7);
  }
  if (select.options.length === months.length + 1) return;
  select.innerHTML = '<option value="">Choose…</option>' + months.map(v =>
    `<option value="${v}">${new Date(`${v}-01T00:00:00Z`).toLocaleDateString('en-IN', { timeZone: 'UTC', month: 'long', year: 'numeric' })}</option>`).join('');
  showDateControls();
}

// Every account ever seen, so the filter does not depend on the period being looked at
async function loadAccountOptions() {
  try {
    const { issuer_breakdown: items } = await getJson('/transactions/summary', loadAccountOptions);
    const select = document.getElementById('issuerFilter');
    const current = select.value;
    select.innerHTML = `<option value="">All accounts</option>` + items.map(i => `<option value="${escapeHtml(i.issuer)}">${escapeHtml(i.issuer)}</option>`).join('');
    select.value = current;
    showActiveFilters();
  } catch (err) {
    console.warn('Failed to load accounts:', err);
  }
}

// Everything a page shows is loaded through here. What fails is kept with the way to load it
// again, so the bar can say the numbers may be old and the next answer can put them right.
const failedLoads = new Map();

async function getJson(path, loader, options) {
  // A sleeping computer never answers, and requests left waiting block the ones after them
  options = { signal: AbortSignal.timeout?.(15000), ...options };
  const key = `${loader.name} ${path.split('?')[0]}`;
  let answered = false;
  try {
    const res = await fetch(`/api/v1${path}`, options);
    answered = true;
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    failedLoads.delete(key);
    return data;
  } catch (err) {
    failedLoads.set(key, { loader, answered });
    // "Loading…" and "Nothing here" would both be untrue now. Rows already shown stay
    document.querySelectorAll(`[data-loader="${loader.name}"]`).forEach(el => { el.textContent = 'Could not load this.'; });
    throw err;
  } finally {
    showConnection();
  }
}

function showConnection() {
  const failed = [...failedLoads.values()];
  document.getElementById('connectionBar').hidden = failed.length === 0;
  if (!failed.length) return;
  const message = failed.some(f => !f.answered || f.loader === refreshIfChanged)
    ? "Can't reach Passbook. These numbers may be out of date."
    : 'Some of this did not load. These numbers may be out of date.';
  const text = document.getElementById('connectionText');
  if (text.textContent !== message) text.textContent = message; // announced once, not at every check
}

async function retryConnection() {
  const button = document.getElementById('connectionRetry');
  if (button.getAttribute('aria-disabled')) return;
  button.setAttribute('aria-disabled', 'true'); // not disabled, which would drop the keyboard focus
  button.textContent = 'Trying…';
  // A refusal comes back at once: hold on long enough to show that it was tried
  await Promise.all([refreshIfChanged(), new Promise(done => setTimeout(done, 500))]);
  button.removeAttribute('aria-disabled');
  button.textContent = 'Try again';
}

let ledgerVersion = null;
async function refreshIfChanged() {
  if (document.hidden) return;
  const wasDown = [...failedLoads.values()].some(f => f.loader === refreshIfChanged);
  let version;
  try {
    ({ version } = await getJson('/transactions/version', refreshIfChanged, { signal: AbortSignal.timeout?.(8000) }));
  } catch (err) {
    return; // the bar says so
  }
  const again = new Set([...failedLoads.values()].map(f => f.loader));
  if (wasDown || (ledgerVersion && version !== ledgerVersion)) {
    [loadSummaryStats, loadRecentTransactions, loadUnreviewedQueue].forEach(load => again.add(load));
    // These two follow the ledger; after an outage any page may be old
    const page = addressSection();
    if (wasDown || page === 'transactions' || page === 'analytics') sectionLoaders(page).forEach(load => again.add(load));
    if (wasDown) again.add(checkActiveTripBanner);
  }
  ledgerVersion = version;
  await Promise.all([...again].map(load => load()));
}

let recentTxnsCache = [];
let allTxnsCache = [];
let unreviewedCache = [];

document.addEventListener('DOMContentLoaded', () => {
  initAppTitle();
  fillMonthOptions();
  loadAccountOptions();
  loadCategoryCatalog();
  loadSummaryStats();
  checkActiveTripBanner();
  populateTagFilter();
  updateDebugModeUI();
  loadRecentTransactions();
  loadUnreviewedQueue();

  handleHashRouting();
  refreshIfChanged();
  setInterval(refreshIfChanged, 10000);
  document.addEventListener('visibilitychange', refreshIfChanged);
  window.addEventListener('online', refreshIfChanged);
  window.addEventListener('hashchange', handleHashRouting);
  window.addEventListener('popstate', closeBoxOnBack);
  if (history.state?.box) history.back(); // a reload closes the box, so its step goes too
  // Loading reports itself in the bar; this is for a window or a save that failed without a word
  window.addEventListener('unhandledrejection', () => showToast('That did not work. Please try again.', 'danger'));

  // Non-modal Popover & Panel dismissal handlers
  window.addEventListener('click', (e) => {
    const popover = document.getElementById('tagPopover');
    if (popover && popover.style.display !== 'none') {
      if (!popover.contains(e.target) && !e.target.closest('.btn-tag-action')) {
        closeTagPopover();
      }
    }
  });

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeTagPopover();
      toggleTripCreatorPanel(false);
    }
  });
});

// The page the address names, and the overview when it names none
function addressSection() {
  return window.location.hash.slice(1).split('?')[0].trim() || 'dashboard';
}

function handleHashRouting() {
  const query = window.location.hash.split('?')[1];
  if (addressSection() === 'transactions' && query) readDatesFromHash(query);
  const validSections = ['dashboard', 'transactions', 'review', 'budgets', 'categories', 'analytics', 'upload', 'tags', 'people', 'names'];
  if (!validSections.includes(addressSection())) history.replaceState(null, '', '#dashboard');
  showSection(addressSection());
}

// What each page loads when it opens
function sectionLoaders(sectionId) {
  return {
    transactions: [loadFullTransactions],
    tags: [loadTripsAndTags],
    review: [loadUnreviewedQueue],
    budgets: [loadBudgets, loadPots],
    categories: [loadMerchantRules, loadCategoryCatalog],
    analytics: [loadAnalyticsTrends],
    people: [loadPeople],
    names: [loadNames],
    upload: [loadImportAccounts]
  }[sectionId] || [];
}

function initAppTitle() {
  const title = (window.APP_CONFIG && window.APP_CONFIG.APP_TITLE) ? window.APP_CONFIG.APP_TITLE : "Passbook";
  document.title = title;
  const brandEl = document.getElementById('brandTitle');
  if (brandEl) brandEl.textContent = title;
}

let searchTimer = null;
function debounceSearch() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    loadFullTransactions();
  }, 300);
}

function showSection(sectionId) {
  const sections = ['sectionDashboard', 'sectionTransactions', 'sectionReview', 'sectionBudgets', 'sectionCategories', 'sectionAnalytics', 'sectionTags', 'sectionUpload', 'sectionPeople', 'sectionNames'];
  const titleMap = {
    'dashboard': 'Overview',
    'transactions': 'Transactions',
    'analytics': 'Trends',
    'budgets': 'Budgets',
    'categories': 'Categories',
    'review': 'Review',
    'upload': 'Import',
    'tags': 'Trips & tags',
    'people': 'Owed',
    'names': 'Names'
  };

  // The address always names the page on screen, so Back and a reload land where expected
  if (addressSection() !== sectionId) {
    // A page opened from a box takes the box's step, so Back returns to the page before
    history[history.state?.box ? 'replaceState' : 'pushState'](null, '', `#${sectionId}`);
  }
  closeTagPopover();
  document.body.dataset.section = sectionId;
  document.getElementById('pageTitle').textContent = titleMap[sectionId] || 'Overview';
  // This picker is for the overview; the transaction list has its own dates
  document.getElementById('periodBar').style.display = sectionId === 'dashboard' ? 'flex' : 'none';

  sections.forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    const matches = id === 'section' + sectionId.charAt(0).toUpperCase() + sectionId.slice(1);
    el.style.display = matches ? (id === 'sectionDashboard' ? 'grid' : 'flex') : 'none';
  });

  // Update nav highlight
  document.querySelectorAll('.nav-item, .mobile-nav-item').forEach(item => {
    // More stands in for the pages behind it
    const here = item.id === 'mobNavMore' ? Boolean(document.querySelector(`#moreSheet [href="#${sectionId}"]`))
      : item.getAttribute('href') === `#${sectionId}`;
    item.classList.toggle('active', here);
    if (here) item.setAttribute('aria-current', item.id === 'mobNavMore' ? 'true' : 'page');
    else item.removeAttribute('aria-current');
  });
  window.scrollTo(0, 0);

  if (sectionId === 'transactions') {
    showDateControls();
    writeDatesToHash();
  } else {
    toggleFilters(false);
  }
  sectionLoaders(sectionId).forEach(load => load());
}

// The phone's More sheet
function openMore() {
  const button = document.getElementById('mobNavMore');
  const sheet = document.getElementById('moreSheet');
  button.focus(); // focus returns to what had it, and Safari doesn't focus what is tapped
  sheet.style.display = 'flex';
  button.setAttribute('aria-expanded', true);
  // It opens under the finger: the second tap of a double tap must not press what appeared there
  const { top, left } = button.getBoundingClientRect();
  const secondTap = e => {
    if (e.clientY < top || e.clientX < left) return;
    e.preventDefault();
    e.stopImmediatePropagation();
  };
  sheet.addEventListener('click', secondTap, true);
  setTimeout(() => sheet.removeEventListener('click', secondTap, true), 400);
}

function closeMore(sectionId) {
  document.getElementById('moreSheet').style.display = 'none';
  document.getElementById('mobNavMore').setAttribute('aria-expanded', false);
  if (!sectionId || sectionId === addressSection()) return;
  showSection(sectionId);
  setTimeout(() => document.getElementById('pageTitle').focus({ preventScroll: true }), 0); // after the sheet has handed focus back
}

async function loadSummaryStats() {
  try {
    const [data, spending] = await Promise.all([
      getJson(`/transactions/summary?${periodQuery()}`, loadSummaryStats),
      getJson('/analytics/spending', loadSummaryStats).catch(() => null) // only the colours need it
    ]);

    // Update Title if returned from API
    if (data.app_title) {
      const brandEl = document.getElementById('brandTitle');
      if (brandEl) brandEl.textContent = data.app_title;
    }

    // Total Spend
    const totalFormatted = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(data.total_spend_inr);
    document.getElementById('valTotalSpend').textContent = totalFormatted;

    const money = (v, digits = 0) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: digits }).format(v);
    const choice = document.getElementById('periodSelect').value;
    const [from] = periodRange();
    const monthName = from ? new Date(from).toLocaleDateString('en-IN', { timeZone: 'UTC', month: 'long' }) : '';
    document.getElementById('spendLabel').textContent =
      choice === 'all' ? 'Spent, all time' : choice === 'custom' ? 'Spent in these dates' : `Spent in ${monthName}`;

    // The budget is monthly, so it only means something for one month
    const oneMonth = choice === 'this' || choice === 'last';
    document.getElementById('budgetBlock').style.display = oneMonth ? 'block' : 'none';
    if (oneMonth) {
      const budgetTotal = (window.APP_CONFIG && window.APP_CONFIG.DEFAULT_BUDGET_INR) ? window.APP_CONFIG.DEFAULT_BUDGET_INR : 180000;
      const left = budgetTotal - data.total_spend_inr;
      document.getElementById('valBudgetRemaining').textContent = left >= 0 ? `${money(left)} left` : `${money(-left)} over`;
      document.getElementById('valBudgetLabel').textContent = `Budget ${money(budgetTotal)}`;
      const fill = document.getElementById('progressBudgetFill');
      fill.style.width = `${Math.min(100, (data.total_spend_inr / budgetTotal) * 100)}%`;
      fill.classList.toggle('over', left < 0);
    }

    // Each row counts money going out only, so its list does too
    const rows = (data.movements || []).map(m => [m.category, m.amount_inr, m.category, 'debit', m.count]);
    rows.push(['Money received', data.income_inr, 'income', '', '']);
    document.getElementById('movementList').innerHTML = rows.map(([name, amount, kind, direction, count]) => `
      <button type="button" class="list-row list-button" onclick="openTransactions({ kind: ${jsArg(kind)}, direction: '${direction}' })" title="View ${escapeHtml(name)} transactions">
        <span>${escapeHtml(name)} <span class="muted">${count}</span></span>
        <span>${money(amount, 2)}</span>
      </button>`).join('');

    // Net Receivables
    const recFormatted = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(data.net_receivables_inr || 0);
    const recEl = document.getElementById('valNetReceivables');
    if (recEl) recEl.textContent = recFormatted;

    // Unreviewed Counter
    const unreviewedEl = document.getElementById('valUnreviewedCount');
    const badgeEl = document.getElementById('sidebarReviewCount');
    unreviewedEl.textContent = data.unreviewed_count;
    
    for (const badge of [badgeEl, document.getElementById('mobileReviewCount')]) {
      badge.textContent = data.unreviewed_count > 99 && badge !== badgeEl ? '99+' : data.unreviewed_count;
      badge.style.display = data.unreviewed_count > 0 ? 'inline-flex' : 'none';
    }
    document.getElementById('mobNavReview').setAttribute('aria-label', data.unreviewed_count ? `Review, ${data.unreviewed_count} to sort` : 'Review');

    // Category Breakdown List
    renderCategoryBreakdown(data.category_breakdown, topCategories(spending?.months
      || [{ categories: Object.fromEntries(data.category_breakdown.map(c => [c.category, c.amount_inr])) }], Infinity));

    // Issuer Breakdown List
    renderIssuerBreakdown(data.issuer_breakdown);

  } catch (err) {
    console.warn('Failed loading stats:', err);
  }
}

function renderCategoryBreakdown(items, ranked) {
  const container = document.getElementById('categoryBreakdownList');
  if (!items || items.length === 0) {
    container.innerHTML = `<div style="color:var(--text-muted); padding:12px;" data-loader="loadSummaryStats">Nothing spent in this period.</div>`;
    return;
  }

  // The five biggest of this period get a slice; the rest share a grey one and keep their own rows.
  // A colour goes with the rank over all months, as on Trends, so it stays put when the period changes
  const named = items.map(cat => cat.category).filter(c => c !== 'Uncategorized').slice(0, 5);
  const colors = named.map(c => ranked.indexOf(c) + 1).map(n => n >= 1 && n <= 8 ? n : 0);
  const spare = [8, 7, 6, 5, 4, 3, 2, 1].filter(n => !colors.includes(n));
  const colorOf = i => `var(--series-${colors[i] || (colors[i] = spare.shift())})`;
  const money = (v, digits) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: digits }).format(v);
  const slices = [
    ...named.map((c, i) => ({ name: c, color: colorOf(i), amount: 0 })),
    { name: 'Other categories', color: 'var(--series-other)', amount: 0 },
    { name: 'Uncategorized', color: 'var(--series-none)', amount: 0 }
  ];
  const sliceOf = category => category === 'Uncategorized' ? slices.length - 1
    : named.includes(category) ? named.indexOf(category) : slices.length - 2;
  items.forEach(cat => { slices[sliceOf(cat.category)].amount += cat.amount_inr; });

  const total = slices.reduce((sum, s) => sum + s.amount, 0) || 1;
  const radius = 88, around = 2 * Math.PI * radius;
  let start = 0;
  const ring = slices.map((s, i) => {
    if (s.amount <= 0) return '';
    const length = s.amount / total * around;
    const open = s.name === 'Other categories' ? '' : ` onclick="openTransactions({ category: ${jsArg(s.name)} })" class="opens"`;
    const circle = `<circle data-slice="${i}" cx="110" cy="110" r="${radius}" stroke-dasharray="${Math.max(length - 2, 1)} ${around}" stroke-dashoffset="${-start}" style="stroke:${s.color}"${open}/>`;
    start += length;
    return circle;
  }).join('');

  container.innerHTML = `
    <div class="category-donut">
      <svg viewBox="0 0 220 220" role="img" aria-label="Spending split: ${escapeHtml(slices.filter(s => s.amount > 0).map(s => `${s.name} ${Math.round(s.amount / total * 100)}%`).join(', '))}">
        <g transform="rotate(-90 110 110)">${ring}</g>
      </svg>
      <div class="category-donut-label" aria-hidden="true"><span></span><strong></strong></div>
    </div>
    <div class="category-list">${items.map(cat => `
      <button type="button" class="category-spend-row" data-slice="${sliceOf(cat.category)}" onclick="openTransactions({ category: ${jsArg(cat.category)} })" title="View ${escapeHtml(cat.category)} transactions">
        <i class="category-dot" style="background:${slices[sliceOf(cat.category)].color}"></i>
        <span class="category-name">${escapeHtml(cat.category)}</span>
        <span class="category-pct">${cat.percentage}%</span>
        <span class="category-amount">${money(cat.amount_inr, 2)}</span>
        <span class="category-go" aria-hidden="true">›</span>
      </button>`).join('')}
    </div>`;

  const [label, value] = container.querySelector('.category-donut-label').children;
  const show = index => {
    const slice = slices[index];
    label.textContent = slice ? slice.name : document.getElementById('spendLabel').textContent;
    value.textContent = money(slice ? slice.amount : total, 0);
    container.classList.toggle('picking', Boolean(slice));
    container.querySelectorAll('[data-slice]').forEach(el => el.classList.toggle('picked', el.dataset.slice === index));
  };
  container.onpointerover = e => show(e.target.closest('[data-slice]')?.dataset.slice);
  container.onpointerleave = () => show();
  show();
}

function renderIssuerBreakdown(items) {
  const container = document.getElementById('issuerBreakdownList');
  if (!container) return;

  if (!items || items.length === 0) {
    container.innerHTML = `<div style="color:var(--text-muted); padding:12px;" data-loader="loadSummaryStats">No spending in this period.</div>`;
    return;
  }

  container.innerHTML = items.map(iss => {
    const formatted = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(iss.amount_inr);
    return `
      <button type="button" onclick="filterByIssuer(${jsArg(iss.issuer)})" class="list-row list-button" title="View ${escapeHtml(iss.issuer)} transactions">
        <span>${escapeHtml(iss.issuer)} <span class="muted">${iss.count}</span></span>
        <span>${formatted}</span>
      </button>
    `;
  }).join('');
}

// From an overview figure to the entries behind it: same period, only that filter
function openTransactions({ category = '', issuer = '', kind = '', direction = '' }) {
  document.getElementById('kindFilter').value = kind;
  document.getElementById('directionFilter').value = direction;
  document.getElementById('categoryFilter').disabled = false;
  const select = document.getElementById('categoryFilter');
  if (category && ![...select.options].some(o => o.value === category)) select.add(new Option(category, category));
  select.value = category;
  document.getElementById('issuerFilter').value = issuer;
  document.getElementById('payeeFilter').value = '';
  document.getElementById('tagFilter').value = '';
  document.getElementById('searchInput').value = '';
  document.getElementById('merchantFilter').value = '';
  if (kind) updateCategoryFilter();
  const [from, to] = periodRange();
  const choice = document.getElementById('periodSelect').value;
  const range = { this: 'month', last: 'lastmonth', all: 'all' }[choice] || 'custom';
  txDates = range === 'custom' ? { range, from, to } : { range, from: '', to: '' };
  showSection('transactions');
}

// From a merchant on Trends to its spending in the month shown there
function openMerchant(name) {
  Object.values(FILTER_IDS).forEach(id => { document.getElementById(id).value = ''; });
  const select = document.getElementById('merchantFilter');
  select.replaceChildren(new Option('All merchants', ''), new Option(name, name, true, true));
  document.getElementById('kindFilter').value = 'spending';
  updateCategoryFilter();
  const [from, to] = monthBounds(trendData.selected);
  const range = from === monthRange(0)[0] ? 'month' : from === monthRange(-1)[0] ? 'lastmonth' : 'custom';
  txDates = range === 'custom' ? { range, from, to } : { range, from: '', to: '' };
  showSection('transactions');
}

function filterByIssuer(issuer) {
  openTransactions({ issuer });
}

async function loadRecentTransactions() {
  try {
    const items = await getJson('/transactions?limit=8', loadRecentTransactions);

    const tbody = document.getElementById('recentTransactionsTable');
    const mobileList = document.getElementById('recentTransactionsMobile');

    recentTxnsCache = items || [];
    showRepaymentBanner();

    if (!items || items.length === 0) {
      if (tbody) tbody.innerHTML = `<tr><td colspan="5" data-loader="loadRecentTransactions" style="text-align:center; color:var(--text-muted); padding:24px;">No transactions recorded. Sync from phone app or upload statement.</td></tr>`;
      if (mobileList) mobileList.innerHTML = `<div data-loader="loadRecentTransactions" style="text-align:center; color:var(--text-muted); padding:24px;">No transactions recorded.</div>`;
      return;
    }

    if (tbody) tbody.innerHTML = items.map(t => renderTransactionRow(t, false)).join('');
    if (mobileList) mobileList.innerHTML = items.map(t => renderMobileTransactionCard(t)).join('');
  } catch (err) {
    console.warn('Failed loading recent transactions:', err);
  }
}

let txRequest = 0;
// Newest first until a column heading is picked
let txSort = { key: 'date', order: 'desc' };

function sortTransactions(key) {
  // A second click reverses; names start A to Z, dates and amounts start with the largest
  const first = key === 'date' || key === 'amount' ? 'desc' : 'asc';
  txSort = { key, order: txSort.key === key ? (txSort.order === 'asc' ? 'desc' : 'asc') : first };
  showSortState();
  loadFullTransactions();
}

function showSortState() {
  document.querySelectorAll('th[data-sort]').forEach(th => {
    const active = th.dataset.sort === txSort.key;
    if (active) th.setAttribute('aria-sort', txSort.order === 'asc' ? 'ascending' : 'descending');
    else th.removeAttribute('aria-sort');
    th.querySelector('.sort-mark').textContent = active ? (txSort.order === 'asc' ? '↑' : '↓') : '↕';
  });
}

const FILTER_IDS = { search: 'searchInput', issuer: 'issuerFilter', kind: 'kindFilter', category: 'categoryFilter', payee: 'payeeFilter', tag: 'tagFilter', merchant: 'merchantFilter', named: 'namedFilter', transaction_type: 'directionFilter' };

// The dates plus whatever is set, ready for the list and the totals alike
function txFilters() {
  const [from, to] = txDateRange();
  const values = Object.entries(FILTER_IDS).map(([name, id]) => [name, document.getElementById(id).value]);
  return new URLSearchParams([['from', from], ['to', to], ...values].filter(([, v]) => v));
}

// A filter that is on gets a coloured border, and the way to clear them appears
function showActiveFilters() {
  const active = Object.values(FILTER_IDS).map(id => document.getElementById(id));
  active.forEach(el => {
    if (el.id !== 'searchInput') showChoice(el.id);
    (document.getElementById(`${el.id}Button`) || el).classList.toggle('filter-on', Boolean(el.value));
  });
  // Only set from Trends and Overview figures, so these are out of sight until then
  ['merchant', 'named', 'direction'].forEach(name => {
    document.getElementById(`${name}Field`).hidden = !document.getElementById(`${name}Filter`).value;
  });
  document.getElementById('clearFilters').hidden = !active.some(el => el.value);
  // On a phone the pickers are folded away: the button counts what is on, and the line below names it
  const picked = active.filter(el => el.value && el.id !== 'searchInput');
  const toggle = document.getElementById('filtersToggle');
  toggle.classList.toggle('filter-on', picked.length > 0);
  toggle.innerHTML = picked.length ? `Filters · ${picked.length}<span class="sr-only"> on</span>` : 'Filters';
  document.getElementById('filterNames').textContent = picked.map(el => el.selectedOptions[0].text).join(', ');
}

function toggleFilters(open = document.getElementById('filterPanel').hidden) {
  document.getElementById('filterPanel').hidden = !open;
  document.getElementById('filtersToggle').setAttribute('aria-expanded', open);
}

// Dates stay as they are
async function clearFilters() {
  Object.values(FILTER_IDS).forEach(id => { document.getElementById(id).value = ''; });
  await updateCategoryFilter();
  loadFullTransactions();
}

// Only offer categories that the chosen type can have
let typeOptions = null;

async function updateCategoryFilter() {
  const kind = document.getElementById('kindFilter').value;
  const select = document.getElementById('categoryFilter');
  const current = select.value;
  select.disabled = Boolean(kind) && kind !== 'spending' && kind !== 'income';
  try {
    typeOptions = typeOptions || await getJson('/categories/types', updateCategoryFilter);
  } catch (err) {
    return showActiveFilters(); // the categories offered stay as they were
  }
  const names = kind === 'spending' ? typeOptions.spending
    : kind === 'income' ? typeOptions.income : categoryList;
  const list = select.disabled ? [] : [...new Set(['Uncategorized', ...names])];
  select.innerHTML = '<option value="">All categories</option>' +
    list.map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('');
  select.value = list.includes(current) ? current : '';
  showActiveFilters();
}

let shownFilters = null; // what the rows on screen are the answer to
let totalledFilters = null;

async function loadFullTransactions(append = false) {
  const request = ++txRequest;
  const offset = append === true ? allTxnsCache.length : 0;
  const pageSize = 100;
  const filters = txFilters();
  showActiveFilters();
  const url = `/transactions?limit=${pageSize}&offset=${offset}&sort=${txSort.key}&order=${txSort.order}&${filters}`;
  showSortState();
  if (append !== true) loadTotals(filters, request);

  try {
    const page = await getJson(url, loadFullTransactions);
    if (request !== txRequest) return; // a newer filter has taken over
    shownFilters = String(filters);
    document.getElementById('txStale').textContent = '';
    const items = append === true ? allTxnsCache.concat(page) : page;
    allTxnsCache = items || [];
    document.getElementById('loadMoreBtn').style.display = page.length === pageSize ? 'block' : 'none';

    const tbody = document.getElementById('fullTransactionsTable');
    const mobileList = document.getElementById('fullTransactionsMobile');

    if (!items || items.length === 0) {
      if (tbody) tbody.innerHTML = `<tr><td colspan="6" data-loader="loadFullTransactions" style="text-align:center; color:var(--text-muted); padding:24px;">No matching transactions found.</td></tr>`;
      if (mobileList) mobileList.innerHTML = `<div data-loader="loadFullTransactions" style="text-align:center; color:var(--text-muted); padding:24px;">No matching transactions found.</div>`;
      return;
    }

    if (tbody) tbody.innerHTML = items.map(t => renderTransactionRow(t, true)).join('');
    if (mobileList) mobileList.innerHTML = items.map(t => renderMobileTransactionCard(t)).join('');
  } catch (err) {
    console.warn('Failed loading full transactions:', err);
    // Older rows stay, but must not pass for the answer to a new choice
    if (request === txRequest) {
      document.getElementById('txStale').textContent = shownFilters !== null && shownFilters !== String(filters)
        ? 'Could not load what you chose. This list is from before.' : '';
    }
  }
}

async function loadTotals(filters, request) {
  try {
    const data = await getJson(`/transactions/totals?${filters}`, loadFullTransactions);
    if (request !== txRequest) return;
    totalledFilters = String(filters);
    const money = v => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(v);
    const day = iso => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });
    const [from, to] = txDateRange();
    const dates = from && from === to ? day(from)
      : from && to ? `${day(from)} to ${day(to)}`
      : from ? `From ${day(from)}` : to ? `Up to ${day(to)}` : 'All dates';
    document.getElementById('txTotals').innerHTML = `
      <span>${dates} · ${data.count} transaction${data.count === 1 ? '' : 's'}</span>
      <span title="Card bills, own-account transfers, investments and cash are not counted">Spent <strong>${money(data.spent_inr)}</strong></span>
      <span>Received <strong>${money(data.received_inr)}</strong></span>`;
    fillMonthOptions(data.first_date);
  } catch (err) {
    console.warn('Failed to load totals:', err);
    if (request === txRequest && totalledFilters !== String(filters)) {
      document.getElementById('txTotals').textContent = 'Could not load the totals.';
    }
  }
}

// What the entry cost the user: their share of a split bill, otherwise the whole amount
function ownAmount(t) {
  return t.is_split && t.my_share_inr !== null && t.my_share_inr !== undefined ? t.my_share_inr : t.amount_inr;
}

// The share leads, so rows add up to the totals; the full bill stays visible for checking against the bank
function amountHtml(t) {
  const money = v => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(v);
  const sign = t.transaction_type === 'credit' ? '+' : '';
  if (ownAmount(t) === t.amount_inr && !t.is_split) return sign + money(t.amount_inr);
  const full = money(t.amount_inr).replace(/\.00$/, '');
  if (t.split_ratio_label === 'came back in part') {
    return `${money(ownAmount(t))}<span class="split-note">of ${full}, rest came back</span>`;
  }
  return `${money(ownAmount(t))}<button type="button" class="split-note" onclick="openSplitDialog(${t.id})" aria-label="Your share ${money(ownAmount(t))} of ${full}. View split">Split · of ${full}</button>`;
}

// The chosen name of a person leads; the bank's name stays underneath for checking
// Two different shapes, so the difference doesn't rest on colour; unmarked names get neither
const KIND_ICONS = {
  business: ['Business', '<path d="M3 9l1.5-5h15L21 9M3 9h18M3 9a3 3 0 006 0 3 3 0 006 0 3 3 0 006 0M5 11v9h14v-9M10 20v-5h4v5"/>'],
  person: ['Person', '<path d="M12 11a4 4 0 100-8 4 4 0 000 8M5 21v-1a6 6 0 016-6h2a6 6 0 016 6v1"/>']
};

function kindIcon(kind) {
  if (!KIND_ICONS[kind]) return '';
  const [label, path] = KIND_ICONS[kind];
  return `<span class="kind-icon ${kind}" title="${label}"><svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24" aria-hidden="true">${path}</svg><span class="sr-only">${label}: </span></span>`;
}

function nameHtml(t, merchant) {
  if (t.own_name) {
    const bank = t.person_name || (['', 'transaction'].includes((t.merchant_clean || '').toLowerCase()) ? '' : t.merchant_clean);
    return `${kindIcon(t.shown_kind)}${escapeHtml(t.own_name)}${bank && bank.toLowerCase() !== t.own_name.toLowerCase() ? `<small class="bank-name">${escapeHtml(bank)}</small>` : ''}`;
  }
  // A guessed kind has the icon but keeps the bank's name
  if (!t.person_name) return kindIcon(t.person_kind) + escapeHtml(merchant);
  const same = t.person_name.toLowerCase() === merchant.toLowerCase();
  return `${kindIcon(t.person_kind)}${escapeHtml(t.person_name)}${same ? '' : `<small class="bank-name">${escapeHtml(merchant)}</small>`}`;
}

const nameButton = (t, merchant) =>
  `<button type="button" class="name-edit" data-name="${t.id}" title="Name, note and history" onclick="openEntryName(${t.id})">${nameHtml(t, merchant)}</button>`;

// Leaves out what marking a repayment writes by itself: the row says that already
function noteHtml(t) {
  const note = (t.notes || '').split(' | ').filter(part => !/^Repayment (from|to) /.test(part)).join(' | ');
  return note ? `<div class="entry-note">${escapeHtml(note)}</div>` : '';
}

// Paid out of money already counted when it was set aside
const setAsideNote = t => t.from_set_aside ? '<div class="set-aside-note">From set-aside, not counted again</div>' : '';

// Only when the entry came with one: a statement or a hand-made entry may have just the day
const timeHtml = t => t.has_time === false || !t.transacted_at_utc ? '' :
  `<span class="entry-time">${new Date(t.transacted_at_utc).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit', hour12: true })}</span>`;

function renderTransactionRow(t, showAction) {
  const merchant = t.merchant_clean || t.merchant_raw || 'Transaction';
  const totalAmountFormatted = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(t.amount_inr);
  const dateFormatted = t.transacted_at_utc ? new Date(t.transacted_at_utc).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric' }) : '';
  const categoryStr = t.category || 'Uncategorized';
  const issuerStr = t.issuer || 'Bank';

  let locationBadgeHtml = t.location_name 
    ? `<div style="font-size:11px; color:var(--text-secondary); margin-top:2px; display:flex; align-items:center; gap:4px;"><span style="color:var(--accent-warning); display:inline-flex; align-items:center;">${SVG_ICONS.location}</span> ${escapeHtml(t.location_name)}</div>`
    : '';

  const nonSplittable = ['Transfers & Payments', 'Transfers', 'Transfer', 'Rewards & Cashback', 'Loans', 'Loan', 'Family Support', 'Set aside'];
  const isCredit = t.transaction_type === 'credit';
  const isEligibleCategory = !nonSplittable.includes(categoryStr);
  const isSplittable = !isCredit && !t.from_set_aside && isEligibleCategory && (t.amount_inr > 0) && t.issuer !== 'No bank message';

  // Smart Heuristic Classifier for high-likelihood split candidate expenses
  const amt = t.amount_inr || 0;
  const catLower = categoryStr.toLowerCase();
  let isHighLikelihoodSplit = false;

  if (catLower.includes('food') || catLower.includes('dining') || catLower.includes('restaurant') || catLower.includes('cafe')) {
    if (amt >= 350) isHighLikelihoodSplit = true; // Dining >= Rs 350
  } else if (catLower.includes('travel') || catLower.includes('entertainment') || catLower.includes('movie') || catLower.includes('hotel')) {
    if (amt >= 500) isHighLikelihoodSplit = true; // Travel / Events / Outings >= Rs 500
  } else if (catLower.includes('grocery') || catLower.includes('shopping')) {
    if (amt >= 1000) isHighLikelihoodSplit = true; // Shared Groceries / Shopping >= Rs 1000
  }

  let splitBadgeHtml = '';
  if (t.split_state === 'pending' && !t.is_split) {
    splitBadgeHtml = `<button type="button" class="chip split-pending" onclick="openSplitDialog(${t.id})">Shared? Add split</button>`;
  }

  let repaymentBadgeHtml = '';
  if (t.is_repayment_candidate) {
    const cp = t.counterparty || merchant;
    repaymentBadgeHtml = `
      <div style="margin-top:4px;">
        <button onclick="promptRepaymentModal(${t.id})" class="btn-icon" style="height:22px; padding:0 8px; font-size:11px; font-weight:600; background:var(--accent-soft); color:var(--accent-primary); border:1px solid var(--border-strong); border-radius:4px; cursor:pointer; display:inline-flex; align-items:center; gap:4px;" title="Mark as repayment">
          Repayment ${isCredit ? 'from' : 'to'} ${escapeHtml(cp)}?
        </button>
      </div>
    `;
  } else if (categoryStr.toLowerCase() === 'repayments' || categoryStr.toLowerCase() === 'repayment') {
    const cp = t.person_name || t.counterparty || merchant;
    repaymentBadgeHtml = `
      <div style="font-size:11px; color:var(--accent-primary); margin-top:3px;">
        Repayment (${escapeHtml(cp)})
      </div>
    `;
  }

  // Tags pill HTML (Impeccable standard: Author-styled SVG tag pills & inline non-modal popover trigger)
  let tagsHtml = '<div style="display:flex; flex-wrap:wrap; align-items:center; gap:4px; margin-top:4px;">';
  const tagList = (t.tag_details && t.tag_details.length > 0)
    ? t.tag_details
    : (t.tags || []).map(name => {
        const found = (allTagsCache || []).find(tg => tg.name.toLowerCase() === name.toLowerCase());
        return found ? { id: found.id, name: found.name, color: found.color, icon: found.icon } : { id: name, name: name, color: '#6366F1', icon: 'tag' };
      });

  tagList.forEach(tg => {
    const tagIdentifier = tg.id !== undefined && tg.id !== null ? tg.id : tg.name;
    tagsHtml += `
      <span class="tag-pill" style="border-color:${safeColor(tg.color) || '#6366F1'};" title="Tag: ${escapeHtml(tg.name)}">
        <span style="display:inline-flex; align-items:center; color:${safeColor(tg.color) || '#6366F1'};">${getTagSvg(tg.icon, 11)}</span>
        <span>${escapeHtml(tg.name)}</span>
        <button onclick="removeTagFromTxn(${t.id}, ${jsArg(String(tagIdentifier))}, event)" class="tag-pill-remove" title="Remove tag">${SVG_ICONS.close}</button>
      </span>
    `;
  });
  tagsHtml += `<button class="btn-tag-action" onclick="toggleTagPopover(event, ${t.id})" title="Attach Tag">${SVG_ICONS.plus} Tag</button></div>`;

  let actionButtonsHtml = '';
  if (t.is_repayment_candidate) {
    actionButtonsHtml += `<button class="btn-icon-only" style="width:28px; height:28px; border-radius:4px; padding:0; display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--border-strong); background:var(--accent-soft); color:var(--accent-primary); cursor:pointer;" onclick="promptRepaymentModal(${t.id})" title="Mark as Repayment">₹</button>`;
  }
  if (isSplittable && !t.is_split) {
    actionButtonsHtml += `<button class="btn-icon-only" style="width:28px; height:28px; border-radius:4px; padding:0; display:inline-flex; align-items:center; justify-content:center; border:none; cursor:pointer;" onclick="openSplitDialog(${t.id})" title="Split Expense">${SVG_ICONS.split}</button>`;
  }
  if (showAction) {
    actionButtonsHtml += `<button class="btn-icon-only" style="width:28px; height:28px; margin-left:4px;" onclick="dismissTxnDirect(${t.id})" title="Dismiss as Non-Expense"><svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg></button>`;
  }

  let debugButtonsHtml = '';
  if (isDevDebugMode()) {
    const hasNote = Boolean(t.notes);
    const notePreview = hasNote ? (t.notes.length > 25 ? t.notes.substring(0, 22) + '...' : t.notes) : '';
    debugButtonsHtml = `
      <div style="display:inline-flex; align-items:center; gap:4px; margin-top:4px;">
        <button onclick="openRawMessageDebug(${t.id})" class="btn-debug-action" title="Inspect Raw Inbound SMS/Payload & Parser Diagnostics">Raw</button>
        <button onclick="openDevNotesModal(${t.id})" class="btn-debug-action btn-debug-notes ${hasNote ? 'debug-has-note' : ''}" title="${hasNote ? 'Edit Notes: ' + escapeHtml(t.notes) : 'Add Classification Feedback Note'}">
          ${hasNote ? 'Note: ' + escapeHtml(notePreview) : 'Add note'}
        </button>
      </div>
    `;
  }

  return `
    <tr>
      <td class="merchant-cell">
        ${nameButton(t, merchant)}
        ${noteHtml(t)}
        ${setAsideNote(t)}
        ${locationBadgeHtml}
        ${splitBadgeHtml}
        ${repaymentBadgeHtml}
        ${tagsHtml}
        ${debugButtonsHtml}
      </td>
      <td>${categoryControl(t)}</td>
      <td>${escapeHtml(issuerStr)}</td>
      <td class="nowrap">${dateFormatted}${timeHtml(t)}</td>
      <td class="amount-text num${isCredit ? ' credit' : ''}">${amountHtml(t)}</td>
      <td class="actions">${actionButtonsHtml}</td>
    </tr>
  `;
}

function renderMobileTransactionCard(t) {
  const merchant = t.merchant_clean || t.merchant_raw || 'Transaction';
  const amountFormatted = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(t.amount_inr);
  const dateFormatted = t.transacted_at_utc ? new Date(t.transacted_at_utc).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric' }) : '';
  const categoryStr = t.category || 'Uncategorized';
  const issuerStr = t.issuer || 'Bank';

  let locationBadgeHtml = t.location_name 
    ? `<div style="font-size:11px; color:var(--text-secondary); margin-top:2px; display:flex; align-items:center; gap:4px;"><span style="color:var(--accent-warning); display:inline-flex; align-items:center;">${SVG_ICONS.location}</span> ${escapeHtml(t.location_name)}</div>`
    : '';

  const nonSplittable = ['Transfers & Payments', 'Transfers', 'Transfer', 'Rewards & Cashback', 'Loans', 'Loan', 'Family Support', 'Set aside'];
  const isCredit = t.transaction_type === 'credit';
  const isEligibleCategory = !nonSplittable.includes(categoryStr);
  const isSplittable = !isCredit && !t.from_set_aside && isEligibleCategory && (t.amount_inr > 0) && t.issuer !== 'No bank message';

  let splitControlsHtml = '';
  if (t.split_state === 'pending' && !t.is_split) {
    splitControlsHtml = `<button type="button" class="chip split-pending" onclick="openSplitDialog(${t.id})">Shared? Add split</button>`;
  }

  const mobScissorBtn = (isSplittable && !t.is_split)
    ? `<button type="button" class="btn-icon mob-split" aria-label="Split expense" onclick="openSplitDialog(${t.id})" title="Split Expense">${SVG_ICONS.split}</button>`
    : '';

  let mobTagsHtml = '<div class="mob-tags">';
  const mobTagList = (t.tag_details && t.tag_details.length > 0)
    ? t.tag_details
    : (t.tags || []).map(name => {
        const found = (allTagsCache || []).find(tg => tg.name.toLowerCase() === name.toLowerCase());
        return found ? { id: found.id, name: found.name, color: found.color, icon: found.icon } : { id: name, name: name, color: '#6366F1', icon: 'tag' };
      });

  mobTagList.forEach(tg => {
    const tagIdentifier = tg.id !== undefined && tg.id !== null ? tg.id : tg.name;
    mobTagsHtml += `
      <span class="tag-pill" style="border-color:${safeColor(tg.color) || '#6366F1'}; font-size:10px; padding:1px 5px;" title="Tag: ${escapeHtml(tg.name)}">
        <span style="display:inline-flex; align-items:center; color:${safeColor(tg.color) || '#6366F1'};">${getTagSvg(tg.icon, 10)}</span>
        <span>${escapeHtml(tg.name)}</span>
        <button onclick="removeTagFromTxn(${t.id}, ${jsArg(String(tagIdentifier))}, event)" class="tag-pill-remove" title="Remove tag">${SVG_ICONS.close}</button>
      </span>
    `;
  });
  mobTagsHtml += `<button class="btn-tag-action" style="font-size:10px; padding:1px 5px;" onclick="toggleTagPopover(event, ${t.id})" title="Attach Tag">${SVG_ICONS.plus} Tag</button></div>`;

  let mobRepaymentBadgeHtml = '';
  if (t.is_repayment_candidate) {
    const cp = t.counterparty || merchant;
    mobRepaymentBadgeHtml = `
      <div style="margin-top:4px;">
        <button onclick="promptRepaymentModal(${t.id})" class="btn-icon" style="height:22px; padding:0 8px; font-size:11px; font-weight:600; background:var(--accent-soft); color:var(--accent-primary); border:1px solid var(--border-strong); border-radius:4px; cursor:pointer;" title="Mark as repayment">
          Repayment ${isCredit ? 'from' : 'to'} ${escapeHtml(cp)}?
        </button>
      </div>
    `;
  } else if (categoryStr.toLowerCase() === 'repayments' || categoryStr.toLowerCase() === 'repayment') {
    const cp = t.person_name || t.counterparty || merchant;
    mobRepaymentBadgeHtml = `
      <div style="font-size:11px; color:var(--accent-primary); margin-top:3px;">
        Repayment (${escapeHtml(cp)})
      </div>
    `;
  }

  let mobDebugHtml = '';
  if (isDevDebugMode()) {
    const hasNote = Boolean(t.notes);
    mobDebugHtml = `
      <div style="display:flex; align-items:center; gap:6px; margin-top:6px; padding-top:4px; border-top:1px dashed var(--border-subtle);">
        <button onclick="openRawMessageDebug(${t.id})" class="btn-debug-action" style="font-size:10px;">Raw</button>
        <button onclick="openDevNotesModal(${t.id})" class="btn-debug-action btn-debug-notes ${hasNote ? 'debug-has-note' : ''}" style="font-size:10px;">
          ${hasNote ? 'Edit Note' : 'Add note'}
        </button>
        ${hasNote ? `<span style="font-size:10px; color:var(--accent-warning); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:140px;">${escapeHtml(t.notes)}</span>` : ''}
      </div>
    `;
  }

  return `
    <div class="mobile-txn-card">
      <div class="mobile-txn-top">
        <span class="mobile-txn-merchant">
          ${nameButton(t, merchant)}
          ${noteHtml(t)}
          ${setAsideNote(t)}
          ${locationBadgeHtml}
          ${mobRepaymentBadgeHtml}
        </span>
        <span class="mobile-txn-amount${isCredit ? ' credit' : ''}">${amountHtml(t)}</span>
      </div>
      <div class="mobile-txn-bottom">
        <div class="mobile-txn-tags">
          <span class="mob-meta">${categoryControl(t)} · ${escapeHtml(issuerStr)}</span>
          ${mobScissorBtn}
          ${mobTagsHtml}
        </div>
        <span class="mob-date">${dateFormatted}${timeHtml(t)}</span>
      </div>
      ${mobDebugHtml}
      ${splitControlsHtml}
    </div>
  `;

}

async function loadUnreviewedQueue() {
  try {
    unreviewedCache = await getJson('/categories/unreviewed?limit=500', loadUnreviewedQueue) || [];
    showRepaymentBanner();
    renderReviewQueue();
  } catch (err) {
    console.warn('Failed loading unreviewed queue:', err);
  }
}

// Rows stay open across refreshes; removals wait a few seconds so they can be undone
const openReviewRows = new Set();
const pendingDismissals = new Map();
const TRASH_ICON = '<svg width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>';

function renderReviewQueue() {
  const container = document.getElementById('unreviewedCardsContainer');
  const items = unreviewedCache.filter(t => !pendingDismissals.has(t.id));
  document.getElementById('reviewQueueBadge').textContent = `${items.length} to review`;

  if (items.length === 0) {
    container.innerHTML = `<div class="empty" data-loader="loadUnreviewedQueue">Nothing to review. Every transaction has a category.</div>`;
    return;
  }

  // One question per merchant: answering it settles that merchant's other entries too
  const groups = new Map();
  items.forEach(t => {
    const key = (!t.own_name && (t.merchant_clean || '').toLowerCase()) || `#${t.id}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(t);
  });

  const money = v => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(v);
  const day = t => t.transacted_at_utc ? new Date(t.transacted_at_utc).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short' }) : '';
  const sum = list => list.reduce((total, t) => total + ownAmount(t), 0);
  // Money out first, biggest first: those change the category totals most
  const rows = [...groups].map(([key, list]) => {
    const debits = list.filter(t => t.transaction_type !== 'credit');
    return { key, list, out: sum(debits), in: debits.length ? 0 : sum(list) };
  }).sort((a, b) => b.out - a.out || b.in - a.in);

  const focused = document.activeElement?.closest?.('.review-row')?.dataset.key;

  container.innerHTML = rows.map(({ key, list, out, in: received }) => {
    const t = list[0];
    const merchant = t.merchant_clean || t.merchant_raw || 'Unknown merchant';
    const named = !t.own_name && t.merchant_clean && t.merchant_clean.toLowerCase() !== 'transaction';
    const last = t.suggested_category;
    const meta = [t.issuer, list.length > 1 ? `${list.length} entries` : day(t), last === 'Set aside' ? 'your monthly set-aside?' : last ? (t.own_name ? `usually ${last}` : `last time: ${last}`) : ''].filter(Boolean).join(' · ');
    const categories = t.transaction_type === 'credit'
      ? [['Salary', 'Salary'], ['Dividends & Interest', 'Dividends'], ['Other Income', 'Other income'], ['Repayments', 'Repayment'], ['Pass-through', 'Pass-through'], ['Shared Contribution', 'Shared contribution'], ['Self Transfer', 'Own transfer']]
      : [['Food & Dining', 'Food'], ['Grocery', 'Grocery'], ['Shopping & E-Commerce', 'Shopping'], ['Travel & Commute', 'Travel'], ['Fuel', 'Fuel'], ['Loans', 'Loans'], ['Repayments', 'Repayment'], ['Pass-through', 'Pass-through'], ['Self Transfer', 'Own transfer']];
    return `
      <details class="review-row" id="reviewCard_${t.id}" data-key="${escapeHtml(key)}" data-ids="${list.map(e => e.id).join(',')}"${openReviewRows.has(key) ? ' open' : ''}>
        <summary>
          <span class="review-name">${kindIcon(t.shown_kind)}${escapeHtml(t.own_name || t.person_name || merchant)}<small>${escapeHtml(meta)}</small></span>
          <span class="review-amount${out ? '' : ' credit'}">${out ? money(out) : '+' + money(received)}</span>
        </summary>
        <div class="review-body">
          ${t.is_repayment_candidate ? `
            <div class="review-note">
              <span>Was this ${money(t.amount_inr)} ${t.transaction_type === 'credit' ? 'from' : 'to'} ${escapeHtml(t.counterparty || merchant)} a repayment?</span>
              <button type="button" class="btn btn-primary" onclick="promptRepaymentModal(${t.id})">Mark repayment</button>
            </div>` : ''}
          ${t.raw_body ? `<div class="review-raw">${escapeHtml(t.raw_body)}</div>` : ''}
          ${last ? `<button type="button" class="btn btn-primary review-suggest" onclick="categorizeUnreviewed(${t.id}, ${jsArg(last)})">${last === 'Set aside' ? 'Set aside, my monthly transfer' : `${escapeHtml(last)}${t.own_name ? '' : ', like last time'}`}</button>` : ''}
          <div class="review-actions" role="group" aria-label="Category for ${escapeHtml(merchant)}">
            ${categories.map(([value, label]) => `<button type="button" class="chip" onclick="categorizeUnreviewed(${t.id}, ${jsArg(value)})">${label}</button>`).join('')}
            <button type="button" class="chip" onclick="openEditDialog(${t.id})">More…</button>
          </div>
          ${list.length > 1 ? `<label class="edit-check"><input type="checkbox" class="review-all" checked> Apply to all ${list.length} entries here</label>` : ''}
          ${named ? `<label class="edit-check"><input type="checkbox" class="review-remember"> Remember this for future entries from ${escapeHtml(merchant)}</label>` : ''}
          <div class="review-actions" role="group" aria-label="Split">
            ${t.is_split ? `<span class="muted">Split: your share ${money(t.my_share_inr)}, owed ${money(t.reimbursable_inr)}</span>` : ''}
            <button type="button" class="chip" onclick="openEntryName(${t.id})">${list.length > 1 ? 'Name the latest' : 'Name or note'}</button>
            <button type="button" class="chip" onclick="openSplitDialog(${t.id})">${t.is_split ? 'Change split' : list.length > 1 ? 'Split the latest' : 'Split'}</button>
          </div>
          <div>
            ${list.map(e => `
              <div class="list-row">
                <span>${day(e)} · ${e.transaction_type === 'credit' ? '+' : ''}${money(e.amount_inr)}</span>
                <button type="button" class="btn-icon review-remove" aria-label="Remove ${money(e.amount_inr)} on ${day(e)}: not an expense" onclick="dismissUnreviewed(${e.id})">${TRASH_ICON} Not an expense</button>
              </div>`).join('')}
          </div>
        </div>
      </details>
    `;
  }).join('');

  container.querySelectorAll('.review-row').forEach(row => {
    row.addEventListener('toggle', () => openReviewRows[row.open ? 'add' : 'delete'](row.dataset.key));
    if (row.dataset.key === focused) row.querySelector('summary').focus({ preventScroll: true });
  });
}

// Answers every entry in the row, and remembers the merchant only if the box is ticked
async function categorizeUnreviewed(txnId, category) {
  const row = document.getElementById(`reviewCard_${txnId}`);
  if (!row) return;
  const remember = Boolean(row.querySelector('.review-remember')?.checked);
  const all = row.querySelector('.review-all');
  const ids = !all || all.checked ? row.dataset.ids.split(',').map(Number) : [txnId];
  row.querySelectorAll('button').forEach(b => { b.disabled = true; });

  try {
    for (const id of ids) {
      const res = await fetch(`/api/v1/categories/${id}/assign`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category, remember })
      });
      if (!res.ok) throw new Error(res.status);
    }
    showToast(ids.length > 1 ? `Filed ${ids.length} entries` : 'Filed', 'success');
  } catch (err) {
    console.error('Failed to categorize:', err);
    showToast('Could not save that change', 'danger');
  }
  loadSummaryStats();
  loadRecentTransactions();
  loadUnreviewedQueue();
}

function dismissUnreviewed(txnId) {
  if (pendingDismissals.has(txnId)) return;
  pendingDismissals.set(txnId, setTimeout(() => sendDismissal(txnId), 8000));
  renderReviewQueue();
  const undo = showToast('Removed as not an expense', 'info', {
    label: 'Undo',
    ms: 8000,
    onClick: () => {
      clearTimeout(pendingDismissals.get(txnId));
      pendingDismissals.delete(txnId);
      renderReviewQueue();
    }
  });
  undo?.focus({ preventScroll: true });
}

async function sendDismissal(txnId) {
  clearTimeout(pendingDismissals.get(txnId));
  try {
    const res = await fetch(`/api/v1/categories/${txnId}/dismiss-non-transactional`, { method: 'POST', keepalive: true });
    if (!res.ok) throw new Error(res.status);
    unreviewedCache = unreviewedCache.filter(t => t.id !== txnId);
    pendingDismissals.delete(txnId);
    loadSummaryStats();
    loadRecentTransactions();
  } catch (err) {
    console.error('Failed to dismiss:', err);
    pendingDismissals.delete(txnId);
    renderReviewQueue();
    showToast('Could not remove that entry', 'danger');
  }
}

// Leaving the page within the undo window still removes what was removed
window.addEventListener('pagehide', () => [...pendingDismissals.keys()].forEach(sendDismissal));

async function dismissTxnDirect(txnId) {
  if (!confirm("Remove this one entry as not an expense?")) return;
  try {
    const res = await fetch(`/api/v1/categories/${txnId}/dismiss-non-transactional`, {
      method: 'POST'
    });
    if (!res.ok) throw new Error(res.status);
    loadSummaryStats();
    loadFullTransactions();
  } catch (err) {
    console.error('Failed to dismiss txn:', err);
    showToast('Could not remove that entry', 'danger');
  }
}

async function loadCategoryCatalog() {
  try {
    const [list, customList, types] = await Promise.all([
      getJson('/categories/catalog', loadCategoryCatalog),
      getJson('/categories/custom', loadCategoryCatalog),
      getJson('/categories/types', loadCategoryCatalog)
    ]);
    categoryList = list;
    typeOptions = null; // the filter's list is fetched again too
    const customMap = new Map(customList.map(c => [c.name.toLowerCase(), c]));

    updateCategoryFilter();

    const chip = c => {
      const own = customMap.get(c.toLowerCase());
      return `<div class="chip" style="cursor:default;"><span>${escapeHtml(c)}</span>
        ${own ? `<button type="button" class="btn-icon-only chip-delete" aria-label="Delete category ${escapeHtml(c)}" title="Delete" onclick="promptDeleteCustomCategory(${own.id})">${TRASH_ICON}</button>` : ''}</div>`;
    };
    // Set aside is a type of its own when filing, but the money counts as spent
    const spends = c => types.spending.includes(c) || c === 'Set aside';
    const mine = list.filter(c => customMap.has(c.toLowerCase()));
    const spending = [...mine, ...list.filter(c => spends(c) && !mine.includes(c))];
    const group = (name, about, names, extra = '') => `<div class="category-group">
      <div><h3>${name}</h3><p class="muted">${about}</p></div>
      <div class="chip-list">${names.map(chip).join('')}${extra}</div></div>`;
    document.getElementById('categoryCatalogList').innerHTML =
      group('Spending', 'Money you spent', spending, '<button type="button" class="chip chip-add" onclick="openCategoryDialog()">+ Add category</button>')
      + group('Income', 'Money you earned', types.income)
      + group('Neither', 'Only moved around, not in your totals', list.filter(c => !spending.includes(c) && !types.income.includes(c)));
  } catch (err) {
    console.warn('Failed to load category catalog:', err);
  }
}

// The small add and edit windows on Budgets and Categories
const categoryOptions = first => `<option value="">${first}</option>` + categoryList.map(c => `<option>${escapeHtml(c)}</option>`).join('');

function openFormDialog(title, onsubmit, fields, button, extra = '') {
  openPeopleDialog(title, `<form class="people-form" onsubmit="event.preventDefault(); ${onsubmit}">
    ${fields}
    <div id="peopleDialogError" class="form-error" role="alert"></div>
    <div class="dialog-actions">${extra}<button type="submit" class="btn btn-primary">${button}</button></div>
  </form>`);
}

// Saves, closes and reloads; a refusal stays in the window, beside what was typed
async function saveDialog(action) {
  const button = document.querySelector('#peopleDialogBody [type=submit]');
  button.disabled = true;
  try {
    await action();
    closePeopleDialog();
  } catch (err) {
    document.getElementById('peopleDialogError').textContent = err.message;
  } finally {
    button.disabled = false;
  }
}

function openCategoryDialog() {
  openFormDialog('Add category', 'saveCategory()', `
    <label for="newCategoryInput">Name</label>
    <input type="text" id="newCategoryInput" class="input-control" placeholder="For example Pets" required maxlength="40" autocomplete="off">`, 'Add');
  document.getElementById('newCategoryInput').focus();
}

function saveCategory() {
  return saveDialog(async () => {
    const { name } = await api('/categories', { name: document.getElementById('newCategoryInput').value.trim() });
    loadCategoryCatalog();
    showToast(`Added ${name}`, 'success');
  });
}

// One in use says where its entries go first, so none is left under a name that is gone
async function promptDeleteCustomCategory(id) {
  // Asked now: an entry may have been filed there since the page loaded
  const own = await api('/categories/custom').catch(err => showToast(err.message, 'danger'));
  const category = own?.find(c => c.id === id);
  if (!category) return own && loadCategoryCatalog(); // deleted somewhere else
  const { name, entries, used } = category;
  const proceed = document.getElementById('confirmDialogProceedBtn');
  document.getElementById('confirmDialogTitle').textContent = `Delete ${name}?`;
  const what = entries ? `${name} has ${entries} ${entries === 1 ? 'entry' : 'entries'}. Amounts stay as they are.`
    : 'It has no entries, but a rule or budget uses it.';
  document.getElementById('confirmDialogBody').innerHTML = !used ? 'Nothing uses it.' : `
    <p>${escapeHtml(what)}</p>
    <div class="person-picker" style="margin-top:12px;">
      <div id="moveCategoryToLabel" class="field-label">Move to</div>
      <button type="button" id="moveCategoryToButton" class="input-control picker-button" aria-haspopup="dialog" aria-expanded="false" aria-labelledby="moveCategoryToLabel moveCategoryToButton" onclick="openChoices('moveCategoryTo', 'Move to')">Choose a category</button>
      <select id="moveCategoryTo" onchange="document.getElementById('confirmDialogProceedBtn').disabled = !this.value" hidden></select>
    </div>
    <p class="muted" style="margin-top:8px;">Rules follow along. A budget set for ${escapeHtml(name)} is removed.</p>`;
  if (used) api('/categories/types').then(({ spending }) => {
    const select = document.getElementById('moveCategoryTo');
    if (!select) return;
    select.append(...spending.filter(c => c !== name).map(c => new Option(c, c)));
    select.selectedIndex = -1; // nothing is chosen for the user
  }).catch(() => showToast('Could not load the categories', 'danger'));
  proceed.disabled = used;
  proceed.textContent = used ? 'Move and delete' : 'Delete';
  proceed.onclick = () => executeDeleteCustomCategory(id);
  document.getElementById('confirmDialog').style.display = 'flex';
}

async function executeDeleteCustomCategory(id) {
  const to = document.getElementById('moveCategoryTo')?.value;
  const proceed = document.getElementById('confirmDialogProceedBtn');
  proceed.disabled = true;
  try {
    const { moved } = await api(`/categories/custom/${id}${to ? `?move_to=${encodeURIComponent(to)}` : ''}`, undefined, 'DELETE');
    closeConfirmDialog();
    await loadCategoryCatalog();
    refreshAfterSplit();
    showToast(moved ? `Deleted. ${moved} ${moved === 1 ? 'entry' : 'entries'} moved to ${to}` : 'Deleted', 'success');
  } catch (err) {
    showToast(err.message || 'Could not delete that category', 'danger');
  } finally {
    proceed.disabled = false;
  }
}

let budgetsShown = [];
async function loadBudgets() {
  try {
    budgetsShown = await getJson('/budgets', loadBudgets);
  } catch (err) {
    return; // the bar says so
  }
  document.getElementById('categoryBudgetsList').innerHTML = budgetsShown.map(b => {
    const left = b.monthly_budget_inr - b.spent_inr;
    const color = { exceeded: 'var(--accent-danger)', warning: 'var(--accent-warning)' }[b.status] || 'var(--accent-success)';
    return `<div class="list-row">
      <div class="budget-main">
        <div class="budget-line"><span>${escapeHtml(b.category)}</span>
          <span class="muted">${left < 0 ? `${money(-left)} over` : `${money(left)} left of`} ${money(b.monthly_budget_inr)}</span></div>
        <div class="progress-track"><div class="progress-fill" style="width:${Math.min(100, b.percentage)}%; background-color:${color};"></div></div>
      </div>
      <button type="button" class="chip" aria-label="Edit the ${escapeHtml(b.category)} budget" onclick="openBudgetDialog(${b.id})">Edit</button>
    </div>`;
  }).join('') || '<div class="empty" data-loader="loadBudgets">No budgets yet. Add one to see what is left each month.</div>';
}

function openBudgetDialog(id) {
  const budget = budgetsShown.find(b => b.id === id);
  openFormDialog(budget ? `${budget.category} budget` : 'Add budget', `saveBudget(${budget ? id : ''})`, `
    ${budget ? '' : `<label for="budgetCategory">Category</label>
    <select id="budgetCategory" class="input-control" required>${categoryOptions('Choose a category')}</select>`}
    <label for="budgetLimit">Limit for each month (₹)</label>
    <input type="number" id="budgetLimit" class="input-control" inputmode="decimal" min="0.01" step="0.01" required value="${budget ? budget.monthly_budget_inr : ''}">`,
    'Save', budget ? `<button type="button" class="btn btn-secondary" onclick="removeBudget(${id})">Remove</button>` : '');
}

function saveBudget(id) {
  return saveDialog(async () => {
    const category = id ? budgetsShown.find(b => b.id === id).category : document.getElementById('budgetCategory').value;
    await api('/budgets', { category, monthly_budget_inr: Number(document.getElementById('budgetLimit').value) });
    loadBudgets();
    loadSummaryStats();
  });
}

function removeBudget(id) {
  const { category, monthly_budget_inr } = budgetsShown.find(b => b.id === id);
  const reload = () => { loadBudgets(); loadSummaryStats(); };
  return saveDialog(async () => {
    await api(`/budgets/${id}`, undefined, 'DELETE');
    reload();
    offerPutBack(`Removed the ${category} budget`, () => api('/budgets', { category, monthly_budget_inr }), reload);
  });
}

// For a removal that one more request puts back exactly
function offerPutBack(message, restore, reload) {
  showToast(message, 'info', { label: 'Undo', ms: 8000, onClick: () => restore().then(reload).catch(err => showToast(err.message, 'danger')) });
}

let rulesData = [];
const openRuleGroups = new Set();

async function loadMerchantRules() {
  try {
    rulesData = await getJson('/rules/merchant', loadMerchantRules);
  } catch (err) {
    return; // the bar says so
  }
  rulesData.sort((x, y) => x.merchant_pattern.localeCompare(y.merchant_pattern));
  showRules();
}

// Rules are kept in small letters
const ruleName = r => r.merchant_pattern.replace(/(^|\s)\S/g, letter => letter.toUpperCase());

// One row for each category, the fullest first. A search opens the rows it finds something in
function showRules() {
  const wanted = document.getElementById('ruleSearch').value.trim().toLowerCase();
  const groups = new Map();
  rulesData.filter(r => `${r.merchant_pattern}\n${r.target_category}`.toLowerCase().includes(wanted))
    .forEach(r => groups.set(r.target_category, [...(groups.get(r.target_category) || []), r]));
  const ordered = [...groups].sort(([a, x], [b, y]) => y.length - x.length || a.localeCompare(b));
  document.getElementById('ruleSearchField').hidden = !rulesData.length;
  document.getElementById('merchantRulesList').innerHTML = ordered.map(([category, rules], i) => {
    const open = Boolean(wanted) || openRuleGroups.has(category);
    return `<div class="rule-group">
      <button type="button" class="list-button rule-row" aria-expanded="${open}" aria-controls="ruleGroup${i}" onclick="toggleRuleGroup(this, ${jsArg(category)})">
        <span class="rule-category">${escapeHtml(category)}</span>
        <span class="rule-names muted">${escapeHtml(rules.map(ruleName).join(', '))}</span>
        <span class="rule-count muted">${rules.length}</span>
        <span class="rule-arrow" aria-hidden="true">›</span>
      </button>
      <div id="ruleGroup${i}" class="chip-list" ${open ? '' : 'hidden'}>${rules.map(r => `<div class="chip" style="cursor:default;"><span>${escapeHtml(ruleName(r))}</span>
        <button type="button" class="btn-icon-only chip-delete" aria-label="Stop filing ${escapeHtml(ruleName(r))} automatically" title="Remove" onclick="promptDeleteRule(${r.id})">✕</button></div>`).join('')}</div>
    </div>`;
  }).join('') || `<div class="empty" data-loader="loadMerchantRules">${wanted ? 'Nothing matches that. Try part of the name or the category.' : 'None yet. Add a shop to have its payments filed for you.'}</div>`;
}

function toggleRuleGroup(button, category) {
  const open = button.getAttribute('aria-expanded') !== 'true';
  button.setAttribute('aria-expanded', open);
  button.nextElementSibling.hidden = !open;
  openRuleGroups[open ? 'add' : 'delete'](category);
}

function openRuleDialog() {
  openFormDialog('Add a shop', 'saveRule()', `
    <label for="ruleName">Name, exactly as it shows in Transactions</label>
    <input type="text" id="ruleName" class="input-control" placeholder="For example Instamart" required autocomplete="off">
    <label for="ruleCategory">Always file it under</label>
    <select id="ruleCategory" class="input-control" required>${categoryOptions('Choose a category')}</select>`, 'Save');
  document.getElementById('ruleName').focus();
}

function saveRule() {
  return saveDialog(async () => {
    const merchant_pattern = document.getElementById('ruleName').value.trim();
    const rule = await api('/rules/merchant', { merchant_pattern, target_category: document.getElementById('ruleCategory').value });
    showToast(rule.matched_count
      ? `Saved. ${rule.updated_count} earlier ${rule.updated_count === 1 ? 'entry' : 'entries'} changed; any you filed yourself stay as they are.`
      : `Saved, but no entry has exactly the name "${merchant_pattern}" yet.`, rule.matched_count ? 'success' : 'info');
    openRuleGroups.add(rule.target_category); // so the new name can be seen
    loadMerchantRules();
    loadSummaryStats();
    loadRecentTransactions();
    loadUnreviewedQueue();
  });
}

function promptDeleteRule(id) {
  const rule = rulesData.find(r => r.id === id);
  const proceed = document.getElementById('confirmDialogProceedBtn');
  document.getElementById('confirmDialogTitle').textContent = `Remove ${ruleName(rule)}?`;
  document.getElementById('confirmDialogBody').textContent =
    `New payments to ${ruleName(rule)} will no longer go into ${rule.target_category} on their own. Payments you already have stay as they are.`;
  proceed.textContent = 'Remove';
  proceed.disabled = false;
  proceed.onclick = () => deleteMerchantRule(rule);
  document.getElementById('confirmDialog').style.display = 'flex';
}

async function deleteMerchantRule(rule) {
  const { id, merchant_pattern, target_category } = rule;
  closeConfirmDialog();
  try {
    await api(`/rules/merchant/${id}`, undefined, 'DELETE');
  } catch (err) {
    return showToast(err.message, 'danger');
  }
  loadMerchantRules();
  // Deleting changed no entry, so putting it back must not either
  offerPutBack(`${ruleName(rule)} is no longer filed automatically`,
    () => api('/rules/merchant', { merchant_pattern, target_category, past_entries: false }), loadMerchantRules);
}

// A value passed to a handler written inside an HTML attribute: a JS string, then HTML-escaped
function jsArg(value) {
  return escapeHtml(JSON.stringify(String(value ?? '')));
}

function safeColor(value) {
  return /^#[0-9a-fA-F]{3,8}$/.test(value || '') ? value : '';
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

let trendData = null;
const rupees = v => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(v);
const monthName = (key, style = 'short') => new Date(`${key}-01T00:00:00`).toLocaleDateString('en-IN', { month: style, year: 'numeric' });

async function loadAnalyticsTrends(month) {
  try {
    const wanted = month || document.getElementById('trendMonth').value;
    trendData = await getJson(`/analytics/spending${wanted ? `?month=${encodeURIComponent(wanted)}` : ''}`, loadAnalyticsTrends);
    renderTrends();
  } catch (err) {
    console.warn('Failed to load trends:', err);
  }
}

function renderTrends() {
  const d = trendData;
  document.getElementById('trendEmpty').hidden = d.months.length > 0;
  document.getElementById('trendEmpty').textContent = 'No spending recorded yet.';
  document.getElementById('trendBody').hidden = d.months.length === 0;
  if (!d.months.length) return;

  const select = document.getElementById('trendMonth');
  select.innerHTML = [...d.months].reverse().map(m => `<option value="${m.key}">${monthName(m.key, 'long')}</option>`).join('');
  select.value = d.selected;

  const now = d.months.find(m => m.key === d.selected);
  const spent = d.daily.current.at(-1) || 0;
  const before = d.previous ? d.daily.previous[Math.min(d.running ? d.days : d.daily.previous.length, d.daily.previous.length) - 1] : null;
  const uncategorized = now.categories.Uncategorized || 0;
  const share = now.total ? Math.round(uncategorized / now.total * 100) : 0;
  const span = d.running ? `1–${d.days} ${monthName(d.selected)}` : monthName(d.selected);
  const versus = d.previous ? (d.running ? `the same days of ${monthName(d.previous)}` : monthName(d.previous)) : '';

  const tiles = [
    [`Spent, ${span}`, rupees(spent), ''],
    ['Against the month before', before ? `${spent >= before ? '▲' : '▼'} ${Math.abs(Math.round((spent - before) / before * 100))}%` : '—',
      before ? `${rupees(Math.abs(spent - before))} ${spent >= before ? 'more' : 'less'} than ${versus}` : 'No earlier month to compare'],
    ['Average a day', rupees(spent / d.days), `over ${d.days} days`]
  ];
  document.getElementById('trendTiles').innerHTML = tiles.map(([label, value, note]) => `
    <div class="metric-card"><div class="metric-label">${label}</div><div class="metric-value">${value}</div><div class="trend-sub">${note}</div></div>`).join('');

  const note = document.getElementById('trendNote');
  note.hidden = share === 0;
  note.innerHTML = `${share}% of this month's spending has no category yet, so the category views cover the other ${100 - share}%.
    <button type="button" class="link" onclick="showSection('review')">Categorize in Review</button>`;

  renderTrendDaily();
  renderTrendMonths();
  renderTrendChange(versus);
  renderTrendMerchants();
  renderTrendMoved(now);
}

// Cumulative line: this month over the month before, drawn at the real width
function renderTrendDaily() {
  const d = trendData;
  const box = document.getElementById('trendDaily');
  const width = box.clientWidth;
  if (!width) return;
  const height = 220, left = 44, right = 8, top = 10, bottom = 22;
  const current = d.daily.current, previous = d.daily.previous;
  const span = Math.max(d.days_in_month, previous.length);
  const peak = Math.max(...current, ...previous, 1);
  const unit = 10 ** Math.floor(Math.log10(peak / 3));
  const step = [1, 2, 2.5, 5, 10].map(n => n * unit).find(n => n * 3 >= peak);
  const max = step * 3;
  const x = day => left + (day - 1) / (span - 1) * (width - left - right);
  const y = v => top + (1 - v / max) * (height - top - bottom);
  const path = line => line.map((v, i) => `${i ? 'L' : 'M'}${x(i + 1).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const short = v => v >= 100000 ? `${+(v / 100000).toFixed(1)}L` : v >= 1000 ? `${+(v / 1000).toFixed(1)}k` : v;

  const thisName = monthName(d.selected);
  const lastName = d.previous ? monthName(d.previous) : null;
  box.innerHTML = `
    <div class="trend-legend">
      <span><i style="background:var(--accent-primary)"></i>${thisName}</span>
      ${lastName ? `<span><i style="background:var(--text-muted)"></i>${lastName}</span>` : ''}
    </div>
    <svg width="${width}" height="${height}" role="img" tabindex="0" aria-label="Cumulative spending by day, ${thisName}${lastName ? ' and ' + lastName : ''}. Use left and right arrows to read each day.">
      ${[0, 1, 2, 3].map(i => `<line x1="${left}" x2="${width - right}" y1="${y(step * i)}" y2="${y(step * i)}" class="trend-grid"/><text x="${left - 6}" y="${y(step * i) + 4}" text-anchor="end">${short(step * i)}</text>`).join('')}
      ${[1, 8, 15, 22, span].map(day => `<text x="${x(day)}" y="${height - 6}" text-anchor="${day === 1 ? 'start' : day === span ? 'end' : 'middle'}">${day}</text>`).join('')}
      ${previous.length ? `<path d="${path(previous)}" fill="none" stroke="var(--text-muted)" stroke-width="2" stroke-linejoin="round"/>` : ''}
      <path d="${path(current)}" fill="none" stroke="var(--accent-primary)" stroke-width="2.5" stroke-linejoin="round"/>
      <circle cx="${x(current.length)}" cy="${y(current.at(-1) || 0)}" r="4" fill="var(--accent-primary)"/>
      <line class="trend-cursor" y1="${top}" y2="${height - bottom}" x1="-9" x2="-9"/>
    </svg>
    <div class="trend-readout" aria-live="polite"></div>`;

  const svg = box.querySelector('svg');
  let day = current.length;
  const read = next => {
    day = Math.min(span, Math.max(1, next));
    svg.querySelector('.trend-cursor').setAttribute('x1', x(day));
    svg.querySelector('.trend-cursor').setAttribute('x2', x(day));
    const parts = [`Day ${day}`];
    if (day <= current.length) parts.push(`${thisName} ${rupees(current[day - 1])}`);
    if (day <= previous.length) parts.push(`${lastName} ${rupees(previous[day - 1])}`);
    box.querySelector('.trend-readout').textContent = parts.join(' · ');
  };
  svg.onpointermove = svg.onpointerdown = e => read(Math.round((e.clientX - svg.getBoundingClientRect().left - left) / (width - left - right) * (span - 1)) + 1);
  svg.onkeydown = e => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); read(day + (e.key === 'ArrowLeft' ? -1 : 1)); }
  };
  read(day);
}

// Colour belongs to the category: ranked over all months, so picking a month repaints nothing
function topCategories(months, count = 5) {
  const totals = {};
  months.forEach(m => Object.entries(m.categories).forEach(([c, v]) => { if (c !== 'Uncategorized') totals[c] = (totals[c] || 0) + v; }));
  return Object.keys(totals).sort((a, b) => totals[b] - totals[a]).slice(0, count);
}

function trendSeries() {
  const named = topCategories(trendData.months);
  return [
    ...named.map((c, i) => ({ name: c, color: `var(--series-${i + 1})`, value: m => m.categories[c] || 0 })),
    { name: 'Other categories', color: 'var(--series-other)', value: m => Object.entries(m.categories).reduce((sum, [c, v]) => sum + (c === 'Uncategorized' || named.includes(c) ? 0 : v), 0) },
    { name: 'Uncategorized', color: 'var(--series-none)', value: m => m.categories.Uncategorized || 0 }
  ];
}

function renderTrendMonths() {
  const showNone = document.getElementById('trendShowUncat').checked;
  const series = trendSeries().filter(s => showNone || s.name !== 'Uncategorized');
  const months = [...trendData.months].reverse().slice(0, 6);
  const sum = m => series.reduce((total, s) => total + s.value(m), 0);
  const max = Math.max(...months.map(sum), 1);
  const used = series.filter(s => months.some(m => s.value(m) > 0));

  document.getElementById('trendMonths').innerHTML = `
    ${months.map(m => `
      <div class="trend-month">
        <div class="trend-line"><span class="strong">${monthName(m.key)}</span><span>${rupees(sum(m))}${showNone ? '' : ' categorized'}</span></div>
        <div class="trend-stack" style="width:${sum(m) / max * 100}%" role="img" aria-label="${escapeHtml(used.filter(s => s.value(m)).map(s => `${s.name} ${rupees(s.value(m))}`).join(', '))}">
          ${used.filter(s => s.value(m) > 0).map(s => `<span style="flex:${s.value(m)}; background:${s.color}" data-name="${escapeHtml(s.name)}" data-amount="${rupees(s.value(m))}"></span>`).join('')}
        </div>
      </div>`).join('')}
    <div class="trend-legend">${used.map(s => `<span><i style="background:${s.color}"></i>${escapeHtml(s.name)}</span>`).join('')}</div>
    <details class="trend-table">
      <summary>Show the figures</summary>
      <div class="trend-scroll"><table>
        <thead><tr><th>Category</th>${months.map(m => `<th class="num">${monthName(m.key)}</th>`).join('')}</tr></thead>
        <tbody>${used.map(s => `<tr><th>${escapeHtml(s.name)}</th>${months.map(m => `<td class="num">${rupees(s.value(m))}</td>`).join('')}</tr>`).join('')}</tbody>
      </table></div>
    </details>
    <div class="trend-tip" aria-hidden="true" hidden><span></span><strong></strong></div>`;
}

// Name and amount of the segment under the pointer; on touch, a tap shows it until the next tap or scroll
function showTrendTip(e) {
  const tip = document.querySelector('#trendMonths .trend-tip');
  if (!tip) return;
  const segment = e.target.closest?.('.trend-stack span');
  tip.hidden = !segment;
  if (!segment) return;
  tip.children[0].textContent = segment.dataset.name;
  tip.children[1].textContent = segment.dataset.amount;
  const bar = segment.getBoundingClientRect();
  const half = tip.offsetWidth / 2;
  const above = bar.top - tip.offsetHeight - 6;
  tip.style.left = `${Math.max(8, Math.min(e.clientX - half, document.documentElement.clientWidth - half * 2 - 8))}px`;
  tip.style.top = `${above < 8 ? bar.bottom + 6 : above}px`;
}
document.addEventListener('pointermove', e => { if (e.pointerType !== 'touch') showTrendTip(e); });
document.addEventListener('click', showTrendTip);
document.addEventListener('scroll', () => {
  const tip = document.querySelector('#trendMonths .trend-tip');
  if (tip) tip.hidden = true;
}, { capture: true, passive: true });

function renderTrendChange(versus) {
  const d = trendData;
  document.getElementById('trendChange').innerHTML = `
    <p class="trend-sub">${d.previous ? `Compared with ${versus}` : 'No earlier month to compare'}</p>
    ${d.category_change.map(r => {
      const diff = r.current - r.previous;
      const change = !d.previous ? '' : !r.previous ? 'new' : Math.round(diff) === 0 ? 'no change'
        : `${diff > 0 ? '▲' : '▼'} ${rupees(Math.abs(diff))}${r.previous >= 500 ? ` (${Math.abs(Math.round(diff / r.previous * 100))}%)` : ''}`;
      return `<div class="trend-row${r.category === 'Uncategorized' ? ' muted' : ''}">
        <span>${escapeHtml(r.category)}</span><span class="strong">${rupees(r.current)}</span>
        <small></small><small>${change}</small>
      </div>`;
    }).join('')}`;
}

function trendBars(rows) {
  const max = Math.max(...rows.map(r => r.amount), 1);
  return rows.map(r => `
    ${r.open ? `<button type="button" class="trend-bar trend-open" onclick="${r.open}" title="View ${escapeHtml(r.name)} transactions">` : '<div class="trend-bar">'}
      <span class="trend-line"><span>${escapeHtml(r.name)}${r.note ? ` <small class="muted">${r.note}</small>` : ''}</span><span class="strong">${rupees(r.amount)}</span></span>
      <span class="trend-track"><span style="width:${Math.max(r.amount / max * 100, 1)}%; background:${r.color || 'var(--accent-primary)'}"></span></span>
    ${r.open ? '</button>' : '</div>'}`).join('');
}

function renderTrendMerchants() {
  document.getElementById('trendMerchants').innerHTML = trendData.merchants.length
    ? trendBars(trendData.merchants.map(m => ({ ...m, open: `openMerchant(${jsArg(m.name)})`, note: m.count > 1 ? `${m.count} payments` : '' })))
    : '<div class="empty">No spending this month.</div>';
}

function renderTrendMoved(month) {
  const moved = Object.entries(month.moved).sort((a, b) => b[1] - a[1]);
  const labels = { 'Self Transfer': 'Transfers to your own accounts', 'Card Bill Payment': 'Card bill payments', 'Investment': 'Investments', 'Cash Withdrawal': 'Cash withdrawals', 'Shared Contribution': 'Shared contributions' };
  document.getElementById('trendMoved').innerHTML = `
    <p class="trend-sub">Money out of your accounts in ${monthName(month.key)}. Only the first line counts as spending.</p>
    ${trendBars([{ name: 'Spending', amount: month.total }, ...moved.map(([c, v]) => ({ name: labels[c] || c, amount: v, color: 'var(--series-none)' }))])}`;
}

let trendResize;
window.addEventListener('resize', () => {
  clearTimeout(trendResize);
  trendResize = setTimeout(() => { if (trendData?.months.length) renderTrendDaily(); }, 150);
});



// ==========================================================================
// TRIPS & TAGS CLIENT LOGIC (Impeccable Standard: Utilitarian High-Density Ledger)
// ==========================================================================

let allTagsCache = [];
let currentActiveTrip = null;
let currentPopoverTxnId = null;

async function checkActiveTripBanner() {
  try {
    const data = await getJson('/tags/active-trip', checkActiveTripBanner);
    const banner = document.getElementById('activeTripBanner');
    if (!banner) return;

    if (data.active_trip) {
      currentActiveTrip = data.active_trip;
      const iconEl = document.getElementById('activeTripIcon');
      if (iconEl) iconEl.innerHTML = getTagSvg(currentActiveTrip.icon, 18);
      
      const nameEl = document.getElementById('activeTripName');
      if (nameEl) nameEl.textContent = currentActiveTrip.name;
      
      const startStr = currentActiveTrip.start_date ? tripTime(currentActiveTrip.start_date).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric' }) : '';
      const endStr = currentActiveTrip.end_date ? tripTime(currentActiveTrip.end_date).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric', year: 'numeric' }) : '';
      const totalSpendFmt = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(currentActiveTrip.total_spend_inr || 0);

      const datesEl = document.getElementById('activeTripDates');
      if (datesEl) {
        datesEl.textContent = `${startStr} – ${endStr} • ${totalSpendFmt} spent so far • Auto-tagging active`;
      }
      banner.style.display = 'flex';
    } else {
      currentActiveTrip = null;
      banner.style.display = 'none';
    }
  } catch (err) {
    console.warn('Failed to check active trip:', err);
  }
}

function viewActiveTripTransactions() {
  if (!currentActiveTrip) return;
  filterByTag(currentActiveTrip.name);
}

async function populateTagFilter() {
  try {
    allTagsCache = await getJson('/tags', populateTagFilter);

    const select = document.getElementById('tagFilter');
    if (!select) return;

    const currentVal = select.value;
    select.innerHTML = '<option value="">All tags</option>' + allTagsCache.map(t => `
      <option value="${escapeHtml(t.name)}">${escapeHtml(t.name)}</option>
    `).join('');

    if (currentVal && allTagsCache.some(t => t.name === currentVal)) {
      select.value = currentVal;
    }
    showActiveFilters();
  } catch (err) {
    console.warn('Failed to populate tag filter:', err);
  }
}

async function loadTripsAndTags() {
  const tableBody = document.getElementById('tagsTableBody');
  const mobileList = document.getElementById('tagsMobileList');
  if (!tableBody && !mobileList) return;

  try {
    allTagsCache = await getJson('/tags', loadTripsAndTags);

    if (!allTagsCache || allTagsCache.length === 0) {
      const emptyRow = `
        <tr>
          <td colspan="7" data-loader="loadTripsAndTags" style="text-align:center; padding:36px 16px; color:var(--text-muted);">
            <div style="font-weight:600; color:var(--text-secondary); margin-bottom:4px;">No trips or tags created yet</div>
            <div style="font-size:12px; margin-bottom:14px; max-width:400px; margin-left:auto; margin-right:auto;">
              Define an event tag with a start and end date to automatically tag incoming trip expenses.
            </div>
            <button class="btn btn-primary" onclick="toggleTripCreatorPanel(true)" style="height:32px; font-size:12px; display:inline-flex; align-items:center; gap:5px;">
              ${SVG_ICONS.plus} <span>New Trip / Tag</span>
            </button>
          </td>
        </tr>
      `;
      if (tableBody) tableBody.innerHTML = emptyRow;
      if (mobileList) mobileList.innerHTML = `<div data-loader="loadTripsAndTags" style="text-align:center; padding:24px; color:var(--text-muted); font-size:12px;">No trips or tags defined yet</div>`;
      return;
    }

    if (tableBody) {
      tableBody.innerHTML = allTagsCache.map(tag => renderTagTableRow(tag)).join('');
    }
    if (mobileList) {
      mobileList.innerHTML = allTagsCache.map(tag => renderTagMobileCard(tag)).join('');
    }
  } catch (err) {
    console.warn('Failed loading trips and tags:', err);
  }
}

function renderTagTableRow(tag) {
  const totalFormatted = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(tag.total_spend_inr || 0);

  // Date window
  let windowHtml = '<span style="font-size:12px; color:var(--text-muted);">Standard Tag</span>';
  if (tag.start_date && tag.end_date) {
    const startStr = tripTime(tag.start_date).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric' });
    const endStr = tripTime(tag.end_date).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric', year: 'numeric' });
    windowHtml = `
      <div style="display:inline-flex; align-items:center; gap:5px; font-size:12px; color:var(--text-secondary); font-family:var(--font-mono);">
        ${SVG_ICONS.calendar}
        <span>${startStr} – ${endStr}</span>
      </div>
    `;
  }

  // Status
  let statusHtml = '';
  if (tag.is_active_trip) {
    statusHtml = `<span class="status-pill status-cleared"><span class="pulse-dot"></span> Live Trip</span>`;
  } else if (tag.start_date && tag.end_date) {
    const now = new Date();
    const start = tripTime(tag.start_date);
    const end = tripTime(tag.end_date);
    if (now < start) {
      statusHtml = `<span class="status-pill status-pending">Scheduled</span>`;
    } else if (now > end) {
      statusHtml = `<span class="status-pill" style="background:rgba(100, 116, 139, 0.15); color:var(--text-muted); border:1px solid rgba(100, 116, 139, 0.3);">Concluded</span>`;
    } else {
      statusHtml = `<span class="status-pill status-cleared"><span class="pulse-dot"></span> Live Trip</span>`;
    }
  } else {
    statusHtml = `<span class="status-pill" style="background:rgba(100, 116, 139, 0.1); color:var(--text-secondary); border:1px solid var(--border-subtle);">Tag</span>`;
  }

  // Category breakdown
  let breakdownHtml = '<span style="font-size:11px; color:var(--text-muted); font-style:italic;">No expenses tagged</span>';
  if (tag.category_breakdown && tag.category_breakdown.length > 0) {
    const palette = ['#6366F1', '#10B981', '#F59E0B', '#F43F5E', '#06B6D4', '#64748B'];
    const segments = tag.category_breakdown.map((cat, idx) => {
      const col = palette[idx % palette.length];
      return `<div class="cat-dist-segment" style="width:${cat.percentage}%; background-color:${col};" title="${escapeHtml(cat.category)}: ₹${cat.amount_inr} (${cat.percentage}%)"></div>`;
    }).join('');

    const topCats = tag.category_breakdown.slice(0, 2).map((cat, idx) => {
      const col = palette[idx % palette.length];
      return `<span style="display:inline-flex; align-items:center; gap:4px; font-size:11px; color:var(--text-secondary);"><span style="width:6px; height:6px; border-radius:50%; background:${col};"></span>${escapeHtml(cat.category)} <strong style="font-family:var(--font-mono); font-weight:600; color:var(--text-primary); font-size:10px;">${cat.percentage}%</strong></span>`;
    }).join(' ');

    breakdownHtml = `
      <div style="display:flex; flex-direction:column; gap:4px;">
        <div class="cat-dist-bar">${segments}</div>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">${topCats}</div>
      </div>
    `;
  }

  return `
    <tr>
      <td>
        <div style="display:flex; align-items:center; gap:8px;">
          <div style="width:28px; height:28px; border-radius:var(--radius-sm); background:rgba(99, 102, 241, 0.1); border:1px solid ${safeColor(tag.color) || 'var(--border-subtle)'}; display:flex; align-items:center; justify-content:center; color:${safeColor(tag.color) || 'var(--accent-primary)'}; flex-shrink:0;">
            ${getTagSvg(tag.icon, 14)}
          </div>
          <div>
            <div style="font-weight:600; color:var(--text-primary); font-size:13px;">${escapeHtml(tag.name)}</div>
            ${tag.description ? `<div style="font-size:11px; color:var(--text-muted);">${escapeHtml(tag.description)}</div>` : ''}
          </div>
        </div>
      </td>
      <td>${windowHtml}</td>
      <td>${statusHtml}</td>
      <td class="amount-text" style="font-family:var(--font-mono); font-weight:600;">${totalFormatted}</td>
      <td style="font-family:var(--font-mono); font-size:12px; color:var(--text-secondary);">${tag.transaction_count} txn${tag.transaction_count === 1 ? '' : 's'}</td>
      <td>${breakdownHtml}</td>
      <td style="text-align:right; white-space:nowrap;">
        <button class="btn btn-secondary btn-sm" style="height:28px; padding:0 8px; font-size:11px; margin-right:4px;" onclick="filterByTag(${jsArg(tag.name)})">View in Ledger</button>
        <button class="btn btn-secondary btn-sm" style="height:28px; padding:0 8px; font-size:11px; margin-right:4px;" onclick="editTagFromButton(${tag.id})">Edit</button>
        <button class="btn-icon-only" style="width:28px; height:28px;" onclick="openDeleteTagConfirm(${tag.id}, event)" title="Delete Tag">${SVG_ICONS.trash}</button>
      </td>
    </tr>
  `;
}

function renderTagMobileCard(tag) {
  const totalFormatted = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(tag.total_spend_inr || 0);

  let dateStr = 'Standard Tag';
  if (tag.start_date && tag.end_date) {
    const startStr = tripTime(tag.start_date).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric' });
    const endStr = tripTime(tag.end_date).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric' });
    dateStr = `${startStr} – ${endStr}`;
  }

  let statusBadge = tag.is_active_trip 
    ? `<span class="status-pill status-cleared" style="font-size:10px; padding:1px 6px;"><span class="pulse-dot"></span> Live</span>`
    : '';

  return `
    <div class="mobile-txn-card">
      <div class="mobile-txn-top">
        <div style="display:flex; align-items:center; gap:8px;">
          <div style="width:26px; height:26px; border-radius:var(--radius-sm); background:rgba(99, 102, 241, 0.1); border:1px solid ${safeColor(tag.color) || 'var(--border-subtle)'}; display:flex; align-items:center; justify-content:center; color:${safeColor(tag.color) || 'var(--accent-primary)'};">
            ${getTagSvg(tag.icon, 13)}
          </div>
          <div>
            <div style="font-weight:600; color:var(--text-primary); font-size:13px; display:flex; align-items:center; gap:6px;">
              ${escapeHtml(tag.name)}
              ${statusBadge}
            </div>
            <div style="font-size:11px; color:var(--text-muted);">${dateStr}</div>
          </div>
        </div>
        <div class="mobile-txn-amount">${totalFormatted}</div>
      </div>
      <div style="display:flex; justify-content:space-between; align-items:center; margin-top:8px; border-top:1px solid var(--border-subtle); padding-top:6px;">
        <span style="font-size:11px; color:var(--text-muted); font-family:var(--font-mono);">${tag.transaction_count} txns</span>
        <div style="display:flex; gap:6px;">
          <button class="btn btn-secondary btn-sm" style="height:26px; padding:0 8px; font-size:11px;" onclick="filterByTag(${jsArg(tag.name)})">View</button>
          <button class="btn btn-secondary btn-sm" style="height:26px; padding:0 8px; font-size:11px;" onclick="editTagFromButton(${tag.id})">Edit</button>
          <button class="btn-icon-only" style="width:26px; height:26px;" onclick="openDeleteTagConfirm(${tag.id}, event)" title="Delete Tag">${SVG_ICONS.trash}</button>
        </div>
      </div>
    </div>
  `;
}

function editTagFromButton(tagId) {
  const tag = allTagsCache.find(t => t.id === tagId);
  if (tag) toggleTripCreatorPanel(true, tag);
}

function filterByTag(tagName) {
  const select = document.getElementById('tagFilter');
  // A tag made a moment ago may not be among the choices yet, and would silently filter nothing
  if (![...select.options].some(o => o.value === tagName)) select.add(new Option(tagName, tagName));
  // All of the trip, not the part that an earlier filter lets through
  Object.values(FILTER_IDS).forEach(id => { document.getElementById(id).value = ''; });
  updateCategoryFilter();
  select.value = tagName;
  txDates = { range: 'all', from: '', to: '' };
  showSection('transactions');
}

let currentEditingTagId = null;

function toggleTripCreatorPanel(forceState, tagToEdit = null) {
  const panel = document.getElementById('tripCreatorPanel');
  if (!panel) return;

  const willShow = (forceState !== undefined) ? forceState : (panel.style.display === 'none' || panel.style.display === '');

  if (willShow) {
    const titleEl = document.getElementById('tagFormTitle');
    const editIdEl = document.getElementById('tagFormEditId');
    const nameEl = document.getElementById('tagFormName');
    const descEl = document.getElementById('tagFormDescription');
    const startEl = document.getElementById('tagFormStartDate');
    const endEl = document.getElementById('tagFormEndDate');
    const autoTagEl = document.getElementById('tagFormAutoTagActive');
    const iconHidden = document.getElementById('tagFormIcon');
    const colorHidden = document.getElementById('tagFormColor');
    const submitBtn = document.getElementById('btnSaveTagSubmit');
    const deleteBtn = document.getElementById('btnDeleteTagInPanel');

    if (tagToEdit) {
      currentEditingTagId = tagToEdit.id;
      if (titleEl) titleEl.textContent = 'Edit Trip / Tag';
      if (editIdEl) editIdEl.value = tagToEdit.id;
      if (nameEl) nameEl.value = tagToEdit.name;
      if (descEl) descEl.value = tagToEdit.description || '';
      if (startEl) startEl.value = tagToEdit.start_date ? tagToEdit.start_date.split('T')[0] : '';
      if (endEl) endEl.value = tagToEdit.end_date ? tagToEdit.end_date.split('T')[0] : '';
      if (autoTagEl) autoTagEl.checked = tagToEdit.auto_tag_active !== false;
      if (iconHidden) iconHidden.value = tagToEdit.icon || 'trip';
      if (colorHidden) colorHidden.value = tagToEdit.color || '#6366F1';
      if (submitBtn) submitBtn.textContent = 'Update Trip / Tag';
      if (deleteBtn) {
        deleteBtn.style.display = 'inline-flex';
        deleteBtn.textContent = 'Delete Tag';
        deleteBtn.dataset.confirming = 'false';
      }
    } else {
      currentEditingTagId = null;
      if (titleEl) titleEl.textContent = 'Create Trip / Event Tag';
      if (editIdEl) editIdEl.value = '';
      if (nameEl) nameEl.value = '';
      if (descEl) descEl.value = '';
      if (deleteBtn) deleteBtn.style.display = 'none';

      const tomorrow = new Date();
      tomorrow.setDate(tomorrow.getDate() + 1);
      const returnDate = new Date();
      returnDate.setDate(returnDate.getDate() + 5);

      if (startEl) startEl.value = tomorrow.toISOString().split('T')[0];
      if (endEl) endEl.value = returnDate.toISOString().split('T')[0];
      if (autoTagEl) autoTagEl.checked = true;
      if (iconHidden) iconHidden.value = 'trip';
      if (colorHidden) colorHidden.value = '#6366F1';
      if (submitBtn) submitBtn.textContent = 'Save Tag / Trip';
    }

    const currentIcon = iconHidden ? iconHidden.value : 'trip';
    const currentColor = colorHidden ? colorHidden.value : '#6366F1';

    document.querySelectorAll('#tagIconPicker .icon-btn-choice').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-icon') === currentIcon);
    });
    document.querySelectorAll('#tagColorPicker .swatch-btn').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-color') === currentColor);
    });

    panel.style.display = 'block';
    panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    if (nameEl) setTimeout(() => nameEl.focus(), 100);
  } else {
    panel.style.display = 'none';
  }
}

function selectTagIcon(btn) {
  document.querySelectorAll('#tagIconPicker .icon-btn-choice').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.getElementById('tagFormIcon').value = btn.getAttribute('data-icon');
}

function selectTagColor(btn) {
  document.querySelectorAll('#tagColorPicker .swatch-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.getElementById('tagFormColor').value = btn.getAttribute('data-color');
}

// Trip dates are stored as the clock in India shows them, with no zone written
const tripTime = value => new Date(value + '+05:30');

async function handleSaveTag(event) {
  event.preventDefault();

  const editId = document.getElementById('tagFormEditId').value;
  const name = document.getElementById('tagFormName').value.trim();
  const icon = document.getElementById('tagFormIcon').value;
  const color = document.getElementById('tagFormColor').value;
  const description = document.getElementById('tagFormDescription').value.trim();
  const startDate = document.getElementById('tagFormStartDate').value;
  const endDate = document.getElementById('tagFormEndDate').value;
  const autoTagActive = document.getElementById('tagFormAutoTagActive').checked;

  const payload = {
    name,
    icon,
    color,
    description: description || null,
    start_date: startDate ? startDate + 'T00:00:00' : null,
    end_date: endDate ? endDate + 'T23:59:59' : null,
    auto_tag_active: autoTagActive,
    apply_to_existing: true
  };

  try {
    let res;
    if (editId) {
      payload.reapply_date_range = true;
      res = await fetch(`/api/v1/tags/${editId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
    } else {
      res = await fetch('/api/v1/tags', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
    }

    if (!res.ok) {
      const err = await res.json();
      alert(err.detail || 'Failed to save tag');
      return;
    }

    toggleTripCreatorPanel(false);
    loadTripsAndTags();
    checkActiveTripBanner();
    populateTagFilter();
    loadRecentTransactions();
    loadFullTransactions();
  } catch (err) {
    console.error('Error saving tag:', err);
    showToast('Could not save that tag', 'danger');
  }
}

function handleDeleteFromPanel() {
  if (!currentEditingTagId) return;
  openDeleteTagConfirm(currentEditingTagId);
}

function openDeleteTagConfirm(tagId, event) {
  if (event) {
    event.stopPropagation();
    event.preventDefault();
  }
  const tag = (allTagsCache || []).find(t => t.id === tagId);
  const tagName = tag ? tag.name : `Tag #${tagId}`;
  const txnCount = tag ? (tag.transaction_count || 0) : 0;

  const modal = document.getElementById('confirmDialog');
  const titleEl = document.getElementById('confirmDialogTitle');
  const bodyEl = document.getElementById('confirmDialogBody');
  const proceedBtn = document.getElementById('confirmDialogProceedBtn');

  if (!modal || !proceedBtn) {
    executeDeleteTag(tagId);
    return;
  }

  if (titleEl) titleEl.textContent = 'Delete Tag';
  if (bodyEl) {
    bodyEl.innerHTML = `
      Are you sure you want to permanently delete the tag <strong style="color:var(--text-primary); font-weight:600;">"${escapeHtml(tagName)}"</strong>?<br><br>
      <span style="font-size:12px; color:var(--text-muted);">
        It is currently applied to <strong style="color:var(--text-primary);">${txnCount}</strong> transaction${txnCount === 1 ? '' : 's'}. 
        All transactions will remain in your ledger, but the tag will be removed.
      </span>
    `;
  }

  proceedBtn.disabled = false;
  proceedBtn.textContent = 'Delete Tag';
  proceedBtn.onclick = () => executeDeleteTag(tagId);
  modal.style.display = 'flex';
}

function closeConfirmDialog(event) {
  if (event && event.target && event.target.id !== 'confirmDialog' && !event.target.closest('.btn-icon-only') && !event.target.closest('.btn-secondary')) {
    return;
  }
  const modal = document.getElementById('confirmDialog');
  if (modal) modal.style.display = 'none';
}

// --- Repayment Dialog & Review Functions ---
let currentRepaymentTxn = null;

function promptRepaymentModal(txnId) {
  const t = recentTxnsCache.concat(allTxnsCache, unreviewedCache).find(x => x.id === txnId);
  if (!t) return showToast('That payment is no longer in the list. Refresh the page.', 'danger');
  const counterparty = t.counterparty || t.merchant_clean || 'Unknown';
  const amountInr = t.amount_inr;
  // Whose balance changes. A shared first name is only a guess, so it is asked outright
  const person = t.repayment_person_name || counterparty;
  const guess = t.repayment_person_name && !t.repayment_confirmed;

  // Money you send settles what you owe; money received settles what they owe
  const paid = t.transaction_type === 'debit';
  currentRepaymentTxn = { id: txnId, counterparty, amountInr };
  const modal = document.getElementById('repaymentDialog');
  const title = document.getElementById('repaymentDialogTitle');
  const body = document.getElementById('repaymentDialogBody');
  const confirmBtn = document.getElementById('btnConfirmRepayment');
  const dismissBtn = document.getElementById('btnDismissRepayment');

  if (!modal) return;

  const formattedAmount = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(amountInr);

  title.textContent = `Repayment ${paid ? 'to' : 'from'} ${person}?`;
  body.innerHTML = `
    <div style="display:flex; flex-direction:column; gap:12px;">
      <div style="display:flex; align-items:center; justify-content:space-between; padding:12px; background:var(--bg-app); border-radius:var(--radius-md); border:1px solid var(--border-subtle);">
        <div>
          <div style="font-size:11px; text-transform:uppercase; letter-spacing:0.05em; color:var(--text-muted);">${paid ? 'Money you sent' : 'Money received'}</div>
          <div style="font-weight:600; font-size:14px; color:var(--text-primary); margin-top:2px;">${escapeHtml(counterparty)}</div>
        </div>
        <div style="font-family:var(--font-mono); font-size:18px; font-weight:600; color:var(--accent-primary);">
          ${paid ? '' : '+'}${formattedAmount}
        </div>
      </div>
      <p style="margin:0; font-size:13px; color:var(--text-secondary); line-height:1.5;">
        You ${paid ? 'sent' : 'received'} <strong>${formattedAmount}</strong> ${paid ? 'to' : 'from'} <strong>${escapeHtml(counterparty)}</strong>. ${guess
          ? `Only the first name matches. Is this <strong>${escapeHtml(person)}</strong>, ${paid ? 'whom you owe' : 'who owes you'}?`
          : `Does it settle what ${paid ? `you owe ${escapeHtml(person)}` : `${escapeHtml(person)} owes you`}?`}
      </p>
      <div style="font-size:12px; color:var(--text-muted); padding:8px 10px; background:var(--accent-soft); border-radius:var(--radius-sm);">
        Confirming updates ${escapeHtml(person)}'s balance, and this is not counted as ${paid ? 'spending' : 'income'}.
      </div>
    </div>
  `;

  confirmBtn.onclick = async () => {
    try {
      confirmBtn.disabled = true;
      confirmBtn.textContent = 'Recording...';
      await api(`/transactions/${txnId}/repayment`, { person_id: t.repayment_person_id });
      closeRepaymentDialog();
      repaymentAnswered(txnId);
      showToast(`Marked ${formattedAmount} ${paid ? 'to' : 'from'} ${person} as Repayment`, 'success');
      await loadSummaryStats();
      await loadRecentTransactions();
      await loadFullTransactions();
      await loadUnreviewedQueue();
    } catch (e) {
      showToast('Error marking repayment: ' + e.message, 'danger');
    } finally {
      confirmBtn.disabled = false;
      confirmBtn.textContent = 'Mark as repayment';
    }
  };

  dismissBtn.onclick = async () => {
    try {
      dismissBtn.disabled = true;
      await api(`/transactions/${txnId}/dismiss_repayment`, undefined, 'POST');
      closeRepaymentDialog();
      repaymentAnswered(txnId);
      showToast('Kept as standard personal transfer.', 'info');
      await loadRecentTransactions();
      await loadFullTransactions();
      await loadUnreviewedQueue();
    } catch (e) {
      showToast('Could not save your answer: ' + e.message, 'danger');
    } finally {
      dismissBtn.disabled = false;
    }
  };

  modal.style.display = 'flex';
}

function closeRepaymentDialog(event) {
  if (event && event.target && event.target.id !== 'repaymentDialog' && !event.target.closest('.btn-icon-only') && !event.target.closest('#btnDismissRepayment')) {
    return;
  }
  const modal = document.getElementById('repaymentDialog');
  if (modal) modal.style.display = 'none';
  currentRepaymentTxn = null;
}

// The overview asks about the latest payment that looks like a repayment. "Not now" puts off
// the ones waiting at that moment, so a payment that arrives later still shows
const REPAYMENTS_LATER = 'passbook_repayments_later';

function repaymentCandidates() {
  const found = new Map(unreviewedCache.concat(recentTxnsCache).filter(t => t.is_repayment_candidate).map(t => [t.id, t]));
  return [...found.values()].sort((a, b) => b.transacted_at_utc.localeCompare(a.transacted_at_utc));
}

function showRepaymentBanner() {
  const later = JSON.parse(localStorage.getItem(REPAYMENTS_LATER) || '[]');
  const waiting = repaymentCandidates().filter(t => !later.includes(t.id));
  document.getElementById('repaymentBanner').hidden = waiting.length === 0;
  if (!waiting.length) return;
  const t = waiting[0];
  const what = `${money(t.amount_inr)} ${t.transaction_type === 'credit' ? 'from' : 'to'} ${t.counterparty || t.merchant_clean || 'Unknown'}`;
  document.getElementById('repaymentText').textContent = waiting.length === 1
    ? `Is ${what} a repayment?` : `${waiting.length} payments may be repayments. The latest is ${what}.`;
  document.getElementById('repaymentReview').onclick = () => promptRepaymentModal(t.id);
}

function putOffRepayments() {
  localStorage.setItem(REPAYMENTS_LATER, JSON.stringify(repaymentCandidates().map(t => t.id)));
  showRepaymentBanner();
  document.getElementById('pageTitle').focus({ preventScroll: true }); // its button is gone
}

// The question goes at once, without waiting for the lists to load again
function repaymentAnswered(txnId) {
  recentTxnsCache.concat(unreviewedCache).forEach(t => { if (t.id === txnId) t.is_repayment_candidate = false; });
  showRepaymentBanner();
}

// --- Development Debug Mode & Raw Message Inspector Functions ---
let currentDebugTxn = null;
let currentNotesTxnId = null;

function isDevDebugMode() {
  return localStorage.getItem('adultmoney_debug_mode') === 'true';
}

function toggleDebugMode(explicitState) {
  const current = isDevDebugMode();
  const next = explicitState !== undefined ? Boolean(explicitState) : !current;
  localStorage.setItem('adultmoney_debug_mode', next ? 'true' : 'false');
  updateDebugModeUI();
  // Re-render transactions views to display or remove debug action buttons
  loadRecentTransactions();
  const txSec = document.getElementById('sectionTransactions');
  if (txSec && txSec.style.display !== 'none') {
    loadFullTransactions();
  }
  const revSec = document.getElementById('sectionReviewQueue');
  if (revSec && revSec.style.display !== 'none') {
    loadUnreviewedQueue();
  }
  showToast(next ? 'Developer mode on' : 'Developer mode off', 'info');
}

function updateDebugModeUI() {
  const active = isDevDebugMode();
  const toggleBtn = document.getElementById('btnDebugModeToggle');
  const badge = document.getElementById('debugModeStatusBadge');
  const banner = document.getElementById('debugModeBanner');

  if (toggleBtn) {
    if (active) {
      toggleBtn.classList.add('active');
    } else {
      toggleBtn.classList.remove('active');
    }
  }
  if (badge) {
    badge.textContent = active ? 'ON' : 'OFF';
  }
  document.getElementById('moreDebugState').textContent = active ? 'ON' : 'OFF';
  if (banner) {
    banner.style.display = active ? 'flex' : 'none';
  }
}

async function openRawMessageDebug(txnId) {
  let t = (recentTxnsCache || []).concat(allTxnsCache || []).concat(unreviewedCache || []).find(x => x.id === txnId);
  if (!t) {
    try {
      const res = await fetch(`/api/v1/transactions/${txnId}`);
      if (res.ok) t = await res.json();
    } catch (e) {}
  }
  if (!t) {
    showToast('Transaction details unavailable', 'danger');
    return;
  }
  currentDebugTxn = t;

  const modal = document.getElementById('debugRawModal');
  if (!modal) return;

  document.getElementById('debugModalTxnId').textContent = `Txn #${t.id}`;
  document.getElementById('debugModalSender').textContent = t.raw_sender || t.issuer || '--';
  document.getElementById('debugModalTemplate').textContent = t.parsed_by_template_id || 'generic_fallback';
  document.getElementById('debugModalConfidence').textContent = `${Math.round((t.parser_confidence || 0) * 100)}%`;
  document.getElementById('debugModalRawMsgId').textContent = t.raw_message_id ? `#${t.raw_message_id}` : '--';

  const rawTextElem = document.getElementById('debugRawMessageText');
  rawTextElem.textContent = t.raw_body || '(No raw message body recorded)';

  const parsedBreakdown = document.getElementById('debugModalParsedBreakdown');
  parsedBreakdown.innerHTML = `
    <div><strong>Type:</strong> ${t.transaction_type} • <strong>Amount:</strong> ₹${t.amount_inr} • <strong>Category:</strong> ${escapeHtml(t.category || 'Uncategorized')}</div>
    <div><strong>Clean Merchant / Counterparty:</strong> ${escapeHtml(t.merchant_clean || t.counterparty || 'None')}</div>
    ${t.notes ? `<div style="margin-top:4px; color:#F59E0B;"><strong>Current Notes:</strong> ${escapeHtml(t.notes)}</div>` : ''}
  `;

  const btnOpenNotes = document.getElementById('btnDebugOpenNotesFromRaw');
  if (btnOpenNotes) {
    btnOpenNotes.onclick = () => {
      closeRawMessageDebug();
      openDevNotesModal(t.id);
    };
  }

  modal.style.display = 'flex';
}

function closeRawMessageDebug(event) {
  if (event && event.target && event.target.id !== 'debugRawModal' && !event.target.closest('.btn-icon-only')) {
    return;
  }
  const modal = document.getElementById('debugRawModal');
  if (modal) modal.style.display = 'none';
}

function copyRawMessageText() {
  if (!currentDebugTxn || !currentDebugTxn.raw_body) {
    showToast('No raw message to copy', 'warning');
    return;
  }
  navigator.clipboard.writeText(currentDebugTxn.raw_body).then(() => {
    showToast('Copied raw message to clipboard', 'success');
  }).catch(() => {
    showToast('Failed to copy to clipboard', 'danger');
  });
}

async function openDevNotesModal(txnId) {
  let t = (recentTxnsCache || []).concat(allTxnsCache || []).concat(unreviewedCache || []).find(x => x.id === txnId);
  if (!t) {
    try {
      const res = await fetch(`/api/v1/transactions/${txnId}`);
      if (res.ok) t = await res.json();
    } catch (e) {}
  }
  currentNotesTxnId = txnId;

  const modal = document.getElementById('debugNotesModal');
  if (!modal) return;

  document.getElementById('debugNotesTxnBadge').textContent = `Txn #${txnId}`;
  const input = document.getElementById('debugNotesInput');
  input.value = t && t.notes ? t.notes : '';

  modal.style.display = 'flex';
  setTimeout(() => input.focus(), 60);
}

function closeDevNotesModal(event) {
  if (event && event.target && event.target.id !== 'debugNotesModal' && !event.target.closest('.btn-icon-only')) {
    return;
  }
  const modal = document.getElementById('debugNotesModal');
  if (modal) modal.style.display = 'none';
  currentNotesTxnId = null;
}

function insertNotesPreset(presetText) {
  const input = document.getElementById('debugNotesInput');
  if (!input) return;
  if (!input.value.includes(presetText)) {
    input.value = presetText + input.value;
  }
  input.focus();
}

async function saveDevNotes() {
  if (!currentNotesTxnId) return;
  const input = document.getElementById('debugNotesInput');
  const btn = document.getElementById('btnSaveDevNotes');
  const noteText = input ? input.value.trim() : '';

  try {
    btn.disabled = true;
    btn.textContent = 'Saving...';
    const res = await fetch(`/api/v1/transactions/${currentNotesTxnId}/notes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ notes: noteText })
    });
    if (!res.ok) throw new Error('Failed to save notes');
    const updated = await res.json();

    const updateCache = (list) => {
      const found = (list || []).find(x => x.id === currentNotesTxnId);
      if (found) {
        found.notes = updated.notes;
      }
    };
    updateCache(recentTxnsCache);
    updateCache(allTxnsCache);
    updateCache(unreviewedCache);

    closeDevNotesModal();
    showToast(noteText ? 'Note saved' : 'Note cleared', 'success');
    await loadRecentTransactions();
    const txSec = document.getElementById('sectionTransactions');
    if (txSec && txSec.style.display !== 'none') {
      await loadFullTransactions();
    }
  } catch (err) {
    showToast('Error saving note: ' + err.message, 'danger');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Save note';
  }
}

function promptDeleteTag(tagId, event) {
  openDeleteTagConfirm(tagId, event);
}

async function executeDeleteTag(tagId) {
  const proceedBtn = document.getElementById('confirmDialogProceedBtn');
  if (proceedBtn) {
    proceedBtn.disabled = true;
    proceedBtn.textContent = 'Deleting...';
  }

  try {
    const res = await fetch(`/api/v1/tags/${tagId}`, { method: 'DELETE' });
    if (res.ok) {
      const data = await res.json().catch(() => ({}));
      closeConfirmDialog();
      toggleTripCreatorPanel(false);
      showToast(`Tag "${data.tag_name || 'Tag'}" deleted successfully`, 'success');
      await loadTripsAndTags();
      await checkActiveTripBanner();
      await populateTagFilter();
      await loadRecentTransactions();
      await loadFullTransactions();
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(err.detail || 'Failed to delete tag', 'danger');
    }
  } catch (err) {
    console.error('Failed to delete tag:', err);
    showToast('Network error while deleting tag', 'danger');
  } finally {
    if (proceedBtn) {
      proceedBtn.disabled = false;
      proceedBtn.textContent = 'Delete Tag';
    }
  }
}

// --------------------------------------------------------------------------
// Anchored Non-Modal Dropdown Popover for Transaction Rows
// --------------------------------------------------------------------------

async function toggleTagPopover(event, txnId) {
  if (event) {
    event.stopPropagation();
    event.preventDefault();
  }
  const popover = document.getElementById('tagPopover');
  if (!popover) return;

  if (popover.style.display !== 'none' && currentPopoverTxnId === txnId) {
    closeTagPopover();
    return;
  }

  currentPopoverTxnId = txnId;
  popoverOpener = event.currentTarget || event.target;

  // Position popover relative to button
  const triggerBtn = event.currentTarget || event.target;
  const rect = triggerBtn.getBoundingClientRect();
  
  let top = rect.bottom + window.scrollY + 6;
  let left = rect.left + window.scrollX;
  const popoverWidth = 280;

  if (left + popoverWidth > window.innerWidth - 16) {
    left = Math.max(16, window.innerWidth - popoverWidth - 16);
  }

  popover.style.top = `${top}px`;
  popover.style.left = `${left}px`;
  popover.style.display = 'flex';

  // Populate existing tags list
  const listEl = document.getElementById('popoverTagList');
  let noTags = 'No tags yet';
  if (!allTagsCache || allTagsCache.length === 0) {
    await populateTagFilter();
    if ([...failedLoads.values()].some(f => f.loader === populateTagFilter)) noTags = 'Could not load your tags.';
  }

  if (allTagsCache && allTagsCache.length > 0) {
    listEl.innerHTML = allTagsCache.map(tg => `
      <button type="button" class="popover-tag-item" onclick="attachTagFromPopover(${jsArg(tg.name)})">
        <span style="display:inline-flex; align-items:center; color:${safeColor(tg.color) || '#6366F1'};">${getTagSvg(tg.icon, 12)}</span>
        <span>${escapeHtml(tg.name)}</span>
      </button>
    `).join('');
  } else {
    listEl.innerHTML = `<span style="font-size:11px; color:var(--text-muted);">${noTags}</span>`;
  }

  const input = document.getElementById('popoverTagInput');
  if (input) {
    input.value = '';
    setTimeout(() => input.focus(), 50);
  }
}

let popoverOpener = null;
function closeTagPopover() {
  const popover = document.getElementById('tagPopover');
  if (popover?.contains(document.activeElement) && popoverOpener?.isConnected) popoverOpener.focus();
  if (popover) popover.style.display = 'none';
  currentPopoverTxnId = null;
}

async function attachTagFromPopover(tagName) {
  if (!currentPopoverTxnId || !tagName) return;

  try {
    const res = await fetch(`/api/v1/transactions/${currentPopoverTxnId}/tags`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tag_name: tagName })
    });

    if (res.ok) {
      closeTagPopover();
      loadRecentTransactions();
      loadFullTransactions();
      loadTripsAndTags();
      checkActiveTripBanner();
    } else {
      throw new Error(res.status);
    }
  } catch (err) {
    console.error('Failed to attach tag:', err);
    showToast('Could not add that tag', 'danger');
  }
}

async function handlePopoverCreateTag(event) {
  event.preventDefault();
  const input = document.getElementById('popoverTagInput');
  if (!input) return;
  const name = input.value.trim();
  if (!name) return;

  await attachTagFromPopover(name);
}

async function removeTagFromTxn(txnId, tagIdOrName, event) {
  if (event) {
    event.stopPropagation();
    event.preventDefault();
  }

  try {
    const res = await fetch(`/api/v1/transactions/${txnId}/tags/${encodeURIComponent(tagIdOrName)}`, {
      method: 'DELETE'
    });

    if (res.ok) {
      showToast('Tag removed from transaction', 'success');
      loadRecentTransactions();
      loadFullTransactions();
      loadTripsAndTags();
      checkActiveTripBanner();
    } else {
      const err = await res.json().catch(() => ({}));
      console.error('Failed to remove tag from transaction:', err);
      showToast(err.detail || 'Failed to remove tag', 'danger');
    }
  } catch (err) {
    console.error('Failed to remove tag:', err);
    showToast('Network error while removing tag', 'danger');
  }
}

// --------------------------------------------------------------------------
// Toast Notification Utility
// --------------------------------------------------------------------------
function showToast(message, type = 'info', action = null) {
  const container = document.getElementById('toastContainer');
  if (!container) return;

  // A failure stays until the next press, because one that fades can be missed and one that
  // outlives a second try would be untrue. Only the latest shows, so they never pile up
  const failed = type === 'danger' && !action;
  if (failed) {
    action = { label: 'Dismiss', onClick: () => {} };
    container.querySelectorAll('.toast-danger').forEach(older => older.remove());
    // Not the press that is still being handled
    setTimeout(() => document.addEventListener('click', () => toast.remove(), { once: true, capture: true }), 0);
  }
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;

  let iconSvg = '';
  if (type === 'success') {
    iconSvg = `<svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg>`;
  } else if (type === 'danger') {
    iconSvg = `<svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"/></svg>`;
  } else {
    iconSvg = `<svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>`;
  }

  toast.innerHTML = `
    <span style="display:inline-flex; align-items:center; flex-shrink:0;">${iconSvg}</span>
    <span>${escapeHtml(message)}</span>
  `;
  let button = null;
  if (action) {
    button = document.createElement('button');
    button.type = 'button';
    button.className = 'toast-action';
    button.textContent = action.label;
    button.onclick = () => { action.onClick(); toast.remove(); };
    toast.appendChild(button);
  }
  container.appendChild(toast);

  if (!failed) setTimeout(() => toast.remove(), action ? action.ms : 3200);
  return button;
}


// Pop-ups: focus moves in, Tab stays in, Escape closes, focus goes back
// Change a transaction's type or category from any list
let categoryList = [];
let editing = null;
const MOVEMENT_TYPES = { 'Self Transfer': 'Own transfer', 'Card Bill Payment': 'Card bill payment', 'Investment': 'Investment', 'Cash Withdrawal': 'Cash withdrawal' };

function categoryControl(t) {
  const category = t.category || 'Uncategorized';
  return `<button type="button" class="category-edit${category === 'Uncategorized' ? ' unset' : ''}" data-edit="${t.id}" onclick="openEditDialog(${t.id})" aria-label="Category ${escapeHtml(category)}. Change">${escapeHtml(category)} <span aria-hidden="true">▾</span></button>`;
}

async function openEditDialog(txnId) {
  const t = allTxnsCache.concat(recentTxnsCache, unreviewedCache).find(x => x.id === txnId);
  if (!t) return;
  if (!categoryList.length) await loadCategoryCatalog();
  const credit = t.transaction_type === 'credit';
  const current = t.category || 'Uncategorized';
  const merchant = t.merchant_clean && t.merchant_clean.toLowerCase() !== 'transaction' ? t.merchant_clean : '';
  editing = { id: t.id, trigger: document.activeElement, credit: t.transaction_type === 'credit' };

  document.getElementById('editTitle').textContent = t.own_name || t.person_name || merchant || t.merchant_raw || 'Transaction';
  const inr = v => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(v);
  document.getElementById('editSub').textContent = `${t.is_split ? `${inr(ownAmount(t))} your share of ${inr(t.amount_inr)}` : inr(t.amount_inr)} ${credit ? 'received' : 'paid'} · ${t.issuer || 'Bank'}`;

  const options = await api('/categories/types');
  const types = options[credit ? 'received' : 'paid'];
  const option = (value, label) => `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`;
  const isType = types.some(entry => entry.value === current);
  const type = document.getElementById('editType');
  type.innerHTML = types.map(o => option(o.value, o.label)).join('');
  type.value = isType ? current : '';

  const names = [...new Set(['Uncategorized', ...options[credit ? 'income' : 'spending'], ...(isType ? [] : [current])])];
  const category = document.getElementById('editCategory');
  category.innerHTML = names.map(c => option(c, c)).join('');
  category.value = isType ? 'Uncategorized' : current;

  // Naming the person keeps their balance right; leaving it blank changes only this entry
  const people = (await api('/people')).people;
  editing.repayPeople = people;
  chooseRepay(null);
  closeRepayPanel();
  // Only money received can bring a payment back
  const waiting = credit ? (await api('/pass-through', undefined, 'POST')).items : [];
  document.getElementById('editPassList').innerHTML = waiting.map(i =>
    `<label class="edit-check"><input type="checkbox" value="${i.id}"> ${escapeHtml(i.note)} · ${money(i.left_inr)} from ${i.date}</label>`).join('') +
    '<p class="muted">Leave all unticked if the payment is older than these records.</p>';
  showEditCategory();

  document.getElementById('editOthers').checked = false;
  document.getElementById('editRemember').checked = false;
  document.getElementById('editOthersRow').hidden = true;
  document.getElementById('editOthersList').innerHTML = '';
  document.getElementById('editOthers').indeterminate = false;
  document.getElementById('editMerchantOptions').hidden = !merchant;
  document.getElementById('editRememberText').textContent = `Remember this for future entries from ${merchant}`;
  editing.ownName = t.own_name || '';
  document.getElementById('editMessage').hidden = !t.raw_body;
  document.getElementById('editMessage').open = false;
  document.getElementById('editMessageText').textContent = t.raw_body || '';
  document.getElementById('editDialog').style.display = 'flex';

  document.getElementById('editStandingRow').hidden = true;
  if (!merchant && !credit) {
    const standing = await api(`/transactions/${t.id}/standing`).catch(() => ({}));
    if (editing?.id !== t.id) return;
    if (standing.fits) {
      editing.standing = standing;
      document.getElementById('editStandingText').textContent = standingText(t);
      document.getElementById('editStandingRow').hidden = false;
      showStanding();
    }
  }
  if (!merchant) return;
  const res = await fetch(`/api/v1/categories/${t.id}/same-merchant`);
  const { count = 0, suggestion, remembered, entries = [] } = res.ok ? await res.json() : {};
  if (editing?.id !== t.id) return;
  editing.remembered = remembered;
  if (suggestion && current === 'Uncategorized') {
    if (types.some(o => o.value === suggestion)) document.getElementById('editType').value = suggestion;
    else document.getElementById('editCategory').value = suggestion;
    showEditCategory();
    document.getElementById('editSub').textContent += ` · filled in from last time`;
  }
  showRemembered();
  if (!count) return;
  document.getElementById('editOthersText').textContent = `Also change ${count === 1 ? 'the other entry' : `all ${count} other entries`} from ${merchant}`;
  document.getElementById('editOthersList').innerHTML = entries.map(e => {
    const when = new Date(`${e.date}T00:00:00Z`).toLocaleDateString('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });
    return `<div class="other-entry">
      <label class="other-row">
        <input type="checkbox" class="other-pick" value="${e.id}" onchange="showOthersPicked()">
        <span class="other-main">${when}<small>${escapeHtml([e.account, e.category].filter(Boolean).join(' · '))}</small></span>
        <span class="other-amount">${e.transaction_type === 'credit' ? '+' : ''}${money(e.amount_inr)}</span>
      </label>
      ${e.message ? `<details><summary>Bank message<span class="sr-only"> for ${when}, ${money(e.amount_inr)}</span></summary><p class="review-raw">${escapeHtml(e.message)}</p></details>` : ''}
    </div>`;
  }).join('');
  document.getElementById('editOthersRow').hidden = false;
}

function pickAllOthers(checked) {
  document.querySelectorAll('.other-pick').forEach(box => { box.checked = checked; });
}

// The top box shows a dash when only some entries are picked
function showOthersPicked() {
  const boxes = [...document.querySelectorAll('.other-pick')];
  const picked = boxes.filter(box => box.checked).length;
  const all = document.getElementById('editOthers');
  all.checked = picked === boxes.length;
  all.indeterminate = picked > 0 && picked < boxes.length;
}

const kindLabel = kind => kind === 'business' ? 'Business' : 'Person';

// ----- who a repayment is with -----
let repaySort = { key: 'name', order: 'asc' };

function chooseRepay(id) {
  editing.repayTo = id;
  const person = (editing.repayPeople || []).find(p => p.id === id);
  document.getElementById('editPersonButton').textContent = person
    ? `${person.name} · ${balanceText(person)}` : "Don't change any balance";
}

function toggleRepayPanel() {
  const panel = document.getElementById('editPersonPanel');
  if (!panel.hidden) return closeRepayPanel();
  panel.hidden = false;
  document.getElementById('editPersonButton').setAttribute('aria-expanded', 'true');
  const search = document.getElementById('editPersonSearch');
  search.value = '';
  showRepayChoices();
  placeLists();
  search.focus();
}

function closeRepayPanel() {
  document.getElementById('editPersonPanel').hidden = true;
  document.getElementById('editPersonButton').setAttribute('aria-expanded', 'false');
}

// A second press reverses; names start A to Z, amounts start with the largest
function sortRepay(key) {
  const order = repaySort.key === key ? (repaySort.order === 'asc' ? 'desc' : 'asc') : key === 'name' ? 'asc' : 'desc';
  repaySort = { key, order };
  showRepayChoices();
}

function showRepayChoices() {
  const wanted = document.getElementById('editPersonSearch').value.trim().toLowerCase();
  const { key, order } = repaySort;
  const turn = order === 'asc' ? 1 : -1;
  const people = (editing?.repayPeople || [])
    .filter(p => [p.name.toLowerCase(), ...p.aliases].some(n => n.includes(wanted)))
    .sort((a, b) => turn * (key === 'name'
      ? a.name.localeCompare(b.name)
      : Math.abs(a.balance_inr) - Math.abs(b.balance_inr) || b.name.localeCompare(a.name)));
  [['name', 'repaySortName', 'Name'], ['amount', 'repaySortAmount', 'Amount']].forEach(([k, id, label]) => {
    const button = document.getElementById(id);
    button.textContent = k === key ? `${label} ${order === 'asc' ? '↑' : '↓'}` : label;
    button.setAttribute('aria-pressed', k === key);
  });
  const row = (id, name, note) => `<button type="button" class="person-choice" aria-pressed="${id === editing.repayTo}" onclick="pickRepay(${id})"><span>${escapeHtml(name)}</span><span class="muted">${escapeHtml(note)}</span></button>`;
  document.getElementById('editPersonList').innerHTML =
    (wanted ? '' : row(null, "Don't change any balance", '')) +
    people.map(p => row(p.id, p.name, balanceText(p))).join('') ||
    '<div class="muted">No one by that name. Press Escape to go back.</div>';
}

function pickRepay(id) {
  chooseRepay(id);
  closeRepayPanel();
  document.getElementById('editPersonButton').focus();
}

// A click elsewhere, or Escape, closes an open panel and leaves the window open
const PANELS = [
  ['nameKindPanel', 'nameKindToggle', () => closeKindPanel()],
  ['editPersonPanel', 'editPersonButton', () => closeRepayPanel()],
  ['choicePanel', () => `${choosing.id}Button`, () => closeChoices()]
];
document.addEventListener('click', event => {
  if (!event.target.isConnected) return;
  PANELS.forEach(([panelId, , close]) => {
    const panel = document.getElementById(panelId);
    if (panel && !panel.hidden && !panel.parentElement.contains(event.target)) close();
  });
});
function closeOpenPanel() {
  const open = PANELS.find(([panelId]) => document.getElementById(panelId)?.hidden === false);
  if (!open) return false;
  open[2]();
  document.getElementById(typeof open[1] === 'function' ? open[1]() : open[1])?.focus();
  return true;
}
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && closeOpenPanel()) event.stopImmediatePropagation();
}, true);

function showEditCategory() {
  const type = document.getElementById('editType').value;
  document.getElementById('editCategoryField').hidden = type !== '';
  showChoice('editType');
  showChoice('editCategory');
  document.getElementById('editPersonField').hidden = type !== 'Repayments';
  document.getElementById('editPassField').hidden = !(type === 'Pass-through' && editing?.credit);
  // A remembered repayment would claim all future money from that name
  document.getElementById('editRemember').closest('#editMerchantOptions').classList.toggle('no-remember', ['Repayments', 'Pass-through'].includes(type));
  if (['Repayments', 'Pass-through'].includes(type)) document.getElementById('editRemember').checked = false;
  else showRemembered();
  showStanding();
}

// ----- a dropdown in the site's own style -----
// The <select> stays, unseen, as the list and the value; this shows it as the same pop-up as "With whom"
const choicePanel = document.createElement('div');
choicePanel.id = 'choicePanel';
choicePanel.className = 'popup-shade';
choicePanel.hidden = true;
choicePanel.onclick = event => { if (event.target === choicePanel) closeOpenPanel(); };
let choosing = null; // { id, title, canAdd }

// A list opens right below its box, and above it only where there is too little room below
const openLists = () => [
  [choicePanel, choosing && document.getElementById(`${choosing.id}Button`)],
  [document.getElementById('editPersonPanel'), document.getElementById('editPersonButton')]
].filter(([panel, button]) => panel && !panel.hidden && button);

function placeLists() {
  const width = document.documentElement.clientWidth;
  const height = window.visualViewport?.height || window.innerHeight; // less the phone's keyboard
  openLists().forEach(([panel, button]) => {
    const list = panel.querySelector('.popup-box');
    const at = button.getBoundingClientRect();
    const below = height - at.bottom - 12, above = at.top - 12;
    const up = below < Math.min(list.scrollHeight, 240) && above > below;
    const wide = Math.min(Math.max(at.width, 260), width - 16);
    list.style.width = `${wide}px`;
    list.style.left = `${Math.max(8, Math.min(at.left, width - wide - 8))}px`;
    list.style.top = up ? 'auto' : `${at.bottom + 4}px`;
    list.style.bottom = up ? `${panel.clientHeight - at.top + 4}px` : 'auto';
    list.style.maxHeight = `${Math.max(up ? above : below, 120)}px`;
  });
}
// It stays with its box when the page or the window behind it moves
window.addEventListener('scroll', event => { if (!event.target.closest?.('.popup-box')) placeLists(); }, true);
window.addEventListener('resize', placeLists);
window.visualViewport?.addEventListener('resize', placeLists);

function showChoice(id) {
  const select = document.getElementById(id);
  const button = document.getElementById(`${id}Button`);
  button.innerHTML = `<span>${escapeHtml(select.selectedOptions[0]?.text || 'Choose')}</span>`;
  button.disabled = select.disabled;
  if (button.dataset.title) button.setAttribute('aria-label', `${button.dataset.title}: ${button.textContent}`);
}

// Turns the plain dropdowns in a page or a dialog into the site's own. The code around them goes
// on using the <select>: what it sets, fills in or focuses shows on the button
const ownValue = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
function dressSelects(root) {
  root.querySelectorAll('select.input-control').forEach(select => {
    const { id } = select;
    const label = select.labels[0];
    const around = label?.contains(select);
    const title = select.getAttribute('aria-label') || (around ? label.firstChild.textContent : label?.textContent || '').trim();
    const button = document.createElement('button');
    button.type = 'button';
    button.id = `${id}Button`;
    button.className = 'input-control picker-button';
    button.style.cssText = select.style.cssText;
    button.dataset.title = title;
    button.setAttribute('aria-haspopup', 'dialog');
    button.setAttribute('aria-expanded', 'false');
    if (select.hasAttribute('aria-describedby')) button.setAttribute('aria-describedby', select.getAttribute('aria-describedby'));
    button.onclick = () => openChoices(id, title);
    if (label && !around) label.htmlFor = button.id;
    select.before(button);
    select.className = '';
    select.hidden = true;
    // The browser can't point at an unseen field, so a missing choice is caught on submit, below
    if (select.required) { select.required = false; select.dataset.needed = title.toLowerCase(); }
    select.focus = options => button.focus(options);
    Object.defineProperty(select, 'value', {
      get() { return ownValue.get.call(this); },
      set(value) { ownValue.set.call(this, value); showChoice(id); }
    });
    new MutationObserver(() => button.isConnected && showChoice(id)).observe(select, { childList: true, attributes: true, attributeFilter: ['disabled'] });
    showChoice(id);
  });
}
dressSelects(document);

document.addEventListener('submit', event => {
  const missing = [...event.target.querySelectorAll('select[data-needed]')].find(s => !s.value);
  if (!missing) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  missing.focus();
  showToast(`Choose the ${missing.dataset.needed}`, 'danger');
}, true);

function openChoices(id, title, canAdd = false) {
  choosing = { id, title, canAdd };
  const button = document.getElementById(`${id}Button`);
  // Inside a dialog it belongs to that dialog; on the page nothing may sit above it
  (button.closest('[role=dialog]') ? button.parentElement : document.body).append(choicePanel);
  button.setAttribute('aria-expanded', 'true');
  choicePanel.hidden = false;
  drawChoices();
}

function closeChoices() {
  choicePanel.hidden = true;
  if (choosing) document.getElementById(`${choosing.id}Button`)?.setAttribute('aria-expanded', 'false');
}

const choiceBox = (title, inside) => `<div class="popup-box" role="dialog" aria-modal="true" aria-label="${title}">${inside}</div>`;

function drawChoices() {
  const { id, title } = choosing;
  const many = document.getElementById(id).options.length > 10;
  choicePanel.innerHTML = choiceBox(escapeHtml(title), `
    ${many ? `<input id="choiceSearch" class="input-control" type="search" autocomplete="off" placeholder="Search" aria-label="Search ${escapeHtml(title.toLowerCase())}" oninput="listChoices()">` : ''}
    <div id="choiceList" class="choice-list"></div>
    <div id="choiceAdd" class="choice-add"></div>`);
  listChoices();
  placeLists();
  const current = choicePanel.querySelector('[aria-pressed="true"]');
  current?.scrollIntoView({ block: 'nearest' });
  // On a phone the keyboard would cover the list, so there the search waits for a tap
  const search = document.getElementById('choiceSearch');
  (search && matchMedia('(hover: hover)').matches ? search : current || choicePanel.querySelector('.person-choice'))?.focus();
}

function listChoices() {
  const { id, canAdd } = choosing;
  const select = document.getElementById(id);
  const typed = (document.getElementById('choiceSearch')?.value || '').trim();
  const found = [...select.options].filter(o => o.text.toLowerCase().includes(typed.toLowerCase()));
  document.getElementById('choiceList').innerHTML = found.map(o => {
    const on = o.value === select.value;
    return `<button type="button" class="person-choice" aria-pressed="${on}" onclick="choose(${jsArg(o.value)})"><span>${escapeHtml(o.text)}</span>${on ? '<span aria-hidden="true">✓</span>' : ''}</button>`;
  }).join('') || '<div class="muted">Nothing by that name.</div>';
  document.getElementById('choiceAdd').innerHTML = canAdd
    ? `<button type="button" class="person-choice add" onclick="askNewCategory(${jsArg(found.length ? '' : typed)})">+ New category${found.length || !typed ? '' : ` “${escapeHtml(typed)}”`}</button>` : '';
}

function choose(value) {
  const select = document.getElementById(choosing.id);
  select.value = value;
  showChoice(choosing.id);
  closeOpenPanel();
  select.dispatchEvent(new Event('change', { bubbles: true }));
}

// The same pop-up, now asking for a name
function askNewCategory(name) {
  choicePanel.innerHTML = choiceBox('New category', `
    <h3 class="panel-title">New category</h3>
    <div><label for="newChoice">Name</label>
      <input id="newChoice" class="input-control" maxlength="40" autocomplete="off" placeholder="For example, Pets" value="${escapeHtml(name)}" aria-describedby="newChoiceError">
      <p id="newChoiceError" class="choice-error" role="alert"></p></div>
    <div class="edit-actions">
      <button type="button" class="btn btn-secondary" onclick="drawChoices()">Back</button>
      <button type="button" class="btn btn-primary" id="newChoiceAdd" onclick="addNewCategory()">Add</button>
    </div>`);
  placeLists();
  document.getElementById('newChoice').focus();
}

async function addNewCategory() {
  const { id } = choosing;
  const box = document.getElementById('newChoice');
  const add = document.getElementById('newChoiceAdd');
  const error = document.getElementById('newChoiceError');
  if (add.disabled) return;
  error.textContent = box.value.trim() ? '' : 'Type a name first';
  if (error.textContent) return box.focus();
  add.disabled = true;
  try {
    const { name } = await api('/categories', { name: box.value });
    loadCategoryCatalog();
    if (!box.isConnected || choicePanel.hidden) return; // closed meanwhile: added, not chosen
    const select = document.getElementById(id);
    select.add(new Option(name, name));
    choose(name);
  } catch (err) {
    error.textContent = err.message;
    add.disabled = false;
    box.focus();
  }
}

// Enter must not save the window underneath; the arrows move through the list; Tab stays inside
choicePanel.addEventListener('keydown', event => {
  if (event.key === 'Tab') {
    const stops = [...choicePanel.querySelectorAll(FOCUSABLE)].filter(el => el.offsetParent);
    const [edge, other] = event.shiftKey ? [stops[0], stops[stops.length - 1]] : [stops[stops.length - 1], stops[0]];
    event.stopPropagation();
    if (document.activeElement === edge) { event.preventDefault(); other.focus(); }
    return;
  }
  if (event.key === 'Enter' && event.target.id === 'choiceSearch') {
    event.preventDefault();
    choicePanel.querySelector('.person-choice')?.click();
  } else if (event.key === 'Enter' && event.target.id === 'newChoice') {
    event.preventDefault();
    addNewCategory();
  } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    const rows = [...choicePanel.querySelectorAll('.person-choice')];
    if (!rows.length) return;
    event.preventDefault();
    const at = rows.indexOf(document.activeElement);
    rows[event.key === 'ArrowDown' ? Math.min(at + 1, rows.length - 1) : Math.max(at - 1, 0)].focus();
  }
});

const editChoice = () => document.getElementById('editType').value || document.getElementById('editCategory').value;

// Ticked while the choice is the one already remembered. A different choice unticks it, so a
// one-off change doesn't replace what is remembered. A tick the user set is left alone
function showRemembered() {
  const remembered = editing?.remembered;
  if (!editing?.rememberTouched) document.getElementById('editRemember').checked = Boolean(remembered) && remembered === editChoice();
  const note = document.getElementById('editRememberNote');
  note.hidden = !remembered || remembered === editChoice();
  note.textContent = note.hidden ? '' : `Now remembered as ${remembered}`;
}

const standingText = t => `Remember this for every ${money(t.amount_inr).replace(/\.00$/, '')} standing instruction from ${t.issuer || 'this bank'}`;

// Ticked while this entry says what is remembered; a one-off change leaves the rest alone
function tickStanding(boxId, noteId, rule, touched, name, category) {
  const same = Boolean(rule) && name === (rule.name || '') && (!rule.category || rule.category === category);
  if (!touched) document.getElementById(boxId).checked = same;
  const note = document.getElementById(noteId);
  note.hidden = !rule || same;
  note.textContent = note.hidden ? '' : `Now remembered as ${[rule.name, rule.category].filter(Boolean).join(', ')}`;
}

// The same for a standing instruction, which only its amount tells apart
function showStanding() {
  if (editing?.standing) tickStanding('editStanding', 'editStandingNote', editing.standing.rule, editing.standingTouched, editing.ownName, editChoice());
}

// Unticking what is remembered forgets it on Save
function rememberTouched() {
  editing.rememberTouched = true;
  editing.forget = !document.getElementById('editRemember').checked && Boolean(editing.remembered) && editing.remembered === editChoice();
}

function closeEditDialog() {
  document.getElementById('editDialog').style.display = 'none';
  editing = null;
}

async function saveEdit(event) {
  event.preventDefault();
  if (!editing) return;
  const { id } = editing;
  const save = document.getElementById('editSave');
  save.disabled = true;
  try {
    const person = document.getElementById('editType').value === 'Repayments' && editing.repayTo;
    if (person) {
      await api(`/people/${person}/payment`, { txn_id: id });
      closeEditDialog();
      refreshAfterSplit();
      showToast('Repayment recorded', 'success');
      return;
    }
    if (document.getElementById('editType').value === 'Pass-through' && editing.credit) {
      const item_ids = [...document.querySelectorAll('#editPassList input:checked')].map(box => Number(box.value));
      await api(`/pass-through/receipts/${id}`, { item_ids });
      closeEditDialog();
      refreshAfterSplit();
      showToast('Marked as money that came back', 'success');
      return;
    }
    const res = await fetch(`/api/v1/categories/${id}/assign`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        category: document.getElementById('editType').value || document.getElementById('editCategory').value,
        other_ids: [...document.querySelectorAll('.other-pick:checked')].map(box => Number(box.value)),
        remember: document.getElementById('editRemember').checked,
        forget: Boolean(editing.forget)
      })
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'Could not save that change');
    const changed = new Map((await res.json()).map(t => [t.id, t]));
    // Last, as it copies the name and category just saved
    const standing = Boolean(editing.standing && editing.standingTouched);
    const more = standing ? (await api(`/transactions/${id}/standing`, { on: document.getElementById('editStanding').checked }, 'PUT')).changed : 0;
    closeEditDialog();
    // Redraw from what is already loaded, so the list keeps its length and position
    allTxnsCache = allTxnsCache.map(t => changed.get(t.id) || t);
    // A standing instruction fills in other rows too, so those are fetched again
    if (more) loadFullTransactions();
    document.getElementById('fullTransactionsTable').innerHTML = allTxnsCache.map(t => renderTransactionRow(t, true)).join('');
    document.getElementById('fullTransactionsMobile').innerHTML = allTxnsCache.map(t => renderMobileTransactionCard(t)).join('');
    const filters = txFilters();
    loadTotals(filters, txRequest);
    loadSummaryStats();
    loadRecentTransactions();
    loadUnreviewedQueue();
    showToast(changed.size + more > 1 ? `Updated ${changed.size + more} entries` : 'Updated', 'success');
    // The dialog returns focus to a button that has just been redrawn
    setTimeout(() => [...document.querySelectorAll(`[data-edit="${id}"]`)].find(el => el.offsetParent)?.focus({ preventScroll: true }), 0);
  } catch (err) {
    console.error('Failed to change category:', err);
    showToast(err.message || 'Could not save that change', 'danger');
  } finally {
    save.disabled = false;
  }
}

// ----- name, note and history: opened from an entry's name -----
let naming = null;

async function openEntryName(txnId) {
  const t = allTxnsCache.concat(recentTxnsCache, unreviewedCache).find(x => x.id === txnId);
  if (!t) return;
  const el = id => document.getElementById(id);
  const bank = t.merchant_clean && t.merchant_clean.toLowerCase() !== 'transaction' ? t.merchant_clean : '';
  const usual = t.person_name || bank; // what the row shows without a name of its own
  const credit = t.transaction_type === 'credit';
  naming = { t, bank, usual, name: t.own_name || usual, note: t.notes || '' };

  el('nameTitle').textContent = naming.name || t.merchant_raw || 'Transaction';
  const day = t.transacted_at_utc ? new Date(t.transacted_at_utc).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short' }) : '';
  el('nameSub').textContent = [`${money(t.amount_inr)} ${credit ? 'received' : 'paid'}`, t.issuer || 'Bank', day].filter(Boolean).join(' · ');
  el('nameInput').value = naming.name;
  el('nameInput').placeholder = usual || (credit ? 'Who was this from?' : 'Who was this paid to?');
  el('nameNote').value = naming.note;
  el('nameHistory').hidden = true;
  el('nameEvery').checked = false;
  closeKindPanel();
  showNameChoices();
  el('nameDialog').style.display = 'flex';
  // After the window has taken the focus for itself. On a phone the keyboard would cover it
  if (matchMedia('(hover: hover)').matches) setTimeout(() => { if (naming?.t === t) el('nameInput').select(); }, 60);

  const still = () => naming?.t === t;
  const quiet = promise => promise.catch(() => null); // the name and note work without these
  const [history, standing, typed, known] = await Promise.all([
    quiet(api(`/transactions/${t.id}/history`)),
    !bank && !credit ? quiet(api(`/transactions/${t.id}/standing`)) : null,
    quiet(api('/transactions/names')), quiet(api('/names'))]);
  if (!still()) return;
  naming.known = known || [];
  const names = new Map([...(typed || []), ...naming.known.map(n => n.name)].map(n => [n.toLowerCase(), n]));
  el('ownNames').innerHTML = [...names.values()].map(n => `<option value="${escapeHtml(n)}"></option>`).join('');
  if (standing?.fits) naming.standing = standing;
  if (history?.name) showNameHistory(history);
  showNameChoices();
}

function showNameHistory(history) {
  naming.history = history;
  const line = (label, { count, amount_inr }) => count
    ? `<div><dt>${label} ${count === 1 ? 'once' : `${count} times`}</dt><dd>${money(amount_inr)}</dd></div>` : '';
  const total = history.paid.count + history.received.count;
  const box = document.getElementById('nameHistory');
  box.innerHTML = `<div class="name-sums"><p class="muted">Last 12 months</p><dl>${line('Paid', history.paid)}${line('Received', history.received)}</dl>${total ? '' : 'No payments'}</div>` +
    (total > 1 ? `<button type="button" onclick="openNamed()">See ${total === 2 ? 'both' : `all ${total}`} payments<svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></button>` : '');
  box.hidden = false;
}

// For a person or shop the box is only worth showing while the name differs from their usual one
function showNameChoices() {
  const { t, bank, usual, standing, touched } = naming;
  const typed = document.getElementById('nameInput').value.trim();
  const every = Boolean(bank) && typed !== '' && typed !== usual;
  showKind();
  document.getElementById('nameEveryRow').hidden = !every && !standing;
  if (standing) {
    document.getElementById('nameEveryText').textContent = standingText(t);
    tickStanding('nameEvery', 'nameEveryNote', standing.rule, touched, typed, t.category || 'Uncategorized');
  } else {
    document.getElementById('nameEveryText').textContent = `Use this name for every payment with ${usual}`;
    if (!every) document.getElementById('nameEvery').checked = false;
  }
}

// ----- person or business -----
// A name of the entry's own is marked for this entry alone; otherwise everything from that payee is
function kindIsOwn() {
  const { bank, usual } = naming;
  const typed = document.getElementById('nameInput').value.trim();
  return typed !== '' && typed !== usual && !(bank && document.getElementById('nameEvery').checked);
}

const NO_KIND_ICON = '<svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 11a4 4 0 100-8 4 4 0 000 8M19 8v6M22 11h-6"/></svg>';

function showKind() {
  const { t, bank, kind } = naming;
  const shown = kind || t.shown_kind;
  const toggle = document.getElementById('nameKindToggle');
  toggle.hidden = !bank && !document.getElementById('nameInput').value.trim(); // nobody to mark yet
  toggle.innerHTML = `${kindIcon(shown) || NO_KIND_ICON}<span>${shown ? kindLabel(shown) : 'Person or business'}</span>`;
  toggle.setAttribute('aria-label', shown ? `${kindLabel(shown)}. Change` : 'Not marked yet. Mark as person or business');
  toggle.classList.toggle('marked', Boolean(shown));
}

function toggleKindPanel() {
  const panel = document.getElementById('nameKindPanel');
  if (!panel.hidden) return closeKindPanel();
  const { t, usual, kind } = naming;
  const current = kind || t.shown_kind;
  const sure = kind || (t.own_name ? t.own_kind : t.person_id && !t.kind_guessed);
  panel.innerHTML = `<div class="muted">${!current ? 'Not marked yet. Mark as' : sure ? 'Marked as' : 'Looks like (worked out from the name)'}</div>` +
    ['person', 'business'].map(k => `<button type="button" class="chip" aria-pressed="${k === current}" onclick="pickKind('${k}')">${k === current ? '✓ ' : ''}${kindLabel(k)}</button>`).join('') +
    `<div class="muted">${kindIsOwn() ? 'For this entry only' : `For every payment with ${escapeHtml(usual)}`}</div>`;
  panel.hidden = false;
  document.getElementById('nameKindToggle').setAttribute('aria-expanded', 'true');
  panel.querySelector('button').focus();
}

// Saved with the rest of the window
function pickKind(kind) {
  naming.kind = kind;
  showKind();
  closeKindPanel();
  document.getElementById('nameKindToggle').focus();
}

function closeKindPanel() {
  document.getElementById('nameKindPanel').hidden = true;
  document.getElementById('nameKindToggle').setAttribute('aria-expanded', 'false');
}

// The same name and the same 12 months as the summary, so the two agree
function openNamed() {
  const { name, from, to } = naming.history;
  closeEntryName();
  Object.values(FILTER_IDS).forEach(id => { document.getElementById(id).value = ''; });
  document.getElementById('namedFilter').replaceChildren(new Option('All names', ''), new Option(name, name, true, true));
  updateCategoryFilter();
  txDates = { range: 'custom', from, to };
  // The list takes the box's step, or leaving that step would bring the old dates back
  if (history.state?.box) history.replaceState(null, '');
  showSection('transactions');
}

function closeEntryName() {
  document.getElementById('nameDialog').style.display = 'none';
  naming = null;
}

async function saveEntryName(event) {
  event.preventDefault();
  if (!naming) return;
  const { t, bank, usual, name: before, standing, touched, kind: picked, known = [] } = naming;
  const name = document.getElementById('nameInput').value.trim();
  const note = document.getElementById('nameNote').value.trim();
  const ticked = document.getElementById('nameEvery').checked;
  const everyone = Boolean(bank) && ticked && name !== '' && name !== usual;
  // What was said of this entry's own name goes along when that name is given to everyone
  const said = picked || (t.own_name && name === before ? t.own_kind : null);
  const save = document.getElementById('nameSave');
  save.disabled = true;
  try {
    if (everyone) {
      const same = known.find(n => n.name.toLowerCase() === name.toLowerCase());
      if (t.person_id && (!same || same.id === t.person_id)) await api(`/names/${t.person_id}`, { name, ...(said && { kind: said }) });
      else {
        const kind = said || t.person_kind || (/^\s*(mr|mrs|ms|dr)\b/i.test(bank) || !['credit', 'prepaid', 'debit'].includes(t.card_type) ? 'person' : 'business');
        const id = same ? same.id : (await api('/names', { name, kind })).id;
        await api('/people/link', { txn_id: t.id, person_id: id });
        if (same && said && said !== same.kind) await api(`/names/${id}`, { kind: said });
      }
    }
    // The usual name, or none, takes this entry's own name away again
    const own = everyone || name === usual ? '' : name;
    if (picked && !own && !everyone && bank) {
      if (t.person_id) await api(`/names/${t.person_id}`, { kind: picked });
      else {
        const { id } = await api('/names', { name: bank, kind: picked });
        await api('/people/link', { txn_id: t.id, person_id: id });
      }
    }
    const details = { ...(own !== (t.own_name || '') && { name: own }), ...(note !== naming.note && { note }), ...(own && picked && { kind: picked }) };
    let message = 'Updated';
    if (Object.keys(details).length) {
      const saved = await api(`/transactions/${t.id}/details`, details, 'PUT');
      // A name that is always the same category files an unsorted payment too
      if (details.name && saved.needs_review && saved.suggested_category) {
        await api(`/categories/${t.id}/assign`, { category: saved.suggested_category });
        message = `Named, and filed under ${saved.suggested_category}`;
      }
    }
    if (standing && touched) {
      const { changed } = await api(`/transactions/${t.id}/standing`, { on: ticked }, 'PUT');
      if (changed) message = `Updated ${changed + 1} entries`;
    }
    closeEntryName();
    refreshAfterSplit();
    showToast(message, 'success');
  } catch (err) {
    console.error('Failed to save the name:', err);
    showToast(err.message || 'Could not save that change', 'danger');
  } finally {
    save.disabled = false;
  }
}

const DIALOG_CLOSERS = {
  confirmDialog: () => closeConfirmDialog(),
  moreSheet: () => closeMore(),
  repaymentDialog: () => closeRepaymentDialog(),
  peopleDialog: () => closePeopleDialog(),
  debugRawModal: () => closeRawMessageDebug(),
  debugNotesModal: () => closeDevNotesModal(),
  editDialog: () => closeEditDialog(),
  nameDialog: () => closeEntryName()
};
const FOCUSABLE = 'button:not([disabled]), [href], input:not([type=hidden]), select, textarea';
const dialogOpeners = new Map();

// An open box is a step in the history, so the phone's Back button closes it and not the page.
// One step serves however many are open; closing the last any other way takes the step out again
let steppingOut = false;

function closeBoxOnBack(e) {
  const boxes = [...dialogOpeners.keys()];
  if (!boxes.length) closeChoices(); // a list opened on the page being left
  const asked = !steppingOut;
  steppingOut = false;
  if (e.state?.box) {
    if (!boxes.length) history.back(); // Forward, to a box that is gone
    return;
  }
  // The browser may bring back a scroll position from before a reload; the page stays where it is
  const { scrollX, scrollY } = window, page = addressSection();
  if (!asked || boxes.length) requestAnimationFrame(() => {
    if (addressSection() === page) window.scrollTo(scrollX, scrollY);
  });
  if (asked && boxes.length && !closeOpenPanel()) DIALOG_CLOSERS[boxes.pop()]();
  if (boxes.length) history.pushState({ box: true }, '');
}

function leaveBoxStep() {
  // Another box opened, a page took the step, or a box closed with this one is already leaving
  if (dialogOpeners.size || !history.state?.box || steppingOut) return;
  steppingOut = true;
  history.back();
}

Object.keys(DIALOG_CLOSERS).forEach(id => {
  const dialog = document.getElementById(id);
  if (!dialog) return;
  new MutationObserver(() => {
    const open = dialog.style.display !== 'none';
    if (open && !dialogOpeners.has(id)) {
      dialogOpeners.set(id, document.activeElement);
      if (!history.state?.box) history.pushState({ box: true }, '');
      // The card, not a button: a stray Enter must not confirm anything
      dialog.querySelector('[role=dialog]').focus();
    } else if (!open && dialogOpeners.has(id)) {
      const opener = dialogOpeners.get(id);
      dialogOpeners.delete(id);
      setTimeout(leaveBoxStep, 0); // one box often makes way for another
      if (opener?.isConnected) opener.focus();
    }
  }).observe(dialog, { attributes: true, attributeFilter: ['style'] });
});

document.addEventListener('keydown', (e) => {
  const id = [...dialogOpeners.keys()].pop(); // the one opened last
  if (!id) return;
  if (e.key === 'Escape') {
    e.preventDefault();
    DIALOG_CLOSERS[id]();
  } else if (e.key === 'Tab') {
    const card = document.getElementById(id).querySelector('[role=dialog]');
    const stops = [...card.querySelectorAll(FOCUSABLE)].filter(el => el.offsetParent);
    const edge = e.shiftKey ? stops[0] : stops[stops.length - 1];
    if (document.activeElement === edge || document.activeElement === card) {
      e.preventDefault();
      (e.shiftKey ? stops[stops.length - 1] : stops[0])?.focus();
    }
  }
});
