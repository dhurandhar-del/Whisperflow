set local search_path = public, mm;

-- The doctor's calendar: every slot of the provider linked to the actor in
-- [p_from, p_to), with the active request or booking on it. Only what the
-- calendar shows: name, age and the note the patient wrote for the doctor.
-- Health records stay behind mm.is_clinician_for (confirmed visits only).
create or replace function mm.clinician_calendar(p_from timestamptz, p_to timestamptz)
  returns table (
    slot_id uuid, starts_at timestamptz, ends_at timestamptz,
    appointment_id uuid, status text, requested_at timestamptz,
    patient_name text, patient_age integer, patient_time_zone text, patient_note text,
    records_shared integer, packet_ready boolean
  )
  language sql stable security definer set search_path = public, mm as $$
  select s.id, s.starts_at, s.ends_at,
         a.id, a.status, a.created_at,
         p.display_name,
         case when p.birth_year is null then null
              else extract(year from now() at time zone p.time_zone)::int - p.birth_year end,
         p.time_zone, a.patient_note,
         case when a.id is null then 0 else
           coalesce(jsonb_array_length(vp.snapshot->'notes'), 0)
           + case when jsonb_array_length(coalesce(vp.snapshot->'schedule', '[]'::jsonb)) > 0 then 1 else 0 end
           + case when jsonb_array_length(coalesce(vp.snapshot->'vitals', '[]'::jsonb)) > 0 then 1 else 0 end end,
         coalesce(a.status = 'confirmed' and vp.id is not null and vp.revoked_at is null and vp.expires_at > now(), false)
    from visit_slots s
    join providers pr on pr.id = s.provider_id
    left join appointments a on a.slot_id = s.id and a.status in ('requested', 'confirmed')
    left join patient_profiles p on p.id = a.patient_id
    left join visit_packets vp on vp.appointment_id = a.id
   where pr.account_id = mm.actor() and pr.verified
     and s.starts_at >= p_from and s.starts_at < p_to
   order by s.starts_at
   limit 400
$$;
revoke all on function mm.clinician_calendar(timestamptz, timestamptz) from public;
grant execute on function mm.clinician_calendar(timestamptz, timestamptz) to mm_api;

-- The doctor approves or declines a pending request on their own calendar.
-- Returns the patient so the caller can audit; no row when it is not theirs,
-- not pending, or already started.
create or replace function mm.clinician_decide(p_appointment uuid, p_approve boolean, p_note text)
  returns table (id uuid, patient_id uuid, status text)
  language sql volatile security definer set search_path = public, mm as $$
  update appointments a
     set status = case when p_approve then 'confirmed' else 'declined' end,
         status_rank = 1, decided_at = now(), updated_at = now(),
         doctor_note = nullif(btrim(left(coalesce(p_note, ''), 300)), '')
    from providers pr, visit_slots s
   where a.id = p_appointment and pr.id = a.provider_id and s.id = a.slot_id
     and pr.account_id = mm.actor() and pr.verified
     and a.status = 'requested' and s.starts_at > now()
  returning a.id, a.patient_id, a.status
$$;
revoke all on function mm.clinician_decide(uuid, boolean, text) from public;
grant execute on function mm.clinician_decide(uuid, boolean, text) to mm_api;
