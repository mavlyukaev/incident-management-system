-- Guard functions do not implement incident workflows or generate audit records.
-- Fixed trusted search_path; all operational relation names qualified.
CREATE FUNCTION ims.serialize_write() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,ims,pg_temp AS $$
BEGIN
  -- Conservative serialization of integrity-affecting writes. No network inside.
  -- Future application acquires this same key BEFORE User/Team/Incident row locks.
  PERFORM pg_advisory_xact_lock(714052::bigint);
  IF TG_OP='TRUNCATE' THEN
    RAISE EXCEPTION 'physical deletion forbidden' USING ERRCODE='42501';
  END IF;
  RETURN NULL;
END $$;

CREATE FUNCTION ims.guard_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,ims,pg_temp AS $$
DECLARE o jsonb; n jsonb; forbidden text[]; col text; card bigint; master bigint;
        target_team bigint; source_team bigint; bad boolean;
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'physical deletion forbidden: %',TG_TABLE_NAME USING ERRCODE='42501'; END IF;
  n=to_jsonb(NEW);
  IF TG_OP='UPDATE' THEN
    o=to_jsonb(OLD);
    IF TG_TABLE_NAME IN ('incident_completion','completion_basis','incident_reopen',
       'incident_event','incident_note','incident_attribute_change','cause_result_delivery',
       'admin_event','admin_attribute_change','ei_sla_assignment','ei_sla_rule','mi_sla_rule',
       'action_actor','allowed_completion_result','incident_status','sla_period_kind','completion_reason')
    THEN RAISE EXCEPTION 'immutable fact: %',TG_TABLE_NAME USING ERRCODE='23514'; END IF;
    IF n ? 'id' AND n->'id' IS DISTINCT FROM o->'id' THEN
      RAISE EXCEPTION 'immutable primary key' USING ERRCODE='23514';
    END IF;
    IF TG_TABLE_NAME IN ('single_incident','mass_incident') AND n->'incident_id' IS DISTINCT FROM o->'incident_id' THEN
      RAISE EXCEPTION 'immutable subtype identity' USING ERRCODE='23514';
    END IF;
    IF TG_TABLE_NAME='incident' THEN
      IF n->'number' IS DISTINCT FROM o->'number' OR n->'kind' IS DISTINCT FROM o->'kind'
         OR n->'registered_at' IS DISTINCT FROM o->'registered_at' THEN
        RAISE EXCEPTION 'immutable incident identity/registration' USING ERRCODE='23514';
      END IF;
      IF EXISTS(SELECT 1 FROM ims.incident_status s WHERE s.id=OLD.status_id AND s.code='completed')
        AND EXISTS(SELECT 1 FROM ims.incident_completion c JOIN ims.completion_reason r ON r.id=c.reason_id
          WHERE c.incident_id=OLD.id AND r.code IN ('EI_DUPLICATE','MI_DUPLICATE'))
        AND n IS DISTINCT FROM o THEN
        RAISE EXCEPTION 'closed duplicate is immutable' USING ERRCODE='23514';
      END IF;
    END IF;
    IF TG_TABLE_NAME IN ('team_membership','ei_mass_link','mi_cause_link','ei_duplicate_link',
        'mi_duplicate_link','sla_period','mi_sla_assignment') THEN
      IF (n-'ended_at') IS DISTINCT FROM (o-'ended_at')
         OR (o->>'ended_at' IS NOT NULL AND n->'ended_at' IS DISTINCT FROM o->'ended_at') THEN
        RAISE EXCEPTION 'only first end timestamp may be set: %',TG_TABLE_NAME USING ERRCODE='23514';
      END IF;
      IF TG_TABLE_NAME='mi_duplicate_link' AND EXISTS(
        SELECT 1 FROM ims.incident i JOIN ims.incident_status s ON s.id=i.status_id
        WHERE i.id=(o->>'duplicate_id')::bigint AND s.code='completed') THEN
        RAISE EXCEPTION 'closed MI duplicate link immutable' USING ERRCODE='23514';
      END IF;
      IF TG_TABLE_NAME='ei_duplicate_link' THEN
        RAISE EXCEPTION 'closed EI duplicate link immutable' USING ERRCODE='23514';
      END IF;
    END IF;
    IF TG_TABLE_NAME='integration_message' THEN
      forbidden=ARRAY['client_id','direction','external_id','kind','payload'];
      FOREACH col IN ARRAY forbidden LOOP
        IF n->col IS DISTINCT FROM o->col THEN RAISE EXCEPTION 'immutable message %',col USING ERRCODE='23514'; END IF;
      END LOOP;
      FOREACH col IN ARRAY ARRAY['saved_response','accepted_at','registered_ei_id','request_id','completion_id'] LOOP
        IF o->>col IS NOT NULL AND n->col IS DISTINCT FROM o->col THEN
          RAISE EXCEPTION 'message result/correlation already fixed: %',col USING ERRCODE='23514';
        END IF;
      END LOOP;
    END IF;
    IF TG_TABLE_NAME='clarification_request' THEN
      IF (n-ARRAY['confirmed_at','finished_at','finish_reason']) IS DISTINCT FROM
         (o-ARRAY['confirmed_at','finished_at','finish_reason'])
         OR (OLD.confirmed_at IS NOT NULL AND NEW.confirmed_at IS DISTINCT FROM OLD.confirmed_at)
         OR (OLD.finished_at IS NOT NULL AND
             (NEW.finished_at IS DISTINCT FROM OLD.finished_at OR NEW.finish_reason IS DISTINCT FROM OLD.finish_reason)) THEN
        RAISE EXCEPTION 'request facts already fixed' USING ERRCODE='23514';
      END IF;
    END IF;
    IF TG_TABLE_NAME='delivery_attempt' AND (o->>'finished_at' IS NOT NULL OR
       (n-ARRAY['finished_at','outcome','confirmation','error']) IS DISTINCT FROM
       (o-ARRAY['finished_at','outcome','confirmation','error'])) THEN
      RAISE EXCEPTION 'immutable attempt identity/completed attempt' USING ERRCODE='23514';
    END IF;
  END IF;
  IF TG_TABLE_NAME='incident' AND TG_OP='INSERT' THEN
    IF NEW.number IS NOT NULL THEN RAISE EXCEPTION 'caller-supplied number forbidden' USING ERRCODE='23514'; END IF;
    IF NEW.kind='ei' THEN NEW.number='INC'||lpad(nextval('ims.ei_incident_number_seq')::text,12,'0');
    ELSIF NEW.kind='mi' THEN NEW.number='MI'||lpad(nextval('ims.mi_incident_number_seq')::text,12,'0');
    ELSE RAISE EXCEPTION 'invalid incident kind' USING ERRCODE='23514'; END IF;
  END IF;
  IF TG_TABLE_NAME='incident' AND (TG_OP='INSERT' OR n->'product_id' IS DISTINCT FROM o->'product_id') THEN
    IF NOT EXISTS(SELECT 1 FROM ims.product WHERE id=NEW.product_id AND active) THEN
      RAISE EXCEPTION 'inactive/missing product' USING ERRCODE='23514';
    END IF;
  END IF;
  IF TG_OP='INSERT' AND TG_TABLE_NAME IN ('ei_mass_link','ei_duplicate_link','mi_duplicate_link') THEN
    IF TG_TABLE_NAME='ei_mass_link' THEN card=NEW.ei_id;master=NEW.mi_id;
    ELSE card=(n->>'duplicate_id')::bigint;master=(n->>'master_id')::bigint; END IF;
    SELECT team_id INTO source_team FROM ims.incident WHERE id=card;
    SELECT team_id INTO target_team FROM ims.incident WHERE id=master;
    IF source_team IS DISTINCT FROM target_team THEN RAISE EXCEPTION 'link teams differ at creation' USING ERRCODE='23514'; END IF;
    IF TG_TABLE_NAME<>'ei_mass_link' THEN
      IF EXISTS(SELECT 1 FROM ims.incident i JOIN ims.incident_status s ON s.id=i.status_id WHERE i.id=card AND s.code='completed') THEN
        RAISE EXCEPTION 'cannot classify completed duplicate' USING ERRCODE='23514';
      END IF;
      EXECUTE format('SELECT EXISTS(SELECT 1 FROM ims.%I WHERE ended_at IS NULL AND (duplicate_id=$1 OR master_id=$2))',TG_TABLE_NAME)
        INTO bad USING master,card;
      IF bad THEN RAISE EXCEPTION 'duplicate chains/role combination forbidden' USING ERRCODE='23514'; END IF;
    END IF;
  END IF;
  IF TG_TABLE_NAME='mi_cause_link' AND TG_OP='INSERT' AND n->>'ended_at' IS NULL THEN
    IF NEW.effect_id=NEW.cause_id OR EXISTS(
      WITH RECURSIVE reach(id) AS (
        SELECT NEW.cause_id UNION
        SELECT l.cause_id FROM ims.mi_cause_link l JOIN reach r ON l.effect_id=r.id WHERE l.ended_at IS NULL)
      SELECT 1 FROM reach WHERE id=NEW.effect_id) THEN
      RAISE EXCEPTION 'cause cycle forbidden' USING ERRCODE='23514';
    END IF;
  END IF;
  IF TG_TABLE_NAME='incident_completion' AND TG_OP='INSERT' THEN
    IF NOT EXISTS(SELECT 1 FROM ims.completion_substatus WHERE id=NEW.substatus_id AND available_for_new) THEN
      RAISE EXCEPTION 'substatus unavailable for new result' USING ERRCODE='23514';
    END IF;
  END IF;
  IF TG_TABLE_NAME='admin_event' AND TG_OP='INSERT' THEN
    IF NOT EXISTS(SELECT 1 FROM ims.action_actor a JOIN ims.app_user u ON u.id=a.user_id
      WHERE a.id=NEW.actor_id AND a.kind='user' AND u.access_category='administrator' AND u.active) THEN
      RAISE EXCEPTION 'admin audit requires active administrator' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;

-- Only runtime INSERT path for messages: accepts text BEFORE varchar coercion.
-- Plain INSERT is revoked from runtime. Explicit lossy casts performed by a DBA
-- cannot be recovered by any trigger; caller-side validation remains required.
CREATE FUNCTION ims.insert_message(p_client_id bigint,p_external_id text,p_direction text,
 p_kind text,p_payload text,p_accepted_at timestamptz,p_ei_id bigint,p_request_id bigint,
 p_completion_id bigint,p_processing_state text,p_saved_response jsonb) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,ims,pg_temp AS $$
DECLARE result_id bigint;
BEGIN
  IF p_external_id IS NULL THEN RAISE EXCEPTION 'external_id required' USING ERRCODE='23502'; END IF;
  IF char_length(p_external_id)>255 THEN RAISE EXCEPTION 'external_id exceeds 255 characters' USING ERRCODE='22001'; END IF;
  INSERT INTO ims.integration_message(client_id,external_id,direction,kind,payload,accepted_at,
    registered_ei_id,request_id,completion_id,processing_state,saved_response)
  VALUES(p_client_id,p_external_id,p_direction,p_kind,p_payload,p_accepted_at,
    p_ei_id,p_request_id,p_completion_id,p_processing_state,p_saved_response) RETURNING id INTO result_id;
  RETURN result_id;
END $$;
