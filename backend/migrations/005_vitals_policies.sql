-- v3 policies, grants and helpers. Re-applied on every migrate (the file
-- name contains "policies"), always after 002_policies.sql, which drops all
-- policies and revokes all grants first.

-- 003_graph.sql points the shared migration session at ag_catalog; pin ours.
set local search_path = public, mm;

alter table vital_readings enable row level security;
alter table vital_targets enable row level security;

-- Readings: the owner does everything; family reads with the vitals scope.
create policy vitals_owner on vital_readings for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id) and created_by = mm.actor());
create policy vitals_family on vital_readings for select to mm_api
  using (deleted_at is null and mm.has_scope(patient_id, 'vitals'));

create policy targets_owner on vital_targets for select to mm_api using (mm.owns(patient_id));
create policy targets_family on vital_targets for select to mm_api using (mm.has_scope(patient_id, 'vitals'));

grant select, insert, update on vital_readings to mm_api;
grant select on vital_targets to mm_api;

-- The clinician's day: upcoming requested and confirmed visits for the
-- provider linked to the actor, with only the facts the list shows. Packet
-- contents stay behind mm.is_clinician_for (confirmed visits only).
create or replace function mm.clinician_visits()
  returns table (
    id uuid, status text, starts_at timestamptz, ends_at timestamptz,
    patient_name text, patient_age integer, patient_time_zone text,
    records_shared integer, packet_ready boolean
  )
  language sql stable security definer set search_path = public, mm as $$
  select a.id, a.status, s.starts_at, s.ends_at,
         p.display_name,
         case when p.birth_year is null then null
              else extract(year from now() at time zone p.time_zone)::int - p.birth_year end,
         p.time_zone,
         coalesce(jsonb_array_length(vp.snapshot->'notes'), 0)
           + case when jsonb_array_length(coalesce(vp.snapshot->'schedule', '[]'::jsonb)) > 0 then 1 else 0 end
           + case when jsonb_array_length(coalesce(vp.snapshot->'vitals', '[]'::jsonb)) > 0 then 1 else 0 end,
         a.status = 'confirmed' and vp.id is not null and vp.revoked_at is null and vp.expires_at > now()
    from appointments a
    join providers pr on pr.id = a.provider_id
    join visit_slots s on s.id = a.slot_id
    join patient_profiles p on p.id = a.patient_id
    left join visit_packets vp on vp.appointment_id = a.id
   where pr.account_id = mm.actor() and pr.verified
     and a.status in ('requested', 'confirmed')
     and s.ends_at > now() - interval '12 hours'
   order by s.starts_at
   limit 100
$$;
revoke all on function mm.clinician_visits() from public;
grant execute on function mm.clinician_visits() to mm_api;
