-- Removing a help contact that past calls refer to hides it instead of
-- deleting it, so the call history keeps its name. Runs once.

set local search_path = public, mm;

alter table help_contacts add column if not exists removed_at timestamptz;
