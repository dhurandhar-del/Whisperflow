-- Access policy. Every policy denies by default: with no mm.actor set,
-- nothing matches. Runtime roles are created by migrate.py before this runs.

-- ---------------------------------------------------------------------
-- SECURITY DEFINER helpers (owner-run, narrow return values)
-- ---------------------------------------------------------------------

-- The patient profile the actor owns, if any.
create or replace function mm.owns(p_patient uuid) returns boolean
  language sql stable security definer set search_path = public, mm as $$
  select exists (
    select 1 from patient_profiles p
     where p.id = p_patient and p.account_id = mm.actor()
  )
$$;

-- An active, unrevoked grant from this patient to the actor with the scope.
create or replace function mm.has_scope(p_patient uuid, p_scope text) returns boolean
  language sql stable security definer set search_path = public, mm as $$
  select exists (
    select 1 from grants g
     where g.patient_id = p_patient
       and g.grantee_account = mm.actor()
       and g.revoked_at is null
       and p_scope = any (g.scopes)
  )
$$;

create or replace function mm.has_any_grant(p_patient uuid) returns boolean
  language sql stable security definer set search_path = public, mm as $$
  select exists (
    select 1 from grants g
     where g.patient_id = p_patient and g.grantee_account = mm.actor() and g.revoked_at is null
  )
$$;

-- The actor is the verified clinician on a confirmed, live appointment.
create or replace function mm.is_clinician_for(p_appointment uuid) returns boolean
  language sql stable security definer set search_path = public, mm as $$
  select exists (
    select 1 from appointments a join providers pr on pr.id = a.provider_id
     where a.id = p_appointment and pr.account_id = mm.actor() and pr.verified
       and a.status = 'confirmed'
  )
$$;

-- Identity bootstrap: runs before any actor exists.
create or replace function mm.upsert_account(p_issuer text, p_subject text, p_email text, p_name text)
  returns uuid
  language sql volatile security definer set search_path = public, mm as $$
  insert into accounts (issuer, subject, email, display_name)
  values (p_issuer, p_subject, lower(p_email), coalesce(p_name, ''))
  on conflict (issuer, subject) do update
     set email = excluded.email,
         display_name = case when excluded.display_name = '' then accounts.display_name else excluded.display_name end
  returning id
$$;

create or replace function mm.create_session(p_account uuid, p_token_hash bytea, p_ttl_seconds integer)
  returns uuid
  language sql volatile security definer set search_path = public, mm as $$
  insert into sessions (account_id, token_hash, expires_at, step_up_at)
  values (p_account, p_token_hash, now() + make_interval(secs => p_ttl_seconds), now())
  returning id
$$;

create or replace function mm.session_lookup(p_token_hash bytea)
  returns table (session_id uuid, account_id uuid, kind text, email text, display_name text, step_up_at timestamptz)
  language sql stable security definer set search_path = public, mm as $$
  select s.id, a.id, a.kind, a.email, a.display_name, s.step_up_at
    from sessions s join accounts a on a.id = s.account_id
   where s.token_hash = p_token_hash and s.revoked_at is null and s.expires_at > now()
$$;

create or replace function mm.revoke_session(p_token_hash bytea) returns void
  language sql volatile security definer set search_path = public, mm as $$
  update sessions set revoked_at = now() where token_hash = p_token_hash and revoked_at is null
$$;

-- Invitation acceptance. Recipient-bound, single-use, expiring.
-- Returns a status code instead of raising, so the API can map it.
create or replace function mm.accept_invite(p_token_hash bytea)
  returns table (status text, grant_id uuid, patient_id uuid)
  language plpgsql volatile security definer set search_path = public, mm as $$
#variable_conflict use_column
declare
  inv invite_tokens%rowtype;
  me  accounts%rowtype;
  gid uuid;
begin
  select * into me from accounts where id = mm.actor();
  if not found then
    return query select 'unauthenticated'::text, null::uuid, null::uuid; return;
  end if;
  select * into inv from invite_tokens where token_hash = p_token_hash for update;
  if not found then
    return query select 'not_found'::text, null::uuid, null::uuid; return;
  end if;
  if inv.revoked_at is not null then
    return query select 'revoked'::text, null::uuid, null::uuid; return;
  end if;
  if inv.accepted_at is not null then
    if inv.accepted_account = me.id then
      select g.id into gid from grants g where g.invite_id = inv.id;
      return query select 'already_accepted'::text, gid, inv.patient_id; return;
    end if;
    return query select 'used'::text, null::uuid, null::uuid; return;
  end if;
  if inv.expires_at <= now() then
    return query select 'expired'::text, null::uuid, null::uuid; return;
  end if;
  if lower(inv.intended_email) <> coalesce(lower(me.email), '') then
    return query select 'wrong_recipient'::text, null::uuid, null::uuid; return;
  end if;
  if exists (select 1 from patient_profiles p where p.id = inv.patient_id and p.account_id = me.id) then
    return query select 'self'::text, null::uuid, null::uuid; return;
  end if;
  update invite_tokens set accepted_account = me.id, accepted_at = now() where id = inv.id;
  update grants g set revoked_at = now()
   where g.patient_id = inv.patient_id and g.grantee_account = me.id and g.revoked_at is null;
  insert into grants (patient_id, grantee_account, invite_id, relationship, scopes)
  values (inv.patient_id, me.id, inv.id, inv.relationship, inv.scopes)
  returning id into gid;
  insert into audit_events (actor_account, patient_id, action, resource_kind, resource_id)
  values (me.id, inv.patient_id, 'invite.accept', 'grant', gid);
  return query select 'accepted'::text, gid, inv.patient_id;
end
$$;

-- Enqueue an outbox job. The API may only enqueue for a patient it owns;
-- workers may enqueue for anyone. Duplicate effect keys are ignored.
create or replace function mm.enqueue(p_kind text, p_effect_key text, p_patient uuid, p_payload jsonb, p_delay double precision)
  returns void
  language plpgsql volatile security definer set search_path = public, mm as $$
begin
  -- session_user: inside SECURITY DEFINER, current_user is the owner.
  if session_user = 'mm_api' and p_patient is not null and not mm.owns(p_patient) then
    raise exception 'enqueue denied' using errcode = '42501';
  end if;
  insert into outbox (kind, effect_key, patient_id, payload, available_at)
  values (p_kind, p_effect_key, p_patient, p_payload, now() + make_interval(secs => p_delay))
  on conflict (effect_key) do nothing;
end
$$;

-- Whether a slot has an active reservation by anyone. Returns no patient data.
create or replace function mm.slot_reserved(p_slot uuid) returns boolean
  language sql stable security definer set search_path = public, mm as $$
  select exists (select 1 from appointments where slot_id = p_slot and status in ('requested', 'confirmed'))
$$;

-- Display name of a grantee, for the patient's sharing screen.
create or replace function mm.account_label(p_account uuid) returns text
  language sql stable security definer set search_path = public, mm as $$
  select coalesce(nullif(display_name, ''), email, 'Account')
    from accounts where id = p_account
     and (id = mm.actor()
          or exists (select 1 from grants g join patient_profiles p on p.id = g.patient_id
                      where g.grantee_account = p_account and p.account_id = mm.actor())
          or exists (select 1 from grants g join patient_profiles p on p.id = g.patient_id
                      where g.grantee_account = mm.actor() and p.account_id = p_account))
$$;

-- ---------------------------------------------------------------------
-- Row-level security
-- ---------------------------------------------------------------------

do $$
declare t text;
begin
  foreach t in array array[
    'accounts', 'sessions', 'patient_profiles', 'invite_tokens', 'grants',
    'prescription_drafts', 'draft_images', 'schedule_versions', 'schedule_items',
    'dose_occurrences', 'dose_events', 'health_notes', 'appointments',
    'visit_packets', 'packet_items', 'help_contacts', 'help_attempts',
    'voice_proposals', 'voice_turns', 'request_keys', 'outbox', 'notifications',
    'audit_events', 'delivery_receipts'
  ] loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;

-- Drop and recreate every policy, so this file stays idempotent.
do $$
declare r record;
begin
  for r in select schemaname, tablename, policyname from pg_policies where schemaname = 'public' loop
    execute format('drop policy %I on %I.%I', r.policyname, r.schemaname, r.tablename);
  end loop;
end $$;

-- accounts: an actor sees only themselves. Everything else goes through helpers.
create policy accounts_self on accounts for select to mm_api using (id = mm.actor());

-- patient_profiles
create policy profiles_read on patient_profiles for select to mm_api
  using (account_id = mm.actor() or mm.has_any_grant(id));
create policy profiles_insert on patient_profiles for insert to mm_api
  with check (account_id = mm.actor());
create policy profiles_update on patient_profiles for update to mm_api
  using (account_id = mm.actor()) with check (account_id = mm.actor());
create policy profiles_worker on patient_profiles for select to mm_worker using (true);

-- invites and grants: the patient manages them; a grantee sees their own grant.
create policy invites_owner on invite_tokens for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy grants_read on grants for select to mm_api
  using (mm.owns(patient_id) or grantee_account = mm.actor());
create policy grants_revoke on grants for update to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));

-- drafts and images: owner only.
create policy drafts_owner on prescription_drafts for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy drafts_worker on prescription_drafts for all to mm_worker using (true) with check (true);
create policy images_owner on draft_images for insert to mm_api with check (mm.owns(patient_id));
create policy images_worker on draft_images for all to mm_worker using (true) with check (true);

-- schedules: owner writes; family with 'schedule' or 'doses' reads.
create policy versions_read on schedule_versions for select to mm_api
  using (mm.owns(patient_id) or mm.has_scope(patient_id, 'schedule') or mm.has_scope(patient_id, 'doses'));
create policy versions_write on schedule_versions for insert to mm_api with check (mm.owns(patient_id));
create policy versions_close on schedule_versions for update to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy versions_worker on schedule_versions for all to mm_worker using (true) with check (true);

create policy items_read on schedule_items for select to mm_api
  using (mm.owns(patient_id) or mm.has_scope(patient_id, 'schedule') or mm.has_scope(patient_id, 'doses'));
create policy items_write on schedule_items for insert to mm_api with check (mm.owns(patient_id));
create policy items_worker on schedule_items for select to mm_worker using (true);

create policy occ_read on dose_occurrences for select to mm_api
  using (mm.owns(patient_id) or mm.has_scope(patient_id, 'doses'));
create policy occ_insert on dose_occurrences for insert to mm_api with check (mm.owns(patient_id));
create policy occ_update on dose_occurrences for update to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy occ_worker on dose_occurrences for all to mm_worker using (true) with check (true);

create policy events_read on dose_events for select to mm_api
  using (mm.owns(patient_id) or mm.has_scope(patient_id, 'doses'));
create policy events_insert on dose_events for insert to mm_api
  with check (mm.owns(patient_id) and actor_account = mm.actor());

-- notes: owner; family only when both the grant and the note allow it.
create policy notes_owner on health_notes for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy notes_family on health_notes for select to mm_api
  using (shared_with_family and deleted_at is null and mm.has_scope(patient_id, 'notes'));

-- visits
create policy appts_owner on appointments for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy appts_clinician on appointments for select to mm_api
  using (mm.is_clinician_for(id));
create policy appts_worker on appointments for all to mm_worker using (true) with check (true);

create policy packets_owner on visit_packets for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy packets_clinician on visit_packets for select to mm_api
  using (revoked_at is null and expires_at > now() and mm.is_clinician_for(appointment_id));
create policy packet_items_owner on packet_items for all to mm_api
  using (exists (select 1 from visit_packets v where v.id = packet_id and mm.owns(v.patient_id)))
  with check (exists (select 1 from visit_packets v where v.id = packet_id and mm.owns(v.patient_id)));

-- help: owner only, worker dispatches.
create policy contacts_owner on help_contacts for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy contacts_worker on help_contacts for select to mm_worker using (true);
create policy attempts_owner on help_attempts for all to mm_api
  using (mm.owns(patient_id)) with check (mm.owns(patient_id));
create policy attempts_worker on help_attempts for all to mm_worker using (true) with check (true);

-- voice: bound to the actor and a patient they own.
create policy proposals_actor on voice_proposals for all to mm_api
  using (actor_account = mm.actor()) with check (actor_account = mm.actor() and mm.owns(patient_id));
create policy proposals_worker on voice_proposals for delete to mm_worker using (true);
create policy turns_actor on voice_turns for all to mm_api
  using (actor_account = mm.actor()) with check (actor_account = mm.actor() and mm.owns(patient_id));
create policy turns_worker on voice_turns for delete to mm_worker using (true);
create policy keys_actor on request_keys for all to mm_api
  using (actor_account = mm.actor()) with check (actor_account = mm.actor());

-- outbox: the API can only enqueue; workers own processing.
create policy outbox_enqueue on outbox for insert to mm_api with check (true);
create policy outbox_worker on outbox for all to mm_worker using (true) with check (true);

create policy notifications_read on notifications for select to mm_api using (mm.owns(patient_id));
create policy notifications_worker on notifications for all to mm_worker using (true) with check (true);

create policy audit_insert on audit_events for insert to mm_api with check (actor_account = mm.actor());
create policy audit_owner_read on audit_events for select to mm_api using (mm.owns(patient_id));
create policy audit_worker on audit_events for insert to mm_worker with check (true);

create policy receipts_api on delivery_receipts for insert to mm_api with check (true);
create policy receipts_api_read on delivery_receipts for select to mm_api using (true);
create policy receipts_worker on delivery_receipts for all to mm_worker using (true) with check (true);

-- ---------------------------------------------------------------------
-- Grants. No ownership, no BYPASSRLS, no DDL for runtime roles.
-- ---------------------------------------------------------------------

revoke all on all tables in schema public from mm_api, mm_worker, mm_retrieval;
revoke all on schema mm from public;
grant usage on schema public, mm to mm_api, mm_worker;
grant execute on all functions in schema mm to mm_api, mm_worker;

grant select on accounts to mm_api;
grant select, insert, update on patient_profiles to mm_api;
grant select, insert, update on invite_tokens, grants to mm_api;
grant select, insert, update on prescription_drafts to mm_api;
grant insert on draft_images to mm_api;
grant select, insert, update on schedule_versions to mm_api;
grant select, insert on schedule_items to mm_api;
grant select, insert, update on dose_occurrences to mm_api;
grant select, insert on dose_events to mm_api;
grant select, insert, update on health_notes to mm_api;
grant select on providers, visit_slots to mm_api;
grant select, insert, update on appointments, visit_packets to mm_api;
grant select, insert on packet_items to mm_api;
grant select, insert, update, delete on help_contacts to mm_api;
grant select, insert, update on help_attempts to mm_api;
grant select, insert, update on voice_proposals, voice_turns to mm_api;
grant select, insert, update on request_keys to mm_api;
grant insert on outbox, audit_events to mm_api;
grant select on audit_events, notifications to mm_api;
grant select, insert on delivery_receipts to mm_api;
grant usage on all sequences in schema public to mm_api, mm_worker;

grant select on patient_profiles, schedule_items, help_contacts, providers, visit_slots to mm_worker;
grant select, update (materialized_through) on schedule_versions to mm_worker;
grant select, insert, update on dose_occurrences, prescription_drafts, appointments, help_attempts,
  outbox, notifications, delivery_receipts to mm_worker;
grant select, delete on draft_images, voice_proposals, voice_turns to mm_worker;
grant insert on audit_events to mm_worker;

-- Retrieval sees only published, public guide content.
grant usage on schema public to mm_retrieval;
grant select on guide_versions, guide_chunks, guide_edges, guide_pointer to mm_retrieval;
