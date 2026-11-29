-- Reminder channel consent, checked again at delivery time.
alter table patient_profiles add column if not exists reminders_enabled boolean not null default true;
