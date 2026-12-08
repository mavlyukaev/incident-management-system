\set ON_ERROR_STOP on
-- Read-only inspection after tests in the separate database.
\connect incident_management
\set snapshot_file 'E:/PostgreSQL/stage52-results/database-catalog.json'
\ir inspect.sql
\echo 'Fresh application database snapshot saved; verification database retained.'
