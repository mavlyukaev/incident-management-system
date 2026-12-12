from .test_registration import create,post,reg,send,uuid4,login,TestClient,app,transaction
from app import integration,jobs,workflow
from datetime import timedelta
import simulator


def begin(c):
    n=send(c,dict(reg,message_id=str(uuid4()))).json()["incident_number"]
    assert post(c,n,"take").status_code==200
    return n


def ask(c,n):
    assert post(c,n,"ask",text="Уточните").status_code==200
    assert post(c,n,"send").status_code==200
    with transaction() as s:
        ref=s.value("""select external_id from integration_message m join clarification_request q on q.id=m.request_id
          join incident i on i.id=q.incident_id where i.number=%s and m.kind='request' order by m.id desc""",n)
    return dict(message_id=str(uuid4()),incident_number=n,request_ref=ref,text="Ответ",external_request_id="A")


def deliver():
    with TestClient(simulator.app) as cc:
        while jobs.deliver(cc):
            pass
    jobs.drain()


def state(n):
    with transaction() as s:
        return s.value("select st.code from incident i join incident_status st on st.id=i.status_id where number=%s",n)


def test_boundaries(monkeypatch):
    with TestClient(app) as c:
        login(c,"ivan")
        for us,timer in [(-1,False),(0,False),(1,True)]:
            n=begin(c)
            f=ask(c,n)
            deliver()
            assert state(n)==workflow.WAIT
            with transaction() as s:
                b=s.value("select accepted_at from integration_message where external_id=%s",f["request_ref"])+workflow.LIMIT
            if timer:
                jobs.timers(b)
                assert state(n)=="completed"
            with monkeypatch.context() as mp:
                mp.setattr(integration,"now",lambda:b+timedelta(microseconds=us))
                r=send(c,f,"replies")
                assert r.status_code==200,r.text
                assert send(c,f,"replies").json()==r.json()
            assert state(n)==("assigned" if us<0 else "in_progress")


def test_wait(monkeypatch):
    with TestClient(app) as c:
        login(c,"ivan")
        deliver()
        n=begin(c)
        f=ask(c,n)
        import httpx
        class Lost:
            def post(self,*args,**kw):
                with TestClient(simulator.app) as cc:
                    assert cc.post(*args,**kw).status_code==200
                raise httpx.ReadTimeout("test")
        monkeypatch.setenv("IMS_RETRY","0")
        assert jobs.deliver(Lost())
        assert send(c,f,"replies").status_code==503
        deliver()
        assert state(n)=="assigned"
        post(c,n,"take")
        f=ask(c,n)
        deliver()
        assert post(c,n,"stop").status_code==200
        ask(c,n)
        deliver()
        for _ in range(2):
            assert send(c,f,"replies").status_code==200
        assert state(n)==workflow.WAIT
        post(c,n,"stop")
        assert post(c,n,"transfer",team="support_b").status_code==200
        n=create(c)
        post(c,n,"take")
        assert post(c,n,"impact",impact="low").status_code==200
        assert post(c,n,"ask",team="support_b",text="Проверьте").status_code==200
        assert post(c,n,"return",text="Тест").status_code==403
        assert post(c,n,"stop").status_code==200
        assert post(c,n,"return",text="Тест").status_code==200
        login(c,"coord")
        assert post(c,n,"finish",code="workaround",text="А").status_code==403
        post(c,n,"take")
        assert post(c,n,"finish",code="workaround",text="  ").status_code==422
        assert post(c,n,"finish",code="workaround",text="Обход").status_code==200

def test_restart():
    import os
    with TestClient(app) as c:
        login(c,"ivan")
        n=begin(c)
        f=ask(c,n)
        with transaction(True) as s:
            mid=s.value("select id from integration_message where external_id=%s",f["request_ref"])
            integration.attempt(s,mid,"uncertain",integration.now()-timedelta(seconds=30))
            client=s.code("integration_client","demo")
            key=str(uuid4())
            m=integration.message(s,client,"registration",dict(reg,message_id=key),integration.now())
    with TestClient(app):
        deliver()
        assert state(n)==workflow.WAIT
        with transaction() as s:
            assert s.value("select processing_state from integration_message where id=%s",m)=="done"
            assert s.value("select count(*) from delivery_attempt where message_id=%s",mid)==2
