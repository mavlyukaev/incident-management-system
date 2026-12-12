\set ON_ERROR_STOP on
DO $$ BEGIN
 IF current_database()<>'ims_stage52_verify' THEN RAISE EXCEPTION 'Dedicated verification DB required'; END IF;
END $$;
\ir apply.sql
\ir migrations/008_deferred_batch.sql
