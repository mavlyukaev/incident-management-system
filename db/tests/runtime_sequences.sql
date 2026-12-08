\set ON_ERROR_STOP on
DO $$ BEGIN
 IF current_database()<>'ims_stage52_verify' THEN
  RAISE EXCEPTION 'Runtime tests require isolated verification DB';
 END IF;
 IF (SELECT count(*) FROM stage52_test.results WHERE status='passed')<>58
    OR EXISTS(SELECT 1 FROM stage52_test.results WHERE status<>'passed') THEN
  RAISE EXCEPTION 'Complete and export the original 58 tests first';
 END IF;
END $$;

-- The original exhaustion tests intentionally consumed both ranges. Restore
-- ONLY the disposable DB generators above existing numbers for new runtime tests.
-- Never execute this operation in the application DB.
SELECT setval('ims.ei_incident_number_seq',
 (SELECT max(right(number,12)::bigint)+1 FROM ims.incident WHERE kind='ei'),false);
SELECT setval('ims.mi_incident_number_seq',
 (SELECT max(right(number,12)::bigint)+1 FROM ims.incident WHERE kind='mi'),false);

CREATE FUNCTION stage52_test.runtime_registration(k text) RETURNS bigint
LANGUAGE plpgsql SECURITY INVOKER AS $$ BEGIN
 IF current_user<>'ims_runtime' THEN
  RAISE EXCEPTION 'Expected effective runtime role';
 END IF;
 RETURN stage52_test.make_incident(k);
END $$;

SELECT stage52_test.run('T59','Runtime EI registration and deferred integrity',
 $$SELECT stage52_test.runtime_registration('ei')$$,'00000','ims_runtime');
SELECT stage52_test.run('T60','Runtime MI registration and deferred integrity',
 $$SELECT stage52_test.runtime_registration('mi')$$,'00000','ims_runtime');
SELECT stage52_test.run('T61','Runtime direct EI nextval denied',
 $$SELECT nextval('ims.ei_incident_number_seq')$$,'42501','ims_runtime');
SELECT stage52_test.run('T62','Runtime direct MI nextval denied',
 $$SELECT nextval('ims.mi_incident_number_seq')$$,'42501','ims_runtime');
SELECT stage52_test.run('T63','Runtime EI reset denied',
 $$SELECT setval('ims.ei_incident_number_seq',1)$$,'42501','ims_runtime');
SELECT stage52_test.run('T64','Runtime MI reset denied',
 $$SELECT setval('ims.mi_incident_number_seq',1)$$,'42501','ims_runtime');
SELECT stage52_test.run('T65','Committed runtime registrations, identity and number format',
 $$SELECT stage52_test.assert_true(count(*)=24 AND count(DISTINCT id)=24 AND min(id)>0
   AND count(DISTINCT number)=24 AND count(*) FILTER(WHERE kind='ei')=12
   AND count(*) FILTER(WHERE kind='mi')=12
   AND bool_and((kind='ei' AND number ~ '^INC[0-9]{12}$') OR (kind='mi' AND number ~ '^MI[0-9]{12}$')),
   '24 committed unique rows after runtime registration') FROM ims.incident$$);
SELECT stage52_test.run('T66','Identity USAGE unchanged; number sequences inaccessible',
 $$SELECT stage52_test.assert_true(count(*)=32 AND count(*) FILTER(WHERE has_sequence_privilege('ims_runtime',c.oid,'USAGE'))=30
   AND bool_and(NOT has_sequence_privilege('ims_runtime',c.oid,'UPDATE') AND NOT has_sequence_privilege('ims_runtime',c.oid,'SELECT')),
   '30 identity sequences usable, no SELECT or reset')
 FROM pg_sequence s JOIN pg_class c ON c.oid=s.seqrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='ims'$$);

\set results_file 'E:/PostgreSQL/stage52-results/database-review-tests.json'
\ir export_results.sql
