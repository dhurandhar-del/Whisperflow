-- Re-applied on every migrate, after 002_policies.sql drops all policies and
-- revokes all grants. The worker reads notes, stores their extracted facts,
-- and adds readings the extraction found (source = note).

set local search_path = public, mm;

create policy notes_worker on health_notes for select to mm_worker using (true);
create policy notes_worker_facts on health_notes for update to mm_worker using (true) with check (true);
grant select on health_notes to mm_worker;
grant update (facts, facts_revision) on health_notes to mm_worker;

create policy vitals_worker on vital_readings for all to mm_worker using (true) with check (true);
grant select, insert on vital_readings to mm_worker;
