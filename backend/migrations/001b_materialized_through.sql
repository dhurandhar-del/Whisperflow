-- Track how far each open schedule version has been materialized, so a
-- Today read only writes occurrences when the window actually needs it.
alter table schedule_versions add column if not exists materialized_through date;

