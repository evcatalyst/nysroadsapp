# Implementation — Iteration 1

**Backend path choice (Q2): PATH A — FastAPI + Celery + Redis + Postgres/PostGIS.**

## Answers to Open Questions (Q1–Q10)

**Q1. Auth + roles**
- **Decision:** JWT-based auth with Cognito-compatible OIDC (Auth0/Okta) in the future; MVP uses FastAPI JWT validation with a simple user table and role claims (`end_user`, `ops`, `admin`).
- **TODO:** finalize IdP vendor. **Assumption:** start with internal JWT issuer for MVP. **Validate:** run a spike to test OIDC integration and verify claims mapping in 1–2 days.

**Q2. Primary backend stack choice and why**
- **Decision:** PATH A (FastAPI + Celery + Redis + Postgres/PostGIS).
- **Reason:** fast iteration, strong geospatial ecosystem with PostGIS + SQLAlchemy, and good async webhook handling.

**Q3. Minimal DB tables for MVP**
- `users`, `matters`, `parties`, `addresses`, `geocodes`, `road_segment_snaps`,
  `notices`, `payments`, `mail_pieces`, `process_service_jobs`, `documents`, `events`, `ris_versions`.

**Q4. Idempotency keys across Stripe, Lob, ServeManager**
- **Decision:** internal `idempotency_keys` table keyed by `(provider, scope, key)`; each outbound call writes a key.
- **Stripe:** use `Idempotency-Key` header for payment link creation.
- **Lob/ServeManager:** include `external_id` or `client_reference_id` where supported; fallback to dedupe via events table + unique constraints.
- **TODO:** confirm vendor-specific idempotency fields. **Validate:** read provider docs + run sandbox tests.

**Q5. RIS snap failure/low confidence fallback**
- **Decision:** store unsnapped geocode with `snap_status=FAILED|LOW_CONFIDENCE`, mark `needs_manual_review=true`, and allow ops to manually select a segment in the web console.
- **Validate:** build a manual snap UI that queries nearby segments within 50–100m.

**Q6. Vendor fallback strategies**
- **Mail:** if Lob down, queue for retry; ops can switch to Click2Mail adapter after a feature flag.
- **Process:** if ServeManager down, queue for retry; ops can switch to ABC Legal adapter after a feature flag.
- **TODO:** confirm SLA + APIs. **Validate:** simulate provider outage and flip feature flags.

**Q7. RIS refresh cadence + version tracking**
- **Decision:** annual refresh until proven otherwise; track `ris_versions` with dataset date, checksum, source URL, loaded_at.
- **Validate:** confirm NYSDOT update cadence during onboarding.

**Q8. Document storage + naming scheme**
- **Decision:** S3-compatible object storage with server-side encryption.
- **Naming:** `/{env}/matters/{matter_id}/notices/{notice_id}/{doc_type}/{vendor}/{timestamp}_{doc_id}.pdf`.
- **Validate:** ensure vendors return stable artifact URLs/bytes.

**Q9. Webhook security posture**
- **Decision:** verify signatures (Stripe/Lob) or shared secret (ServeManager), store raw payload, enforce replay protection with `events.dedupe_key` + timestamp validation.
- **TODO:** vendor-specific signature format. **Validate:** use vendor test webhook tooling.

**Q10. Top 10 risks + mitigations**
1. Vendor outage → queue + retry + manual reassign to backup provider.
2. Duplicate sends → idempotency keys + unique constraints + event dedupe.
3. PII leakage → encrypted storage + strict RBAC.
4. Wrong geocode/snap → confidence thresholds + manual review.
5. Stripe webhook delays → payment state derived from webhooks + reconciliation job.
6. Webhook spoofing → signature validation + IP allowlist (if available).
7. Document loss → immutable storage + checksum validation.
8. Queue backlog → metrics + autoscale workers.
9. Data drift in RIS → versioned snaps + periodic refresh job.
10. Operational errors (ops actions) → audit events + restricted admin actions.

## System Components & Responsibilities
- **iOS app:** intake, map selection, launch payment link in Safari, status view.
- **Web app (admin/ops):** case management, vendor monitoring, exceptions, manual snap, resend/cancel.
- **Backend API:** canonical data model, auth, business rules, provider adapters, webhook intake.
- **Worker/Queue:** async tasks for vendor calls, polling, reconciliation.
- **External providers:** Stripe Payment Links, Lob, ServeManager; optional Click2Mail/ABC Legal adapters.
- **RIS ingestion pipeline:** download and load RIS centerlines into PostGIS with versioning.

## Core Flows (Step-by-step)

### 1) Create Matter + Notice(s)
- **Trigger:** user submits intake.
- **Steps:** validate required fields → create `matter`, `party`, `address`, `notice` rows.
- **DB writes:** `matters`, `parties`, `addresses`, `notices`.
- **Vendor calls:** none.
- **Idempotency:** client request id stored in `events` if needed.
- **Audit events:** `events` record `matter.created`, `notice.created`.

### 2) Address/Geocode + RIS Snap
- **Trigger:** address submit or update.
- **Steps:** store geocode from UI → run snap query in PostGIS.
- **DB writes:** `geocodes`, `road_segment_snaps`.
- **Vendor calls:** none (Mapbox geocode done on client; backend stores canonical).
- **Retries/timeouts:** none.
- **Idempotency:** unique `(address_id, provider, lat, lng)` in `geocodes`.
- **Audit events:** `geocode.saved`, `snap.created`.

### 3) Quote + Payment
- **Trigger:** notice ready.
- **Steps:** compute quote → create Stripe Payment Link → return URL.
- **DB writes:** `payments` (status=CREATED).
- **Vendor calls:** Stripe Payment Link create.
- **Retries/timeouts:** 3 retries with backoff; idempotency key per payment.
- **Idempotency keys:** `payments.idempotency_key` used in Stripe request header.
- **Audit events:** `payment.link_created`.

### 4) Mailing Fulfillment + Tracking
- **Trigger:** Stripe payment confirmed webhook → notice becomes PAID.
- **Steps:** queue mail job → create Lob mail piece → store vendor id + proof.
- **DB writes:** `mail_pieces`, update `notices` status.
- **Vendor calls:** Lob create.
- **Retries/timeouts:** 5 retries with backoff; stop if vendor returns 4xx.
- **Idempotency keys:** `mail_pieces.external_id` unique.
- **Audit events:** `mail.created`, `mail.status_updated`.
- **Documents:** proof PDFs stored in `documents`.

### 5) Process Service Job Fulfillment + Tracking
- **Trigger:** Stripe payment confirmed.
- **Steps:** queue process job → create ServeManager job → attach docs.
- **DB writes:** `process_service_jobs`, `documents`, update `notices` status.
- **Vendor calls:** ServeManager create.
- **Retries/timeouts:** 5 retries with backoff.
- **Idempotency keys:** `process_service_jobs.external_id` unique.
- **Audit events:** `process.created`, `process.status_updated`.
- **Documents:** affidavits stored in `documents`.

### 6) Webhook Ingestion (Stripe + Lob + ServeManager)
- **Trigger:** inbound webhook.
- **Steps:** verify signature → store raw payload → dedupe → apply state changes.
- **DB writes:** `events` (immutable), `payments`/`mail_pieces`/`process_service_jobs` updates.
- **Idempotency keys:** `events.dedupe_key` unique.

### 7) Reconciliation Jobs
- **Trigger:** scheduled Celery beat.
- **Steps:** poll providers for stale statuses, update internal status.
- **DB writes:** update rows, append events.
- **Retries/timeouts:** standard backoff, stop after 24h.

## API Contract (REST)

**Auth:** Bearer JWT with role claims. For MVP, accept signed internal JWT.

**Endpoints**
- `POST /v1/matters`
- `GET /v1/matters/{id}`
- `POST /v1/notices`
- `POST /v1/notices/{id}/quote`
- `POST /v1/notices/{id}/payment-link`
- `POST /v1/webhooks/stripe`
- `POST /v1/webhooks/lob`
- `POST /v1/webhooks/servemanager`

**Example: Create Matter**
```json
POST /v1/matters
{
  "title": "Accident 2024-01-15",
  "parties": [
    {"role": "sender", "name": "Jane Doe"},
    {"role": "recipient", "name": "John Smith"}
  ],
  "address": {"line1": "123 Main St", "city": "Albany", "state": "NY", "postal": "12207"},
  "incident": {"lat": 42.6514, "lng": -73.7553}
}
```

**Example: Payment Link**
```json
POST /v1/notices/{id}/payment-link
{
  "currency": "USD",
  "amount_cents": 2500
}
```

**Webhook headers (TODO placeholders)**
- Stripe: `Stripe-Signature: t=..., v1=...`
- Lob: `X-Lob-Signature: ...`
- ServeManager: `Authorization: Bearer <secret>` (TODO)

## Data Model (Postgres + PostGIS)

**Tables (MVP)**
- `users(id, email, role, created_at)`
- `matters(id, title, status, created_by, created_at)`
- `parties(id, matter_id, role, name)`
- `addresses(id, line1, city, state, postal, country)`
- `geocodes(id, address_id, provider, lat, lng, confidence, raw)`
- `road_segment_snaps(id, geocode_id, ris_version_id, segment_id, snap_point, distance_m, status)`
- `notices(id, matter_id, type, status, quote_cents)`
- `payments(id, notice_id, provider, status, amount_cents, payment_link_url, idempotency_key)`
- `mail_pieces(id, notice_id, provider, external_id, status, tracking_id)`
- `process_service_jobs(id, notice_id, provider, external_id, status)`
- `documents(id, notice_id, type, url, checksum, created_at)`
- `events(id, provider, event_type, dedupe_key, payload_json, created_at)`
- `ris_versions(id, source_url, dataset_date, checksum, loaded_at)`

**Indexes**
- `geocodes (address_id, provider)`
- `road_segment_snaps USING GIST (snap_point)`
- `events (provider, dedupe_key) UNIQUE`
- `mail_pieces (provider, external_id) UNIQUE`
- `process_service_jobs (provider, external_id) UNIQUE`

**Event table**
- Immutable append-only, store raw payload, and parsed fields for dedupe + audit.

## Provider Adapter Interfaces (Python)

```python
# app/providers/base.py
from typing import Protocol

class PaymentsProvider(Protocol):
    def create_payment_link(self, amount_cents: int, currency: str, idempotency_key: str) -> str: ...

class MailProvider(Protocol):
    def create_mail_piece(self, notice_id: str, pdf_url: str, external_id: str) -> dict: ...

class ProcessServerProvider(Protocol):
    def create_job(self, notice_id: str, pdf_url: str, external_id: str) -> dict: ...
```

```python
# app/providers/lob.py
class LobProvider:
    def create_mail_piece(self, notice_id: str, pdf_url: str, external_id: str) -> dict:
        # TODO: call Lob API
        return {"external_id": external_id, "status": "created"}
```

```python
# app/providers/servemanager.py
class ServeManagerProvider:
    def create_job(self, notice_id: str, pdf_url: str, external_id: str) -> dict:
        # TODO: call ServeManager API
        return {"external_id": external_id, "status": "created"}
```

```python
# app/providers/stripe_webhooks.py
import hmac
import hashlib

def verify_stripe_signature(payload: bytes, signature: str, secret: str) -> bool:
    # TODO: implement Stripe signature verification
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```

## Background Jobs & Schedules
- **Jobs:**
  - `create_mail_piece` (triggered on payment success)
  - `create_process_job` (triggered on payment success)
  - `poll_mail_status` (hourly)
  - `poll_process_status` (hourly)
  - `reconcile_payments` (daily)
- **Retry policy:** exponential backoff, max 5 attempts.
- **DLQ:** failed jobs stored in `events` + `dead_letters` table (TODO for later).
- **Rate limiting:** per-provider token bucket in Redis.

## Deployment & Environments
- **Envs:** local/dev/staging/prod.
- **Env vars (grouped):**
  - DB: `DATABASE_URL`
  - Redis: `REDIS_URL`
  - Stripe: `STRIPE_API_KEY`, `STRIPE_WEBHOOK_SECRET`
  - Lob: `LOB_API_KEY`, `LOB_WEBHOOK_SECRET`
  - ServeManager: `SERVEMANAGER_API_KEY`
  - Storage: `STORAGE_BUCKET`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`
- **Secrets:** environment variables in MVP.
- **Document storage:** S3-compatible with SSE, naming scheme in Q8.
- **Observability:** structured logs + basic metrics (request count, queue depth).

## Testing Strategy
- Unit tests for provider adapters with mocked HTTP.
- Webhook contract tests using signed fixtures.
- Integration tests with docker-compose (Postgres + Redis + FastAPI + Celery).
- Staging checklist: create matter → pay → vendor job created → webhook updates.

## Risks & Mitigations
- See Q10 list (top 10 risks). Include in risk register in repo.

## Repo Skeleton (Preferred)
```
app/
  main.py
  api/
    v1.py
  models/
    __init__.py
  providers/
    base.py
    lob.py
    servemanager.py
    stripe_webhooks.py
  workers/
    tasks.py
migrations/
  001_init.sql
README.md
```

**Key stub files (examples):**
```python
# app/main.py
from fastapi import FastAPI

app = FastAPI()

@app.get("/health")
def health():
    return {"ok": True}
```

```sql
-- migrations/001_init.sql
CREATE EXTENSION IF NOT EXISTS postgis;
```

---

# Implementation — Iteration 2 (Reliability & Audit)

**Delta from Iteration 1**

## Added/Updated Decisions (Q1–Q10)
- **Q4:** add `idempotency_keys` table with TTL for retries.
- **Q9:** enforce replay protection using `events.dedupe_key` plus a provider timestamp window (e.g., 5–10 minutes). **TODO:** confirm vendor timestamps.

## Reliability Additions
- **Idempotency table**
  - `idempotency_keys(id, provider, scope, key, request_hash, created_at)`
  - Unique `(provider, scope, key)`.
- **Immutable audit events**
  - For every webhook or outbound vendor call, write `events` before state change.
- **Webhook verification**
  - Add strict verification errors and metrics on failures.
- **Reconcile jobs**
  - Add daily job to compare Stripe payments vs internal `payments` table.

## Flow Enhancements (Delta)
- **Webhook ingestion:** store raw payload first, then verify signature, then update state; on failure, mark `events.verification_failed=true`.
- **Mail/process creation:** require idempotency key per notice + type.

## Data Model Delta
- Add `idempotency_keys`, `dead_letters` table.
- Add `events.verification_failed` boolean.

## Testing Delta
- Add replay tests: send same webhook twice → ensure no double send.

---

# Implementation — Iteration 3 (Compliance & Ops Readiness)

**Delta from Iteration 2**

## Added/Updated Decisions (Q1–Q10)
- **Q1:** enforce RBAC via role claims + backend policy checks (`ops` vs `admin`).
- **Q8:** add retention hooks for document lifecycle (delete after retention period). **TODO:** define policy with legal.

## Compliance Additions
- **PII handling:** encrypt address fields at rest (application-level or Postgres pgcrypto).
- **Retention hooks:** scheduled job to flag/delete documents/events past retention.
- **RBAC:** enforce role checks on admin endpoints.
- **Admin tooling:** build ops dashboard for manual snap + resend/cancel.

## Data Model Delta
- `addresses.encrypted_payload` (if app-level encryption).
- `documents.retention_expires_at`.
- `events.retention_expires_at`.

## Observability Delta
- Add metrics for queue lag, webhook verification failures, vendor error rate.

---

# Implementation — Iteration 4 (Production Hardening)

**Delta from Iteration 3**

## Added/Updated Decisions (Q1–Q10)
- **Q6:** automated provider failover rules with feature flags and on-call approval.
- **Q7:** add a runbook to verify RIS ingestion checksums and row counts.

## Production Additions
- **Runbooks:** incident response for vendor outage, webhook failures, payment reconciliation.
- **Disaster recovery:** automated DB backups, restore test quarterly.
- **CI/CD:** build/test/deploy pipeline with migration gate.
- **Multi-tenant readiness:** include `org_id` on core tables and enforce per-tenant scoping.
- **Cost/scale:** partition events table monthly, archive old events to cheaper storage.

## Data Model Delta
- Add `orgs` table + `org_id` foreign key on core entities.
- Add `events` partitioning strategy.

## Ops Delta
- Add runbooks in repo + on-call rotation.

