\set ON_ERROR_STOP on
-- Probe is rolled back; no extra function remains in the application schema.
BEGIN;
SET LOCAL ROLE ims_owner;
CREATE FUNCTION ims.stage52_future_exec_probe() RETURNS integer
LANGUAGE sql AS 'SELECT 1';
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM pg_proc p,
   LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
   WHERE p.oid='ims.stage52_future_exec_probe()'::regprocedure
     AND a.grantee=0 AND a.privilege_type='EXECUTE')
    OR has_function_privilege('ims_runtime','ims.stage52_future_exec_probe()','EXECUTE') THEN
  RAISE EXCEPTION 'Future function unexpectedly executable by PUBLIC/runtime';
 END IF;
END $$;
ROLLBACK;
\echo 'Future function privileges verified; probe rolled back.'
