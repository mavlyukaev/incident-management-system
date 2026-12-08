-- 001: tables and independent incident-number sequences. No IF NOT EXISTS.

CREATE SCHEMA ims AUTHORIZATION ims_owner;

CREATE SEQUENCE ims.ei_incident_number_seq AS bigint INCREMENT BY 1 MINVALUE 1 MAXVALUE 999999999999 START WITH 1 NO CYCLE;

CREATE SEQUENCE ims.mi_incident_number_seq AS bigint INCREMENT BY 1 MINVALUE 1 MAXVALUE 999999999999 START WITH 1 NO CYCLE;

CREATE TABLE ims.app_user (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  identity_source text COLLATE "C" NOT NULL,
  external_subject text COLLATE "C" NOT NULL,
  login text COLLATE "C" NOT NULL,
  display_name text NOT NULL,
  access_category text COLLATE "C" NOT NULL,
  is_senior boolean NOT NULL,
  active boolean NOT NULL
);

CREATE TABLE ims.support_team (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  purpose text COLLATE "C" NOT NULL,
  active boolean NOT NULL
);

CREATE TABLE ims.team_membership (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  user_id bigint NOT NULL,
  team_id bigint NOT NULL,
  started_at timestamptz(6) NOT NULL,
  ended_at timestamptz(6)
);

CREATE TABLE ims.integration_client (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  active boolean NOT NULL,
  credential_reference text
);

CREATE TABLE ims.action_actor (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  kind text COLLATE "C" NOT NULL,
  user_id bigint,
  client_id bigint
);

CREATE TABLE ims.product (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  active boolean NOT NULL
);

CREATE TABLE ims.problem_type (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  active boolean NOT NULL
);

CREATE TABLE ims.urgency_level (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  sort_order integer NOT NULL
);

CREATE TABLE ims.impact_level (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  sort_order integer NOT NULL
);

CREATE TABLE ims.incident_status (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL
);

CREATE TABLE ims.completion_substatus (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  available_for_new boolean NOT NULL
);

CREATE TABLE ims.completion_reason (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  mode text COLLATE "C" NOT NULL
);

CREATE TABLE ims.allowed_completion_result (
  incident_kind text COLLATE "C" NOT NULL,
  reason_id bigint NOT NULL,
  substatus_id bigint NOT NULL
);

CREATE TABLE ims.sla_period_kind (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  code text COLLATE "C" NOT NULL,
  name text NOT NULL,
  counted boolean NOT NULL
);

CREATE TABLE ims.ei_sla_rule (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  product_id bigint NOT NULL,
  problem_id bigint NOT NULL,
  edition integer NOT NULL,
  duration_seconds bigint NOT NULL
);

CREATE TABLE ims.mi_sla_rule (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  impact_id bigint NOT NULL,
  edition integer NOT NULL,
  duration_seconds bigint NOT NULL
);

CREATE TABLE ims.incident (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  number text COLLATE "C" NOT NULL,
  kind text COLLATE "C" NOT NULL,
  summary text,
  description text NOT NULL,
  registered_at timestamptz(6) NOT NULL,
  product_id bigint NOT NULL,
  team_id bigint NOT NULL,
  assignee_id bigint,
  status_id bigint NOT NULL,
  urgency_id bigint
);

CREATE TABLE ims.single_incident (
  incident_id bigint NOT NULL,
  problem_id bigint NOT NULL,
  impact_id bigint NOT NULL,
  client_id bigint NOT NULL,
  external_request_id text COLLATE "C" NOT NULL,
  operation_context text
);

CREATE TABLE ims.mass_incident (
  incident_id bigint NOT NULL,
  product_ownership text COLLATE "C" NOT NULL,
  started_at timestamptz(6) NOT NULL,
  affects_consumers boolean NOT NULL,
  affects_sales boolean NOT NULL
);

CREATE TABLE ims.ei_sla_assignment (
  incident_id bigint NOT NULL,
  rule_id bigint NOT NULL
);

CREATE TABLE ims.mi_sla_assignment (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  incident_id bigint NOT NULL,
  sequence integer NOT NULL,
  rule_id bigint NOT NULL,
  started_at timestamptz(6) NOT NULL,
  ended_at timestamptz(6),
  actor_id bigint NOT NULL
);

CREATE TABLE ims.ei_mass_link (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  ei_id bigint NOT NULL,
  mi_id bigint NOT NULL,
  created_by bigint NOT NULL,
  created_at timestamptz(6) NOT NULL,
  ended_at timestamptz(6)
);

CREATE TABLE ims.mi_cause_link (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  effect_id bigint NOT NULL,
  cause_id bigint NOT NULL,
  created_by bigint NOT NULL,
  created_at timestamptz(6) NOT NULL,
  ended_at timestamptz(6)
);

CREATE TABLE ims.ei_duplicate_link (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  duplicate_id bigint NOT NULL,
  master_id bigint NOT NULL,
  created_by bigint NOT NULL,
  created_at timestamptz(6) NOT NULL,
  ended_at timestamptz(6)
);

CREATE TABLE ims.mi_duplicate_link (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  duplicate_id bigint NOT NULL,
  master_id bigint NOT NULL,
  created_by bigint NOT NULL,
  created_at timestamptz(6) NOT NULL,
  ended_at timestamptz(6)
);

CREATE TABLE ims.clarification_request (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  incident_id bigint NOT NULL,
  author_id bigint NOT NULL,
  created_at timestamptz(6) NOT NULL,
  text text NOT NULL,
  confirmed_at timestamptz(6),
  finished_at timestamptz(6),
  finish_reason text COLLATE "C"
);

CREATE TABLE ims.incident_completion (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  incident_id bigint NOT NULL,
  ordinal integer NOT NULL,
  substatus_id bigint NOT NULL,
  reason_id bigint NOT NULL,
  actor_id bigint NOT NULL,
  completed_at timestamptz(6) NOT NULL,
  solution text NOT NULL
);

CREATE TABLE ims.completion_basis (
  completion_id bigint NOT NULL,
  request_id bigint,
  ei_mass_id bigint,
  ei_duplicate_id bigint,
  mi_duplicate_id bigint,
  source_completion_id bigint
);

CREATE TABLE ims.incident_reopen (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  completion_id bigint NOT NULL,
  actor_id bigint NOT NULL,
  reopened_at timestamptz(6) NOT NULL,
  mode text COLLATE "C" NOT NULL,
  message_id bigint,
  cause_link_id bigint,
  comment text
);

CREATE TABLE ims.sla_period (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  incident_id bigint NOT NULL,
  sequence integer NOT NULL,
  kind_id bigint NOT NULL,
  started_at timestamptz(6) NOT NULL,
  ended_at timestamptz(6)
);

CREATE TABLE ims.sla_period_basis (
  period_id bigint NOT NULL,
  request_id bigint,
  mi_duplicate_id bigint,
  completion_id bigint
);

CREATE TABLE ims.integration_message (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  client_id bigint NOT NULL,
  external_id varchar(255) COLLATE "C" NOT NULL,
  direction text COLLATE "C" NOT NULL,
  kind text COLLATE "C" NOT NULL,
  payload text NOT NULL,
  accepted_at timestamptz(6),
  registered_ei_id bigint,
  request_id bigint,
  completion_id bigint,
  processing_state text NOT NULL,
  saved_response jsonb
);

CREATE TABLE ims.delivery_attempt (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  message_id bigint NOT NULL,
  ordinal integer NOT NULL,
  started_at timestamptz(6) NOT NULL,
  finished_at timestamptz(6),
  outcome text COLLATE "C" NOT NULL,
  confirmation text,
  error text
);

CREATE TABLE ims.incident_note (
  event_id bigint NOT NULL,
  kind text COLLATE "C" NOT NULL,
  text text NOT NULL,
  message_id bigint
);

CREATE TABLE ims.incident_event (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  incident_id bigint NOT NULL,
  sequence integer NOT NULL,
  actor_id bigint NOT NULL,
  occurred_at timestamptz(6) NOT NULL,
  kind text NOT NULL,
  completion_id bigint,
  reopen_id bigint,
  request_id bigint,
  ei_mass_id bigint,
  cause_id bigint,
  ei_duplicate_id bigint,
  mi_duplicate_id bigint
);

CREATE TABLE ims.incident_attribute_change (
  event_id bigint NOT NULL,
  attribute_path text COLLATE "C" NOT NULL,
  old_value jsonb,
  new_value jsonb
);

CREATE TABLE ims.cause_result_delivery (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  cause_link_id bigint NOT NULL,
  completion_id bigint NOT NULL,
  event_id bigint NOT NULL
);

CREATE TABLE ims.admin_event (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  actor_id bigint NOT NULL,
  occurred_at timestamptz(6) NOT NULL,
  action text NOT NULL,
  target_user_id bigint,
  target_team_id bigint,
  target_membership_id bigint,
  target_product_id bigint,
  target_problem_id bigint,
  target_urgency_id bigint,
  target_impact_id bigint,
  target_ei_rule_id bigint,
  target_mi_rule_id bigint
);

CREATE TABLE ims.admin_attribute_change (
  event_id bigint NOT NULL,
  attribute_path text COLLATE "C" NOT NULL,
  old_value jsonb,
  new_value jsonb
);
