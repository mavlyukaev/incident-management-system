\set ON_ERROR_STOP on
-- Only the disposable database created by this stage; never drop application DB.
DO $$ BEGIN
 IF current_database()<>'ims_stage52_verify' THEN
  RAISE EXCEPTION 'Start cleanup connected to ims_stage52_verify';
 END IF;
 IF (SELECT count(*) FROM stage52_test.results)<>58
    OR EXISTS(SELECT 1 FROM stage52_test.results WHERE status<>'passed') THEN
  RAISE EXCEPTION 'Cleanup requires all 58 SQL tests passed and exported';
 END IF;
END $$;
\connect postgres
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_database
  WHERE datname='ims_stage52_verify'
    AND pg_get_userbyid(datdba)='ims_owner'
    AND shobj_description(oid,'pg_database')='IMS stage 5.2 verification created by run_stage52.sql; disposable after verified ownership') THEN
  RAISE EXCEPTION 'Test database provenance/owner mismatch; refusing deletion';
 END IF;
END $$;
-- No FORCE: other open connections must be closed deliberately.
DROP DATABASE ims_stage52_verify;
\pset format unaligned
\pset tuples_only on
\o E:/PostgreSQL/stage52-results/database-cleanup.json
SELECT jsonb_pretty(jsonb_build_object(
 'application_database_exists',EXISTS(SELECT 1 FROM pg_database WHERE datname='incident_management'),
 'verification_database_exists',EXISTS(SELECT 1 FROM pg_database WHERE datname='ims_stage52_verify'),
 'verification_database','ims_stage52_verify',
 'cleanup','DROP DATABASE without FORCE after provenance, owner and test-result checks'));
\o
\pset tuples_only off
\pset format aligned
\echo 'Disposable verification database removed; application database retained.'
