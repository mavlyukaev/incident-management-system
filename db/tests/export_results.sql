\set ON_ERROR_STOP on
\pset format unaligned
\pset tuples_only on
\o :results_file
SELECT jsonb_pretty(jsonb_build_object('database',current_database(),
 'tests',(SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM stage52_test.results r),
 'passed',(SELECT count(*) FROM stage52_test.results WHERE status='passed'),
 'failed',(SELECT count(*) FROM stage52_test.results WHERE status='failed')));
\o
\pset tuples_only off
\pset format aligned
SELECT id,expected,actual,detail FROM stage52_test.results WHERE status='failed' ORDER BY id;
DO $$ BEGIN IF EXISTS(SELECT 1 FROM stage52_test.results WHERE status='failed') THEN RAISE EXCEPTION 'SQL tests failed; inspect exported JSON'; END IF; END $$;
