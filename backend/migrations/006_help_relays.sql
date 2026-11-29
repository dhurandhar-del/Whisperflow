-- Relay calls: "Call Ravi, I'm having a diabetes issue." MediMantra phones
-- the contact, speaks the patient's own words, records the contact's spoken
-- reply and what it means (on the way, getting ready, ...). Runs once;
-- policies and grants are in 007_relays_policies.sql.

set local search_path = public, mm;

alter table voice_proposals drop constraint if exists voice_proposals_action_check;
alter table voice_proposals add constraint voice_proposals_action_check
  check (action in ('dose_taken', 'dose_skipped', 'save_note', 'save_vital', 'call_contact'));

create table if not exists help_relays (
  id               uuid primary key default gen_random_uuid(),
  patient_id       uuid not null references patient_profiles (id) on delete cascade,
  contact_id       uuid not null references help_contacts (id),
  created_by       uuid not null references accounts (id),
  issue            text not null default '' check (length(issue) <= 500),
  locale           text not null default 'en' check (locale in ('en', 'hi', 'te')),
  state            text not null default 'queued'
                   check (state in ('queued', 'calling', 'answered', 'responded', 'no_answer', 'failed', 'unknown')),
  provider_ref     text,
  response_text    text check (response_text is null or length(response_text) <= 1000),
  response_status  text check (response_status in ('on_the_way', 'getting_ready', 'will_call', 'cannot_come', 'other')),
  response_at      timestamptz,
  simulated        boolean not null default true,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create index if not exists help_relays_patient_idx on help_relays (patient_id, created_at desc);
