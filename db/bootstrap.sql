\set ON_ERROR_STOP on
-- Run as postgres. No passwords, no server reconfiguration, no hidden deletion.
\connect postgres
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname IN ('ims_owner','ims_migrator','ims_runtime')) THEN
  RAISE EXCEPTION 'IMS roles already exist; inspect provenance, do not rerun bootstrap'; END IF;
 IF EXISTS(SELECT 1 FROM pg_database WHERE datname IN ('incident_management','ims_stage52_verify')) THEN
  RAISE EXCEPTION 'IMS database already exists; inspect provenance, do not recreate'; END IF;
END $$;
BEGIN;
CREATE ROLE ims_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE ims_migrator LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE ims_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT ims_owner TO ims_migrator WITH INHERIT FALSE, SET TRUE;
ALTER ROLE ims_migrator SET search_path=pg_catalog,ims;
ALTER ROLE ims_runtime SET search_path=pg_catalog,ims;
COMMIT;
-- CREATE DATABASE must be outside a transaction.
CREATE DATABASE incident_management OWNER ims_owner TEMPLATE template0 ENCODING 'UTF8';
REVOKE ALL ON DATABASE incident_management FROM PUBLIC;
GRANT CONNECT ON DATABASE incident_management TO ims_migrator,ims_runtime;
COMMENT ON DATABASE incident_management IS 'IMS application; created by db/bootstrap.sql stage 5.2';
\connect incident_management
\ir apply.sql
