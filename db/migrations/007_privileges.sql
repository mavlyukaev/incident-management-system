-- 007: least privilege; no application passwords in migrations.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA ims FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA ims FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA ims FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA ims FROM PUBLIC;
GRANT USAGE ON SCHEMA ims TO ims_runtime;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA ims TO ims_runtime;
REVOKE INSERT ON ims.integration_message FROM ims_runtime;
REVOKE UPDATE ON ims.integration_message FROM ims_runtime;
GRANT UPDATE (accepted_at,registered_ei_id,request_id,completion_id,processing_state,saved_response)
ON ims.integration_message TO ims_runtime;
REVOKE UPDATE ON ims.incident_completion, ims.incident_reopen, ims.incident_event,
ims.incident_note, ims.incident_attribute_change, ims.admin_event,
ims.admin_attribute_change, ims.cause_result_delivery FROM ims_runtime;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA ims TO ims_runtime;
REVOKE ALL ON SEQUENCE ims.ei_incident_number_seq, ims.mi_incident_number_seq FROM ims_runtime;
GRANT EXECUTE ON FUNCTION ims.insert_message(bigint,text,text,text,text,timestamptz,bigint,bigint,bigint,text,jsonb) TO ims_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE ims_owner IN SCHEMA ims REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE ims_owner IN SCHEMA ims REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE ims_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
-- Future objects are denied to runtime until explicitly reviewed grants.
