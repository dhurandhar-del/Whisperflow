-- Key details extracted from each note (symptoms, events, medicines, and
-- readings said in words), written by the note_extract worker job. Runs once;
-- grants and policies are in 010_note_facts_policies.sql.

set local search_path = public, mm;

alter table health_notes add column if not exists facts jsonb not null default '{}'::jsonb;
alter table health_notes add column if not exists facts_revision integer;
