-- Offline, isolated 009 restore only. Supply externally verified upper bounds for BOTH types.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='10s';
SET LOCAL statement_timeout='120s';
SET LOCAL search_path=pg_catalog,pg_temp;
SELECT pg_advisory_xact_lock(714052::bigint);
SELECT set_config('ims_restore.ei', :'ei_high', true),
       set_config('ims_restore.mi', :'mi_high', true),
       set_config('ims_restore.target', :'restore_db', true);
DO $target$
BEGIN
 IF current_database() <> current_setting('ims_restore.target')
    OR current_database() !~ '^(ims_recovery_[a-z0-9_]+|ims542_recovery[a-z0-9_]*)$'
    OR obj_description('ims'::regnamespace,'pg_namespace') IS DISTINCT FROM
       'IMS 009 deferred batch; event completion context'
    OR EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()
                 AND backend_type='client backend')
    OR current_setting('transaction_isolation') <> 'read committed'
 THEN RAISE EXCEPTION 'Isolated 009 recovery database required'; END IF;
END $target$;
SET LOCAL ROLE ims_owner;
LOCK TABLE ims.incident IN ACCESS EXCLUSIVE MODE;
DO $bounds$
DECLARE
 k text;
 input text;
 suffix bigint;
 seq_high bigint;
 high bigint;
 seq_name text;
BEGIN
 IF EXISTS (SELECT FROM ims_internal.pending_check) THEN RAISE EXCEPTION 'Pending markers'; END IF;
 FOREACH k IN ARRAY ARRAY['ei','mi'] LOOP
   input:=current_setting('ims_restore.'||k);
   IF input !~ '^[0-9]{1,12}$' THEN RAISE EXCEPTION 'Missing or invalid upper bound for %',k; END IF;
   seq_name:=k||'_incident_number_seq';
   IF NOT EXISTS (SELECT FROM pg_sequence WHERE seqrelid=to_regclass('ims.'||seq_name)
     AND seqincrement=1 AND seqmin=1 AND seqmax=999999999999 AND NOT seqcycle AND seqcache=1)
   THEN RAISE EXCEPTION 'Unexpected number sequence'; END IF;
   EXECUTE format('SELECT last_value - CASE WHEN is_called THEN 0 ELSE 1 END FROM ims.%I',seq_name)
     INTO STRICT seq_high;
   SELECT coalesce(max(right(number,12)::bigint),0) INTO suffix FROM ims.incident WHERE kind=k;
   high:=greatest(input::bigint,suffix,seq_high);
   IF high>=999999999999 THEN RAISE EXCEPTION 'Number range exhausted for %',k; END IF;
   EXECUTE format('ALTER SEQUENCE ims.%I RESTART WITH %s',seq_name,high+1);
 END LOOP;
END $bounds$;
COMMIT;
