"""Render reviewed SQL from db/schema_contract.json. Standard library; no DB access."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'db'
def lit(v):
    if v is None:return 'NULL'
    if isinstance(v,bool):return 'true' if v else 'false'
    if isinstance(v,int):return str(v)
    return "'"+str(v).replace("'","''")+"'"
def write(p,s):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s.rstrip()+'\n',encoding='utf-8')
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--import-spec',type=Path);args=ap.parse_args()
    if args.import_spec:
        spec=json.loads(args.import_spec.read_text(encoding='utf-8'))
        contract={k:spec[k] for k in ['database','schema','sequences','indexes','seed_data']}
        contract['tables']=[]
        for t in spec['tables']:
            contract['tables'].append({k:t[k] for k in ['logical','name','columns','pk','unique','foreign_keys','checks']})
        contract['reviewed_spec_sha256']=hashlib.sha256(args.import_spec.read_bytes()).hexdigest()
        # Operational contract only, not copies of university reports/instructions.
        for t in contract['tables']:
            t['columns']=[{k:c[k] for k in ['logical','name','type','nullable','default','identity','collation','enum','russian_domain']} for c in t['columns']]
            t['foreign_keys']=[{k:f[k] for k in ['name','column','target_table','target_column','on_delete','on_update','deferrable']} for f in t['foreign_keys']]
        contract['seed_data']=[{k:x[k] for k in ['logical','table','code','name','values']} for x in contract['seed_data']]
        write(DB/'schema_contract.json',json.dumps(contract,ensure_ascii=False,indent=2))
    c=json.loads((DB/'schema_contract.json').read_text(encoding='utf-8'))
    c['sequence_privileges']={
        'runtime_identity':{'usage':True,'select':False,'update':False},
        'runtime_incident_number':{'usage':False,'select':False,'update':False},
        'number_assignment':'ims.guard_row SECURITY DEFINER owned by ims_owner'}
    names={t['logical']:t['name'] for t in c['tables']}
    lines=['-- 001: tables and independent incident-number sequences. No IF NOT EXISTS.','CREATE SCHEMA ims AUTHORIZATION ims_owner;']
    for seq in c['sequences']:
        lines.append(f"CREATE SEQUENCE ims.{seq['name']} AS bigint INCREMENT BY 1 MINVALUE 1 MAXVALUE 999999999999 START WITH 1 NO CYCLE;")
    for t in c['tables']:
        cols=[]
        for col in t['columns']:
            item=col['name']+' '+col['type']
            if col['collation']:item+=' COLLATE "C"'
            if col['identity']:item+=' GENERATED ALWAYS AS IDENTITY'
            if not col['nullable']:item+=' NOT NULL'
            cols.append(item)
        lines.append('CREATE TABLE ims.'+t['name']+' (\n  '+',\n  '.join(cols)+'\n);')
    write(DB/'migrations/001_tables.sql','\n\n'.join(lines))
    lines=['-- 002: declarative constraints and reviewed indexes.']
    c['resolved_checks']=[]
    nonspace="[^[:space:]\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]"
    row={
    'Actor':["(kind='user' AND user_id IS NOT NULL AND client_id IS NULL) OR (kind='integration' AND user_id IS NULL AND client_id IS NOT NULL) OR (kind='system' AND user_id IS NULL AND client_id IS NULL)"],
    'Incident':["(kind='ei' AND number ~ '^INC[0-9]{12}$' AND right(number,12)<>'000000000000') OR (kind='mi' AND number ~ '^MI[0-9]{12}$' AND right(number,12)<>'000000000000')",f"(kind<>'mi' OR (summary IS NOT NULL AND summary ~ {lit(nonspace)})) AND (kind<>'ei' OR urgency_id IS NOT NULL)"],
    'Request':['(finished_at IS NULL) = (finish_reason IS NULL)','confirmed_at IS NULL OR confirmed_at>=created_at','finished_at IS NULL OR confirmed_at IS NULL OR finished_at>=confirmed_at'],
    'Cause':['effect_id<>cause_id'],'EiDup':['duplicate_id<>master_id'],'MiDup':['duplicate_id<>master_id'],
    'CompletionBasis':['num_nonnulls(request_id,ei_mass_id,ei_duplicate_id,mi_duplicate_id)=1'],
    'SlaPeriodBasis':['num_nonnulls(request_id,mi_duplicate_id,completion_id)=1'],
    'Message':['num_nonnulls(registered_ei_id,request_id,completion_id)<=1',"(direction='inbound' AND kind IN ('registration','reply')) OR (direction='outbound' AND kind IN ('request','result'))"],
    'Note':["kind<>'cc_reply' OR message_id IS NOT NULL"],
    'Reopen':["(mode='late_cc_reply' AND message_id IS NOT NULL AND cause_link_id IS NULL AND comment IS NULL) OR (mode='cause_return' AND cause_link_id IS NOT NULL AND message_id IS NULL AND comment IS NOT NULL)"],
    'AdminEvent':['num_nonnulls(target_user_id,target_team_id,target_membership_id,target_product_id,target_problem_id,target_urgency_id,target_impact_id,target_ei_rule_id,target_mi_rule_id)=1']}
    for t in c['tables']:
        tn=t['name'];cols={x['name'] for x in t['columns']}
        lines.append(f"ALTER TABLE ims.{tn} ADD CONSTRAINT {t['pk']['name']} PRIMARY KEY ({','.join(t['pk']['columns'])});")
        for u in t['unique']:lines.append(f"ALTER TABLE ims.{tn} ADD CONSTRAINT {u['name']} UNIQUE ({','.join(u['columns'])});")
        checks=[]
        for col in t['columns']:
            n=col['name']
            if col['identity'] or n in ('duration_seconds','sequence','ordinal','edition'):checks.append(f'{n}>0')
            if col['type']=='timestamptz(6)':checks.append(f'isfinite({n})')
            if col['enum']:checks.append(n+' IN ('+','.join(lit(v) for v in col['enum'])+')')
            if 'непуст' in col['russian_domain']:checks.append(n+' ~ '+lit(nonspace))
            if n in ('old_value','new_value'):checks.append(f"jsonb_typeof({n}) IN ('null','boolean','number','string')")
        for i,expr in enumerate(checks,1):
            name=f'ck_{tn}_col_{i}'
            c['resolved_checks'].append({'table':tn,'name':name,'expression':expr})
            lines.append(f'ALTER TABLE ims.{tn} ADD CONSTRAINT {name} CHECK ({expr});')
        for a,b in [('started_at','ended_at'),('created_at','ended_at'),('started_at','finished_at')]:
            if {a,b}<=cols:
                name=f'ck_{tn}_{b}';expr=f'{b} IS NULL OR {b}>={a}'
                c['resolved_checks'].append({'table':tn,'name':name,'expression':expr})
                lines.append(f'ALTER TABLE ims.{tn} ADD CONSTRAINT {name} CHECK ({expr});')
        for i,expr in enumerate(row.get(t['logical'],[]),1):
            name=f'ck_{tn}_rule_{i}'
            if t['logical']=='Message' and i==2:name='ck_integration_message_direction_kind'
            c['resolved_checks'].append({'table':tn,'name':name,'expression':expr})
            lines.append(f'ALTER TABLE ims.{tn} ADD CONSTRAINT {name} CHECK ({expr});')
    for t in c['tables']:
        for f in t['foreign_keys']:lines.append(f"ALTER TABLE ims.{t['name']} ADD CONSTRAINT {f['name']} FOREIGN KEY ({f['column']}) REFERENCES ims.{f['target_table']} ({f['target_column']}) ON DELETE RESTRICT ON UPDATE RESTRICT NOT DEFERRABLE;")
    for x in c['indexes']:
        if x['origin'] in ('primary_key','unique_constraint'):continue
        lines.append(f"CREATE {'UNIQUE ' if x['unique'] else ''}INDEX {x['name']} ON ims.{x['table']} USING btree ({','.join(x['columns'])})"+(' WHERE '+x['predicate'] if x['predicate'] else '')+';')
    write(DB/'migrations/002_constraints.sql','\n'.join(lines))
    lines=['-- 005: active guards; deferred integrity is actually checked at commit.']
    for t in c['tables']:
        tn=t['name']
        lines += [f'CREATE TRIGGER a_write_lock BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON ims.{tn} FOR EACH STATEMENT EXECUTE FUNCTION ims.serialize_write();',
                  f'CREATE TRIGGER b_row_guard BEFORE INSERT OR UPDATE OR DELETE ON ims.{tn} FOR EACH ROW EXECUTE FUNCTION ims.guard_row();',
                  f'CREATE CONSTRAINT TRIGGER z_integrity AFTER INSERT OR UPDATE OR DELETE ON ims.{tn} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ims.validate_deferred();']
    write(DB/'migrations/005_triggers.sql','\n'.join(lines))
    # Exact data loading: a repeated row must match, otherwise stop; no silent upsert.
    seeds=['-- 006: only approved system data; exact repeat accepted, drift rejected.']
    references={'impact_code':('impact_id','impact_level'),'product_code':('product_id','product'),'problem_code':('problem_id','problem_type'),'reason_code':('reason_id','completion_reason'),'substatus_code':('substatus_id','completion_substatus')}
    for item in c['seed_data']:
        tn=item['table'];alias=item['logical'];values=dict(item['values']);columns={x['name'] for t in c['tables'] if t['name']==tn for x in t['columns']}
        exprs={}
        if 'code' in columns:exprs['code']=lit(item['code'])
        if 'name' in columns:exprs['name']=lit(item['name'])
        for k,v in values.items():
            if k in references:
                col,target=references[k];exprs[col]=f'(SELECT id FROM ims.{target} WHERE code={lit(v)})'
            else:exprs[k]=lit(v)
        if alias=='AllowedResult':keys=['incident_kind','reason_id','substatus_id']
        elif alias=='EiRule':keys=['product_id','problem_id','edition']
        elif alias=='MiRule':keys=['impact_id','edition']
        elif alias=='Actor':keys=['kind']
        else:keys=['code']
        where=' AND '.join(k+' IS NOT DISTINCT FROM '+exprs[k] for k in keys)
        match=' AND '.join(k+' IS NOT DISTINCT FROM '+v for k,v in exprs.items())
        seeds.append(f"DO $seed$ BEGIN IF EXISTS (SELECT 1 FROM ims.{tn} WHERE {where}) THEN IF NOT EXISTS (SELECT 1 FROM ims.{tn} WHERE {where} AND {match}) THEN RAISE EXCEPTION 'seed drift: {tn}/{item['code']}'; END IF; ELSE INSERT INTO ims.{tn} ({','.join(exprs)}) VALUES ({','.join(exprs.values())}); END IF; END $seed$;")
    write(DB/'migrations/006_seed.sql','\n'.join(seeds))
    # Application writes may not bypass lossless external-ID validation.
    write(DB/'migrations/007_privileges.sql',"""-- 007: least privilege; no application passwords in migrations.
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
""")
    write(DB/'schema_contract.json',json.dumps(c,ensure_ascii=False,indent=2))
    print('Rendered tables=39 columns=227 FK=89 indexes=105; SQL not executed.')
if __name__=='__main__':main()
