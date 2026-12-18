# Eaglytics / Dr. CAPI — Business Development Platform

Internal web application for outbound email infrastructure, lead sourcing, verification, AI personalization, outreach, and reporting.

## Architecture (per Technical Blueprint)

- **Frontend:** Next.js (App Router, TypeScript) — `frontend/`
- **Backend:** FastAPI (Python) + SQLAlchemy — `backend/`
- **Database:** SQLite for zero-config local development; PostgreSQL (`DATABASE_URL`) for Cloud SQL / production.
- **Provider Adapters:** Pluggable backend adapters in `backend/app/adapters/` so Cloudflare, Instantly, Google Workspace / M365, and future lead/verification vendors can run live when credentials are set or in sandbox mode during setup.

## Priority 1 — Email Infrastructure (Implemented)

- **Cloudflare DNS Automation:** Sync existing Cloudflare zones, verify DNS, and configure MX, SPF, DKIM, and DMARC records via Cloudflare API v4.
- **Domain Inventory & Approval Flow:** Search availability, request purchase, approve domains, and track renewal & authentication health.
- **Mailbox Provisioning:** Create mailboxes on verified domains (Google Workspace / Microsoft 365).
- **Instantly Warm-up Integration:** Sync Instantly V2 accounts and warm-up analytics, start/pause/resume warm-up, and monitor the 21-day ramp, inbox placement, and 14-day bounce rate.
- **Webhook Receiver:** `POST /api/webhooks/instantly` with event logging and idempotency deduplication.

## Quick Start

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

API docs available at `http://localhost:8000/docs`.

### 2. Frontend (Next.js)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

## Connecting Live Providers

Add credentials to `backend/.env` (never commit `.env`):

```env
CLOUDFLARE_API_TOKEN=your_cloudflare_api_token
CLOUDFLARE_ACCOUNT_ID=your_cloudflare_account_id
INSTANTLY_API_KEY=your_instantly_v2_api_key
```

When credentials are omitted, each adapter runs in **Sandbox Mode** so the full workflow can be tested safely without buying domains or sending emails.

## Pushing to GitHub

```powershell
git remote add origin <your-github-repo-url>
git push -u origin main
```
