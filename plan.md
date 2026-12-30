# AdultMoney (Personal Expense Intelligence) — Master Architecture & Project Plan

> **Document Version:** 4.0  
> **Status:** Live / Active Development (Phases 0–6 Complete, Phase 7 in progress)  
> **Target Audience:** Engineering Agents & Human Maintainers  
> **Location:** `<repo>/plan.md`

---

## 1. Executive Summary & Product Vision

**AdultMoney** is an automated, self-hosted personal expense intelligence platform tailored for Indian banking, credit card, and UPI ecosystems. It continuously captures credit card, debit card, net banking, wallet, and UPI transactions via a lightweight native Android companion app and SMS/notification listeners, securely pushes raw payloads to a self-hosted FastAPI backend, computes true net personal spend using counterparty-aware ledger accounting, auto-tags date-bounded trips/events, and provides an Impeccable, dark-mode web PWA for analytics and review.

### Primary User Profile & Operating Context
- **User:** Single personal user managing transactions across 9+ credit/debit cards, multiple UPI accounts (Google Pay, PhonePe, Paytm), and meal wallets (Pluxee/Sodexo).
- **Environment:** Self-hosted on a Google Cloud `e2-micro` VM (1 vCPU, 1 GB RAM, Debian Linux) alongside an existing Telegram bot (`ipo-wise-bot`), fronted by Nginx on a dedicated subdomain (`expense.domain.com`) with automated Let's Encrypt SSL.
- **Resource Budget:** Under 50 MB RAM for the entire backend daemon. Zero heavy node runtimes in production.

---

## 2. Core Architectural Principles & Invariants

1. **Store Raw First, Parse Later:** Every incoming SMS or notification payload is stored verbatim in `raw_messages` before parsing. If bank formats change or parsers fail, zero data is lost. Messages can be re-parsed historically at any time.
2. **Deterministic Precision over LLM Hallucinations:** All monetary amounts, dates, card identifiers, and transaction types (`debit`/`credit`) are extracted via deterministic, data-driven regex templates and mathematical normalization. LLMs/heuristics are strictly reserved for non-destructive category labeling and classification.
3. **Signed Integer Paise Arithmetic:** Currency values are stored and calculated strictly as integer paise (`amount_paise = amount_inr * 100`) across SQLite and backend models to eliminate IEEE 754 floating-point rounding errors.
4. **Counterparty-Aware True Net Personal Spend:** When you pay for a group, your personal spend is only `my_share_paise`. The remaining portion (`reimbursable_paise`) is treated as a short-term asset/receivable owed back to you, not an expense.
5. **No Silent Transaction Loss:** Transactions that fail template matching are classified as `needs_review` and surfaced in the Ambiguity Review queue on both the Android companion app and the Web UI.
6. **Data Privacy & Zero Cloud Exposure:** Financial SMS text, unredacted credentials, and banking telemetry never leave the user's private infrastructure. Images and OCR remain entirely on the phone.

---

## 3. Decision Log & Architecture Choices

| ID | Topic | Decision | Context & Rationale | Status |
|:---|:---|:---|:---|:---|
| **D1** | **Phone Client** | **Native Android Companion (Kotlin)** | Tasker was rejected due to fragility across Android OS battery optimizations and lack of on-device Room outbox, HMAC signing, and notification listener capabilities. | **Locked & Implemented** |
| **D2** | **Ingestion Pipeline** | **Store Raw First, Parse Later** | Parsers inevitably encounter format changes or new bank routes. Storing raw SMS payloads first allows historical reprocessing without data loss. | **Locked & Implemented** |
| **D3** | **Parser Subsystem** | **Data-Driven Template Registry (YAML + SQLite)** | Templates live in YAML and sync into SQLite on boot. Custom templates and merchant overrides can be created via API or companion app without deploying code. | **Locked & Implemented** |
| **D4** | **Classifier vs Extractor** | **Deterministic Extraction, Heuristic Classification** | Extracting numbers with AI models introduces hallucinations and latency. Deterministic regex extracts exact numbers; keyword engines classify category. | **Locked & Implemented** |
| **D5** | **Deduplication** | **Multi-tier (Idempotency Key + 5-min Fuzzy Bucketing)** | Handled at two levels: (1) Client UUID in outbox, (2) Backend window deduplication matching card last4, amount paise, and transacted timestamp within a 5-minute bucket. | **Locked & Implemented** |
| **D6** | **Ledger Math** | **Integer Paise Math & Counterparty Splits** | All database transactions track `amount_paise`, `my_share_paise`, and `reimbursable_paise`. Total spend versus personal net burn is derived dynamically. | **Locked & Implemented** |
| **D7** | **Backend Stack** | **FastAPI + SQLite (WAL Mode) + SQLAlchemy** | Python 3.9/3.12 with Uvicorn. SQLite in Write-Ahead-Logging mode uses < 30 MB RAM on the 1 GB VM, with zero external database server overhead. | **Locked & Implemented** |
| **D8** | **Frontend Stack** | **Vanilla HTML5 + Modern CSS + Vanilla JS** | Eliminates Node.js build pipelines and server-side memory bloat. Served directly by FastAPI `StaticFiles` from `backend/static/`. PWA-enabled. | **Locked & Implemented** |
| **D9** | **Design System** | **Impeccable Dark Utilitarian Luxury** | Dark aesthetic (`#090D16`, `#0F172A`), high-contrast financial typography (Inter for UI, JetBrains Mono for figures), accessible non-modal dialogs, zero emojis in UI buttons. | **Locked & Implemented** |
| **D10** | **Transport Security** | **HMAC-SHA256 Signatures & Timestamp Replay Defense** | All requests from the companion app include `X-Device-Id`, `X-Timestamp`, and `X-Signature` (`HMAC-SHA256(secret, timestamp + body)`). Requests older than 300s are rejected. | **Locked & Implemented** |
| **D11** | **Categorizer** | **Keyword Hierarchy + Merchant Memory** | Keyword rules map merchants to categories. When a user manually recategorizes an item, a `merchant_rules` entry is recorded to auto-categorize future transactions. | **Locked & Implemented** |
| **D12** | **Non-Transactional Dismissal** | **1-Tap Dismissal with Ignore Rules** | Bank OTPs, promo SMS, and non-expense alerts can be dismissed with 1 tap, automatically generating regex patterns in `ignore_rules` to suppress future noise. | **Locked & Implemented** |
| **D13** | **Meal / Wallet SMS** | **Pluxee Heuristic Parser** | Expanded financial SMS capture to recognize Sodexo/Pluxee wallet debits (format: `Rs. X spent from Pluxee Meal wallet... at Y`). | **Locked & Implemented** |
| **D14** | **Unparsed SMS Fallback** | **Companion App Raw SMS Inspector + 1-Tap Convert** | In the Android companion app, users can view all captured SMS (including ignored and unparsed) and tap "Convert to Transaction" to teach the backend new rules on the fly. | **Locked & Implemented** |
| **D15** | **Trips & Expense Tags** | **Date-Bounded Window Auto-Tagging** | Users can define tags with `start_date` and `end_date` (e.g. "Goa Trip 2026"). Any transaction occurring within this window automatically inherits the tag upon ingestion. | **Locked & Implemented** |
| **D16** | **Tag Exclusions** | **Manual Untagging Exclusion Rules** | If a user untags a transaction from an active trip (e.g., an automatic home utility bill paid during vacation), a `TagExclusion` record prevents the auto-tagger from re-attaching it. | **Locked & Implemented** |
| **D17** | **Modal Confirmation UX** | **Custom Glassmorphism Modals over Native Alerts** | Replaced all native browser `confirm()` and `alert()` calls with custom `#confirmDialog` components to eliminate WebView/PWA suppression bugs. | **Locked & Implemented** |
| **D18** | **Static Asset Delivery** | **Cache-Busting Query Params + No-Cache Middleware** | Added HTTP headers (`Cache-Control: no-cache, no-store, must-revalidate`) and asset versioning (`app.js?v=...`) to ensure companion WebViews always run fresh code. | **Locked & Implemented** |
| **D19** | **Statement Reconciliation** | **Phase 7: Offline Bank PDF/CSV Parser** | Safety net feature to import monthly bank statements and perform 3-way gap analysis (Missing from SMS, Orphaned SMS, Amount Mismatches). | **In Progress / Planned** |
| **D20** | **Database Disaster Recovery** | **Litestream Continuous Replication** | SQLite WAL continuous replication stream direct to Cloudflare R2 / AWS S3 for zero-maintenance off-site backups. | **Planned** |
| **D21** | **Data Cutoff (Oct 2026)** | **Configurable Ingestion Floor & Historical Purge** | All pre-October 2026 historical test/seed data (470 transactions, 543 raw messages) purged. Ingestion pipeline enforces `DATA_COLLECTION_START_DATE = 2026-10-01T00:00:00` rejecting prior payloads. Companion app provides configurable `collection_start_date` setting with native DatePicker, flooring backfill, SMS receiver, and notification listener to that date. | **Locked & Implemented** |
| **D22** | **Loans Category** | **First-Class Category & Heuristics** | Added `Loans` category to catalog with keywords for Indian NBFCs and bank loan debits (home loan, car loan, EMI, repayment, Bajaj Finance, HDBFS, Tata Capital, etc.). Excluded from automatic split-bill prompts, exposed in web/mobile review dialogs, filters, and budgets. | **Locked & Implemented** |
| **D23** | **Proactive Companion Action Notifications** | **Push Alerts with 1-Tap Split & Non-Expense Dismissal** | On-device notifications enabled via Android 13+ `POST_NOTIFICATIONS`. Ingestion flags `is_split_candidate` on all expenses >= ₹500 or in dining/travel/groceries. Outbox sync immediately posts an actionable notification with 1-tap `½ Split` (setting 50% reimbursable share), `❌ Not Expense` (dismissing & training ignore rules), or `Review` directly from the notification shade. | **Locked & Implemented** |
| **D24** | **Custom Category Provision & Standard Grocery** | **Dynamic Category Manager & Unified Taxonomy** | Standardized `Grocery` category in catalog. Built `CustomCategory` model, migration, and API (`GET /catalog`, `GET /custom`, `POST /`, `DELETE /custom/{id}`). Added Category Manager to Budgets & Rules web dashboard with 1-tap creation and deletion, plus `+ More` custom category prompt in Review Queue. | **Locked & Implemented** |

---

## 4. Current State & Subsystem Breakdown

### 4.1 Backend Engine (`backend/`)
- **Framework:** FastAPI with Uvicorn worker.
- **Database:** SQLite at `backend/expense_tracker.db` with WAL mode and foreign key constraints enabled.
- **Auto-Migrations:** [migrate_sqlite_schema()](backend/app/core/database.py#L35-L95) dynamically checks table definitions on startup and applies schema patches (e.g. `tag_id`, `is_split`, `location_name`, `tags` junction tables, `custom_categories`) without requiring complex Alembic scripts.
- **Tests:** 33 comprehensive tests across 11 modules in `backend/tests/` (100% passing).

#### Key Models (`backend/app/models/`):
1. **Device:** Registered client hardware (`device_id`, `hmac_secret`, `device_name`, `last_seen_at`).
2. **RawMessage:** Durable raw payload audit table (`source`, `sender`, `body`, `received_at`, `status`).
3. **Transaction:** Normalized ledger record (`amount_paise`, `my_share_paise`, `reimbursable_paise`, `category`, `merchant_clean`, `status`, `card_last4`, `transacted_at_utc`, `location_lat`, `location_lng`).
4. **ParserTemplate:** Data-driven regex template registry (`bank_code`, `message_type`, `regex_pattern`, `amount_group`, `merchant_group`, etc.).
5. **MerchantRule:** Learned user categorization memory (`merchant_pattern`, `category`, `confidence`).
6. **IgnoreRule:** Rules to discard non-transactional SMS (OTPs, promotional spam, balance inquiries).
7. **Tag & TagExclusion:** Multi-category tags with date windows (`start_date`, `end_date`, `auto_tag_active`), and junction exclusion table.
8. **CategoryBudget:** Monthly budget limits and burn tracking by category.
9. **CustomCategory:** User-created categories stored in SQLite and merged into the active catalog.

### 4.2 Parser Subsystem (`backend/app/parser/`)
- **Normalizer:** Strips TRAI/DLT carrier headers (e.g., `AD-HDFCBK-A` -> `HDFCBK`) and standardizes currency expressions (`Rs.`, `INR`, `₹`).
- **Template Registry:** 8+ pre-configured YAML bank parser definitions in `backend/app/parser/templates/`:
  - `hdfc_credit_default.yaml`, `hdfc_debit_default.yaml`
  - `icici_credit_default.yaml`, `icici_debit_default.yaml`
  - `hsbc_credit_default.yaml`, `hsbc_multiline.yaml`
  - `sbi_credit_default.yaml`, `axis_card_default.yaml`
  - `scapia_federal_default.yaml`, `jupiter_csb_default.yaml`
  - `gpay_upi_default.yaml`, `pluxee_wallet_default.yaml`
- **Dynamic Learning Endpoint:** `/api/v1/parser/templates` allows runtime ingestion of new templates.
- **Raw Reparse CLI & Service:** Reprocesses all or selected raw messages when a new template is registered.

### 4.3 Auto-Categorizer & Rules Engine (`backend/app/categorizer/`)
- **Default Catalog:** Curated Indian expense categories:
  - `Food & Dining`, `Grocery`, `Shopping & E-Commerce`, `Travel & Commute`, `Fuel`, `Bills & Utilities`, `Entertainment & Subscriptions`, `Health & Medical`, `Loans`, `Transfers`, `Rewards & Cashback`.
- **Dynamic Custom Categories:** Users can add new categories on the website; they are persisted in `custom_categories` and dynamically populated in all dropdowns, filters, review queues, and budgets.
- **Merchant Rule Precedence:** If a transaction merchant matches an existing `MerchantRule`, that category takes priority over generic keyword heuristics.
- **Ignore Engine:** Regex patterns evaluate sender and body. When matched, raw messages are marked as `ignored` and omitted from the transaction ledger.

### 4.4 Shared Expenses & Split Bills (`backend/app/api/v1/endpoints/transactions.py`)
- **Quick Presets:** ½ Split, ⅓ Split, and Custom Share calculations.
- **Smart Suggestions:** Auto-identifies dining or entertainment transactions over ₹1,000 as split candidates with visual indicators.
- **Reimbursable Ledger:** Aggregates group receivables pool and net out-of-pocket spend on the dashboard.

### 4.5 Trips & Expense Tags System (`backend/app/services/tag_service.py`)
- **Concept:** Orthogonal tagging over standard categories.
- **Date Window Automation:** A tag configured with dates automatically captures incoming expenses in that timeframe without manual intervention.
- **Retroactive Batching:** Creating or editing a trip offers 1-tap retroactive tagging across historical transactions within the date window.
- **Manual Overrides:** Users can remove a tag from an individual transaction. The system records a `TagExclusion`, ensuring auto-tagging will not re-add it.
- **Deletion Safety:** Deleting a tag clears associated exclusions and unlinks transactions while leaving ledger records fully intact.

### 4.6 Native Android Companion App (`android/`)
- **Language & SDK:** Kotlin, MinSDK 26, TargetSDK 34, Material 3 Design System.
- **SmsBroadcastReceiver:** Intercepts incoming SMS with `android.provider.Telephony.SMS_RECEIVED`.
- **ExpenseNotificationListenerService:** Monitors status bar notifications for UPI and banking apps (Google Pay, PhonePe, Paytm, CRED).
- **Room Database Outbox:** Every captured SMS is instantly stored in local SQLite (`outbox_messages`) with status `PENDING`.
- **WorkManager & Immediate Sync:** Triggered immediately on message receipt, with exponential backoff retry in background if offline.
- **Security:** In-memory HMAC-SHA256 signature generator utilizing secret stored in Android Keystore / SharedPreferences.
- **In-App Review Trays (`MainActivity.kt`):**
  - **Review Queue BottomSheet:** List of unreviewed/ambiguous transactions with 1-tap category chips.
  - **Raw SMS Inspector BottomSheet:** View all captured SMS (Parsed, Ignored, Unparsed). Provides a **Convert to Transaction** button to manually capture ignored/unparsed messages.

### 4.7 Web Dashboard & PWA (`backend/static/`)
- **Aesthetic:** Dark utilitarian luxury with clean glassmorphism, accent badges, and tabular figures.
- **Views:**
  - **Dashboard:** Monthly spend total, budget burn progress bar, pending review pill, active live trip banner, recent transactions.
  - **Transactions Ledger:** Desktop table and mobile card layouts, category filters, issuer badges, split controls, tag pills with inline tag popover.
  - **Review Queue:** Card-based inspection showing raw SMS body alongside parsed values, with 1-tap category selectors and "Dismiss Non-Expense" button.
  - **Trips & Tags:** Dedicated management ledger, date-window displays, outflow metrics, category breakdown bars, and slide-in trip creator/editor drawer.
  - **Analytics:** Category donut breakdown, daily outflow bars, issuer volume cards.
  - **Budgets & Rules:** Category budget manager and inspectable list of active `Ignore Rules` with deletion support.

---

## 5. API Route Specification

All routes are prefixed with `/api/v1`.

### Ingestion & Raw Messages
- `POST /ingest/sms` — Ingest raw SMS with HMAC verification.
- `POST /ingest/notification` — Ingest raw Android notification.
- `POST /ingest/convert-raw` — Manually convert an unparsed raw SMS into a transaction and optionally create a merchant rule.
- `GET /raw-messages/unreviewed` — Fetch unreviewed/ambiguous raw messages.
- `GET /raw-messages/all` — Fetch raw messages across all states (parsed, ignored, unparsed).

### Transactions
- `GET /transactions` — Paginated transactions with optional filters (`category`, `issuer`, `tag`, `search`, `status`).
- `GET /transactions/recent` — Fetch recent transactions for dashboard preview.
- `POST /transactions/{id}/split` — Set split parameters (`my_share_inr`, `reimbursable_inr`, `split_ratio_label`).
- `POST /transactions/{id}/unsplit` — Revert split and return to 100% personal expense.
- `POST /transactions/{id}/tags` — Attach a tag by name or ID.
- `DELETE /transactions/{id}/tags/{tag_name_or_id}` — Remove a tag and create a `TagExclusion`.
- `GET /transactions/export/csv` — Stream full ledger as RFC-compliant CSV.

### Tags & Trips
- `GET /tags` — List all tags with spending metrics, transaction counts, and active status.
- `POST /tags` — Create a new tag/trip with optional date window and retroactive tagging.
- `GET /tags/{tag_id}` — Retrieve tag details and linked transactions.
- `PUT /tags/{tag_id}` — Update tag name, color, icon, date window, or auto-tagging status.
- `DELETE /tags/{tag_id}` — Safely delete a tag and clear exclusions.

### Categorization & Rules
- `GET /categories/catalog` — Retrieve catalog of standard categories.
- `POST /categories/{txn_id}/categorize` — Categorize transaction and remember merchant preference.
- `POST /categories/{txn_id}/dismiss-non-transactional` — Dismiss transaction and generate `ignore_rules` entry.
- `GET /categories/ignore-rules` — List active ignore rules.
- `DELETE /categories/ignore-rules/{rule_id}` — Delete an ignore rule.

### Parser & Analytics
- `POST /parser/templates` — Register a custom dynamic parser template.
- `POST /parser/reparse` — Trigger historical re-parsing of raw messages.
- `GET /analytics/summary` — High-level summary metrics (spend, budget burn, receivables pool).
- `GET /analytics/trends` — Daily spend breakdown and issuer distribution.

---

## 6. Database Schema Diagram (Logical)

```mermaid
erDiagram
    devices ||--o{ raw_messages : sends
    raw_messages ||--o| transactions : parsed_into
    transactions }o--o{ tags : transaction_tags
    tags ||--o{ tag_exclusions : excludes
    transactions ||--o{ tag_exclusions : excluded_from
    categories ||--o{ merchant_rules : maps_to
    categories ||--o{ category_budgets : limits

    raw_messages {
        int id PK
        string source
        string sender
        string body
        datetime received_at
        string status
        string client_message_id
    }

    transactions {
        int id PK
        int raw_message_id FK
        string issuer
        string card_last4
        string transaction_type
        int amount_paise
        int my_share_paise
        int reimbursable_paise
        string currency
        string merchant_raw
        string merchant_clean
        string category
        datetime transacted_at_utc
        boolean is_split
        string status
    }

    tags {
        int id PK
        string name
        string color
        string icon
        datetime start_date
        datetime end_date
        boolean auto_tag_active
    }

    tag_exclusions {
        int id PK
        int tag_id FK
        int transaction_id FK
        datetime created_at_utc
    }
```

---

## 7. Operational Runbook

### Local Development & Verification
1. **Activate Virtualenv:**
   ```bash
   cd <repo>
   source .venv/bin/activate
   ```
2. **Run Backend Server:**
   ```bash
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --app-dir backend
   ```
   - Web App UI: `http://localhost:8000/`
   - API Docs: `http://localhost:8000/docs`
3. **Run Test Suite:**
   ```bash
   pytest backend/tests/ -v
   ```

### Building the Android Companion App
1. **Navigate to Android Root:**
   ```bash
   cd <repo>/android
   ```
2. **Build Debug APK:**
   ```bash
   ./gradlew assembleDebug
   ```
   - APK output location: `android/app/build/outputs/apk/debug/app-debug.apk`
3. **Install on Connected Device via ADB:**
   ```bash
   adb install -r app/build/outputs/apk/debug/app-debug.apk
   ```
4. **Required Device Permissions to Grant:**
   - SMS Permission (`RECEIVE_SMS`, `READ_SMS`)
   - Notification Access (enable `Expense Companion` in Android Settings -> Special App Access -> Notification Access)
   - Unrestricted Battery Optimization (Settings -> Battery -> Unrestricted)

### Production Deployment (Google Cloud VM)
- **Host:** Debian Linux (`e2-micro`, 1 GB RAM).
- **Service Directory:** `/home/<vm_user>/expense-tracker/backend`
- **Process Manager:** PM2 (`ecosystem.config.js`).
- **Commands on VM:**
  ```bash
  pm2 start ecosystem.config.js
  pm2 save
  pm2 logs expense-tracker-api
  ```
- **Nginx Reverse Proxy:** Configuration available at [deploy/nginx/expense.domain.com.conf](deploy/nginx/expense.domain.com.conf).

---

## 8. Remaining Roadmap & Next Steps

1. **Phase 7: Statement Import & 3-Way Reconciliation:**
   - Build client-side PDF/CSV parser for monthly credit card statements (HDFC, ICICI, SBI).
   - Implement reconciliation diff algorithm comparing statement transactions with SMS ledger:
     - Flag missing transactions (never arrived via SMS).
     - Flag amount discrepancies (e.g., dynamic currency conversion or forex markups).
     - Reconcile and auto-clear verified transactions.
2. **Continuous Cloud Backup (Litestream):**
   - Configure Litestream sidecar on the GCP VM to replicate `expense_tracker.db` WAL frames continuously to an S3/Cloudflare R2 bucket.
3. **Optional Telegram Alerts Bot:**
   - Connect `TELEGRAM_BOT_TOKEN` to send instant notifications for ambiguity reviews or daily spend summaries.
4. **Android APK Release Build:**
   - Configure release signing keystore in `android/app/build.gradle.kts` for persistent production sideloading.
