"""Compare a pg_catalog JSON snapshot with the reviewed schema contract; no DB access."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def expression(value):
    """Normalize deparser formatting, preserving literals and Boolean precedence.

    Handles only the expressions in this contract. Unknown differences fail closed;
    this is not a general SQL equivalence prover.
    """
    if value is None:
        return None
    literals = []
    def save(m):
        literals.append(m[0])
        return f"LITERAL{len(literals)-1}"
    text = re.sub(r"'(?:''|[^'])*'", save, value)
    text = re.sub(r"::(?:text|bigint|integer|numeric|character varying)(?:\[\])?", "", text)
    text = re.sub(r"\bCHECK\s*", "", text, flags=re.I)
    text = re.sub(r'"([a-z_][a-z0-9_]*)"', r'\1', text)
    text = re.sub(r"=\s*ANY\s*\(ARRAY\[([^]]*)\]\)", r"IN (\1)", text, flags=re.I)
    tokens = re.findall(r"LITERAL\d+|[a-zA-Z_][\w.]*|\d+(?:\.\d+)?|<>|!=|>=|<=|\S", text)
    tokens = [literals[int(t[7:])] if t.startswith('LITERAL') else t.lower() for t in tokens]
    def tree(ts):
        while ts and ts[0] == '(' and ts[-1] == ')':
            depth = 0
            closes = []
            for i, t in enumerate(ts):
                depth += (t == '(') - (t == ')')
                if depth == 0:
                    closes.append(i)
            if closes != [len(ts)-1]:
                break
            ts = ts[1:-1]
        for op in ('or', 'and'):
            depth, start, parts = 0, 0, []
            for i, t in enumerate(ts):
                depth += (t == '(') - (t == ')')
                if t == op and depth == 0:
                    parts.append(tree(ts[start:i])); start = i + 1
            if parts:
                return (op, *parts, tree(ts[start:]))
        return tuple(ts)
    return tree(tokens)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--contract', type=Path, default=ROOT/'db/schema_contract.json')
    parser.add_argument('--spec', type=Path, help='Also verify provenance against the approved physical-model.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    contract = json.loads(args.contract.read_text(encoding='utf-8-sig'))
    actual = json.loads(args.snapshot.read_text(encoding='utf-8-sig'))
    errors = []
    checks = 0
    def check(ok, label):
        nonlocal checks
        checks += 1
        if not ok:
            errors.append(label)
    if args.spec:
        check(hashlib.sha256(args.spec.read_bytes()).hexdigest() == contract['reviewed_spec_sha256'], 'Reviewed specification SHA256')
    check(actual['database'] in (contract['database'], 'ims_stage52_verify'), 'Database name')
    for k, v in [('encoding','UTF8'),('timezone','UTC'),('database_owner','ims_owner'),('schema_owner','ims_owner')]:
        check(actual[k] == v, k)
    tables = {t['name']:t for t in contract['tables']}
    check({t['name'] for t in actual['tables']} == set(tables), 'Exact table set')
    check(all(t['owner']=='ims_owner' for t in actual['tables']), 'Table owners')
    columns = {(c['table'],c['name']):c for c in actual['columns']}
    check(set(columns) == {(t['name'],c['name']) for t in tables.values() for c in t['columns']}, 'Exact column set')
    for tn, table in tables.items():
        for position, col in enumerate(table['columns'], 1):
            ac = columns.get((tn,col['name']), {})
            typ = col['type'].replace('varchar(', 'character varying(').replace('timestamptz(', 'timestamp(')
            if 'timestamptz' in col['type']:
                typ += ' with time zone'
            expected = {'position':position,'type':typ,'not_null':not col['nullable'],
                        'identity':'a' if col['identity'] else '', 'default':None if col['identity'] else col['default'],
                        'collation':col['collation']}
            if col['collation'] is None and (typ == 'text' or typ.startswith('character varying')):
                expected['collation'] = 'default'
            for key, value in expected.items():
                check(ac.get(key)==value, f'Column {tn}.{col["name"]}: {key}: {ac.get(key)!r} != {value!r}')
    constraints = {(c['table'],c['name']):c for c in actual['constraints'] if c['type'] not in ('n','t')}
    expected_names = set()
    for tn, table in tables.items():
        for kind, entries in [('p',[table['pk']]),('u',table['unique']),('f',table['foreign_keys'])]:
            for item in entries:
                key = (tn,item['name']); expected_names.add(key)
                ac = constraints.get(key,{})
                wanted = [item['column']] if kind=='f' else item['columns']
                check(ac.get('type')==kind and ac.get('columns')==wanted, f'Constraint {key}: type/columns')
                check(ac.get('validated') is True and ac.get('deferrable') is False and ac.get('deferred') is False, f'Constraint {key}: state')
                if kind=='f':
                    check(ac.get('target_table')==item['target_table'] and ac.get('target_columns')==[item['target_column']] and ac.get('delete')=='r' and ac.get('update')=='r',f'FK {key}: target/actions')
    for item in contract['resolved_checks']:
        key = (item['table'],item['name']); expected_names.add(key)
        ac = constraints.get(key,{})
        check(ac.get('type')=='c' and ac.get('validated') is True and not ac.get('deferrable'), f'CHECK {key}: state')
        check(expression(ac.get('definition'))==expression(item['expression']), f'CHECK {key}: expression: {ac.get("definition")} != {item["expression"]}')
    check(set(constraints)==expected_names, 'Exact PK/UQ/FK/CHECK set')
    indexes = {i['name']:i for i in actual['indexes']}
    check(set(indexes)=={i['name'] for i in contract['indexes']}, 'Exact index set')
    for item in contract['indexes']:
        ac = indexes.get(item['name'],{})
        for k in ('table','columns','method','unique'):
            check(ac.get(k)==item[k],f'Index {item["name"]}: {k}')
        check(ac.get('valid') is True and ac.get('ready') is True and ac.get('owner')=='ims_owner',f'Index {item["name"]}: state/owner')
        check(expression(ac.get('predicate'))==expression(item['predicate']),f'Index {item["name"]}: predicate')
    seqs = {s['name']:s for s in actual['sequences']}
    expected_seq = {s['name'] for s in contract['sequences']} | {f'{t["name"]}_{c["name"]}_seq' for t in tables.values() for c in t['columns'] if c['identity']}
    check(set(seqs)==expected_seq,'Exact identity and number sequence set')
    for seq in contract['sequences']:
        ac = seqs.get(seq['name'],{})
        for k in ('type','start','increment','min','max','cycle'):
            check(ac.get(k)==seq[k], f'Sequence {seq["name"]}: {k}')
    number_names = {s['name'] for s in contract['sequences']}
    for name, s in seqs.items():
        policy = contract['sequence_privileges']['runtime_incident_number' if name in number_names else 'runtime_identity']
        check(s['owner']=='ims_owner' and all(s['runtime_'+k]==v for k,v in policy.items()),
              f'Sequence {name}: exact runtime privileges and owner')
    funcs = {f['name']:f for f in actual['functions']}
    check(set(funcs)=={'serialize_write','guard_row','validate_deferred','insert_message'},'Exact function set')
    for name, f in funcs.items():
        check(f['owner']=='ims_owner' and f['security_definer'] and f['settings']==['search_path=pg_catalog, ims, pg_temp'], f'Function {name}: owner/security/search_path')
        check(not re.search(r'(?:\{|,)=', f['acl'] or ''), f'Function {name}: PUBLIC execute denied')
        check(('ims_runtime=X/' in (f['acl'] or '')) == (name=='insert_message'), f'Function {name}: runtime execute')
    triggers = {(t['table'],t['name']):t for t in actual['triggers']}
    check(set(triggers)=={(tn,n) for tn in tables for n in ('a_write_lock','b_row_guard','z_integrity')},'Exact trigger set')
    for (tn,name), t in triggers.items():
        deferred = name=='z_integrity'
        check(t['enabled']=='O' and t['deferrable']==deferred and t['deferred']==deferred, f'Trigger {tn}.{name}: state')
        check(t['function']=={'a_write_lock':'serialize_write','b_row_guard':'guard_row','z_integrity':'validate_deferred'}[name], f'Trigger {tn}.{name}: function')
    roles = {r['name']:r for r in actual['roles']}
    check(set(roles)=={'ims_owner','ims_migrator','ims_runtime'},'Role set')
    for name, r in roles.items():
        check(r['login']==(name!='ims_owner') and not any(r[k] for k in ('superuser','createdb','createrole','replication','bypassrls')),f'Role {name}: privileges')
        if name!='ims_owner':
            check(r['settings']==['search_path=pg_catalog, ims'], f'Role {name}: search_path')
    check(actual['memberships']==[{'set':True,'role':'ims_owner','admin':False,'member':'ims_migrator','inherit':False}], 'Role membership options')
    check(actual['runtime_schema_create'] is False, 'Runtime cannot CREATE in ims')
    defaults = actual.get('default_acl') or []
    check(any(d['owner']=='ims_owner' and d['type']=='f' and d.get('schema') is None
              and d['acl']=='{ims_owner=X/ims_owner}' for d in defaults),
          'Future functions: global owner default ACL denies PUBLIC and runtime EXECUTE')
    for priv in actual['runtime_table_privileges']:
        check(priv['select'] and not any(priv[k] for k in ('delete','trigger','truncate')),f'Runtime table privileges: {priv["table"]}')
        if priv['table']=='integration_message':
            check(not priv['insert'] and not priv['update'], 'Message direct INSERT/table UPDATE denied')
    # Resolve approved reference codes through actual rows, never by fixed numeric IDs.
    ref = {'impact_code':('impact_id','impact_level'),'product_code':('product_id','product'),
           'problem_code':('problem_id','problem_type'),'reason_code':('reason_id','completion_reason'),
           'substatus_code':('substatus_id','completion_substatus')}
    expected_counts = Counter()
    for item in contract['seed_data']:
        tn = item['table']; expected_counts[tn] += 1
        expected = {}
        names = {c['name'] for c in tables[tn]['columns']}
        if 'code' in names: expected['code']=item['code']
        if 'name' in names: expected['name']=item['name']
        for k,v in item['values'].items():
            if k in ref:
                target_col,target_table=ref[k]
                rows=[r for r in actual['data'].get(target_table,[]) if r.get('code')==v]
                expected[target_col]=rows[0]['id'] if len(rows)==1 else 'MISSING'
            else: expected[k]=v
        rows=[r for r in actual['data'].get(tn,[]) if all(r.get(k)==v for k,v in expected.items())]
        check(len(rows)==1,f'Seed {tn}/{item["code"]}: all fields')
    check(actual['row_counts']=={tn:expected_counts[tn] for tn in tables},'Only exact approved initial data; no synthetic records')
    metrics = {'tables':len(actual['tables']),'columns':len(columns),'indexes':len(indexes),
               'constraints':dict(Counter(c['type'] for c in actual['constraints'])),
               'number_sequences':len(contract['sequences']),'identity_sequences':len(seqs)-2,
               'initial_rows':sum(actual['row_counts'].values())}
    result = {'status':'failed' if errors else 'passed','snapshot_sha256':hashlib.sha256(args.snapshot.read_bytes()).hexdigest(),
              'checks':checks,'metrics':metrics,'errors':errors,
              'scope':'Catalog comparison and initial rows; SQL behavior is verified separately. Role LOGIN authentication and load targets not verified.'}
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(bool(errors))


if __name__=='__main__':
    main()
