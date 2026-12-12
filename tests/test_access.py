import re, os
import pytest
import stand
stand.configure()
os.environ['IMS_HOME']=str(stand.root/'tests')
(stand.root/'tests').mkdir(exist_ok=True)
os.environ['IMS_JOBS']='off'
from fastapi.testclient import TestClient
from app.main import app
from app.storage import transaction, Refusal
from app.access import profile, engineer, administer


def token(r):
    return re.search('name="csrf" value="([^"]+)',r.text)[1]


def login(c,name):
    return c.post("/login",data=dict(login=name,password=os.environ["IMS_DEMO"],csrf=token(c.get("/login"))),
                  follow_redirects=False)


def test_access():
    with TestClient(app) as c:
        assert c.get("/health").json()=={"status":"ok"}
        assert login(c,"off").status_code==401
        assert login(c,"ivan").status_code==303
        assert c.get("/admin").status_code==403
        assert login(c,"admin").status_code==303
        assert c.post("/admin",data={"kind":"product"}).status_code==403
        import uuid
        name=uuid.uuid4().hex
        assert name in c.post("/admin",data=dict(csrf=token(c.get("/admin")),kind="product",code=name,name=name)).text
        with transaction() as s,pytest.raises(Refusal):
            engineer(profile(s,("demo","admin")))
        with transaction(True) as s:
            uid=s.value("select id from app_user where login='ivan'")
            m=s.one("select * from team_membership where user_id=%s and ended_at is null",uid)
            with pytest.raises(Refusal,match="переназначьте"):
                with s.connection.transaction():
                    s.execute("""insert into incident(kind,summary,description,registered_at,product_id,team_id,assignee_id,status_id)
                    values('mi','test','test',now(),%s,%s,%s,%s)""",s.code("product","sim"),m["team_id"],uid,s.code("incident_status","in_progress"))
                    administer(s,profile(s,("demo","admin")),dict(kind="membership",id=m["id"]))
