"""Verify the exact 008 delta against independently verified 007 snapshots."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import build_batch as gen


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def require(condition, label):
    if not condition:
        raise ValueError(label)


def verify(base, candidate, internal):
    contract = load(gen.DB/'contract_008.json')
    for name, value in gen.generate().items():
        require((gen.DB/name).read_text(encoding='utf8') == value, name)
    expected = deepcopy(base)
    require((len(expected['tables']), len(expected['triggers']), len(expected['columns']),
             len(expected['indexes']), len(expected['sequences']), len(expected['functions'])) ==
            (39,117,227,105,32,4), '007 dimensions')
    expected['database'] = candidate['database']
    for table in contract['tables']:
        z = [t for t in expected['triggers'] if t['table']==table and t['name']=='z_integrity']
        require(len(z)==1 and z[0]['deferred'] and z[0]['enabled']=='O',table)
        expected['triggers'].append(dict(table=table, name='c_mark_pending', function='mark_pending',
            enabled='O', deferrable=False, deferred=False,
            definition=f'CREATE TRIGGER c_mark_pending AFTER INSERT OR DELETE OR UPDATE ON ims.{table} '
                       'FOR EACH ROW EXECUTE FUNCTION ims_internal.mark_pending()'))
    for f in expected['functions']:
        if f['name']=='validate_deferred':
            s = f['definition'].replace('\r\n','\n')
            a = s.index('  IF EXISTS(')
            b = s.index('  RETURN NULL;')
            require(gen.digest(s[a:b])==contract['predicates_sha256'],'original V01..V21')
            f['definition'] = s[:a]+gen.ENTER+s[a:b]+gen.LEAVE+s[b:]
    def normalize(x):
        obj = deepcopy(x)
        for f in obj['functions']:
            f['definition']=f['definition'].replace('\r\n','\n')
        for k in obj:
            if isinstance(obj[k],list):
                obj[k].sort(key=lambda row:json.dumps(row,sort_keys=True))
        for rows in obj['data'].values():
            rows.sort(key=lambda row:json.dumps(row,sort_keys=True))
        return obj
    a,b = normalize(expected),normalize(candidate)
    require(a==b,'domain mismatch '+str([k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)]))
    owner = 'ims_owner'
    acl = ['ims_owner=X/ims_owner']
    required = dict(version=gen.NEW, rows=0, extra_triggers=0, runtime_access=False,
        schema=[owner,['ims_owner=UC/ims_owner'],False],
        relations=[['pending_check','r','p',owner,['ims_owner=arwdDxtm/ims_owner']],
                   ['pending_check_pkey','i','p',owner,None]],
        columns=[['x','xid8',True,None,False]],
        pk=[['pending_check_pkey','PRIMARY KEY (x)',True],['pending_check_x_not_null','NOT NULL x',True]],
        indexes=[['CREATE UNIQUE INDEX pending_check_pkey ON ims_internal.pending_check USING btree (x)',True,True,True]],
        defaults=[['f',acl,'-']])
    require(required=={k:v for k,v in internal.items() if k!='functions'},'internal catalog')
    functions=internal['functions']
    require(len(functions)==5,'function count')
    for f,g in zip(functions[:4],sorted(expected['functions'],key=lambda t:t['name'])):
        public=g['name']=='insert_message'
        require(f[:8]==['ims',g['name'],owner,'v',True,['search_path=pg_catalog, ims, pg_temp'],
                          acl+(['ims_runtime=X/ims_owner'] if public else []),public],g['name'])
        require(f[8].replace('\r\n','\n')==g['definition'].replace('\r\n','\n'),g['name'])
    marker=functions[-1]
    require(marker[:8]==['ims_internal','mark_pending',owner,'v',True,
                         ['search_path=pg_catalog, pg_temp'],acl,False],'mark privileges')
    require(marker[9]==contract['marker_sha256'] and functions[3][9]==contract['validator_sha256'],'body')
    require(marker[8].replace('\r\n','\n').split('$function$')[1]==gen.CREATE.split('$$')[1],'marker definition')
    return dict(pairs=39,domain=[39,227,105,156,4,32],internal=[1,1,1,0,1,0],
                order=['tables','columns','indexes','triggers','functions','sequences'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for part in ('verified_007','candidate','internal'):
        parser.add_argument(part,type=Path)
    opt=parser.parse_args()
    print(json.dumps(verify(load(opt.verified_007),load(opt.candidate),load(opt.internal))))
