\set ON_ERROR_STOP on
\if :{?qa_dir}
\else
  \echo 'Set qa_dir to an existing local output directory before running.'
  \quit 1
\endif
\ir bootstrap.sql
\set snapshot_file :qa_dir '/database-catalog.json'
\ir inspect.sql
\connect postgres
CREATE DATABASE ims_stage52_verify OWNER ims_owner TEMPLATE template0 ENCODING 'UTF8';
COMMENT ON DATABASE ims_stage52_verify IS 'IMS stage 5.2 verification created by run_stage52.sql; disposable after verified ownership';
REVOKE ALL ON DATABASE ims_stage52_verify FROM PUBLIC;
GRANT CONNECT ON DATABASE ims_stage52_verify TO ims_migrator,ims_runtime;
\connect ims_stage52_verify
\ir apply.sql
\set snapshot_file :qa_dir '/database-test-catalog.json'
\ir inspect.sql
\ir tests/primary.sql
\set results_file :qa_dir '/database-primary-tests.json'
\ir tests/export_results.sql
\echo 'Core deployment and primary tests finished. Keep test DB for concurrency and sequence tests.'
