from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os
from .test_access import TestClient,app,transaction,login,token
from app.queries import search
from datetime import timedelta

mass=dict(summary="Оформление",description="Ошибка оплаты",started="2026-10-12T10:00",
          product="sim",impact="high",sales="yes",consumers="yes",team="support_a",ownership="own")
reg=dict(external_request_id="A",description="Не проходит заказ",product="sim",problem="order_error",
         team="support_a",impact="high",urgency="normal")


def send(c,f,path="registrations"):
    return c.post("/api/v1/cc/"+path,json=f,headers={"Authorization":"Bearer "+os.environ["CC_IN"]})


def create(c,**kw):
    r=c.post("/incidents/mass/new",data=dict(dict(mass,csrf=token(c.get("/incidents"))),**kw))
    assert r.status_code==200,r.text
    return r.url.path.split("/")[-1]


def post(c,n,op,**kw):
    import re
    r=c.get("/incidents/"+n)
    return c.post(r.url.path,data=dict(dict(csrf=token(r),version=re.search('name="version" value="(.*?)"',r.text)[1],op=op),**kw))


def test_registration():
    with TestClient(app) as c:
        f=dict(reg,message_id=str(uuid4()))
        with ThreadPoolExecutor(2) as pool:
            a,b=pool.map(lambda _:send(c,f),range(2))
        assert a.status_code==201 and a.json()==b.json(),a.text
        assert send(c,dict(f,description="x")).status_code==409
        assert send(c,dict(reversed(list(f.items())))).json()==a.json()
        assert send(c,dict(f,message_id=str(uuid4()))).json()!=a.json()
        n=a.json()["incident_number"]
        assert send(c,dict(f,message_id=str(uuid4()),product="bad")).status_code==422
        login(c,"anna")
        assert "Не проходит заказ" in c.get("/incidents/"+n).text
        def take(user):
            from app.services import act
            from app.access import profile,Refusal
            try:
                with transaction(True) as s:
                    act(s,profile(s,("demo",user),True),n,dict(op="take",version="1"))
                return True
            except Refusal:
                return False
        assert not take("anna")
        with ThreadPoolExecutor(2) as pool:
            assert sum(pool.map(take,["ivan","lead"]))==1
        with transaction() as s:
            i=search(s,dict(number=n))[0]
            m=s.value("select id from team_membership where user_id=%s and ended_at is null",i["assignee_id"])
            for us in (-1,0,1):
                rows=search(s,dict(number=n,late="1"),i["registered_at"]+timedelta(seconds=i["norm"],microseconds=us))
                assert bool(rows)==(us>=0)
        login(c,"admin")
        t=token(c.get("/admin"))
        assert c.post("/admin",data=dict(csrf=t,kind="membership",id=m)).status_code==409
        assert c.post("/incidents/"+n,data=dict(op="note",csrf=t,version=2,text="a")).status_code==403
        login(c,"ivan")
        assert "по заданным" in c.get("/incidents?number=ZZ").text
        n=create(c)
        assert post(c,n,"take").status_code==200
        assert "Запись" in post(c,n,"note",text="Запись").text
