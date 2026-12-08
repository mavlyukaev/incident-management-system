\set ON_ERROR_STOP on
\encoding UTF8
-- Run from db/ with psql as postgres. No passwords in files or arguments.
\connect postgres
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM pg_database WHERE datname='ims_stage52_verify') THEN
  RAISE EXCEPTION 'Test database already exists; inspect provenance before proceeding';
 END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_database WHERE datname='incident_management' AND pg_get_userbyid(datdba)='ims_owner') THEN
  RAISE EXCEPTION 'Application DB or expected owner missing';
 END IF;
END $$;
\connect incident_management
BEGIN;
SET LOCAL ROLE ims_owner;
\ir migrations/007_privileges.sql
COMMIT;
\ir tests/future_function_privileges.sql
\set snapshot_file 'E:/PostgreSQL/stage52-results/database-review-catalog.json'
\ir inspect.sql

\connect postgres
CREATE DATABASE ims_stage52_verify OWNER ims_owner TEMPLATE template0 ENCODING 'UTF8';
COMMENT ON DATABASE ims_stage52_verify IS 'IMS stage 5.2 verification created by run_stage52.sql; disposable after verified ownership';
REVOKE ALL ON DATABASE ims_stage52_verify FROM PUBLIC;
GRANT CONNECT ON DATABASE ims_stage52_verify TO ims_migrator,ims_runtime;
\connect ims_stage52_verify
\ir apply.sql
\ir tests/future_function_privileges.sql
\set snapshot_file 'E:/PostgreSQL/stage52-results/database-review-test-catalog.json'
\ir inspect.sql
\ir tests/primary.sql
\! D:\Apps\PostgreSQL\18\bin\pgbench.exe -h 127.0.0.1 -p 5432 -U postgres -d ims_stage52_verify -n -c 2 -j 2 -t 5 -f tests/concurrent_numbers.sql > E:\PostgreSQL\stage52-results\database-review-pgbench.txt
\if :SHELL_ERROR
 \echo 'pgbench failed; stop and inspect its output. Do not rerun this script.'
 \quit 1
\endif
\ir tests/finish_numbers.sql
\ir tests/runtime_sequences.sql
DO $$ BEGIN
 IF (SELECT count(*) FROM stage52_test.results)<>66
   OR EXISTS(SELECT 1 FROM stage52_test.results WHERE status<>'passed') THEN
  RAISE EXCEPTION 'Expected all 66 tests passed and exported before cleanup';
 END IF;
END $$;
\connect postgres
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_database WHERE datname='ims_stage52_verify'
   AND pg_get_userbyid(datdba)='ims_owner'
   AND shobj_description(oid,'pg_database')='IMS stage 5.2 verification created by run_stage52.sql; disposable after verified ownership') THEN
  RAISE EXCEPTION 'Unexpected test DB provenance';
 END IF;
END $$;
DROP DATABASE ims_stage52_verify;
\connect incident_management
\set snapshot_file 'E:/PostgreSQL/stage52-results/database-review-catalog.json'
\ir inspect.sql
\pset format unaligned
\pset tuples_only on
\o E:/PostgreSQL/stage52-results/database-review-cleanup.json
SELECT jsonb_pretty(jsonb_build_object(
 'application_database_exists',EXISTS(SELECT 1 FROM pg_database WHERE datname='incident_management'),
 'verification_database_exists',EXISTS(SELECT 1 FROM pg_database WHERE datname='ims_stage52_verify'),
 'verification_database','ims_stage52_verify','sql_tests',66,
 'application_incidents',(SELECT count(*) FROM ims.incident),
 'application_users',(SELECT count(*) FROM ims.app_user),
 'application_integration_clients',(SELECT count(*) FROM ims.integration_client),
 'cleanup','DROP DATABASE without FORCE after verified provenance and exported tests'));
\o
\pset tuples_only off
\pset format aligned
\echo 'Stage 5.2 review: 66 SQL tests passed; snapshots saved; test DB removed.'
