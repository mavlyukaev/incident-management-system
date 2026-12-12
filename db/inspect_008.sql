\set ON_ERROR_STOP on
\pset format unaligned
\pset tuples_only on
\pset pager off
\o :internal_file
SELECT jsonb_pretty(jsonb_build_object(
 'version',obj_description('ims'::regnamespace,'pg_namespace'),
 'schema',(SELECT jsonb_build_array(pg_get_userbyid(nspowner),coalesce(nspacl,acldefault('n',nspowner)),has_schema_privilege('ims_runtime',oid,'USAGE,CREATE'))
    FROM pg_namespace WHERE nspname='ims_internal'),
 'relations',(SELECT jsonb_agg(jsonb_build_array(relname,relkind,relpersistence,pg_get_userbyid(relowner),CASE WHEN relkind='r' THEN coalesce(relacl,acldefault('r',relowner)) ELSE relacl END)
     ORDER BY relname) FROM pg_class WHERE relnamespace='ims_internal'::regnamespace),
 'columns',(SELECT jsonb_agg(jsonb_build_array(attname,format_type(atttypid,atttypmod),attnotnull,attacl,atthasdef))
     FROM pg_attribute WHERE attrelid='ims_internal.pending_check'::regclass AND attnum>0),
 'pk',(SELECT jsonb_agg(jsonb_build_array(conname,pg_get_constraintdef(oid),convalidated) ORDER BY conname)
     FROM pg_constraint WHERE connamespace='ims_internal'::regnamespace),
 'indexes',(SELECT jsonb_agg(jsonb_build_array(pg_get_indexdef(indexrelid),indisprimary,indisready,indisvalid))
     FROM pg_index WHERE indrelid='ims_internal.pending_check'::regclass),
 'runtime_access',has_table_privilege('ims_runtime','ims_internal.pending_check','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN'),
 'functions',(SELECT jsonb_agg(jsonb_build_array(n.nspname,proname,pg_get_userbyid(proowner),provolatile,prosecdef,
       proconfig,proacl,has_function_privilege('ims_runtime',p.oid,'EXECUTE'),pg_get_functiondef(p.oid),
       encode(sha256(convert_to(replace(prosrc,chr(13),''),'UTF8')),'hex')) ORDER BY n.nspname,proname)
     FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname IN ('ims','ims_internal')),
 'extra_triggers',(SELECT count(*) FROM pg_trigger WHERE tgrelid='ims_internal.pending_check'::regclass),
 'rows',(SELECT count(*) FROM ims_internal.pending_check),
 'defaults',(SELECT jsonb_agg(jsonb_build_array(defaclobjtype,defaclacl,defaclnamespace::regnamespace::text)
     ORDER BY defaclobjtype) FROM pg_default_acl WHERE defaclrole='ims_owner'::regrole)
));
\o
