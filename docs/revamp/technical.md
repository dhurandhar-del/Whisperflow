# Technical delivery and operations

## Build stages and exit criteria

| Stage | Work | Exit criterion |
| --- | --- | --- |
| 0. Baseline and hosting | Record baseline behavior, inspect schema and share-code usage, confirm Python runtime, AGE, pgvector, Redis, and private network support | Staging can load both extensions using the planned roles. Authenticated test accounts and a rollback target exist. |
| 1. Care foundation | Add Python identity mapping, policies, reviewed schedules, notes, dose events, and patient and family screens | One patient and a separately authenticated family account can complete touch flows. Revocation and cross-patient denial are tested. |
| 2. Voice and Graph RAG | Add transcription, typed intent, confirmations, text-first speech, guide publication, and fallbacks | End-to-end voice works in all three languages with simulated provider errors and auditable writes. Graph and vector reads are verified on staging. |
| 3. Visits and help | Add simulated provider adapters, approval previews, slot handling, and cancelable help flow | Booking conflicts, retries, cancel-versus-dispatch races, and duplicate callbacks pass integration tests. |
| 4. Connected pilot | Approve vendors, user consent, clinical boundaries, incident ownership, and accessible emergency fallback. Replace simulator adapters selectively. | Named owners sign off on privacy, accessibility, and operational readiness. Enroll a small cohort first and expand after the PRD gates pass. |

## Data pipelines

| Pipeline | Owner and inputs | Output and recovery |
| --- | --- | --- |
| Prescription ingestion | Python worker receives a short-lived draft reference. Validate image size and type, strip unnecessary metadata, extract candidate fields, and validate the response schema. | Save a review-only draft. Require patient or authorized reviewer approval before schedule publication. Retrying the job cannot publish a schedule. Expire images and drafts according to policy. |
| Schedule and reminder projection | Consume a schedule publication or preference change from the outbox. Materialize a rolling occurrence window in the patient's time zone. | Upsert by schedule item and due time. Cancel obsolete future notifications. Check current consent and schedule version again at delivery. The Today screen still reads independently of the notification queue. |
| Guide indexing | Ingest only reviewed app help and care-navigation material. Assign stable source IDs, hash content, chunk with language and provenance, and derive allowlisted edges. | Batch embeddings, stage AGE and vector versions, verify IDs and counts, test sample queries, then switch the publication pointer. Failed refreshes retain the last published version. |
| Consultation and help delivery | Consume minimal committed outbox records. Provider callbacks go through signature verification and event deduplication. | Record durable receipts, reconcile unknown outcomes, and expose the result and manual fallback. Hold the job when a provider's status is unknown and repeating the effect could create a duplicate. |
| Retention and export | Trigger authorized export or deletion. Include source records, derived rows, and provider-side obligations in the workflow. | Export with an expiring authorized download. Deletion removes access promptly and propagates to active copies. Record completion and handle backup expiry through the retention policy. |

Workers claim jobs with row locking and skip locked, write a lease and attempt count, and release the transaction before calling providers. Use exponential backoff with jitter for retryable jobs, a maximum attempt count, and a review queue. Choose effect keys supported by providers. Internal at-least-once processing requires deduplication and reconciliation for external effects.

## Environments and configuration

Run a Next.js client, Python API and worker processes, PostgreSQL with both extensions, and Redis in development and staging. Use a local identity emulator or a test tenant with fictional records. Pin extension and client versions in deployment definitions and test migrations against the exact production major version.

| Setting group | Intended contents |
| --- | --- |
| Application | Public origin, locales, canonical clinic time handling, request size, deadlines, feature flags, and dry-run mode |
| Data | Separate database roles and pool budgets, Redis connection, migration credentials, backup policy |
| Identity | Issuer, audience, JWK configuration, cookie settings, session and step-up limits |
| Models | Secret reference, configurable STT, Responses, TTS and embedding models, speech and decision budgets |
| Providers | Simulation enabled by default, webhook verification secrets, allowed callback hosts, and outbound adapter timeouts |
| Observability | Redacted structured logs, correlation IDs, per-stage metrics, job queue alerts, and sampled traces without request bodies |

These are configuration groups proposed for implementation. The current repository has its own configuration and run instructions.

## Migration and rollback

1. Inventory old patient, medicine, and dose records, especially records associated with share codes. Define identity linking and patient consent before importing real records. Use a one-time migration tool with a dry run and deterministic source-to-target ID mapping.
2. Rehearse on a synthetic copy and inspect counts, ownership, time-zone conversions, and sampled occurrence histories. Record unmapped rows and import errors without including health content in general logs.
3. Run additive migrations and keep legacy and V2 environments separate for the early pilot. Issue fresh invitations scoped to V2. Freeze writes briefly for a real cutover and capture a final delta. Avoid uncontrolled writes to both systems.
4. Route only the pilot cohort to V2. On rollback, pause reminders and outbound provider jobs, preserve already-written V2 records for reconciliation, and restore the practiced user flow. Keep legacy share-code paths out of the V2 access model.
5. Confirm restore and recovery on staging. Proposed pilot targets are an RPO of 15 minutes and an RTO of four hours, subject to host capability and restore drills.

## Verification and operating targets

| Check | Proposed pilot target |
| --- | --- |
| Senior usability | At least 80% complete the two everyday tasks independently. Verify live voice and touch alternatives, zoom, screen reader, visible focus, and reduced motion. |
| Speech | Evaluate real volunteers with consent in quiet and noisy rooms. Include Indian English, Hindi, Telugu, code-switching, and similar-sounding medicine names. Report task accuracy and confirmation corrections by language. |
| Access | Zero cross-account disclosures in end-to-end tests. Exercise direct links, expired sessions, invite reuse, revocation, concurrent reads, and actual database policy roles. |
| Write correctness | Zero unconfirmed wrong-dose writes in acceptance. Test midnight boundaries, retries, multiple tabs, stale proposals, undo, server restarts, and partial provider failures. |
| Responsiveness | Under representative pilot load, target p95 under 1 second for incremental Today reads and under 5 seconds from Stop to reply text for ordinary voice tasks on a reliable mobile connection. Track speech time separately. |
| Scale and spend | Before the connected pilot, benchmark 100 concurrent signed-in sessions and 10 simultaneous voice turns using synthetic data. Measure STT seconds, decision tokens, TTS usage, and cost per completed task. Set a per-account allowance and monthly budget based on observed usage. |
| Delivery | Exercise failed and unknown call outcomes, disconnected devices, duplicated webhooks, and action cancellation. Confirm that synthetic emergency actions reach only simulated endpoints in demo mode. |

## Operational responses

- Model outage or budget breach. Disable costly turns by feature flag, preserve Today and manual input, and keep short localized canned replies where appropriate.
- Queue backlog. Prioritize time-sensitive delivery, expire stale reminders, check worker lease health, and reconcile uncertain external actions before replay.
- Access issue. Revoke affected sessions and grants, block the relevant read path, preserve redacted audit records, and invoke the incident process.
- Graph or index issue. Use canonical guide search, verify the active version against both projections, then rebuild or revert the publication pointer.
- Unexpected urgent-help behavior. Disable the relay adapter, keep direct calling visible, and halt pilot expansion until the failure is corrected and retested.

Open decisions before the connected pilot include provider selection, production extension hosting, cohort and budget limits, retention and deletion windows, the approved clinician workflow, and emergency relay coverage. Document the decision owner and approval evidence before enabling real-data traffic.
