-- v3: vital readings, targets, and profile preferences for the Glass UI.
-- Runs once. Policies and grants for these tables live in
-- 005_vitals_policies.sql, which re-runs after 002_policies.sql (that file
-- drops every policy and revokes every grant on each migrate).

-- 003_graph.sql points the shared migration session at ag_catalog; pin ours.
set local search_path = public, mm;

-- Profile: voice speed for replies, and birth year for the clinician's list.
alter table patient_profiles add column if not exists voice_speed text not null default 'slow';
alter table patient_profiles drop constraint if exists patient_profiles_voice_speed_check;
alter table patient_profiles add constraint patient_profiles_voice_speed_check check (voice_speed in ('slow', 'normal'));
alter table patient_profiles add column if not exists birth_year integer;
alter table patient_profiles drop constraint if exists patient_profiles_birth_year_check;
alter table patient_profiles add constraint patient_profiles_birth_year_check check (birth_year is null or birth_year between 1900 and 2100);

-- A new family scope: vitals. Existing grants keep exactly what they had.
alter table grants drop constraint if exists grants_scopes_check;
alter table grants add constraint grants_scopes_check
  check (scopes <@ array['doses', 'schedule', 'notes', 'vitals']::text[] and cardinality(scopes) > 0);
alter table invite_tokens drop constraint if exists invite_tokens_scopes_check;
alter table invite_tokens add constraint invite_tokens_scopes_check
  check (scopes <@ array['doses', 'schedule', 'notes', 'vitals']::text[] and cardinality(scopes) > 0);

-- Voice can propose a reading; a visit packet can carry readings.
alter table voice_proposals drop constraint if exists voice_proposals_action_check;
alter table voice_proposals add constraint voice_proposals_action_check
  check (action in ('dose_taken', 'dose_skipped', 'save_note', 'save_vital'));
alter table packet_items drop constraint if exists packet_items_kind_check;
alter table packet_items add constraint packet_items_kind_check
  check (kind in ('note', 'schedule_item', 'dose_summary', 'vital'));

create table if not exists vital_readings (
  id           uuid primary key default gen_random_uuid(),
  patient_id   uuid not null references patient_profiles (id) on delete cascade,
  kind         text not null check (kind in ('bp', 'sugar', 'pulse', 'weight')),
  value        numeric(6, 1) not null,
  value2       numeric(6, 1),
  context      text check (context in ('fasting', 'after_food', 'random')),
  measured_at  timestamptz not null,
  local_date   date not null,
  source       text not null check (source in ('voice', 'typed', 'note')),
  note_id      uuid references health_notes (id) on delete cascade,
  created_by   uuid not null references accounts (id),
  revision     integer not null default 1,
  created_at   timestamptz not null default now(),
  deleted_at   timestamptz,
  -- Final guard; the API validates the same ranges with a friendlier error.
  check ((kind = 'bp') = (value2 is not null)),
  check (context is null or kind = 'sugar'),
  check ((source = 'note') = (note_id is not null)),
  check (
    (kind = 'bp' and value between 60 and 260 and value2 between 30 and 160 and value > value2)
    or (kind = 'sugar' and value between 20 and 600)
    or (kind = 'pulse' and value between 25 and 220)
    or (kind = 'weight' and value between 10 and 300)
  )
);
create index if not exists vital_readings_patient_date_idx
  on vital_readings (patient_id, local_date desc, measured_at desc) where deleted_at is null;
create index if not exists vital_readings_note_idx on vital_readings (note_id) where note_id is not null;

-- A range a clinician set for the patient. Drawn as a band only when a row
-- exists; the app never invents a target. Seeded for the demo; clinician
-- editing is outside v3.
create table if not exists vital_targets (
  patient_id  uuid not null references patient_profiles (id) on delete cascade,
  kind        text not null check (kind in ('bp', 'sugar', 'pulse', 'weight')),
  low         numeric(6, 1) not null,
  high        numeric(6, 1) not null,
  low2        numeric(6, 1),
  high2       numeric(6, 1),
  set_by      text not null default '',
  updated_at  timestamptz not null default now(),
  primary key (patient_id, kind),
  check (low < high),
  check ((low2 is null) = (high2 is null) and (low2 is null or low2 < high2))
);
