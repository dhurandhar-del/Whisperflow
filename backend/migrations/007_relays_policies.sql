-- Relay call policies and grants. Re-applied on every migrate, after
-- 002_policies.sql has dropped all policies and revoked all grants.

set local search_path = public, mm;

alter table help_relays enable row level security;

-- The patient sees and starts their own relay calls; nobody else can.
create policy relays_owner on help_relays for select to mm_api using (mm.owns(patient_id));
create policy relays_insert on help_relays for insert to mm_api
  with check (mm.owns(patient_id) and created_by = mm.actor());
-- The worker places the call and the signed provider webhooks record the reply.
create policy relays_worker on help_relays for all to mm_worker using (true) with check (true);

grant select, insert on help_relays to mm_api;
grant select, update on help_relays to mm_worker;
