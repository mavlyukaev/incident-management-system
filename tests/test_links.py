from .test_workflow import begin,state,deliver,ask
from .test_registration import TestClient,app,post,create,login,transaction,send,mass
from app import links,jobs,workflow
import pytest


def mi(c):
    n=create(c)
    assert post(c,n,"take").status_code==200
    return n


def link(c,n,key,target):
    return post(c,n,"link",edge=key,target=target).status_code


def close(c,n):
    r=post(c,n,"finish",code="not_confirmed",text="Работы согласованы")
    assert r.status_code==200,r.text


def test_cascade(monkeypatch):
    with TestClient(app) as c:
        login(c,"ivan")
        master,d,e,other=[mi(c) for _ in range(4)]
        x,y=begin(c),begin(c)
        assert link(c,x,"mass",master)==200
        assert link(c,y,"mass",d)==200
        assert link(c,e,"cause",other)==200
        assert link(c,e,"cause",master)==200
        assert link(c,master,"cause",e)==409
        assert link(c,d,"mi",master)==200
        assert link(c,master,"mi",other)==409
        assert link(c,other,"mi",d)==409
        assert link(c,other,"mi",other)==409
        assert post(c,master,"return",text="Маршрут").status_code==200
        login(c,"coord")
        assert post(c,master,"assign",team="support_b").status_code==200
        login(c,"anna")
        post(c,master,"take")
        with monkeypatch.context() as mp:
            def fault(*args,**kw):
                raise RuntimeError("event")
            mp.setattr(links,"event",fault)
            with pytest.raises(RuntimeError):
                close(c,master)
        assert state(x)==state(master)=="in_progress"
        close(c,master)
        assert all(state(n)=="completed" for n in (master,x,y,d))
        assert state(e)=="in_progress"
        login(c,"ivan")
        assert "Работы согласованы" in c.get("/incidents/"+e).text
        assert post(c,e,"reopen",edge="cause",text="Проверьте").status_code==200
        assert state(master)=="assigned" and state(d)=="completed"
        assert link(c,begin(c),"mass",d)==200


def test_special():
    with TestClient(app) as c:
        login(c,"ivan")
        a,b=mi(c),mi(c)
        x,y=begin(c),begin(c)
        assert link(c,y,"ei",x)==200 and state(y)=="completed"
        post(c,a,"ask",team="support_a",text="Вопрос")
        assert link(c,a,"mi",b)==200
        login(c,"coord")
        assert post(c,a,"unlink",edge="mi").status_code==200
        assert state(a)==workflow.WAIT
        login(c,"ivan")
        assert link(c,x,"mass",b)==200
        f=ask(c,x)
        deliver()
        with transaction() as s:
            boundary=s.value("select accepted_at from integration_message where external_id=%s",f["request_ref"])+workflow.LIMIT
        from unittest.mock import patch
        jobs.timers(boundary)
        close(c,b)
        with patch("app.integration.now",return_value=boundary):
            assert send(c,f,"replies").status_code==200
        assert state(x)=="in_progress"
        assert post(c,a,"newcause",edge="cause",**mass).status_code==200


def test_race_and_v21():
    from concurrent.futures import ThreadPoolExecutor
    from app.services import act
    from app.access import profile,Refusal
    import psycopg
    with TestClient(app) as c:
        login(c,"ivan")
        a,b=mi(c),mi(c)
        def race(pair):
            try:
                with transaction(True) as s:
                    act(s,profile(s,("demo","ivan"),True),pair[0],dict(version="2",op="link",edge="cause",target=pair[1]))
                return True
            except Refusal:
                return False
        with ThreadPoolExecutor(2) as pool:
            assert sum(pool.map(race,[(a,b),(b,a)]))==1
        close(c,a)
        with pytest.raises(psycopg.errors.CheckViolation):
            with transaction(True) as s:
                s.execute("""insert into incident_event(incident_id,sequence,actor_id,occurred_at,kind,completion_id)
                    select i.id,9999,ac.id,now(),'test',c.id from incident i, action_actor ac,incident_completion c
                    join incident t on t.id=c.incident_id where t.number=%s and i.number=%s and ac.kind='system'""",a,b)
