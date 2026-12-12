\set ON_ERROR_STOP on
BEGIN READ ONLY;
SET LOCAL ROLE ims_owner;
SET LOCAL search_path=pg_catalog,pg_temp;
DO $audit$
BEGIN
  IF EXISTS(SELECT 1 FROM ims.incident i
    LEFT JOIN ims.single_incident e ON e.incident_id=i.id
    LEFT JOIN ims.mass_incident m ON m.incident_id=i.id
    WHERE (i.kind='ei' AND (e.incident_id IS NULL OR m.incident_id IS NOT NULL))
       OR (i.kind='mi' AND (m.incident_id IS NULL OR e.incident_id IS NOT NULL))) THEN
    RAISE EXCEPTION 'K-04: exactly one matching subtype' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.team_membership a JOIN ims.team_membership b
    ON a.user_id=b.user_id AND a.team_id=b.team_id AND a.id<b.id
    WHERE a.started_at<coalesce(b.ended_at,'infinity') AND b.started_at<coalesce(a.ended_at,'infinity')
      AND coalesce(a.ended_at,'infinity')>a.started_at AND coalesce(b.ended_at,'infinity')>b.started_at) THEN
    RAISE EXCEPTION 'K-02: membership intervals overlap' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident i JOIN ims.incident_status s ON s.id=i.status_id
    JOIN ims.support_team t ON t.id=i.team_id LEFT JOIN ims.app_user u ON u.id=i.assignee_id
    WHERE (s.code<>'completed' AND NOT t.active)
       OR (s.code='assigned' AND i.assignee_id IS NOT NULL)
       OR (s.code<>'completed' AND i.assignee_id IS NOT NULL AND
         (NOT u.active OR u.access_category<>'engineer' OR NOT EXISTS(
          SELECT 1 FROM ims.team_membership tm WHERE tm.user_id=i.assignee_id AND tm.team_id=i.team_id AND tm.ended_at IS NULL)))
       OR (s.code='in_progress' AND i.assignee_id IS NULL AND NOT(i.kind='ei' AND EXISTS(
          SELECT 1 FROM ims.incident_completion c JOIN ims.incident_reopen r ON r.completion_id=c.id
          WHERE c.incident_id=i.id AND r.mode='late_cc_reply' AND NOT EXISTS(
            SELECT 1 FROM ims.incident_completion later WHERE later.incident_id=i.id AND later.ordinal>c.ordinal))))) THEN
    RAISE EXCEPTION 'K-02/K-05: invalid current assignment/team' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.single_incident e JOIN ims.incident i ON i.id=e.incident_id
    LEFT JOIN ims.ei_sla_assignment a ON a.incident_id=e.incident_id
    LEFT JOIN ims.ei_sla_rule r ON r.id=a.rule_id
    WHERE r.id IS NULL OR r.product_id<>i.product_id OR r.problem_id<>e.problem_id) THEN
    RAISE EXCEPTION 'K-04/K-19: EI SLA assignment/classification' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.mass_incident m WHERE
    (SELECT count(*) FROM ims.mi_sla_assignment a WHERE a.incident_id=m.incident_id AND a.ended_at IS NULL)<>1) THEN
    RAISE EXCEPTION 'K-19: one current MI SLA assignment required' USING ERRCODE='23514';
  END IF;
  IF EXISTS(WITH timeline AS (
    SELECT a.*,row_number() OVER w rn,lag(ended_at) OVER w prev_end,
      lead(id) OVER w next_id FROM ims.mi_sla_assignment a
    WINDOW w AS (PARTITION BY incident_id ORDER BY sequence))
    SELECT 1 FROM timeline a JOIN ims.incident i ON i.id=a.incident_id
    WHERE (rn=1 AND started_at<>i.registered_at) OR (rn>1 AND prev_end IS DISTINCT FROM started_at)
      OR (ended_at IS NULL AND next_id IS NOT NULL)) THEN
    RAISE EXCEPTION 'K-19: MI SLA assignment timeline gap/overlap' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident i WHERE
    (SELECT count(*) FROM ims.sla_period p WHERE p.incident_id=i.id AND p.ended_at IS NULL)<>1) THEN
    RAISE EXCEPTION 'K-18: exactly one open SLA period required' USING ERRCODE='23514';
  END IF;
  IF EXISTS(WITH timeline AS (
    SELECT p.*,row_number() OVER w rn,lag(ended_at) OVER w prev_end,
      lead(id) OVER w next_id FROM ims.sla_period p
    WINDOW w AS (PARTITION BY incident_id ORDER BY sequence))
    SELECT 1 FROM timeline p JOIN ims.incident i ON i.id=p.incident_id
    WHERE (rn=1 AND started_at<>i.registered_at) OR (rn>1 AND prev_end IS DISTINCT FROM started_at)
      OR (ended_at IS NULL AND next_id IS NOT NULL)) THEN
    RAISE EXCEPTION 'K-18: SLA timeline gap/overlap' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.sla_period p JOIN ims.sla_period_kind k ON k.id=p.kind_id
    LEFT JOIN ims.sla_period_basis b ON b.period_id=p.id
    LEFT JOIN ims.clarification_request q ON q.id=b.request_id
    LEFT JOIN ims.mi_duplicate_link d ON d.id=b.mi_duplicate_id
    LEFT JOIN ims.incident_completion c ON c.id=b.completion_id
    WHERE (k.counted AND b.period_id IS NOT NULL) OR (NOT k.counted AND b.period_id IS NULL)
     OR (k.code='cc_wait' AND (b.request_id IS NULL OR q.incident_id<>p.incident_id OR q.confirmed_at IS NULL))
     OR (k.code='mi_master_wait' AND (b.mi_duplicate_id IS NULL OR d.duplicate_id<>p.incident_id))
     OR (k.code='closed' AND (b.completion_id IS NULL OR c.incident_id<>p.incident_id))) THEN
    RAISE EXCEPTION 'K-18: wrong SLA basis/kind/owner' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident i JOIN ims.incident_status s ON s.id=i.status_id
    JOIN ims.sla_period p ON p.incident_id=i.id AND p.ended_at IS NULL
    JOIN ims.sla_period_kind k ON k.id=p.kind_id
    WHERE (s.code='completed') IS DISTINCT FROM (k.code='closed')) THEN
    RAISE EXCEPTION 'K-18: completed state/closed period disagree' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident_completion c JOIN ims.incident i ON i.id=c.incident_id
    WHERE NOT EXISTS(SELECT 1 FROM ims.allowed_completion_result a
      WHERE a.incident_kind=i.kind AND a.reason_id=c.reason_id AND a.substatus_id=c.substatus_id)) THEN
    RAISE EXCEPTION 'K-20: result combination forbidden' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident_completion c JOIN ims.completion_reason r ON r.id=c.reason_id
    JOIN ims.action_actor a ON a.id=c.actor_id
    WHERE (r.mode='manual' AND a.kind<>'user') OR (r.mode='automatic' AND a.kind<>'system')) THEN
    RAISE EXCEPTION 'K-03/K-20: completion initiator kind' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident_completion c JOIN ims.completion_reason r ON r.id=c.reason_id
    LEFT JOIN ims.completion_basis b ON b.completion_id=c.id
    LEFT JOIN ims.clarification_request q ON q.id=b.request_id
    LEFT JOIN ims.ei_mass_link em ON em.id=b.ei_mass_id
    LEFT JOIN ims.ei_duplicate_link ed ON ed.id=b.ei_duplicate_id
    LEFT JOIN ims.mi_duplicate_link md ON md.id=b.mi_duplicate_id
    LEFT JOIN ims.incident_completion src ON src.id=b.source_completion_id
    WHERE (r.mode='manual' AND b.completion_id IS NOT NULL)
     OR (r.mode='automatic' AND b.completion_id IS NULL)
     OR (r.code='CC_TIMEOUT' AND (b.request_id IS NULL OR b.source_completion_id IS NOT NULL
         OR q.incident_id<>c.incident_id OR q.finish_reason IS DISTINCT FROM 'timeout_completion' OR q.confirmed_at IS NULL))
     OR (r.code='BY_MASS' AND (b.ei_mass_id IS NULL OR em.ei_id<>c.incident_id OR src.id IS NULL OR src.incident_id<>em.mi_id))
     OR (r.code='EI_DUPLICATE' AND (b.ei_duplicate_id IS NULL OR ed.duplicate_id<>c.incident_id OR (src.id IS NOT NULL AND src.incident_id<>ed.master_id)))
     OR (r.code='MI_DUPLICATE' AND (b.mi_duplicate_id IS NULL OR md.duplicate_id<>c.incident_id OR src.id IS NULL OR src.incident_id<>md.master_id))) THEN
    RAISE EXCEPTION 'K-20: completion basis/owner mismatch' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident i JOIN ims.incident_status s ON s.id=i.status_id
    LEFT JOIN LATERAL (SELECT c.id FROM ims.incident_completion c WHERE c.incident_id=i.id ORDER BY ordinal DESC LIMIT 1) last_c ON true
    LEFT JOIN ims.incident_reopen r ON r.completion_id=last_c.id
    WHERE (s.code='completed' AND (last_c.id IS NULL OR r.id IS NOT NULL))
       OR (s.code<>'completed' AND last_c.id IS NOT NULL AND r.id IS NULL)) THEN
    RAISE EXCEPTION 'K-20: current state/completion cycle mismatch' USING ERRCODE='23514';
  END IF;
  IF EXISTS(WITH ordered AS (
    SELECT c.*,lag(id) OVER w previous_id,lag(completed_at) OVER w previous_time
    FROM ims.incident_completion c WINDOW w AS(PARTITION BY incident_id ORDER BY ordinal))
    SELECT 1 FROM ordered c LEFT JOIN ims.incident_reopen r ON r.completion_id=c.previous_id
    WHERE c.previous_id IS NOT NULL AND (r.id IS NULL OR r.reopened_at>c.completed_at OR c.previous_time>r.reopened_at)) THEN
    RAISE EXCEPTION 'K-20: invalid completion/reopen order' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident_reopen r JOIN ims.incident_completion c ON c.id=r.completion_id
    JOIN ims.completion_reason reason ON reason.id=c.reason_id
    LEFT JOIN ims.completion_basis b ON b.completion_id=c.id
    LEFT JOIN ims.integration_message m ON m.id=r.message_id
    LEFT JOIN ims.clarification_request q ON q.id=b.request_id
    LEFT JOIN ims.mi_cause_link cause ON cause.id=r.cause_link_id
    JOIN ims.completion_substatus sub ON sub.id=c.substatus_id
    JOIN ims.action_actor actor ON actor.id=r.actor_id
    WHERE r.reopened_at<c.completed_at
      OR (r.mode='late_cc_reply' AND (reason.code<>'CC_TIMEOUT' OR actor.kind<>'system'
        OR m.kind IS DISTINCT FROM 'reply' OR m.request_id IS DISTINCT FROM b.request_id
        OR q.finish_reason IS DISTINCT FROM 'timeout_completion' OR m.accepted_at IS NULL
        OR m.accepted_at<q.confirmed_at+interval '72 hours'))
      OR (r.mode='cause_return' AND (cause.cause_id IS DISTINCT FROM c.incident_id
        OR sub.code NOT IN ('not_confirmed','insufficient_data') OR actor.kind<>'user'))) THEN
    RAISE EXCEPTION 'K-20: invalid reopen source' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.integration_message m
    LEFT JOIN ims.single_incident e ON e.incident_id=m.registered_ei_id
    LEFT JOIN ims.clarification_request q ON q.id=m.request_id
    LEFT JOIN ims.single_incident qe ON qe.incident_id=q.incident_id
    LEFT JOIN ims.incident_completion c ON c.id=m.completion_id
    LEFT JOIN ims.single_incident ce ON ce.incident_id=c.incident_id
    WHERE (m.registered_ei_id IS NOT NULL AND (m.kind<>'registration' OR e.client_id<>m.client_id))
       OR (m.request_id IS NOT NULL AND (m.kind NOT IN ('request','reply') OR qe.client_id<>m.client_id))
       OR (m.completion_id IS NOT NULL AND (m.kind<>'result' OR ce.incident_id IS NULL OR ce.client_id<>m.client_id))) THEN
    RAISE EXCEPTION 'K-11/K-21: message correlation/client mismatch' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident_note n JOIN ims.incident_event e ON e.id=n.event_id
    LEFT JOIN ims.integration_message m ON m.id=n.message_id
    LEFT JOIN ims.clarification_request q ON q.id=m.request_id
    WHERE n.kind='cc_reply' AND (m.kind IS DISTINCT FROM 'reply' OR q.incident_id IS DISTINCT FROM e.incident_id)) THEN
    RAISE EXCEPTION 'K-22: reply note correlation mismatch' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident_event e LEFT JOIN ims.incident_note n ON n.event_id=e.id
    WHERE e.kind='COORDINATOR_RETURN' AND (n.event_id IS NULL OR n.kind<>'coordinator_return_comment')) THEN
    RAISE EXCEPTION 'K-06/K-22: return comment required' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.cause_result_delivery d JOIN ims.mi_cause_link l ON l.id=d.cause_link_id
    JOIN ims.incident_completion c ON c.id=d.completion_id JOIN ims.incident_event e ON e.id=d.event_id
    WHERE c.incident_id<>l.cause_id OR e.incident_id<>l.effect_id) THEN
    RAISE EXCEPTION 'cause result source/recipient mismatch' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM ims.incident_event e
    LEFT JOIN ims.clarification_request q ON q.id=e.request_id
    LEFT JOIN ims.incident_reopen r ON r.id=e.reopen_id
    LEFT JOIN ims.incident_completion rc ON rc.id=r.completion_id
    LEFT JOIN ims.incident_completion ec ON ec.id=e.completion_id
    LEFT JOIN ims.mi_cause_link ca ON ca.id=e.cause_id
    LEFT JOIN ims.ei_mass_link em ON em.id=e.ei_mass_id
    LEFT JOIN ims.ei_duplicate_link ed ON ed.id=e.ei_duplicate_id
    LEFT JOIN ims.mi_duplicate_link md ON md.id=e.mi_duplicate_id
    WHERE (q.id IS NOT NULL AND q.incident_id<>e.incident_id)
      OR (r.id IS NOT NULL AND rc.incident_id<>e.incident_id)
      OR (e.completion_id IS NOT NULL AND ec.incident_id IS DISTINCT FROM e.incident_id
          AND NOT EXISTS (
            SELECT 1 FROM ims.cause_result_delivery d
            JOIN ims.mi_cause_link edge ON edge.id=d.cause_link_id
            WHERE d.event_id=e.id AND d.completion_id=e.completion_id
              AND edge.cause_id=ec.incident_id AND edge.effect_id=e.incident_id
              AND (e.cause_id IS NULL OR e.cause_id=edge.id)))
      OR (ca.id IS NOT NULL AND e.incident_id NOT IN (ca.effect_id,ca.cause_id))
      OR (em.id IS NOT NULL AND e.incident_id NOT IN (em.ei_id,em.mi_id))
      OR (ed.id IS NOT NULL AND e.incident_id NOT IN (ed.duplicate_id,ed.master_id))
      OR (md.id IS NOT NULL AND e.incident_id NOT IN (md.duplicate_id,md.master_id))) THEN
    RAISE EXCEPTION 'K-11/K-22: event context outside incident' USING ERRCODE='23514';
  END IF;
END $audit$;
COMMIT;
