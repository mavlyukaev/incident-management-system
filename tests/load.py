"""Run from the repository root with python -m tests.load."""
import asyncio, json, os, time, threading
from uuid import uuid4
import uvicorn
from playwright.async_api import async_playwright
import stand
from app.storage import transaction,database
from app.services import act,register
from app.access import profile
from tests.test_registration import mass


def populate():
    name="ims_load_"+uuid4().hex[:8]
    env=dict(os.environ,PGUSER="postgres",PGPASSWORD=(stand.root/"admin").read_text())
    stand.run("createdb","-O","ims_owner","-T","incident_management",name,env=env)
    os.environ["PGDATABASE"]=name
    with database(),transaction(True) as s:
        numbers=[]
        for j in range(20):
            login="perf"+str(j)
            uid=s.insert("app_user",identity_source="demo",login=login,external_subject=login,
                 display_name="Инженер "+str(j),access_category="engineer",active=True,is_senior=False)["id"]
            s.insert("action_actor",kind="user",user_id=uid)
            s.execute("insert into team_membership(user_id,team_id,started_at) values(%s,%s,now())",uid,s.code("support_team","support_a"))
            user=profile(s,("demo",login))
            n=register(s,mass,user)["number"]
            act(s,user,n,dict(version="1",op="take"))
            numbers.append(n)
        s.connection.execute("""
        insert into incident(kind,description,registered_at,product_id,team_id,status_id,urgency_id)
        select 'ei','Проверка заказа '||g,now()-g*interval '4 seconds',
          (select id from product where code='sim'),(select id from support_team where code='support_a'),
          (select id from incident_status where code='assigned'),(select id from urgency_level where code='normal')
          from generate_series(1,10000-(select count(*) from incident)) g;
        insert into single_incident(incident_id,problem_id,impact_id,client_id,external_request_id)
        select id,(select id from problem_type where code='order_error'),(select id from impact_level where code='high'),
        (select id from integration_client where code='demo'),number from incident where description like 'Проверка заказа %';
        insert into ei_sla_assignment select i.id,(select r.id from ei_sla_rule r join product p on p.id=r.product_id
        where p.code='sim' order by edition desc limit 1) from incident i where description like 'Проверка заказа %';
        insert into sla_period(incident_id,sequence,kind_id,started_at)
        select id,1,(select id from sla_period_kind where code='counted'),registered_at from incident where description like 'Проверка заказа %';
        insert into incident_event(incident_id,sequence,actor_id,occurred_at,kind)
        select id,1,(select id from action_actor where kind='integration'),registered_at,'Регистрация'
        from incident where description like 'Проверка заказа %';
        """)
        assert s.value("select count(*) from incident")==10000
    return numbers


async def run(numbers):
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(channel="chrome",headless=True)
        barrier=asyncio.Barrier(20)
        url="http://127.0.0.1:8120"
        async def scenario(j,n):
            page=await browser.new_page()
            await page.goto(url+"/login")
            await page.fill("[name=login]","perf"+str(j))
            await page.fill("[name=password]",os.environ["IMS_DEMO"])
            await page.click("button")
            await page.wait_for_selector(".ticket")
            await asyncio.wait_for(barrier.wait(),90)
            await asyncio.sleep(.35*j)
            times={}
            start=time.perf_counter()
            await page.click('header a[href="/incidents"]')
            await page.wait_for_selector(".ticket")
            times["queue"]=time.perf_counter()-start
            await asyncio.sleep(1+j%3)
            start=time.perf_counter()
            await page.goto(url+"/incidents/"+n)
            await page.wait_for_selector("#work")
            times["card"]=time.perf_counter()-start
            await page.click('[data-tab="history"]')
            await page.wait_for_selector("#history .row")
            await asyncio.sleep(3+j%4)
            await page.click('[data-tab="work"]')
            await page.fill('[placeholder="Внутренняя запись"]',"Анализ завершён "+n)
            start=time.perf_counter()
            await page.click("text=Сохранить запись")
            await page.wait_for_selector("#history p",state="attached")
            assert n in await page.locator("#history p").first.text_content()
            times["save"]=time.perf_counter()-start
            return times
        rows=await asyncio.gather(*(scenario(j,n) for j,n in enumerate(numbers)))
        print(json.dumps({"version":browser.version,"database":os.environ["PGDATABASE"],"rows":rows}))
        await browser.close()


if __name__=="__main__":
    stand.configure()
    ns=populate()
    os.environ.pop("IMS_JOBS",None)
    os.environ["IMS_CC_URL"]="http://127.0.0.1:8121"
    server=uvicorn.Server(uvicorn.Config("app.main:app",host="127.0.0.1",port=8120,log_level="warning"))
    t=threading.Thread(target=server.run,daemon=True)
    t.start()
    try:
        while t.is_alive() and not server.started:
            time.sleep(.1)
        assert server.started
        asyncio.run(run(ns))
    finally:
        server.should_exit=True
        t.join()
