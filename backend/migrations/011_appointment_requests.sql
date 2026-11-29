set local search_path = public, mm;

-- A booking is a request until the doctor approves it. The patient can add a
-- short note for the doctor; the doctor can add one when deciding.
alter table appointments add column if not exists patient_note text
  check (patient_note is null or length(patient_note) <= 500);
alter table appointments add column if not exists doctor_note text
  check (doctor_note is null or length(doctor_note) <= 300);
alter table appointments add column if not exists decided_at timestamptz;
alter table appointments drop constraint if exists appointments_status_check;
alter table appointments add constraint appointments_status_check
  check (status in ('requested', 'confirmed', 'canceled', 'failed', 'declined'));
