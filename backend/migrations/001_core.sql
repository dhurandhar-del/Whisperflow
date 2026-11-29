-- MediMantra v2 core schema.
--
-- Applied by `python -m medimantra.migrate` with the owner (migration)
-- credentials. The owner owns every table; the runtime roles below never do,
-- so row-level security always applies to them. Tables are not FORCEd, which
-- lets the narrow SECURITY DEFINER helpers in schema `mm` (owned by the owner)
-- read grants and sessions without opening a policy hole.
--
-- Roles (created by migrate.py with passwords from the environment):
--   mm_api        request-time API work, subject to RLS on every row
--   mm_worker     background jobs (outbox, reminders, projections)
--   mm_retrieval  published, non-personal guide content only

create extension if not exists pgcrypto;
create extension if not exists vector;
create extension if not exists age;

create schema if not exists mm;

-- ---------------------------------------------------------------------
-- Actor context. Python sets these with set_config(..., true), which is
-- transaction-local, so a pooled connection never carries them over.
-- ---------------------------------------------------------------------

create or replace function mm.actor() returns uuid
  language sql stable as $$
  select nullif(current_setting('mm.actor', true), '')::uuid
$$;

-- ---------------------------------------------------------------------
-- Identity
-- ---------------------------------------------------------------------

create table if not exists accounts (
  id            uuid primary key default gen_random_uuid(),
  issuer        text not null,
  subject       text not null,
  email         text,
  display_name  text not null default '',
  kind          text not null default 'person' check (kind in ('person', 'clinician')),
  created_at    timestamptz not null default now(),
  unique (issuer, subject)
);

create table if not exists sessions (
  id           uuid primary key default gen_random_uuid(),
  account_id   uuid not null references accounts (id) on delete cascade,
  token_hash   bytea not null unique,
  created_at   timestamptz not null default now(),
  expires_at   timestamptz not null,
  step_up_at   timestamptz,
  revoked_at   timestamptz
);
create index if not exists sessions_account_idx on sessions (account_id);

create table if not exists patient_profiles (
  id              uuid primary key default gen_random_uuid(),
  account_id      uuid not null unique references accounts (id) on delete cascade,
  display_name    text not null check (length(btrim(display_name)) between 1 and 80),
  locale          text not null default 'en' check (locale in ('en', 'hi', 'te')),
  time_zone       text not null default 'Asia/Kolkata',
  text_size       text not null default 'large' check (text_size in ('normal', 'large', 'xlarge')),
  reduced_motion  boolean not null default false,
  simplified      boolean not null default true,
  created_at      timestamptz not null default now()
);

-- ---------------------------------------------------------------------
-- Family access
-- ---------------------------------------------------------------------

create table if not exists invite_tokens (
  id               uuid primary key default gen_random_uuid(),
  patient_id       uuid not null references patient_profiles (id) on delete cascade,
  token_hash       bytea not null unique,
  intended_email   text not null,
  relationship     text not null default '',
  scopes           text[] not null check (scopes <@ array['doses', 'schedule', 'notes']::text[] and cardinality(scopes) > 0),
  created_at       timestamptz not null default now(),
  expires_at       timestamptz not null,
  accepted_account uuid references accounts (id),
  accepted_at      timestamptz,
  revoked_at       timestamptz
);
create index if not exists invite_tokens_patient_idx on invite_tokens (patient_id);

create table if not exists grants (
  id               uuid primary key default gen_random_uuid(),
  patient_id       uuid not null references patient_profiles (id) on delete cascade,
  grantee_account  uuid not null references accounts (id) on delete cascade,
  invite_id        uuid references invite_tokens (id),
  relationship     text not null default '',
  scopes           text[] not null check (scopes <@ array['doses', 'schedule', 'notes']::text[] and cardinality(scopes) > 0),
  created_at       timestamptz not null default now(),
  revoked_at       timestamptz
);
create unique index if not exists grants_one_active
  on grants (patient_id, grantee_account) where revoked_at is null;
create index if not exists grants_active_grantee_idx
  on grants (grantee_account, patient_id) where revoked_at is null;

-- ---------------------------------------------------------------------
-- Schedules and doses
-- ---------------------------------------------------------------------

create table if not exists prescription_drafts (
  id            uuid primary key default gen_random_uuid(),
  patient_id    uuid not null references patient_profiles (id) on delete cascade,
  created_by    uuid not null references accounts (id),
  source        text not null check (source in ('photo', 'manual')),
  status        text not null default 'processing'
                check (status in ('processing', 'ready', 'failed', 'published', 'expired')),
  revision      integer not null default 1,
  items         jsonb not null default '[]'::jsonb,
  warnings      jsonb not null default '[]'::jsonb,
  error_code    text,
  reviewed_by   uuid references accounts (id),
  reviewed_at   timestamptz,
  created_at    timestamptz not null default now(),
  expires_at    timestamptz not null default now() + interval '7 days'
);
create index if not exists prescription_drafts_patient_idx on prescription_drafts (patient_id, created_at desc);

-- Short-lived image for extraction; the worker deletes it after reading.
create table if not exists draft_images (
  draft_id    uuid primary key references prescription_drafts (id) on delete cascade,
  patient_id  uuid not null references patient_profiles (id) on delete cascade,
  mime_type   text not null,
  bytes       bytea not null,
  expires_at  timestamptz not null default now() + interval '1 hour'
);

create table if not exists schedule_versions (
  id            uuid primary key default gen_random_uuid(),
  patient_id    uuid not null references patient_profiles (id) on delete cascade,
  version_no    integer not null,
  draft_id      uuid references prescription_drafts (id),
  published_by  uuid not null references accounts (id),
  valid_from    timestamptz not null default now(),
  valid_to      timestamptz,
  unique (patient_id, version_no)
);
create unique index if not exists schedule_versions_one_open
  on schedule_versions (patient_id) where valid_to is null;

create table if not exists schedule_items (
  id                  uuid primary key default gen_random_uuid(),
  schedule_version_id uuid not null references schedule_versions (id) on delete cascade,
  patient_id          uuid not null references patient_profiles (id) on delete cascade,
  stable_key          uuid not null default gen_random_uuid(),
  medicine_name       text not null check (length(btrim(medicine_name)) between 1 and 120),
  dose_text           text not null default '',
  instructions        text not null default '',
  times               text[] not null check (cardinality(times) between 1 and 6),
  start_date          date not null,
  end_date            date,
  provenance          text not null check (provenance in ('photo', 'manual', 'carried')),
  check (end_date is null or end_date >= start_date)
);
create index if not exists schedule_items_version_idx on schedule_items (schedule_version_id);

create table if not exists dose_occurrences (
  id                  uuid primary key default gen_random_uuid(),
  patient_id          uuid not null references patient_profiles (id) on delete cascade,
  schedule_item_id    uuid not null references schedule_items (id) on delete cascade,
  due_at              timestamptz not null,
  local_date          date not null,
  local_time          text not null,
  -- Labels are frozen at generation so history never shows a newer instruction.
  label_name          text not null,
  label_dose          text not null,
  label_instructions  text not null,
  state               text not null default 'pending' check (state in ('pending', 'taken', 'skipped', 'canceled')),
  state_at            timestamptz,
  revision            integer not null default 1,
  unique (schedule_item_id, due_at)
);
create index if not exists dose_occurrences_patient_date_idx on dose_occurrences (patient_id, local_date);

create table if not exists dose_events (
  id              uuid primary key default gen_random_uuid(),
  occurrence_id   uuid not null references dose_occurrences (id) on delete cascade,
  patient_id      uuid not null references patient_profiles (id) on delete cascade,
  kind            text not null check (kind in ('taken', 'skipped', 'undo')),
  source          text not null check (source in ('touch', 'voice')),
  actor_account   uuid not null references accounts (id),
  revision_after  integer not null,
  created_at      timestamptz not null default now()
);
create index if not exists dose_events_occurrence_idx on dose_events (occurrence_id, created_at);

-- ---------------------------------------------------------------------
-- Persistent health memory
-- ---------------------------------------------------------------------

create table if not exists health_notes (
  id                     uuid primary key default gen_random_uuid(),
  patient_id             uuid not null references patient_profiles (id) on delete cascade,
  observed_on            date not null,
  body                   text not null check (length(btrim(body)) between 1 and 2000),
  source                 text not null check (source in ('voice', 'typed')),
  revision               integer not null default 1,
  shared_with_family     boolean not null default false,
  created_at             timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  deleted_at             timestamptz,
  search                 tsvector generated always as (to_tsvector('simple', body)) stored
);
create index if not exists health_notes_patient_date_idx on health_notes (patient_id, observed_on desc) where deleted_at is null;
create index if not exists health_notes_search_idx on health_notes using gin (search);

-- ---------------------------------------------------------------------
-- Visits
-- ---------------------------------------------------------------------

create table if not exists providers (
  id            uuid primary key default gen_random_uuid(),
  display_name  text not null,
  specialty     text not null,
  account_id    uuid references accounts (id),
  verified      boolean not null default false,
  simulated     boolean not null default true
);

create table if not exists visit_slots (
  id           uuid primary key default gen_random_uuid(),
  provider_id  uuid not null references providers (id) on delete cascade,
  starts_at    timestamptz not null,
  ends_at      timestamptz not null,
  unique (provider_id, starts_at)
);
create index if not exists visit_slots_provider_time_idx on visit_slots (provider_id, starts_at);

create table if not exists appointments (
  id            uuid primary key default gen_random_uuid(),
  patient_id    uuid not null references patient_profiles (id) on delete cascade,
  slot_id       uuid not null references visit_slots (id),
  provider_id   uuid not null references providers (id),
  status        text not null default 'requested'
                check (status in ('requested', 'confirmed', 'canceled', 'failed')),
  status_rank   integer not null default 0,
  provider_ref  text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
-- Only one active reservation per slot; history is kept.
create unique index if not exists appointments_one_active_per_slot
  on appointments (slot_id) where status in ('requested', 'confirmed');
create index if not exists appointments_patient_idx on appointments (patient_id, created_at desc);

create table if not exists visit_packets (
  id               uuid primary key default gen_random_uuid(),
  appointment_id   uuid not null references appointments (id) on delete cascade,
  patient_id       uuid not null references patient_profiles (id) on delete cascade,
  audience_account uuid references accounts (id),
  consent_at       timestamptz not null default now(),
  expires_at       timestamptz not null,
  revoked_at       timestamptz,
  snapshot         jsonb not null
);

create table if not exists packet_items (
  packet_id    uuid not null references visit_packets (id) on delete cascade,
  kind         text not null check (kind in ('note', 'schedule_item', 'dose_summary')),
  record_id    uuid,
  revision     integer,
  primary key (packet_id, kind, record_id)
);

-- ---------------------------------------------------------------------
-- Urgent help
-- ---------------------------------------------------------------------

create table if not exists help_contacts (
  id                uuid primary key default gen_random_uuid(),
  patient_id        uuid not null references patient_profiles (id) on delete cascade,
  name              text not null check (length(btrim(name)) between 1 and 80),
  phone             text not null check (phone ~ '^\+?[0-9][0-9 ()-]{6,19}$'),
  auto_contact      boolean not null default false,
  verified          boolean not null default false,
  cooldown_seconds  integer not null default 120,
  created_at        timestamptz not null default now()
);

create table if not exists help_attempts (
  id               uuid primary key default gen_random_uuid(),
  patient_id       uuid not null references patient_profiles (id) on delete cascade,
  contact_id       uuid not null references help_contacts (id),
  state            text not null default 'scheduled'
                   check (state in ('scheduled', 'canceled', 'dispatching', 'connected', 'failed', 'unknown')),
  cancel_deadline  timestamptz not null,
  simulated        boolean not null default true,
  provider_ref     text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create index if not exists help_attempts_patient_idx on help_attempts (patient_id, created_at desc);

-- ---------------------------------------------------------------------
-- Voice proposals, private replies and request keys
-- ---------------------------------------------------------------------

create table if not exists voice_proposals (
  id               uuid primary key default gen_random_uuid(),
  actor_account    uuid not null references accounts (id) on delete cascade,
  patient_id       uuid not null references patient_profiles (id) on delete cascade,
  action           text not null check (action in ('dose_taken', 'dose_skipped', 'save_note')),
  target_id        uuid,
  target_revision  integer,
  payload          jsonb not null default '{}'::jsonb,
  expires_at       timestamptz not null,
  consumed_at      timestamptz,
  created_at       timestamptz not null default now()
);

create table if not exists voice_turns (
  id             uuid primary key default gen_random_uuid(),
  actor_account  uuid not null references accounts (id) on delete cascade,
  patient_id     uuid not null references patient_profiles (id) on delete cascade,
  locale         text not null,
  reply_text     text not null,
  expires_at     timestamptz not null,
  created_at     timestamptz not null default now()
);

create table if not exists request_keys (
  actor_account  uuid not null references accounts (id) on delete cascade,
  key            text not null check (length(key) between 8 and 100),
  operation      text not null,
  payload_hash   text not null,
  result         jsonb,
  created_at     timestamptz not null default now(),
  primary key (actor_account, key)
);

-- ---------------------------------------------------------------------
-- Graph RAG guide content (public, non-personal)
-- ---------------------------------------------------------------------

create table if not exists guide_versions (
  id               uuid primary key default gen_random_uuid(),
  version_no       integer not null unique,
  status           text not null default 'staging' check (status in ('staging', 'published', 'retired', 'failed')),
  embedding_model  text not null,
  embedding_dim    integer not null,
  content_hash     text not null,
  created_at       timestamptz not null default now(),
  published_at     timestamptz
);

create table if not exists guide_chunks (
  id           uuid primary key default gen_random_uuid(),
  version_id   uuid not null references guide_versions (id) on delete cascade,
  guide_id     text not null,
  node_kind    text not null check (node_kind in ('HelpTopic', 'GuideArticle', 'AppAction')),
  locale       text not null,
  title        text not null,
  body         text not null,
  app_path     text,
  content_hash text not null,
  embedding    vector not null,
  search       tsvector generated always as (to_tsvector('simple', title || ' ' || body)) stored,
  unique (version_id, guide_id, locale)
);
create index if not exists guide_chunks_search_idx on guide_chunks using gin (search);

create table if not exists guide_edges (
  version_id   uuid not null references guide_versions (id) on delete cascade,
  src_guide_id text not null,
  rel          text not null check (rel in ('EXPLAINS', 'RELATED_TO', 'NEXT_STEP')),
  dst_guide_id text not null,
  primary key (version_id, src_guide_id, rel, dst_guide_id)
);

-- One row: the published version every reader uses.
create table if not exists guide_pointer (
  singleton   boolean primary key default true check (singleton),
  version_id  uuid not null references guide_versions (id),
  switched_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------
-- Outbox, receipts, audit, notifications
-- ---------------------------------------------------------------------

create table if not exists outbox (
  id            uuid primary key default gen_random_uuid(),
  kind          text not null,
  effect_key    text not null unique,
  patient_id    uuid,
  payload       jsonb not null default '{}'::jsonb,
  status        text not null default 'pending' check (status in ('pending', 'done', 'failed', 'review', 'held')),
  available_at  timestamptz not null default now(),
  lease_until   timestamptz,
  lease_token   uuid,
  attempts      integer not null default 0,
  max_attempts  integer not null default 6,
  last_error    text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index if not exists outbox_eligible_idx on outbox (available_at, lease_until) where status = 'pending';

create table if not exists delivery_receipts (
  id                 uuid primary key default gen_random_uuid(),
  provider           text not null,
  provider_event_id  text not null,
  kind               text not null,
  payload            jsonb not null,
  received_at        timestamptz not null default now(),
  unique (provider, provider_event_id)
);

create table if not exists notifications (
  id             uuid primary key default gen_random_uuid(),
  patient_id     uuid not null references patient_profiles (id) on delete cascade,
  occurrence_id  uuid references dose_occurrences (id) on delete cascade,
  channel        text not null,
  status         text not null check (status in ('delivered', 'suppressed', 'failed')),
  reason         text,
  simulated      boolean not null default true,
  created_at     timestamptz not null default now(),
  unique (occurrence_id, channel)
);

-- Links actors and resources; never copies health text.
create table if not exists audit_events (
  id             bigserial primary key,
  actor_account  uuid,
  patient_id     uuid,
  action         text not null,
  resource_kind  text not null,
  resource_id    uuid,
  at             timestamptz not null default now()
);
create index if not exists audit_events_patient_idx on audit_events (patient_id, at desc);
