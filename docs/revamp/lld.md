# Low-level design

## Python modules and request path

| Module | Responsibilities |
| --- | --- |
| identity | Identity-provider claims, session binding, step-up, role mapping, and session revocation |
| schedules | Prescription drafts, reviewed schedule versions, dose occurrences, history, and reminders |
| memory | Notes, date resolution, deletion, and observable sharing |
| voice | Audio validation, transcription, routing, decision schema, proposals, localized response, and speech |
| retrieval | Versioned guides, vector ranking, AGE traversal, citation validation, and fallbacks |
| access | Invitations, grants, clinician audiences, and disclosure audit |
| visits | Slot views, bookings, patient-approved packets, and provider state |
| help | Contact setup, cancellation window, dispatch policy, and provider receipts |
| workers | Leased jobs, reminders, ingestion, delivery, reconciliation, and maintenance |

Run each care operation in an explicit transaction with the actor context assigned by Python. With pooled connections, use transaction-local context and verify it resets after release. Policies deny by default. The API role has no ownership of protected tables or policy bypass. Test direct SQL access using the actual runtime role. Apply authorization before any data goes to an AI provider.

## Data model

Use UUID identifiers and timezone-aware timestamps. Each patient has an IANA time zone, initially Asia/Kolkata. Store recurrence rules in local time and materialized occurrence times in UTC. A schedule change closes the previous version and affects future occurrences. Retain historical occurrence labels so reviewing an old dose never shows a new medicine instruction.

| Entity | Keys and invariants |
| --- | --- |
| accounts, patient_profiles | External issuer and subject form a unique identity. The server resolves the effective role. Keep locale, time zone, and accessibility preferences on the profile. |
| invite_tokens, grants | Hash one-time invite tokens. Store expiration, intended recipient, patient, accepted account, scope, and revocation. Scope is checked on every read. Do not carry legacy code permissions into V2. |
| prescription_drafts, schedule_versions, schedule_items | Record who reviewed the draft and when. Store stable item IDs, start/end dates, recurrence, instructions, and provenance. Publication is atomic. |
| dose_occurrences, dose_events | Patient and dose ID identify the occurrence. A uniqueness key on schedule item and due time prevents double generation. Append dose events and track current state and revision. |
| health_notes | Patient, observation date, text, source, revision, sharing flags, and deletion state. No durable voice transcript by default. Use lexical and date search for V2 patient notes. |
| providers, visit_slots, appointments | A unique active reservation per slot. Keep provider reference separately from the internal status. Store changes and webhook events with unique provider IDs. |
| visit_packets, packet_items | Time-limited consultation audience, selected record IDs and revisions, consent receipt, and revocation. Capture the approved snapshot inside the transaction. Require a fresh preview after material changes. |
| help_contacts, help_attempts | Verified configuration for the connected pilot. Store recipient references, cooldown, dispatch state, and delivery state. Keep the canceled attempt from entering the dispatch queue. |
| voice_proposals, request_keys | Bind short-lived proposals and request keys to actor and patient. Store action, target revision, expiry, and consumed status. A repeated request key for a different payload gives a conflict. |
| guide_versions, guide_chunks, guide_edges | Canonical versions and edges in SQL, vector with model and dimension metadata, stable guide IDs projected to AGE. Search only the published version. |
| outbox, delivery_receipts, audit_events | Unique effect and provider-event keys, lease expiry, attempts, timestamps, and outcome. Audit links authorized actors and resource IDs without copying health text. |

Indexes cover patient and local date for occurrences, patient and observation date for notes, active grants by grantee and patient, available slots by provider and time, and eligible jobs by availability and lease expiry. Use foreign keys and uniqueness constraints as the final guard for concurrent changes.

### Core relationships

[Open the rendered data relationships SVG](diagrams/core-data-relationships.svg)

```mermaid
erDiagram
    ACCOUNT ||--o| PATIENT_PROFILE : has
    ACCOUNT ||--o{ GRANT : receives
    PATIENT_PROFILE ||--o{ GRANT : authorizes
    PATIENT_PROFILE ||--o{ SCHEDULE_VERSION : owns
    SCHEDULE_VERSION ||--|{ SCHEDULE_ITEM : contains
    SCHEDULE_ITEM ||--o{ DOSE_OCCURRENCE : generates
    DOSE_OCCURRENCE ||--o{ DOSE_EVENT : records
    PATIENT_PROFILE ||--o{ HEALTH_NOTE : owns
    PATIENT_PROFILE ||--o{ APPOINTMENT : requests
    VISIT_SLOT ||--o{ APPOINTMENT : tracks
    APPOINTMENT ||--o{ VISIT_PACKET : permits
    VISIT_PACKET ||--o{ PACKET_ITEM : includes
    PATIENT_PROFILE ||--o{ HELP_CONTACT : configures
    HELP_CONTACT ||--o{ HELP_ATTEMPT : receives
    GUIDE_VERSION ||--o{ GUIDE_CHUNK : publishes
    GUIDE_VERSION ||--o{ GUIDE_EDGE : publishes
```

A visit slot can have several historical requests. The database permits only one active reservation at a time.

## API contract

Use a same-origin ingress and a versioned Python API. Return a stable error code, localized UI mapping, request ID, and retryability. Validate language, timezone, identifiers, MIME type, byte size, and text length. Use 404 or a uniform denial response where record existence would itself disclose information.

| Endpoint | Actor | Contract |
| --- | --- | --- |
| GET /v2/me, PATCH /v2/me/preferences | Authenticated | Role and first-run preferences, locale, text size, motion, and time zone |
| POST /v2/prescriptions/drafts | Patient or explicitly delegated editor | Bounded image upload returns a job ID. Use GET /v2/jobs/{id} for status and review data. |
| POST /v2/prescriptions/{id}/publish | Patient or explicitly delegated editor | Reviewed fields, draft revision, and idempotency key. Returns the new schedule version. |
| GET /v2/today, GET /v2/doses?from=&to= | Patient, scoped family | Today's schedule or bounded history. Return recorded, upcoming, overdue, or known skipped status. |
| POST /v2/voice/turns | Patient | Recording or text with locale and optional clarification reference. Returns transcript if available, intent category, display text, and short-lived proposal or speech reference. |
| GET /v2/voice/turns/{id}/speech | Same actor | Stream audio for a short-lived private response. A missing stream leaves the text usable. |
| POST /v2/voice/proposals/{id}/confirm | Same actor | Requires idempotency key. Checks the current revision and writes only the exact confirmed action. |
| POST /v2/doses/{id}/events | Patient | Confirm or undo by touch. Require expected revision and a request key. |
| GET/POST /v2/notes, PATCH/DELETE /v2/notes/{id} | Patient, scoped family for reads | Dated note list, create, edit, share flag, or delete with revision check. |
| POST /v2/family/invites, POST /v2/family/invites/{id}/accept, DELETE /v2/family/grants/{id} | Patient or intended invitee | Expiring invitation, explicit scopes, authenticated acceptance, and revocation. |
| GET /v2/visits/slots, POST /v2/visits | Patient | Select slot and approved packet items. Return pending or confirmed only from actual state. |
| GET /v2/visits/{id}/packet | Patient or assigned clinician | Check audience, appointment state, expiry, and revocation before projecting fields. |
| POST /v2/help/attempts, POST /v2/help/attempts/{id}/cancel | Patient | Returns the configured recipient and cancellation deadline. Dispatch happens after an atomic transition. |
| POST /v2/webhooks/{provider} | Provider | Validate signature and deduplicate the event. Return success after durable acceptance. |

## Rules for state changes and retries

1. Accept only enumerated decisions: schedule question, dose proposal, save or find note, visit, help, guide, or unclear. Treat recognized text, OCR, and retrieved documents as untrusted. Do not pass model-generated SQL, Cypher, phone numbers, or authorization decisions into execution.
2. Match against the patient's visible records. If the name, dose, or date is ambiguous, offer a short set of choices. Store proposal scope, exact action, revision, and expiry for up to two minutes. Retain only the minimum draft content needed for continuation.
3. In the confirm transaction, lock the proposal and applicable target, check permissions and revision again, claim the request key, apply the change, write the audit event and outbox row, and consume the proposal. Generate the reply from committed rows. A stale proposal produces a new preview. A network retry returns the existing result.
4. A booking starts pending and reserves the slot inside a transaction. On verified provider confirmation it becomes confirmed. On definitive failure release its reservation, with timeout and reconciliation for unknown provider outcomes. Guard against status regression when callbacks arrive out of order.
5. Help attempts move through scheduled, canceled, dispatching, connected, failed, or unknown. Cancellation wins when it commits before the dispatch claim. State clearly when a call has already been dispatched. Check a provider's actual call receipt before saying it connected. Never silently retry an uncertain urgent call.
6. Evaluate grants and consultation permissions against current state every time. Revocation blocks new reads promptly. It cannot retract information previously viewed or exported. Revoke relevant access when underlying data is deleted, and document backup deletion windows.

## Cache and request limits

Set a Redis token bucket by account and operation for costly actions. Acquire the voice concurrency lease with an atomic set-if-absent, a unique lease token, and a TTL longer than the API deadline. Release it only if the stored token matches. Reject oversized recordings before provider calls and return a retry hint for quota or concurrency failures.

Cache only audio for approved static phrases and published guides, keyed by language, voice, model, and content version. A guide publication changes the version namespace. Personal replies stay on the private speech path, and revoked or expired sessions cannot replay them. Private speech references expire after two minutes. Keep private response data in the same restricted store as voice proposals, with cleanup on expiry. Redis failure cannot change authorization or expose a private reply.

See [flow diagrams](flows.md) for the user-visible retry and failure paths.
