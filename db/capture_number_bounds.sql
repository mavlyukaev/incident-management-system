-- Run only against the fenced source. Retain the output outside the restored database.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
SELECT pg_advisory_xact_lock(714052::bigint);
SELECT current_database() AS source_database, clock_timestamp() AS captured_at,
  greatest((SELECT last_value - CASE WHEN is_called THEN 0 ELSE 1 END FROM ims.ei_incident_number_seq),
           coalesce(max(right(number,12)::bigint) FILTER (WHERE kind='ei'),0)) AS ei_high,
  greatest((SELECT last_value - CASE WHEN is_called THEN 0 ELSE 1 END FROM ims.mi_incident_number_seq),
           coalesce(max(right(number,12)::bigint) FILTER (WHERE kind='mi'),0)) AS mi_high
FROM ims.incident;
COMMIT;
