"""Local disposable PostgreSQL cluster. Never connect to the installed service."""
import os, secrets, subprocess, sys
from pathlib import Path
import psycopg

root = Path(os.environ["LOCALAPPDATA"]) / "ims_lab009"
bin_dir = Path(os.getenv("PG_BIN", "D:/Apps/PostgreSQL/18/bin"))
port = 55439
data = root / "cluster"


def run(name, *args, **kw):
    subprocess.run([bin_dir / (name + ".exe"), *args], check=True, **kw)


def configure():
    for key in ("PGUSER", "PGHOST", "PGPORT", "PGDATABASE", "PGPASSWORD", "PGSERVICE"):
        os.environ.pop(key, None)
    os.environ.update(PGHOST="127.0.0.1", PGPORT=str(port), PGDATABASE="incident_management",
                      PGUSER="ims_runtime", IMS_MODE="demo", IMS_HOME=str(root), PGCLIENTENCODING="UTF8")
    for key in ["PGPASSWORD", "CC_IN", "CC_OUT", "IMS_DEMO"]:
        os.environ[key] = (root / key).read_text().strip()


def owner():
    return psycopg.connect(user="postgres", password=(root / "admin").read_text().strip(),
                           host="127.0.0.1", port=port, dbname="incident_management")


def start():
    run("pg_ctl", "-D", data, "-l", root / "server.log", "-o", f"-p {port} -h 127.0.0.1", "-w", "start")


def init():
    root.mkdir(exist_ok=False)
    for name in ("admin", "PGPASSWORD", "CC_IN", "CC_OUT", "IMS_DEMO"):
        (root / name).write_text(secrets.token_hex(24))
    run("initdb", "-D", data, "-U", "postgres", "-A", "scram-sha-256",
        "--pwfile", root / "admin", "-E", "UTF8", "--locale=C")
    start()
    configure()
    env = dict(os.environ, PGUSER="postgres", PGPASSWORD=(root/"admin").read_text())
    for file, db in [("bootstrap", "postgres"), ("upgrade_007_to_009", "incident_management")]:
        run("psql", "-Xq", "-d", db, "-f", f"db/{file}.sql", env=env)
    with owner() as c:
        from psycopg.sql import SQL, Literal
        c.execute(SQL("alter role ims_runtime password {}").format(Literal(os.environ["PGPASSWORD"])))
    seed()


def seed():
    with psycopg.connect() as c:
        c.execute("""
        insert into support_team(code,name,purpose,active) values
        ('support_a','Витрина','support',true),('support_b','Оформление','support',true);
        insert into urgency_level(code,name,sort_order) values ('normal','Обычная',2),('urgent','Срочная',1);
        insert into integration_client(code,name,active,credential_reference) values ('demo','Учебный КЦ',true,'CC_IN');
        insert into action_actor(kind,client_id) select 'integration',id from integration_client;
        insert into app_user(identity_source,external_subject,login,display_name,access_category,is_senior,active)
        select 'demo',login,login,name,case when login='admin' then 'administrator' else 'engineer' end,login='lead',true
        from (values ('admin','Администратор'),('ivan','Иван Смирнов'),('anna','Анна Волкова'),
        ('coord','Олег Миронов'),('lead','Мария Павлова'),('off','Неактивный профиль')) u(login,name);
        update app_user set active=false where login='off';
        insert into action_actor(kind,user_id) select 'user',id from app_user;
        insert into team_membership(user_id,team_id,started_at) select u.id,t.id,now() from app_user u
        join support_team t on t.code=case login when 'coord' then 'coordinators' when 'anna' then 'support_b'
        else 'support_a' end where access_category='engineer' and u.active;
        """)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "demo-init":
        configure()
        env=dict(os.environ,PGUSER="postgres",PGPASSWORD=(root/"admin").read_text())
        name="ims_stage52_verify"
        run("createdb","-O","ims_owner",name,env=env)
        for file in ("apply","upgrade_007_to_009"):
            run("psql","-Xq","-d",name,"-f","db/"+file+".sql",env=env)
        os.environ["PGDATABASE"]=name
        seed()
    elif cmd == "init":
        init()
    elif cmd == "stop":
        run("pg_ctl", "-D", data, "stop", "-m", "smart")
    elif cmd == "start":
        start()
    elif cmd in ("app", "cc", "dev"):
        configure()
        import uvicorn
        if cmd=="cc":
            os.environ["IMS_HOME"]=str(root/"preview")
        if cmd=="dev":
            os.environ.update(PGDATABASE="ims_stage52_verify",IMS_PREVIEW="1")
        uvicorn.run("simulator:app" if cmd=="cc" else "app.main:app",host="127.0.0.1",
                    port=8101 if cmd=="cc" else 8100,reload=cmd=="dev",reload_dirs=["app"] if cmd=="dev" else None)
    else:
        sys.exit("init | demo-init | start | stop | app | dev | cc")
