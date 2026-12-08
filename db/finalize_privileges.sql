\set ON_ERROR_STOP on
\connect incident_management
BEGIN;
SET LOCAL ROLE ims_owner;
\ir migrations/007_privileges.sql
COMMIT;
\ir tests/future_function_privileges.sql
\set snapshot_file 'E:/PostgreSQL/stage52-results/database-catalog.json'
\ir inspect.sql

\connect postgres
-- Previous disposable DB was deleted; never mask an existing database.
CREATE DATABASE ims_stage52_verify OWNER ims_owner TEMPLATE template0 ENCODING 'UTF8';
COMMENT ON DATABASE ims_stage52_verify IS 'IMS stage 5.2 final clean reproduction; created by finalize_privileges.sql';
REVOKE ALL ON DATABASE ims_stage52_verify FROM PUBLIC;
GRANT CONNECT ON DATABASE ims_stage52_verify TO ims_migrator,ims_runtime;
\connect ims_stage52_verify
\ir apply.sql
\ir tests/future_function_privileges.sql
\set snapshot_file 'E:/PostgreSQL/stage52-results/database-test-catalog.json'
\ir inspect.sql
\connect postgres
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_database WHERE datname='ims_stage52_verify'
   AND pg_get_userbyid(datdba)='ims_owner'
   AND shobj_description(oid,'pg_database')='IMS stage 5.2 final clean reproduction; created by finalize_privileges.sql') THEN
  RAISE EXCEPTION 'Unexpected test DB provenance; refusing cleanup';
 END IF;
END $$;
DROP DATABASE ims_stage52_verify;
\pset format unaligned
\pset tuples_only on
\o E:/PostgreSQL/stage52-results/database-cleanup.json
SELECT jsonb_pretty(jsonb_build_object(
 'application_database_exists',EXISTS(SELECT 1 FROM pg_database WHERE datname='incident_management'),
 'verification_database_exists',EXISTS(SELECT 1 FROM pg_database WHERE datname='ims_stage52_verify'),
 'verification_database','ims_stage52_verify',
 'cleanup','DROP DATABASE without FORCE after verified final clean reproduction provenance',
 'future_function_privilege_probe','passed in both databases; probe DDL rolled back'));
\o
\pset tuples_only off
\pset format aligned
\echo 'Final privilege probes and clean reproduction finished; disposable DB removed.'
