\set ON_ERROR_STOP on
\encoding UTF8
\pset format unaligned
\pset tuples_only on
\pset pager off
\o :snapshot_file
SELECT jsonb_pretty(jsonb_build_object(
 'database',current_database(),
 'database_owner',(SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()),
 'encoding',current_setting('server_encoding'),'timezone',current_setting('TimeZone'),
 'schema_owner',(SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname='ims'),
 'tables',(SELECT jsonb_agg(jsonb_build_object('name',c.relname,'owner',pg_get_userbyid(c.relowner)) ORDER BY c.relname)
   FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='ims' AND c.relkind='r'),
 'columns',(SELECT jsonb_agg(jsonb_build_object('table',c.relname,'name',a.attname,'position',a.attnum,
   'type',format_type(a.atttypid,a.atttypmod),'not_null',a.attnotnull,'identity',a.attidentity,
   'default',pg_get_expr(d.adbin,d.adrelid),'collation',co.collname) ORDER BY c.relname,a.attnum)
   FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace
   LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
   LEFT JOIN pg_collation co ON co.oid=a.attcollation
   WHERE n.nspname='ims' AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped),
 'constraints',(SELECT jsonb_agg(jsonb_build_object('table',r.relname,'name',c.conname,'type',c.contype,
   'definition',pg_get_constraintdef(c.oid,true),'validated',c.convalidated,'deferrable',c.condeferrable,
   'deferred',c.condeferred,'delete',c.confdeltype,'update',c.confupdtype,
   'columns',(SELECT jsonb_agg(a.attname ORDER BY k.ord) FROM unnest(c.conkey) WITH ORDINALITY k(num,ord) JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.num),
   'target_table',tr.relname,'target_columns',(SELECT jsonb_agg(a.attname ORDER BY k.ord) FROM unnest(c.confkey) WITH ORDINALITY k(num,ord) JOIN pg_attribute a ON a.attrelid=c.confrelid AND a.attnum=k.num)) ORDER BY r.relname,c.conname)
   FROM pg_constraint c JOIN pg_class r ON r.oid=c.conrelid JOIN pg_namespace n ON n.oid=r.relnamespace
   LEFT JOIN pg_class tr ON tr.oid=c.confrelid WHERE n.nspname='ims'),
 'indexes',(SELECT jsonb_agg(jsonb_build_object('table',t.relname,'name',i.relname,'method',am.amname,
   'unique',ix.indisunique,'valid',ix.indisvalid,'ready',ix.indisready,'owner',pg_get_userbyid(i.relowner),
   'columns',(SELECT jsonb_agg(a.attname ORDER BY k.ord) FROM unnest(ix.indkey) WITH ORDINALITY k(num,ord) JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.num),
   'predicate',pg_get_expr(ix.indpred,ix.indrelid),'definition',pg_get_indexdef(i.oid)) ORDER BY i.relname)
   FROM pg_index ix JOIN pg_class i ON i.oid=ix.indexrelid JOIN pg_class t ON t.oid=ix.indrelid
   JOIN pg_namespace n ON n.oid=t.relnamespace JOIN pg_am am ON am.oid=i.relam WHERE n.nspname='ims'),
 'sequences',(SELECT jsonb_agg(jsonb_build_object('name',c.relname,'owner',pg_get_userbyid(c.relowner),
   'type',format_type(s.seqtypid,NULL),'start',s.seqstart,'increment',s.seqincrement,'min',s.seqmin,'max',s.seqmax,'cycle',s.seqcycle,
   'runtime_usage',has_sequence_privilege('ims_runtime',c.oid,'USAGE'),'runtime_select',has_sequence_privilege('ims_runtime',c.oid,'SELECT'),'runtime_update',has_sequence_privilege('ims_runtime',c.oid,'UPDATE')) ORDER BY c.relname)
   FROM pg_sequence s JOIN pg_class c ON c.oid=s.seqrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='ims'),
 'functions',(SELECT jsonb_agg(jsonb_build_object('name',p.proname,'arguments',pg_get_function_identity_arguments(p.oid),
   'owner',pg_get_userbyid(p.proowner),'security_definer',p.prosecdef,'settings',p.proconfig,
   'definition',pg_get_functiondef(p.oid),'acl',p.proacl::text) ORDER BY p.proname)
   FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='ims'),
 'triggers',(SELECT jsonb_agg(jsonb_build_object('table',c.relname,'name',t.tgname,'enabled',t.tgenabled,
   'deferrable',t.tgdeferrable,'deferred',t.tginitdeferred,'function',p.proname,'definition',pg_get_triggerdef(t.oid)) ORDER BY c.relname,t.tgname)
   FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace
   JOIN pg_proc p ON p.oid=t.tgfoid WHERE n.nspname='ims' AND NOT t.tgisinternal),
 'roles',(SELECT jsonb_agg(jsonb_build_object('name',rolname,'login',rolcanlogin,'superuser',rolsuper,
   'createdb',rolcreatedb,'createrole',rolcreaterole,'replication',rolreplication,'bypassrls',rolbypassrls,'settings',rolconfig) ORDER BY rolname)
   FROM pg_roles WHERE rolname IN ('ims_owner','ims_migrator','ims_runtime')),
 'memberships',(SELECT jsonb_agg(jsonb_build_object('role',pg_get_userbyid(roleid),'member',pg_get_userbyid(member),'admin',admin_option,'inherit',inherit_option,'set',set_option)) FROM pg_auth_members WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname='ims_owner')),
 'runtime_schema_create',has_schema_privilege('ims_runtime','ims','CREATE'),
 'runtime_table_privileges',(SELECT jsonb_agg(jsonb_build_object('table',c.relname,
   'select',has_table_privilege('ims_runtime',c.oid,'SELECT'),'insert',has_table_privilege('ims_runtime',c.oid,'INSERT'),
   'update',has_table_privilege('ims_runtime',c.oid,'UPDATE'),'delete',has_table_privilege('ims_runtime',c.oid,'DELETE'),
   'truncate',has_table_privilege('ims_runtime',c.oid,'TRUNCATE'),'trigger',has_table_privilege('ims_runtime',c.oid,'TRIGGER')) ORDER BY c.relname)
   FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='ims' AND c.relkind='r'),
 'default_acl',(SELECT jsonb_agg(jsonb_build_object('owner',pg_get_userbyid(defaclrole),'schema',n.nspname,'type',defaclobjtype,'acl',defaclacl::text)) FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace WHERE pg_get_userbyid(defaclrole)='ims_owner' AND (n.nspname='ims' OR d.defaclnamespace=0)),
 'row_counts',jsonb_build_object(
 'app_user',(SELECT count(*) FROM ims.app_user),
 'support_team',(SELECT count(*) FROM ims.support_team),
 'team_membership',(SELECT count(*) FROM ims.team_membership),
 'integration_client',(SELECT count(*) FROM ims.integration_client),
 'action_actor',(SELECT count(*) FROM ims.action_actor),
 'product',(SELECT count(*) FROM ims.product),
 'problem_type',(SELECT count(*) FROM ims.problem_type),
 'urgency_level',(SELECT count(*) FROM ims.urgency_level),
 'impact_level',(SELECT count(*) FROM ims.impact_level),
 'incident_status',(SELECT count(*) FROM ims.incident_status),
 'completion_substatus',(SELECT count(*) FROM ims.completion_substatus),
 'completion_reason',(SELECT count(*) FROM ims.completion_reason),
 'allowed_completion_result',(SELECT count(*) FROM ims.allowed_completion_result),
 'sla_period_kind',(SELECT count(*) FROM ims.sla_period_kind),
 'ei_sla_rule',(SELECT count(*) FROM ims.ei_sla_rule),
 'mi_sla_rule',(SELECT count(*) FROM ims.mi_sla_rule),
 'incident',(SELECT count(*) FROM ims.incident),
 'single_incident',(SELECT count(*) FROM ims.single_incident),
 'mass_incident',(SELECT count(*) FROM ims.mass_incident),
 'ei_sla_assignment',(SELECT count(*) FROM ims.ei_sla_assignment),
 'mi_sla_assignment',(SELECT count(*) FROM ims.mi_sla_assignment),
 'ei_mass_link',(SELECT count(*) FROM ims.ei_mass_link),
 'mi_cause_link',(SELECT count(*) FROM ims.mi_cause_link),
 'ei_duplicate_link',(SELECT count(*) FROM ims.ei_duplicate_link),
 'mi_duplicate_link',(SELECT count(*) FROM ims.mi_duplicate_link),
 'clarification_request',(SELECT count(*) FROM ims.clarification_request),
 'incident_completion',(SELECT count(*) FROM ims.incident_completion),
 'completion_basis',(SELECT count(*) FROM ims.completion_basis),
 'incident_reopen',(SELECT count(*) FROM ims.incident_reopen),
 'sla_period',(SELECT count(*) FROM ims.sla_period),
 'sla_period_basis',(SELECT count(*) FROM ims.sla_period_basis),
 'integration_message',(SELECT count(*) FROM ims.integration_message),
 'delivery_attempt',(SELECT count(*) FROM ims.delivery_attempt),
 'incident_note',(SELECT count(*) FROM ims.incident_note),
 'incident_event',(SELECT count(*) FROM ims.incident_event),
 'incident_attribute_change',(SELECT count(*) FROM ims.incident_attribute_change),
 'cause_result_delivery',(SELECT count(*) FROM ims.cause_result_delivery),
 'admin_event',(SELECT count(*) FROM ims.admin_event),
 'admin_attribute_change',(SELECT count(*) FROM ims.admin_attribute_change)),
 'schema_acl',(SELECT nspacl::text FROM pg_namespace WHERE nspname='ims'),
 'data',ims_data.value
)) FROM (
 SELECT jsonb_object_agg(name,rows) value FROM (
 -- Only startup reference data, not incident payloads or user profiles.
 SELECT 'incident_status' name,coalesce(jsonb_agg(to_jsonb(t)),'[]') rows FROM ims.incident_status t UNION ALL
 SELECT 'completion_substatus',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.completion_substatus t UNION ALL
 SELECT 'completion_reason',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.completion_reason t UNION ALL
 SELECT 'allowed_completion_result',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.allowed_completion_result t UNION ALL
 SELECT 'sla_period_kind',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.sla_period_kind t UNION ALL
 SELECT 'impact_level',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.impact_level t UNION ALL
 SELECT 'product',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.product t UNION ALL
 SELECT 'problem_type',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.problem_type t UNION ALL
 SELECT 'ei_sla_rule',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.ei_sla_rule t UNION ALL
 SELECT 'mi_sla_rule',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.mi_sla_rule t UNION ALL
 SELECT 'support_team',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.support_team t UNION ALL
 SELECT 'action_actor',coalesce(jsonb_agg(to_jsonb(t)),'[]') FROM ims.action_actor t
 ) startup
) ims_data;
\o
\pset tuples_only off
\pset format aligned
