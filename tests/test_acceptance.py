from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
import json
from .test_registration import reg,uuid4,send,create,post,transaction,login,TestClient,app,token,mass,search
from .test_workflow import deliver,ask,begin,state
from .test_links import mi,close,link
from app.services import act,now
from app.access import profile,Refusal
from app.workflow import MANUAL
from app import jobs
import pytest


@pytest.fixture
def client():
    with TestClient(app) as c:
        login(c,"ivan")
        yield c


def command(n,op,**kwargs):
    try:
        with transaction(True) as s:
            version=s.value("select max(sequence) from incident_event e join incident i on i.id=e.incident_id where number=%s",n)
            act(s,profile(s,("demo","ivan"),True),n,dict(op=op,version=str(version),**kwargs))
        return True
    except Refusal:
        return False


def test_rules(client):
    c=client
    assert c.post("/incidents/mass/new",data=dict(mass,csrf=token(c.get("/incidents")),team="support_b")).status_code==403
    assert c.post("/incidents/mass/new",data=dict(mass,csrf=token(c.get("/incidents")),sales="")).status_code==422
    for p,k,h in [("sim","order_error",8),("esim","esim_error",8),("website","unavailable",2),
                  ("website","incorrect_information",24),("number_porting","porting_error",12)]:
        n=send(c,dict(reg,message_id=str(uuid4()),product=p,problem=k)).json()["incident_number"]
        with transaction() as s:
            assert search(s,{"number":n})[0]["norm"]==3600*h
    for k,h in [("highest",1),("high",6),("medium",24),("low",72)]:
        n=create(c,impact=k)
        with transaction() as s:
            assert search(s,{"number":n})[0]["norm"]==3600*h
    t=now()-timedelta(hours=82)
    with patch("app.services.now",return_value=t):
        n=create(c,impact="medium")
        command(n,"take")
    with patch("app.services.now",return_value=t+timedelta(hours=7)):
        assert command(n,"impact",impact="high")
        assert command(n,"ask",team="support_b",text="Сведения")
    with transaction() as s:
        row=search(s,dict(number=n,late="1",status="awaiting_clarification",person=s.value(
            "select id from app_user where login='ivan'"),start=str(t.date()),end=str(t.date())),t+timedelta(hours=81))[0]
        assert row["remaining"]==-75*3600
        rows=search(s,{})
        assert rows==sorted(rows,key=lambda x:(x["kind"]=="ei",x["remaining"],x["priority"] or 999,x["rank"],x["id"]))


def test_return_clock(client):
    t=now()-timedelta(hours=30)
    def clock(h):
        return patch("app.services.now",return_value=t+timedelta(hours=h))
    with clock(0):
        a,b=mi(client),mi(client)
        assert link(client,a,"cause",b)==200
    with clock(2):
        close(client,b)
    with clock(12):
        assert not command(a,"reopen",edge="cause",text=" ")
        assert command(a,"reopen",edge="cause",text="Проверка")
        command(b,"take")
    with clock(13):
        assert command(b,"finish",code="insufficient_data",text="Проверка")
    with clock(23):
        assert command(a,"reopen",edge="cause",text="Повтор")
        command(b,"take")
        assert command(b,"impact",impact="medium")
    with transaction() as s:
        for h,v in [(23,21),(24,20)]:
            assert search(s,{"number":b},t+timedelta(hours=h))[0]["remaining"]==3600*v


@pytest.mark.parametrize("code",[*MANUAL,"mi_duplicate"])
def test_results(client,code):
    c=client
    a,b=mi(c),mi(c)
    x,y=begin(c),begin(c)
    assert link(c,x,"mass",a)==200
    assert link(c,y,"mass",a)==200
    assert link(c,b,"cause",a)==200
    assert not command(x,"finish",code="by_mass",text="Недопустимо")
    assert command(y,"finish",code=code if code in MANUAL else "workaround",text="Ранее завершён")
    if code in MANUAL:
        assert command(a,"finish",code=code,text="Решение")
    else:
        z=mi(c)
        assert link(c,a,"mi",z)==200
        close(c,z)
    assert state(x)==state(y)=="completed" and state(b)=="in_progress"
    assert command(begin(c),"link",edge="mass",target=a)
    with transaction() as s:
        assert s.value("""select solution from incident_completion c join incident i on i.id=c.incident_id
          where i.number=%s""",y)=="Ранее завершён"
        assert s.value("""select count(*) from cause_result_delivery d join incident_event e on e.id=d.event_id
          join incident i on i.id=e.incident_id where i.number=%s""",b)==1


def test_more_graphs(client):
    c=client
    a,b,d,e=[mi(c) for _ in range(4)]
    assert link(c,a,"cause",b)==link(c,b,"cause",d)==link(c,e,"cause",d)==200
    assert link(c,d,"cause",a)==409
    assert command(e,"unlink",edge="cause")
    assert command(e,"newcause",edge="cause",**dict(mass,team="support_b"))
    x,y=begin(c),begin(c)
    assert link(c,x,"mass",a)==200 and link(c,x,"mass",b)==200
    assert command(x,"unlink",edge="mass")
    close(c,x)
    assert command(x,"link",edge="mass",target=a)
    assert state(x)=="completed"
    assert link(c,y,"ei",x)==200
    assert not command(y,"unlink",edge="ei")
    assert not command(y,"link",edge="mass",target=d)
    close(c,d)
    assert command(e,"link",edge="mi",target=d) and state(e)=="completed"


def test_competing_closures(client):
    for manual in (False,True):
        n=begin(client)
        a=mi(client)
        if manual:
            assert link(client,n,"mass",a)==200
        with ThreadPoolExecutor(2) as pool:
            p=pool.submit(command,a,"finish",code="workaround",text="Обход")
            q=(pool.submit(command,n,"finish",code="workaround",text="Обход") if manual else
               pool.submit(command,n,"link",edge="mass",target=a))
            assert p.result()
            assert q.result() or manual
        with transaction() as s:
            assert s.value("""select count(*) from incident_completion c join incident i on i.id=c.incident_id
              join integration_message m on m.completion_id=c.id where i.number=%s""",n)==1


def test_exchange(client):
    c=client
    deliver()
    n=begin(c)
    secret=str(uuid4())
    command(n,"note",text=secret)
    f=ask(c,n)
    class Deny:
        def post(self,*args,**kw):
            import httpx
            return httpx.Response(403)
    assert jobs.deliver(Deny())
    assert state(n)=="in_progress"
    assert command(n,"finish",code="insufficient_data",text="Результат")
    send(c,f,"replies")
    assert state(n)=="completed"
    deliver()
    with transaction() as s:
        assert not s.value("select 1 from integration_message where direction='outbound' and strpos(payload,%s)>0",secret)
        assert s.value("select processing_state from integration_message where external_id=%s",f["request_ref"])=="failed"
    assert c.post("/api/v1/cc/registrations",json=reg).status_code==422
    assert send(c,dict(reg,message_id="x"*256)).status_code==422
    assert c.post("/api/v1/cc/registrations",json=dict(reg,message_id="a")).status_code==401

def test_late_repeat(client):
    c=client
    n=begin(c)
    f=ask(c,n)
    deliver()
    with transaction() as s:
        b=s.value("select accepted_at from integration_message where external_id=%s",f["request_ref"])+timedelta(hours=72)
    with patch("app.integration.now",return_value=b):
        assert send(c,f,"replies").status_code==200
    with patch("app.services.now",return_value=b+timedelta(hours=1)):
        assert command(n,"take")
        assert command(n,"finish",code="workaround",text="Решение")
    with transaction() as s:
        rows=s.all("""select external_id from integration_message m join incident_completion c on c.id=m.completion_id
          join incident i on i.id=c.incident_id where i.number=%s""",n)
        assert len(rows)==2 and len({r["external_id"] for r in rows})==2
    assert send(c,f,"replies").status_code==200
    assert state(n)=="completed"


def test_fifo():
    import threading
    from app.integration import ordered
    ready=threading.Event()
    release=threading.Event()
    def task():
        with ordered() as stamp:
            ready.set()
            release.wait(5)
            return stamp
    with ThreadPoolExecutor(2) as pool:
        first=pool.submit(task)
        assert ready.wait(2)
        second=pool.submit(task)
        release.set()
        assert first.result()<=second.result()
