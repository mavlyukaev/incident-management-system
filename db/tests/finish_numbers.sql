\set ON_ERROR_STOP on
DO $$ BEGIN
 IF current_database()<>'ims_stage52_verify' THEN
  RAISE EXCEPTION 'sequence tests require disposable ims_stage52_verify';
 END IF;
 IF (SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database())
    IS DISTINCT FROM 'IMS stage 5.2 verification created by run_stage52.sql; disposable after verified ownership' THEN
  RAISE EXCEPTION 'unrecognized test database provenance';
 END IF;
END $$;

SELECT stage52_test.run('T53','Concurrent committed registration',
 $$SELECT stage52_test.assert_true(count(*)=22 AND count(*) FILTER(WHERE kind='ei')=11 AND count(*) FILTER(WHERE kind='mi')=11,'expected initial 2 plus concurrent 20 committed incidents') FROM ims.incident$$);
SELECT stage52_test.run('T54','Concurrent unique numbers',
 $$SELECT stage52_test.assert_true(count(*)=count(DISTINCT number) AND bool_and((kind='ei' AND number ~ '^INC[0-9]{12}$') OR (kind='mi' AND number ~ '^MI[0-9]{12}$')),'unique numbers and prefixes after concurrent registration') FROM ims.incident$$);
SELECT stage52_test.run('T55','Sequence bounds and NO CYCLE',
 $$SELECT stage52_test.assert_true(count(*)=2 AND bool_and(seqstart=1 AND seqincrement=1 AND seqmin=1 AND seqmax=999999999999 AND NOT seqcycle),'number sequence parameters') FROM pg_sequence WHERE seqrelid IN ('ims.ei_incident_number_seq'::regclass,'ims.mi_incident_number_seq'::regclass)$$);

-- Nontransactional setval is intentional and restricted to this disposable DB.
SELECT pg_catalog.setval('ims.ei_incident_number_seq',999999999999,true);
SELECT pg_catalog.setval('ims.mi_incident_number_seq',999999999999,true);
SELECT stage52_test.run('T56','EI exhausted sequence rejects next value',
 $$SELECT pg_catalog.nextval('ims.ei_incident_number_seq')$$,'2200H');
SELECT stage52_test.run('T57','MI exhausted sequence rejects next value',
 $$SELECT pg_catalog.nextval('ims.mi_incident_number_seq')$$,'2200H');
SELECT stage52_test.run('T58','No wrap after exhaustion',
 $$SELECT stage52_test.assert_true((SELECT last_value=999999999999 AND is_called FROM ims.ei_incident_number_seq) AND (SELECT last_value=999999999999 AND is_called FROM ims.mi_incident_number_seq),'both sequences remain at maximum')$$);

\set results_file 'E:/PostgreSQL/stage52-results/database-primary-tests.json'
\ir export_results.sql
\echo 'Number checks finished. Keep test DB until remaining verification is complete.'
