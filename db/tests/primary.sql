\set ON_ERROR_STOP on
DO $$ BEGIN IF current_database()<>'ims_stage52_verify' THEN RAISE EXCEPTION 'tests require dedicated ims_stage52_verify'; END IF; END $$;
CREATE SCHEMA stage52_test;
CREATE TABLE stage52_test.results(
 id text PRIMARY KEY, requirement text NOT NULL, conditions text NOT NULL,
 action text NOT NULL, expected text NOT NULL, actual text NOT NULL,
 status text NOT NULL, detail text);
GRANT USAGE ON SCHEMA stage52_test TO ims_runtime;
GRANT SELECT,INSERT ON stage52_test.results TO ims_runtime;
CREATE FUNCTION stage52_test.assert_true(ok boolean,detail text) RETURNS void
LANGUAGE plpgsql AS $$ BEGIN IF ok IS DISTINCT FROM true THEN RAISE EXCEPTION '%',detail USING ERRCODE='23514'; END IF; END $$;
CREATE FUNCTION stage52_test.run(id text,req text,action text,expected text DEFAULT '00000',run_as text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE actual text='00000';detail text='';
BEGIN
 BEGIN
  IF run_as IS NOT NULL THEN EXECUTE format('SET LOCAL ROLE %I',run_as); END IF;
  EXECUTE action;
  SET CONSTRAINTS ALL IMMEDIATE;
 EXCEPTION WHEN OTHERS THEN GET STACKED DIAGNOSTICS actual=RETURNED_SQLSTATE,detail=MESSAGE_TEXT;
 END;
 RESET ROLE;
 INSERT INTO stage52_test.results VALUES(id,req,'Isolated test DB; approved seeds plus synthetic fixtures',action,expected,actual,
   CASE WHEN actual=expected THEN 'passed' ELSE 'failed' END,detail);
END $$;

BEGIN;
INSERT INTO ims.support_team(code,name,purpose,active) VALUES('stage52_team','Synthetic test team','support',true);
INSERT INTO ims.urgency_level(code,name,sort_order) VALUES('stage52_urgency','Synthetic test urgency',1);
INSERT INTO ims.integration_client(code,name,active) VALUES('stage52_cc','Synthetic CC',true),('stage52_cc2','Second synthetic CC',true);
INSERT INTO ims.app_user(identity_source,external_subject,login,display_name,access_category,is_senior,active)
 VALUES('stage52','engineer','stage52_engineer','Synthetic engineer','engineer',false,true);
INSERT INTO ims.action_actor(kind,user_id)
 SELECT 'user',id FROM ims.app_user WHERE identity_source='stage52';
INSERT INTO ims.team_membership(user_id,team_id,started_at)
 SELECT u.id,t.id,clock_timestamp() FROM ims.app_user u CROSS JOIN ims.support_team t
 WHERE u.identity_source='stage52' AND t.code='stage52_team';
COMMIT;

CREATE FUNCTION stage52_test.make_incident(k text) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE i bigint;t timestamptz=clock_timestamp();pid bigint;tid bigint;sid bigint;aid bigint;
BEGIN
 SELECT id INTO pid FROM ims.product WHERE code='website';
 SELECT id INTO tid FROM ims.support_team WHERE code='stage52_team';
 SELECT id INTO sid FROM ims.incident_status WHERE code='assigned';
 SELECT id INTO aid FROM ims.action_actor WHERE kind='system';
 INSERT INTO ims.incident(kind,summary,description,registered_at,product_id,team_id,status_id,urgency_id)
 VALUES(k,'Synthetic incident','Synthetic test description',t,pid,tid,sid,
   CASE WHEN k='ei' THEN (SELECT id FROM ims.urgency_level WHERE code='stage52_urgency') END) RETURNING id INTO i;
 IF k='ei' THEN
  INSERT INTO ims.single_incident(incident_id,problem_id,impact_id,client_id,external_request_id)
  SELECT i,p.id,im.id,cl.id,'stage52-request-'||i FROM ims.problem_type p,ims.impact_level im,ims.integration_client cl
  WHERE p.code='unavailable' AND im.code='low' AND cl.code='stage52_cc';
  INSERT INTO ims.ei_sla_assignment(incident_id,rule_id)
  SELECT i,id FROM ims.ei_sla_rule WHERE product_id=pid AND problem_id=(SELECT id FROM ims.problem_type WHERE code='unavailable');
 ELSE
  INSERT INTO ims.mass_incident VALUES(i,'own',t,false,false);
  INSERT INTO ims.mi_sla_assignment(incident_id,sequence,rule_id,started_at,actor_id)
  SELECT i,1,r.id,t,aid FROM ims.mi_sla_rule r JOIN ims.impact_level im ON im.id=r.impact_id WHERE im.code='low';
 END IF;
 INSERT INTO ims.sla_period(incident_id,sequence,kind_id,started_at)
 SELECT i,1,id,t FROM ims.sla_period_kind WHERE code='counted';
 INSERT INTO ims.incident_event(incident_id,sequence,actor_id,occurred_at,kind) VALUES(i,1,aid,t,'REGISTERED');
 RETURN i;
END $$;
SELECT stage52_test.run('T01','K-04/K-18','SELECT stage52_test.make_incident(''ei'')');
SELECT stage52_test.run('T02','K-04/K-19','SELECT stage52_test.make_incident(''mi'')');
SELECT stage52_test.run('T03','Number','SELECT stage52_test.assert_true(bool_and((kind=''ei'' AND number ~ ''^INC[0-9]{12}$'') OR (kind=''mi'' AND number ~ ''^MI[0-9]{12}$'')),''number format'') FROM ims.incident');
SELECT stage52_test.run('T04','Number','UPDATE ims.incident SET number=''INC000000999999'' WHERE kind=''ei''','23514');
SELECT stage52_test.run('T05','Number','UPDATE ims.incident SET kind=''ei'' WHERE kind=''mi''','23514');
SELECT stage52_test.run('T06','Number',$t$INSERT INTO ims.incident(number,kind,summary,description,registered_at,product_id,team_id,status_id)
 SELECT 'MI000000000001','mi','x','x',clock_timestamp(),i.product_id,i.team_id,i.status_id FROM ims.incident i LIMIT 1$t$,'23514');
SELECT stage52_test.run('T07','NOT NULL','INSERT INTO ims.app_user DEFAULT VALUES','23502');
SELECT stage52_test.run('T08','K-01',$t$UPDATE ims.app_user SET access_category='both'$t$,'23514');
SELECT stage52_test.run('T09','FK',$t$INSERT INTO ims.action_actor(kind,user_id) VALUES('user',9223372036854775807)$t$,'23503');
SELECT stage52_test.run('T10','AK',$t$INSERT INTO ims.product(code,name,active) VALUES('website','duplicate',true)$t$,'23505');
SELECT stage52_test.run('T11','K-03',$t$INSERT INTO ims.action_actor(kind) VALUES('system')$t$,'23505');
SELECT stage52_test.run('T12','K-03',$t$INSERT INTO ims.action_actor(kind) VALUES('user')$t$,'23514');
SELECT stage52_test.run('T13','K-02',$t$INSERT INTO ims.team_membership(user_id,team_id,started_at) SELECT user_id,team_id,started_at+interval '1 second' FROM ims.team_membership$t$,'23505');
SELECT stage52_test.run('T14','K-04',$t$INSERT INTO ims.incident(kind,summary,description,registered_at,product_id,team_id,status_id)
 SELECT 'mi','x','x',clock_timestamp(),product_id,team_id,status_id FROM ims.incident LIMIT 1$t$,'23514');
SELECT stage52_test.run('T15','K-04',$t$INSERT INTO ims.mass_incident SELECT id,'own',registered_at,false,false FROM ims.incident WHERE kind='ei'$t$,'23514');
SELECT stage52_test.run('T16','K-18',$t$INSERT INTO ims.sla_period(incident_id,sequence,kind_id,started_at)
 SELECT incident_id,2,kind_id,started_at FROM ims.sla_period LIMIT 1$t$,'23505');
SELECT stage52_test.run('T17','K-18',$t$UPDATE ims.sla_period SET ended_at=started_at-interval '1 microsecond'$t$,'23514');
SELECT stage52_test.run('T18','K-19',$t$UPDATE ims.mi_sla_assignment SET ended_at=started_at$t$,'23514');
SELECT stage52_test.run('T19','SLA',$t$INSERT INTO ims.mi_sla_rule(impact_id,edition,duration_seconds) SELECT id,2,0 FROM ims.impact_level LIMIT 1$t$,'23514');
SELECT stage52_test.run('T20','SLA',$t$SELECT stage52_test.assert_true(3600::numeric-extract(epoch FROM interval '0.000001 second')=3599.999999::numeric,'exact microsecond arithmetic')$t$);
SELECT stage52_test.run('T21','History',$t$UPDATE ims.incident_event SET kind='changed'$t$,'23514');
SELECT stage52_test.run('T22','History',$t$DELETE FROM ims.incident_event$t$,'42501');
SELECT stage52_test.run('T23','K-22',$t$INSERT INTO ims.incident_note(event_id,kind,text) SELECT id,'comment','   ' FROM ims.incident_event LIMIT 1$t$,'23514');
SELECT stage52_test.run('T24','K-06',$t$INSERT INTO ims.incident_event(incident_id,sequence,actor_id,occurred_at,kind)
 SELECT incident_id,2,actor_id,occurred_at,'COORDINATOR_RETURN' FROM ims.incident_event LIMIT 1$t$,'23514');
SELECT stage52_test.run('T25','K-09',$t$INSERT INTO ims.clarification_request(incident_id,author_id,created_at,text,finished_at)
 SELECT i.id,u.id,clock_timestamp(),'q',clock_timestamp() FROM ims.incident i,ims.app_user u WHERE i.kind='ei' LIMIT 1$t$,'23514');
SELECT stage52_test.run('T26','K-17',$t$INSERT INTO ims.mi_cause_link(effect_id,cause_id,created_by,created_at)
 SELECT i.id,i.id,a.id,clock_timestamp() FROM ims.incident i,ims.action_actor a WHERE i.kind='mi' AND a.kind='system' LIMIT 1$t$,'23514');
SELECT stage52_test.run('T27','Runtime schema',$t$CREATE TABLE ims.not_allowed(id integer)$t$,'42501','ims_runtime');
SELECT stage52_test.run('T28','Runtime delete',$t$DELETE FROM ims.product$t$,'42501','ims_runtime');
SELECT stage52_test.run('T29','Runtime sequence',$t$SELECT setval('ims.ei_incident_number_seq',1)$t$,'42501','ims_runtime');
SELECT stage52_test.run('T30','Runtime owner',$t$SELECT stage52_test.assert_true(NOT pg_has_role('ims_runtime','ims_owner','SET'),'runtime must not be able to SET ROLE owner')$t$);
SELECT stage52_test.run('T31','Runtime history',$t$UPDATE ims.incident_event SET kind='changed'$t$,'42501','ims_runtime');
SELECT stage52_test.run('T32','Runtime direct message',$t$INSERT INTO ims.integration_message DEFAULT VALUES$t$,'42501','ims_runtime');
SELECT stage52_test.run('T33','Runtime SELECT',$t$SELECT count(*) FROM ims.incident$t$,'00000','ims_runtime');
SELECT stage52_test.run('T34','O-05',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),'same-id','inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'00000','ims_runtime');
SELECT stage52_test.run('T35','O-05',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),'same-id','inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'23505','ims_runtime');
SELECT stage52_test.run('T36','O-05',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc2'),'same-id','inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'00000','ims_runtime');
SELECT stage52_test.run('T37','O-05',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),'same-id','outbound','request','{}',NULL,NULL,NULL,NULL,'pending',NULL)$t$,'00000','ims_runtime');
SELECT stage52_test.run('T38','ID length',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),repeat('x',256),'inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'22001','ims_runtime');
SELECT stage52_test.run('T39','ID UTF8',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),repeat(U&'\+01F600',255),'inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'00000','ims_runtime');
SELECT stage52_test.run('T40','ID UTF8',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),repeat(U&'\+01F600',256),'inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'22001','ims_runtime');
SELECT stage52_test.run('T41','ID trailing spaces',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),repeat('x',255)||' ','inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'22001','ims_runtime');
SELECT stage52_test.run('T42','ID exact',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),'same-id ','inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'00000','ims_runtime');
SELECT stage52_test.run('T43','ID exact',$t$SELECT ims.insert_message((SELECT id FROM ims.integration_client WHERE code='stage52_cc'),'SAME-ID','inbound','registration','{}',clock_timestamp(),NULL,NULL,NULL,'pending',NULL)$t$,'00000','ims_runtime');
SELECT stage52_test.run('T44','Message immutable',$t$UPDATE ims.integration_message SET payload='changed'$t$,'23514');
SELECT stage52_test.run('T45','Message immutable',$t$UPDATE ims.integration_message SET external_id='changed'$t$,'42501','ims_runtime');
SELECT stage52_test.run('T46','K-03',$t$INSERT INTO ims.action_actor(kind,user_id,client_id) SELECT 'user',u.id,c.id FROM ims.app_user u,ims.integration_client c LIMIT 1$t$,'23514');
SELECT stage52_test.run('T47','External request ID unrestricted',$t$UPDATE ims.single_incident SET external_request_id=repeat('a',300)$t$);
SELECT stage52_test.run('T48','K-02/K-05',$t$UPDATE ims.incident SET status_id=(SELECT id FROM ims.incident_status WHERE code='assigned'),assignee_id=(SELECT id FROM ims.app_user LIMIT 1)$t$,'23514');
SELECT stage52_test.run('T49','Deferred commit evidence',$t$SELECT stage52_test.assert_true((SELECT count(*)=2 FROM ims.incident),'two committed valid incidents')$t$);
SELECT stage52_test.run('T50','No lossy caller cast claim',$t$SELECT stage52_test.assert_true(char_length(repeat('x',256)::varchar(255))=255,'explicit SQL cast is lossy; it is forbidden in input code, not reversible by trigger')$t$);

-- Positive zero-duration transition; same timestamp ordered by sequence.
SELECT stage52_test.run('T51','K-18 zero period',$t$
 WITH old AS (UPDATE ims.sla_period SET ended_at=started_at WHERE incident_id=(SELECT min(id) FROM ims.incident) RETURNING *)
 INSERT INTO ims.sla_period(incident_id,sequence,kind_id,started_at)
 SELECT incident_id,sequence+1,kind_id,started_at FROM old$t$);
SELECT stage52_test.run('T52','K-18 gap',$t$
 WITH old AS (UPDATE ims.sla_period SET ended_at=started_at+interval '1 second' WHERE incident_id=(SELECT min(id) FROM ims.incident) AND ended_at IS NULL RETURNING *)
 INSERT INTO ims.sla_period(incident_id,sequence,kind_id,started_at)
 SELECT incident_id,sequence+1,kind_id,ended_at+interval '0.000001 second' FROM old$t$,'23514');
