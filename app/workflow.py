from datetime import timedelta
from uuid import uuid4
from .services import (incident,event,move,rule,period,system,field,require,WORK,WAIT,DONE)

LIMIT=timedelta(hours=72)
MANUAL=("permanent_solution","workaround","not_confirmed","insufficient_data","irrelevant")


def subname(s,code):
    if code in ("mi_duplicate","ei_duplicate"):
        return "Закрыт как дубль"
    return s.value("select name from completion_substatus where code=%s",code)


def outbound(s,i,kind,**data):
    from .integration import message
    ei=s.one("select * from single_incident where incident_id=%s",i["id"])
    payload=dict(message_id=str(uuid4()),incident_number=i["number"],external_request_id=ei["external_request_id"])
    if kind=="request":
        payload.update(text=data.pop("text"))
    else:
        code=data.pop("code")
        payload.update(substatus_code=code,substatus=subname(s,code),solution=data.pop("solution"),
                       completed_at=data.pop("at").isoformat())
    message(s,ei["client_id"],kind,payload,**data)


def finish(s,i,at,code,solution,actor=None,reason="MANUAL",**basis):
    require(i["state"]!=DONE,"Уже завершён",409)
    actor=actor or system(s)
    pk=i["id"]
    s.execute("""update clarification_request set finished_at=%s,finish_reason=%s
      where incident_id=%s and finished_at is null""",at,
      "timeout_completion" if reason=="CC_TIMEOUT" else "other_completion",pk)
    n=s.value("select coalesce(max(ordinal),0)+1 from incident_completion where incident_id=%s",pk)
    cid=s.insert("incident_completion",incident_id=pk,ordinal=n,substatus_id=s.code("completion_substatus",code),
                 reason_id=s.code("completion_reason",reason),actor_id=actor,completed_at=at,solution=solution)["id"]
    if basis:
        s.insert("completion_basis",completion_id=cid,**basis)
    period(s,i,at,"closed",completion_id=cid)
    move(s,i,actor,at,"Завершение · "+subname(s,code),DONE,i["assignee_id"],completion_id=cid)
    if i["kind"]=="ei":
        outbound(s,i,"result",completion=cid,code=code,solution=solution,at=at)
    else:
        from .links import cascade
        cascade(s,i,at)
    return cid


def reopen(s,i,cid,at,actor,**refs):
    automatic="message_id" in refs
    rid=s.insert("incident_reopen",completion_id=cid,reopened_at=at,actor_id=actor,
                 mode="late_cc_reply" if automatic else "cause_return",**refs)["id"]
    period(s,i,at)
    move(s,i,actor,at,"Открытие по ответу КЦ" if automatic else "Возврат причины",WORK if automatic else "assigned",
         None,reopen_id=rid,note=None if automatic else ("comment",refs["comment"]))


def timeout(s,q,i):
    b=q["confirmed_at"]+LIMIT
    ref=s.value("select external_id from integration_message where request_id=%s and kind='request'",q["id"])
    return finish(s,i,b,"insufficient_data",f"Срок ожидания ответа на запрос {ref} истёк.",
                  reason="CC_TIMEOUT",request_id=q["id"])


def answer(s,m,f):
    q=s.one("select * from clarification_request where id=%s",m["request_id"])
    i=incident(s,f["incident_number"])
    at=m["accepted_at"]
    if not q["confirmed_at"] and not q["finished_at"]:
        return False
    require(not q["confirmed_at"] or at>=q["confirmed_at"],"Ответ предшествует приёму запроса КЦ",409)
    actor=system(s)
    event(s,i,s.value("select id from action_actor where client_id=%s",m["client_id"]),at,
          "Ответ КЦ",note=("cc_reply",f["text"],m["id"]),request_id=q["id"])
    if not q["finished_at"]:
        if at<q["confirmed_at"]+LIMIT:
            s.execute("update clarification_request set finished_at=%s,finish_reason='timely_reply' where id=%s",at,q["id"])
            period(s,i,at)
            move(s,i,actor,at,"Уточнение получено","assigned",None,request_id=q["id"])
            return True
        cid=timeout(s,q,i)
    elif q["finish_reason"]=="timeout_completion":
        cid=s.value("""select completion_id from completion_basis b where request_id=%s
         and not exists(select from incident_reopen r where r.completion_id=b.completion_id)""",q["id"])
    else:
        cid=None
    if cid:
        reopen(s,i,cid,at,actor,message_id=m["id"])
    return True


def confirm(s,request,at):
    q=s.one("select * from clarification_request where id=%s",request)
    if q["confirmed_at"] or q["finished_at"]:
        return
    i=incident(s,s.value("select number from incident where id=%s",q["incident_id"]))
    if i["state"]!=WORK or i["assignee_id"]!=q["author_id"]:
        s.execute("update clarification_request set finished_at=%s,finish_reason='manual_stop' where id=%s",at,request)
        return
    s.execute("update clarification_request set confirmed_at=%s where id=%s",at,request)
    period(s,i,at,"cc_wait",request_id=request)
    move(s,i,system(s),at,"Запрос принят КЦ",WAIT,i["assignee_id"],request_id=request)


def returned(s,i):
    return i["purpose"]=="coordinators" and i["state"]=="assigned" and not i["assignee_id"] and s.value("""
      select kind from incident_event where incident_id=%s and kind in
      ('COORDINATOR_RETURN','Регистрация','Переназначение','Принятие','Передача')
      order by sequence desc limit 1""",i["id"])=="COORDINATOR_RETURN"


def workflow(s,u,i,f,at,rights):
    pk,a,op=i["id"],u["actor"],f["op"]
    mi=i["kind"]=="mi"
    q=s.one("select * from clarification_request where incident_id=%s and finished_at is null",pk)
    if op=="assign":
        require(u["coord"] and returned(s,i))
        team=s.code("support_team",f["team"],True)
        require(team!=i["team_id"])
        move(s,i,a,at,"Переназначение","assigned",None,team)
        return
    require(rights["edit"])
    if op in ("transfer","return"):
        require(i["state"]==WORK and (mi or not s.value(
            "select 1 from ei_mass_link where ei_id=%s and ended_at is null",pk)) and not s.value(
            "select 1 from mi_duplicate_link where duplicate_id=%s and ended_at is null",pk),
            "Нужен статус «Выполняется» и отсутствие связи с МИ или мастером")
        require(not q or not s.value("select 1 from integration_message where request_id=%s and processing_state='pending'",q["id"]),
                "Дождитесь результата отправки")
        if q:
            s.execute("update clarification_request set finished_at=%s,finish_reason='manual_stop' where id=%s",at,q["id"])
        if op=="return":
            move(s,i,a,at,"COORDINATOR_RETURN","assigned",None,s.code("support_team","coordinators",True),
                 note=("coordinator_return_comment",field(f,"text")))
        else:
            team=s.code("support_team",f["team"],True)
            require(not mi and team!=i["team_id"] and s.value("select purpose='support' from support_team where id=%s",team))
            move(s,i,a,at,"Передача","assigned",None,team)
    elif op=="impact":
        require(mi)
        r=rule(s,f["impact"])
        old=s.one("""select m.sequence,r.* from mi_sla_assignment m join mi_sla_rule r on r.id=m.rule_id
          where incident_id=%s and ended_at is null""",pk)
        require(old["impact_id"]!=r["impact_id"],"Влияние не изменилось",422)
        s.execute("update mi_sla_assignment set ended_at=%s where incident_id=%s and ended_at is null",at,pk)
        s.insert("mi_sla_assignment",incident_id=pk,sequence=old["sequence"]+1,rule_id=r["id"],started_at=at,actor_id=a)
        event(s,i,a,at,"Изменение влияния",{k:(old[k],r[k]) for k in ("impact_id","duration_seconds")})
    elif op=="ask":
        require(i["state"]==WORK and not q)
        text=field(f,"text")
        if mi:
            team=s.code("support_team",f["team"],True)
            name=s.value("select name from support_team where id=%s",team)
            move(s,i,a,at,"Внутреннее уточнение",WAIT,u["id"],note=("comment",name+" · "+text))
        else:
            rid=s.insert("clarification_request",author_id=u["id"],incident_id=pk,created_at=at,text=text)["id"]
            event(s,i,a,at,"Подготовлено уточнение",request_id=rid)
    elif op=="send":
        require(not mi and q and not q["confirmed_at"] and i["state"]==WORK and
                not s.value("select 1 from integration_message where kind='request' and request_id=%s",q["id"]))
        outbound(s,i,"request",text=q["text"],request=q["id"])
        event(s,i,a,at,"Передано на отправку",request_id=q["id"])
    elif op=="stop":
        require(i["state"]==WAIT)
        if not mi:
            require(q and q["confirmed_at"]+LIMIT>at,"Срок истёк. Обновите карточку.",409)
            s.execute("update clarification_request set finished_at=%s,finish_reason='manual_stop' where id=%s",at,q["id"])
            period(s,i,at)
        move(s,i,a,at,"Ожидание прекращено",WORK,u["id"],request_id=q and q["id"])
    elif op=="finish":
        require(f["code"] in MANUAL and not s.value(
            "select 1 from mi_duplicate_link where duplicate_id=%s and ended_at is null",pk))
        finish(s,i,at,f["code"],field(f,"text"),a)
    else:
        require(False)
