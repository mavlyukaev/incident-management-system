import json
import os
import secrets
from contextlib import contextmanager
from threading import RLock, Condition
from collections import deque
from fastapi import APIRouter,Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
import psycopg
from .storage import transaction, require, Refusal, now
from .services import register

router=APIRouter()
dispatch=RLock()
_gate=Condition()
_waiters=deque()


@contextmanager
def ordered():
    """Stamp admissions before waiting on a write. Timers use the same FIFO."""
    ticket=object()
    with _gate:
        at=now()
        _waiters.append(ticket)
        _gate.wait_for(lambda: _waiters[0] is ticket)
    try:
        with dispatch:
            yield at
    finally:
        with _gate:
            _waiters.popleft()
            _gate.notify_all()

fields={
    "registration":"message_id external_request_id product problem description team urgency impact",
    "reply":"message_id request_ref external_request_id incident_number text",
    "request":"message_id external_request_id incident_number text",
    "result":"message_id external_request_id incident_number substatus_code substatus solution completed_at",
}


def parse(raw,kind):
    def pairs(xs):
        require(len(xs)==len(dict(xs)),"Повтор ключа",422)
        return dict(xs)
    obj=json.loads(raw.decode(),object_pairs_hook=pairs)
    keys=set(fields[kind].split())
    require(isinstance(obj,dict) and keys<=obj.keys()<=keys|({"operation_context"} if kind=="registration" else set())
            and all(isinstance(v,str) and v.strip() and chr(0) not in v and v.encode() for v in obj.values())
            and len(obj["message_id"])<=255,"Некорректные поля",422)
    return obj


def error(e,mid=None):
    body=dict(code=str(e.status),detail=e.detail)
    if mid:
        body.update(message_id=mid)
    return body


def attempt(s,mid,outcome,at):
    n=s.value("select coalesce(max(ordinal),0)+1 from delivery_attempt where message_id=%s",mid)
    return s.insert("delivery_attempt",message_id=mid,ordinal=n,started_at=at,outcome=outcome,
                    finished_at=None if outcome=="uncertain" else at)["id"]


def message(s,client,kind,payload,at=None,request=None,completion=None):
    return s.value("select ims.insert_message(%s,%s,%s,%s,%s,%s,null,%s,%s,%s,null)",client,payload["message_id"],
                   "inbound" if at else "outbound",kind,json.dumps(payload,ensure_ascii=False),at,request,completion,
                   "received" if at else "pending")


def process(mid):
    with transaction(True) as s:
        m=s.one("select * from integration_message where id=%s",mid)
        if m["saved_response"]:
            return m["saved_response"]
        f=json.loads(m["payload"])
        state="done"
        try:
            with s.connection.transaction():
                if m["kind"]=="reply":
                    from .workflow import answer
                    if not answer(s,m,f):
                        return dict(http_status=503,body=error(Refusal("Повторите после подтверждения",503),f["message_id"]))
                    result=dict(http_status=200,body=dict(message_id=f["message_id"],accepted_at=m["accepted_at"].isoformat()))
                else:
                    i=register(s,f,client=m["client_id"],at=m["accepted_at"])
                    s.execute("update integration_message set registered_ei_id=%s where id=%s",i["id"],mid)
                    result=dict(http_status=201,body=dict(message_id=f["message_id"],incident_number=i["number"],status="assigned"))
        except Refusal as e:
            result=dict(http_status=e.status,body=error(e,f["message_id"]))
            state="rejected"
        s.execute("update integration_message set processing_state=%s,saved_response=%s where id=%s",state,Jsonb(result),mid)
        attempt(s,mid,"success" if state=="done" else "failure",now())
        return result


def accept(kind,f,auth):
    with ordered() as at:
        with transaction(True) as s:
            client=next((c["id"] for c in s.all("select * from integration_client where active")
                         if c["credential_reference"] and c["credential_reference"].startswith("CC_IN")
                         and (token:=os.getenv(c["credential_reference"])) and
                         secrets.compare_digest(auth.encode(),("Bearer "+token).encode())),None)
            require(client,"Нет доступа",401)
            m=s.one("select * from integration_message where client_id=%s and direction='inbound' and external_id=%s",
                    client,f["message_id"])
            if m:
                mid=m["id"]
                if m["kind"]!=kind or json.loads(m["payload"])!=f:
                    attempt(s,mid,"conflict",now())
                    return dict(http_status=409,body=error(Refusal("Конфликт ключа",409),f["message_id"]))
                attempt(s,mid,"retry",now())
            else:
                rid=None
                if kind=="reply":
                    rid=s.value("""select q.id from integration_message m join clarification_request q on q.id=m.request_id
                      join incident i on i.id=q.incident_id join single_incident e on e.incident_id=i.id
                      where m.client_id=%s and m.direction='outbound' and m.kind='request' and m.external_id=%s
                      and i.number=%s and e.external_request_id=%s""",client,f["request_ref"],f["incident_number"],f["external_request_id"])
                    require(rid,"Запрос не найден",404)
                mid=message(s,client,kind,f,at,rid)
        # A previous reply may have been stored while the first receipt was missing.
        if kind=="reply":
            with transaction() as s:
                earlier=s.all("""select id from integration_message where request_id=
                  (select request_id from integration_message where id=%s) and id<%s
                  and kind='reply' and processing_state='received' order by accepted_at,id""",mid,mid)
            for row in earlier:
                process(row["id"])
        return process(mid)


@router.post("/api/v1/cc/replies")
@router.post("/api/v1/cc/registrations")
async def receive(r:Request):
    try:
        require(r.headers.get("content-type","").split(";")[0]=="application/json","Требуется JSON",400)
        kind="reply" if r.url.path.endswith("replies") else "registration"
        f=parse(await r.body(),kind)
        out=await run_in_threadpool(accept,kind,f,r.headers.get("authorization",""))
        return JSONResponse(out["body"],out["http_status"])
    except Refusal as e:
        return JSONResponse(error(e,locals().get("f",{}).get("message_id")),e.status)
    except (ValueError,RecursionError):
        return JSONResponse({"code":"400","detail":"Ошибка JSON"},400)
    except (psycopg.Error,TimeoutError):
        return JSONResponse({"code":"503","detail":"Повторите с тем же ID"},503)
