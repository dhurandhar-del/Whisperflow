# Implementation status

Status as of 29 November 2026: delivery stages 0–3 from the [delivery plan](technical.md) are built on the `feature/medimantra` branch. Stage 4, the connected pilot, still needs the approvals and real providers the plan lists. Everything runs on fictional patients and simulated consultation, call and notification providers.

## Where each part of the design lives

| Design element | Code | Verified by |
| --- | --- | --- |
| PostgreSQL authoritative store, UUIDs, timezone-aware timestamps | [`backend/migrations/001_core.sql`](../../backend/migrations/001_core.sql) | All suites |
| Deny-by-default RLS, transaction-local actor, separate runtime / worker / retrieval roles with no ownership or BYPASSRLS | [`002_policies.sql`](../../backend/migrations/002_policies.sql), [`db.py`](../../backend/src/medimantra/db.py), [`migrate.py`](../../backend/src/medimantra/migrate.py) | `test_database_policies_with_runtime_role`, `test_retrieval_role_cannot_read_patient_data`, `test_pooled_connections_do_not_leak_actor`, `test_api_cannot_enqueue_for_other_patients` |
| Managed identity provider (OIDC ID token → HTTP-only server session), local identity emulator | [`identity/`](../../backend/src/medimantra/identity/) | `test_invalid_id_token_rejected`, `test_sign_out_revokes_session`, `test_unauthenticated_and_forged_session` |
| Same-origin ingress: origin checks on mutations, request limits, no-store, redacted logs, request IDs | [`main.py`](../../backend/src/medimantra/main.py), Next.js rewrites | `test_cross_origin_mutation_blocked`, `test_sign_in_rate_limited` |
| Prescription drafts, review-only extraction worker, atomic publication, schedule versions, frozen occurrence labels | [`schedules/`](../../backend/src/medimantra/schedules/), [`workers/jobs.py`](../../backend/src/medimantra/workers/jobs.py) | `test_photo_extraction_through_worker`, `test_publish_requires_review_and_is_idempotent`, `test_new_version_keeps_history_labels`, `test_keep_items_carry_forward` |
| Duplicate-ingredient prompts ("check with a clinician") | [`schedules/logic.py`](../../backend/src/medimantra/schedules/logic.py) | `test_duplicate_ingredient_surfaces_warning`, `test_form_words_are_not_ingredients` |
| Dose events with expected revision, request keys, Undo; "no entry" kept separate from a confirmed skip | [`schedules/logic.py`](../../backend/src/medimantra/schedules/logic.py) | `test_today_statuses_and_dose_events`, `test_overdue_is_distinct_from_skipped` |
| Reminder projection and delivery that recheck the schedule version and consent | [`workers/jobs.py`](../../backend/src/medimantra/workers/jobs.py) | `test_reminders_check_version_and_consent_at_delivery`, `test_reminder_delivered_with_minimal_content` |
| Persistent health notes: dated, editable, deletable, shareable, lexical and date search | [`memory/`](../../backend/src/medimantra/memory/) | `test_note_crud_with_revisions`, `test_relative_dates`, `test_multiple_notes_offer_a_choice` |
| Voice: bounded audio, transcription, rules first then a strict-schema Responses decision, scoped resolution, two-minute proposals, confirm in one transaction, text-first replies with separate speech | [`voice/`](../../backend/src/medimantra/voice/), [`providers/models.py`](../../backend/src/medimantra/providers/models.py) | 18 tests in `test_voice.py`, plus `scripts/verify_live.py` |
| Redis token buckets, voice concurrency lease, shared audio cache for approved static phrases only | [`ratelimit.py`](../../backend/src/medimantra/ratelimit.py), [`voice/routes.py`](../../backend/src/medimantra/voice/routes.py) | `test_voice_concurrency_lease`, `test_voice_rate_limit`, `test_redis_down_sheds_costly_requests`, `test_static_phrase_audio_cache` |
| Graph RAG: versioned guides, pgvector top 5, one Apache AGE hop, verification against the published version, up to three citations; keyword and canonical-edge fallbacks | [`retrieval/`](../../backend/src/medimantra/retrieval/) | 8 tests in `test_retrieval.py`, including a failed publication that keeps the previous version |
| Family access: recipient-bound, single-use, expiring invitations; read-only scopes; prompt revocation | [`access/`](../../backend/src/medimantra/access/), `mm.accept_invite` | `test_family_invitation_lifecycle`, `test_expired_and_revoked_invites` |
| Doctor preparation: slots, an exact packet preview, a snapshot captured in the booking transaction, one active reservation per slot, forward-only status, signed webhooks, deduplication, reconciliation | [`visits/`](../../backend/src/medimantra/visits/), [`webhooks.py`](../../backend/src/medimantra/webhooks.py) | 8 tests in `test_visits.py` |
| Urgent help: cancel window, atomic dispatch claim, verified outcomes, unknown outcomes held and never silently retried, native-call fallback | [`help/`](../../backend/src/medimantra/help/), [`workers/jobs.py`](../../backend/src/medimantra/workers/jobs.py) | 5 tests in `test_help.py` |
| Leased outbox workers (`SKIP LOCKED`, backoff with jitter, review queue) | [`workers/runner.py`](../../backend/src/medimantra/workers/runner.py) | Exercised by the visits, help, reminder and extraction tests |
| Export of the patient's own records | `GET /v2/me/export` | `test_export_contains_own_records` |

## Verification results

| Check | Result |
| --- | --- |
| Backend acceptance suite (`cd backend && uv run pytest`) | 67 passed. It runs against real PostgreSQL 16 with AGE 1.6.0 and pgvector 0.8.7, plus Redis, using the offline model provider. |
| Live speech round trip (`uv run python scripts/verify_live.py`) | 10 of 10 tasks correct across English, Hindi, Telugu and Hinglish, using OpenAI TTS, then `gpt-4o-transcribe`, then rules or `gpt-5.4-mini` |
| Live prescription extraction (synthetic fixture from `scripts/make_prescription.py`) | Every shorthand was read correctly: 1-0-1, OD, TDS, HS, AC and PC. The one true duplicate (Dolo and Crocin are both paracetamol) was flagged. |
| Live Graph RAG with `text-embedding-3-small` | Correct top source for English, Hindi and Telugu guide questions, with the vector and AGE lanes both active |
| Load (`scripts/benchmark.py`, 4 API workers, laptop with Docker) | 100 concurrent closed-loop sessions reading Today: p95 853 ms at 168 req/s, with no errors. 10 simultaneous voice turns: p95 328 ms for our own pipeline; provider time is tracked separately. |

## Not yet done (stage 4 and beyond)

- Replace the identity emulator with a managed provider: set `MM_IDP_EMULATOR=false` and configure the issuer, audience and JWKS URL.
- Approve and integrate real consultation, call relay and notification vendors. The simulator adapters in `providers/simulated.py` define the contract. Real webhooks need per-vendor signature schemes.
- Web Push or SMS delivery for reminders. The worker records simulated in-app deliveries.
- Volunteer speech evaluation in noisy rooms, a privacy and accessibility review, restore drills against the RPO and RTO targets, and provider data-retention settings.
- Migration tooling for legacy share-code records. By design, v2 starts with fresh invitations and does not import legacy codes.
