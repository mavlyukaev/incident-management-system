"""Reproduce the 009 release from the immutable 008 contract, or verify its snapshots."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import build_batch as batch
from verify_batch import verify as verify8, require, load

DB = batch.DB
VERSION = 'IMS 009 deferred batch; event completion context'
UP = 'migrations/009_event_completion.sql'
DIRECT = 'upgrade_007_to_009.sql'
DOWN = 'rollback/009_to_008.sql'
JOIN = '    LEFT JOIN ims.incident_completion rc ON rc.id=r.completion_id\n'
EXTRA = '    LEFT JOIN ims.incident_completion ec ON ec.id=e.completion_id\n'
REOPEN = '      OR (r.id IS NOT NULL AND rc.incident_id<>e.incident_id)\n'
CHECK = """      OR (e.completion_id IS NOT NULL AND ec.incident_id IS DISTINCT FROM e.incident_id
          AND NOT EXISTS (
            SELECT 1 FROM ims.cause_result_delivery d
            JOIN ims.mi_cause_link edge ON edge.id=d.cause_link_id
            WHERE d.event_id=e.id AND d.completion_id=e.completion_id
              AND edge.cause_id=ec.incident_id AND edge.effect_id=e.incident_id
              AND (e.cause_id IS NULL OR e.cause_id=edge.id)))
"""


def patch(s, reverse=False):
    for anchor, extra in [(JOIN, EXTRA), (REOPEN, CHECK)]:
        require(s.count(anchor) == 1 and s.count(extra) == int(reverse), 'V21 context')
        s = s.replace(anchor+extra, anchor) if reverse else s.replace(anchor, anchor+extra)
    return s


def release():
    files = batch.generate()
    for path, body in files.items():
        require((DB/path).read_text(encoding='utf8') == body, path)
    src, down = files[batch.UP], files[batch.DOWN]
    start = 'CREATE OR REPLACE FUNCTION ims.validate_deferred()'
    function = src[src.index(start):src.index('CREATE TRIGGER c_mark_pending')]
    new = patch(function)
    before = batch.digest(function.split('$$')[1])
    after = batch.digest(new.split('$$')[1])
    pre = down[:down.index(start)]
    audit = patch(pre[pre.index('DO $audit$'):pre.index('END $audit$;')+len('END $audit$;')])
    tail = "COMMENT ON SCHEMA ims IS '{}';\nCOMMIT;\n"

    def header(s, main=True):
        s = s.replace('tools/build_batch.py', 'tools/final_schema.py')
        key = "IF current_database() <> 'ims_stage52_verify'"
        require(s.count(key) == 1, 'target guard')
        if main:
            s = s.replace(key, """IF NOT EXISTS (
    SELECT FROM pg_database WHERE datname=current_database()
    AND datname='incident_management' AND datdba='ims_owner'::regrole
    AND shobj_description(oid,'pg_database')='IMS application; created by db/bootstrap.sql stage 5.2'
 ) AND current_database() <> 'ims_stage52_verify'""").replace(
                'Only isolated verification databases are allowed', 'Unexpected migration target')
        return s.replace("SET LOCAL lock_timeout='10s';",
                         "SET LOCAL lock_timeout='10s';\nSET LOCAL statement_timeout='120s';")

    # The audit runs before any schema change. There is no committed intermediate 008.
    direct = header(src.replace(function, new).replace(batch.NEW, VERSION))
    a = direct.index('DO $audit$')
    b = direct.index('END $audit$;')+len('END $audit$;')
    direct = direct[:a]+audit+direct[b:]
    delta = header(patch(pre))+new+tail.format(VERSION)
    reverse = header(patch(pre).replace(batch.NEW, VERSION).replace(before, after), False)
    reverse += function+tail.format(batch.NEW)
    result = {UP: delta, DIRECT: direct, DOWN: reverse,
              'audit_009.sql': '\\set ON_ERROR_STOP on\nBEGIN READ ONLY;\nSET LOCAL ROLE ims_owner;\n'
              'SET LOCAL search_path=pg_catalog,pg_temp;\n'+audit+'\nCOMMIT;\n'}
    contract = dict(version=VERSION, validator_sha256=after, prior_sha256=before,
                    files={k:batch.digest(v) for k,v in result.items()})
    result['contract_009.json'] = json.dumps(contract,indent=2)+'\n'
    return result


def check():
    for path, sql in release().items():
        require((DB/path).read_text(encoding='utf8') == sql, path)


def verify(base, candidate, internal):
    check()
    obj, aux = deepcopy(candidate), deepcopy(internal)
    require(aux['version']==VERSION, '009 version')
    aux['version']=batch.NEW
    contract=load(DB/'contract_009.json')
    val=next(x for x in obj['functions'] if x['name']=='validate_deferred')
    row=next(x for x in aux['functions'] if x[:2]==['ims','validate_deferred'])
    original=val['definition'].replace('\r\n','\n')
    require(row[8].replace('\r\n','\n')==original and row[9]==contract['validator_sha256'], '009 body')
    val['definition']=row[8]=patch(original,True)
    row[9]=contract['prior_sha256']
    return verify8(base,obj,aux)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,help='write generated files exclusively into a separate directory')
    parser.add_argument('--verify',type=Path,nargs=3,metavar=('BASE007','CANDIDATE009','INTERNAL009'))
    args=parser.parse_args()
    if args.output:
        for path,sql in release().items():
            file=args.output/path
            file.parent.mkdir(parents=True,exist_ok=True)
            with file.open('x',encoding='utf8',newline='\n') as stream:
                stream.write(sql)
    else:
        check()
    if args.verify:
        print(json.dumps(verify(*map(load,args.verify))))
