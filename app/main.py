import secrets
import time
from pathlib import Path
from contextlib import asynccontextmanager
from urllib.parse import parse_qsl
import psycopg
from fastapi import FastAPI, Request, Depends
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from .storage import database, transaction, Refusal, require
from .access import profile, authenticate, administer, catalog, field, os

base = Path(__file__).parent
templates = Jinja2Templates(directory=base/"templates")
sessions = {}


@asynccontextmanager
async def lifespan(app):
    from threading import Thread, Event
    from .jobs import worker
    with database():
        stop=Event()
        thread=Thread(target=worker,args=(stop,),daemon=True)
        if os.getenv("IMS_JOBS")!="off":
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if thread.is_alive():
                thread.join()


app = FastAPI(title="Служба поддержки", lifespan=lifespan)
app.mount("/static",StaticFiles(directory=base/"static"))


@app.get("/health")
def health():
    return {"status":"ok"}


def session(r):
    key = r.cookies.get("sid")
    user,csrf,expires = sessions.get(key,(None,None,0))
    require(expires>time.time(),"Войдите снова",401)
    require(user or r.url.path=="/login","Войдите в систему",401)
    return user,csrf


async def form(r:Request):
    require(r.headers.get("content-type","").split(";")[0]=="application/x-www-form-urlencoded")
    f = dict(parse_qsl((await r.body()).decode(),keep_blank_values=True))
    require(secrets.compare_digest(session(r)[1].encode(),f.get("csrf","").encode()),"Обновите форму")
    return f


def page(r,name,user=None,**data):
    return templates.TemplateResponse(request=r,name=name+".html",
        context=dict(user=user,csrf=session(r)[1] if user else "",**data),
        headers={"Cache-Control":"no-store"})


@app.exception_handler(Refusal)
def refused(r,err):
    if err.status==401:
        sessions.pop(r.cookies.get("sid"),None)
    res = page(r,"error",error=err.detail,login=err.status==401)
    res.status_code=err.status
    return res


@app.exception_handler(ValueError)
@app.exception_handler(KeyError)
@app.exception_handler(psycopg.Error)
def invalid(r,err):
    import logging
    logging.warning("Rejected operation %s %s", type(err).__name__,getattr(err,"sqlstate",""))
    return refused(r,Refusal("Сохранение отклонено. Проверьте поля и актуальность данных.",409))


@app.get("/login")
def login(r:Request):
    return page(r,"login",token=issue(r,None))


@app.post("/login")
def enter(r:Request, f:dict=Depends(form)):
    subject = authenticate(field(f,"login"),f.get("password",""))
    with transaction() as s:
        profile(s,subject)
    sessions.pop(r.cookies.get("sid"),None)
    issue(r,subject)
    return redirect("/incidents")


def redirect(url):
    return RedirectResponse(url,303)


@app.middleware("http")
async def cookie(r,call_next):
    res = await call_next(r)
    if getattr(r.state,"new_session",False):
        res.set_cookie("sid",r.state.new_session,httponly=True,samesite="strict",
                       secure=os.getenv("IMS_MODE")!="demo",max_age=28800)
    return res


def issue(r,subject):
    key = secrets.token_urlsafe()
    csrf = secrets.token_urlsafe()
    sessions[key]=(subject,csrf,time.time()+28800)
    r.state.new_session=key
    return csrf


@app.post("/logout")
def logout(r:Request,f:dict=Depends(form)):
    sessions.pop(r.cookies.get("sid"),None)
    return redirect("/login")


@app.get("/admin")
def admin(r:Request,kind:str="user"):
    with transaction() as s:
        u=profile(s,session(r)[0])
        require(u["admin"] and kind in catalog)
        data={k:s.all(f"select * from {t} order by id") for k,(t,_) in catalog.items()}
        events=s.all("""select e.action,e.occurred_at,u.display_name,c.attribute_path,c.old_value,c.new_value
          from admin_event e join action_actor a on a.id=e.actor_id join app_user u on u.id=a.user_id
          join admin_attribute_change c on c.event_id=e.id order by e.id desc""")
    return page(r,"admin",u,kind=kind,data=data,catalog=catalog,events=events)


@app.post("/admin")
def change(r:Request,f:dict=Depends(form)):
    with transaction(True) as s:
        administer(s,profile(s,session(r)[0],True),f)
    return redirect("/admin?kind="+f["kind"])

from . import services, integration, queries
from .access import engineer
from urllib.parse import urlencode

app.include_router(integration.router)


def sla(seconds):
    n=abs(int(seconds))
    return ("−" if seconds<0 else "")+f"{n//3600:02}:{n//60%60:02}:{n%60:02}"


templates.env.filters.update(sla=sla,dt=lambda x:x.strftime("%d.%m.%Y %H:%M:%S") if x else "—")


@app.get("/")
def index():
    return redirect("/login")


@app.get("/incidents")
def queue(r:Request):
    f=dict(r.query_params)
    num=max(1,int(f.pop("page",1)))
    with transaction() as s:
        user=profile(s,session(r)[0])
        rows=queries.search(s,dict(f,page=num))
        return page(r,"queue",user,rows=rows,f=f,num=num,filters=urlencode(f),**queries.choices(s))


@app.get("/incidents/mass/new")
def new(r:Request):
    with transaction() as s:
        u=profile(s,session(r)[0])
        engineer(u)
        return page(r,"new",u,**queries.choices(s))


@app.post("/incidents/mass/new")
def create(r:Request,f:dict=Depends(form)):
    with transaction(True) as s:
        i=services.register(s,f,profile(s,session(r)[0],True))
    return redirect("/incidents/"+i["number"])


@app.get("/incidents/{number}")
def card(number:str,r:Request):
    with transaction() as s:
        u=profile(s,session(r)[0])
        data=queries.detail(s,number)
        return page(r,"card",u,rights=services.rights(u,data["i"]),**data,**queries.choices(s))


@app.post("/incidents/{number}")
def command(number:str,r:Request,f:dict=Depends(form)):
    from .jobs import timers
    with integration.dispatch:
        timers()
        with transaction(True) as s:
            services.act(s,profile(s,session(r)[0],True),number,f)
    return redirect("/incidents/"+number+("?"+r.url.query if r.url.query else ""))
