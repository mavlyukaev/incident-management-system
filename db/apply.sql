\set ON_ERROR_STOP on
\encoding UTF8
DO $$ BEGIN
 IF current_database() NOT IN ('incident_management','ims_stage52_verify') THEN RAISE EXCEPTION 'unexpected target database'; END IF;
 IF EXISTS(SELECT 1 FROM pg_namespace WHERE nspname='ims') THEN
  RAISE EXCEPTION 'ims already exists. This migration batch is single-application; verify existing schema instead of rerunning';
 END IF;
END $$;
BEGIN;
SET LOCAL ROLE ims_owner;
\ir migrations/001_tables.sql
\ir migrations/002_constraints.sql
\ir migrations/003_guards.sql
\ir migrations/004_integrity.sql
\ir migrations/005_triggers.sql
\ir migrations/006_seed.sql
\ir migrations/007_privileges.sql
COMMENT ON SCHEMA ims IS 'IMS migration batch 0001; 39 tables / 227 columns / 89 FK / 105 indexes';
COMMIT;
