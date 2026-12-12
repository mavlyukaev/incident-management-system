"""Offline disposable recovery exercise, only for the cluster initialized by stand.py."""
import os,hashlib,time,json,subprocess
from uuid import uuid4
from pathlib import Path
import stand
from .test_registration import app,TestClient,login,create,reg,send
from .test_workflow import deliver
from app import jobs
from psycopg import connect
from psycopg.sql import SQL,Identifier


def inventory(db):
    with connect(dbname=db,user="postgres",password=env["PGPASSWORD"],options="-c timezone=UTC") as c:
        tables={}
        for name, in c.execute("select tablename from pg_tables where schemaname='ims'"):
            tables[name]=c.execute(SQL("""select count(*),md5(string_agg(to_jsonb(t)::text,'' order by to_jsonb(t)::text))
                from ims.{} t""").format(Identifier(name))).fetchone()
        seq={name:c.execute(SQL("select last_value,is_called from ims.{}").format(Identifier(name))).fetchone()
             for name, in c.execute("select sequencename from pg_sequences where schemaname='ims'")}
        rights=c.execute("""select table_name,privilege_type from information_schema.table_privileges
            where grantee='ims_runtime' and table_schema='ims' order by 1,2""").fetchall()
        outbound=c.execute("""select external_id,payload from ims.integration_message
            where direction='outbound' and processing_state='sent' order by external_id""").fetchall()
        assert not c.execute("select 1 from ims_internal.pending_check").fetchone()
        return tables,seq,rights,outbound


def psql(db,*opts):
    stand.run("psql","-P","pager=off","-Xq","-v","ON_ERROR_STOP=1","-d",db,*opts,env=env,stdout=subprocess.DEVNULL)


if __name__=="__main__":
    env=dict(os.environ,PGUSER="postgres",PGPASSWORD=(stand.root/"admin").read_text())
    source="incident_management"
    name="ims_recovery_"+uuid4().hex[:8]
    archive=stand.root/(name+".dump")
    with TestClient(app):
        deliver()
    tables,seq,rights,msg=inventory(source)
    point=time.perf_counter()
    stand.run("pg_dump","-Fc","-d",source,"-f",archive,env=env)
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    stand.run("pg_restore","--list","-f",str(archive)+".list",archive)
    stand.run("pg_restore","--exit-on-error","--file=NUL",archive)
    # Reserve two new numbers beyond the dump. No business actions after the copy.
    psql(source,"-c","select nextval('ims.ei_incident_number_seq'),nextval('ims.mi_incident_number_seq')")
    failure=time.perf_counter()
    assert digest==hashlib.sha256(archive.read_bytes()).hexdigest()
    bounds=subprocess.check_output([stand.bin_dir/"psql.exe","-P","pager=off","-XAtq","-d",source,"-f","db/capture_number_bounds.sql"],
                                  env=env,text=True).strip().split("|")
    ei,mi=map(int,bounds[-2:])
    stand.run("createdb","-O","ims_owner","-T","template0",name,env=env)
    psql(name,"-c",f"revoke all on database {name} from public; grant connect on database {name} to ims_runtime,ims_migrator")
    stand.run("pg_restore","--exit-on-error","--single-transaction","-d",name,archive,env=env)
    psql(name,"-f","db/audit_009.sql")
    restored=inventory(name)
    for a,b in zip(restored,(tables,seq,rights,msg)):
        assert a==b,([k for k in a if a[k]!=b[k]] if isinstance(a,dict) else len(a))
    psql(name,"-v",f"restore_db={name}","-v",f"ei_high={ei}","-v",f"mi_high={mi}","-f","db/recover_numbers.sql")
    t2,s2,r2,m2=inventory(name)
    assert (t2,r2,m2)==(tables,rights,msg)
    for k in seq:
        expected={"ei_incident_number_seq":(ei+1,False),"mi_incident_number_seq":(mi+1,False)}
        assert s2[k]==expected.get(k,seq[k])
    mails=[stand.root/"mail",stand.root/"tests"/"mail"]
    for key,payload in msg:
        path=hashlib.sha256(key.encode()).hexdigest()+".json"
        assert any((folder/path).exists() and json.loads((folder/path).read_text("utf8"))["body"]==json.loads(payload)
                   for folder in mails)
    os.environ["PGDATABASE"]=name
    from app.storage import transaction
    with TestClient(app) as c:
        assert c.get("/health").status_code==200
        assert login(c,"ivan").status_code==303
        assert c.get("/admin").status_code==403
        assert c.get("/incidents").status_code==200
        with transaction() as s:
            n=s.value("select i.number from incident i join ei_mass_link l on l.ei_id=i.id limit 1")
        card=c.get("/incidents/"+n)
        assert card.status_code==200 and "Массовый инцидент" in card.text and "Регистрация" in card.text
        newei=send(c,dict(reg,message_id=str(uuid4()))).json()["incident_number"]
        newmi=create(c)
        assert int(newei[-12:])==ei+1 and int(newmi[-12:])==mi+1
        print(json.dumps(dict(database=name,dump_sha256=digest,age_s=failure-point,restore_s=time.perf_counter()-failure,
             tables=len(tables),sequences=len(seq),grants=len(rights),acknowledged=len(msg),ei_high=ei,
             mi_high=mi,new_ei=newei,new_mi=newmi,source_rows={k:v[0] for k,v in tables.items()})))
