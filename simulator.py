"""Отдельный учебный КЦ. Только локальный запуск."""
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse,RedirectResponse,HTMLResponse
from pathlib import Path
from hashlib import sha256
from uuid import uuid4
from urllib.parse import parse_qsl
from html import escape
import json,os,secrets,httpx
from app.integration import parse,error,Refusal,require,now

app=FastAPI()
home=Path(os.environ["IMS_HOME"])/"mail"
home.mkdir(exist_ok=True,parents=True)
csrf=secrets.token_urlsafe()


def save(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False),"utf8")
    tmp.replace(path)


@app.post("/api/v1/ims/requests")
@app.post("/api/v1/ims/results")
async def receive(r:Request):
    try:
        require(secrets.compare_digest(r.headers.get("authorization","").encode(),("Bearer "+os.environ["CC_OUT"]).encode()),"Доступ запрещён",401)
        require(r.headers.get("content-type","").split(";")[0]=="application/json","Ожидается JSON",400)
        f=parse(await r.body(),"request" if r.url.path.endswith("requests") else "result")
        path=home/(sha256(f["message_id"].encode()).hexdigest()+".json")
        if path.exists():
            entry=json.loads(path.read_text("utf8"))
            require(entry["body"]==f,"Конфликт",409)
        else:
            entry=dict(body=f,ack=dict(message_id=f["message_id"],accepted_at=now().isoformat()))
            save(path,entry)
        return entry["ack"]
    except Refusal as e:
        return JSONResponse(error(e),e.status)
    except ValueError:
        return JSONResponse({"code":"400","detail":"Ошибка JSON"},400)


@app.get("/",response_class=HTMLResponse)
def inbox():
    def form(content):
        return f'<form method="post"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="message_id" value="{uuid4()}">{content}<button>Отправить</button></form>'
    body="""<!doctype html><meta charset="utf-8"><title>Контактный центр</title>
    <style>body{max-width:820px;margin:40px auto;font:16px Segoe UI;background:#f1f5fa;color:#163552}
    section,form{padding:18px;background:white;border-radius:12px;margin:14px 0}input,select,button,textarea{font:inherit;padding:10px;border:1px solid #dfe6ef;margin:5px;border-radius:8px}button{background:#126860;color:white}</style>
    <h1>Контактный центр · Имитатор</h1><h2>Новое обращение</h2>"""
    body+=form("""<select name="pair"><option value="sim/order_error">SIM · Заказ</option>
    <option value="esim/esim_error">eSIM · Оформление</option><option value="website/unavailable">Сайт · Недоступность</option>
    <option value="website/incorrect_information">Сайт · Данные</option><option value="number_porting/porting_error">Перенос номера</option></select>
    <select name="team"><option value="support_a">Витрина</option><option value="support_b">Оформление</option></select>
    <textarea name="description" placeholder="Описание проблемы" required></textarea>""")
    body+="<h2>Запросы и результаты</h2>"
    for p in sorted(home.glob("*.json"),key=lambda x:x.stat().st_mtime,reverse=True):
        f=json.loads(p.read_text("utf8"))["body"]
        body+="<section>"+escape(f["incident_number"]+" · "+f.get("substatus","Уточнение")+" · "+f.get("solution",f.get("text","")))
        if "text" in f:
            body+=form(f'<input type="hidden" name="ref" value="{p.stem}"><input required name="text" placeholder="Ответ">')
        body+="</section>"
    return body


@app.post("/")
async def submit(r:Request):
    f=dict(parse_qsl((await r.body()).decode()))
    if f.get("csrf")!=csrf:
        return HTMLResponse('<meta charset="utf-8"><a href="/">Обновите страницу КЦ</a>',403)
    mid=f["message_id"]
    if "ref" in f:
        ref=f["ref"]
        if len(ref)!=64 or any(c not in "0123456789abcdef" for c in ref):
            return JSONResponse({},400)
        original=json.loads((home/(ref+".json")).read_text("utf8"))["body"]
        data=dict(message_id=mid,request_ref=original["message_id"],text=f["text"],
                  incident_number=original["incident_number"],external_request_id=original["external_request_id"])
        path="replies"
    else:
        product,problem=f["pair"].split("/")
        data=dict(message_id=mid,product=product,problem=problem,external_request_id="A-"+mid,
                  description=f["description"],team=f["team"],impact="high",urgency="normal")
        path="registrations"
    async with httpx.AsyncClient(trust_env=False) as client:
        res=await client.post(os.environ.get("IMS_APP_URL","http://127.0.0.1:8100")+"/api/v1/cc/"+path,json=data,
                              headers={"Authorization":"Bearer "+os.environ["CC_IN"]})
    reply=res.json()
    label=reply.get("incident_number") or reply.get("detail") or "Ответ принят"
    return HTMLResponse('<meta charset="utf-8"><style>body{font:18px Segoe UI;margin:8%;color:#163552}</style>'
                        +'<h2>'+escape(label)+'</h2><p>Сообщение '+escape(mid)+'</p><a href="/">К обращениям</a>',res.status_code)
