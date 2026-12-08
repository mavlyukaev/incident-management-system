-- pgbench custom script; use only the disposable stage 5.2 verification DB.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'ims_stage52_verify' THEN
  RAISE EXCEPTION 'concurrency test requires ims_stage52_verify';
 END IF;
END $$;
SELECT stage52_test.make_incident('ei');
SELECT stage52_test.make_incident('mi');
COMMIT;
