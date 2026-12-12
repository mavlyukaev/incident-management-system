from datetime import datetime, UTC
from psycopg.types.json import Jsonb
from .access import field, engineer
from .storage import require, now

WAIT="awaiting_clarification"
WORK="in_progress"
DONE="completed"


def incident(s,number):
    i=s.one("""select i.*,st.code state,t.purpose,
    (select max(sequence) from incident_event where incident_id=i.id) version
    from incident i join incident_status st on st.id=i.status_id join support_team t on t.id=i.team_id
    where i.number=%s for update of i""",number)
    require(i,"Инцидент не найден",404)
    return i


def system(s):
    return s.value("select id from action_actor where kind='system'")


def event(s,i,actor,at,kind,changes=None,note=None,**refs):
    seq=s.value("select coalesce(max(sequence),0)+1 from incident_event where incident_id=%s",i["id"])
    e=s.insert("incident_event",incident_id=i["id"],sequence=seq,actor_id=actor,occurred_at=at,kind=kind,**refs)["id"]
    for k,(a,b) in (changes or {}).items():
        if a!=b:
            s.insert("incident_attribute_change",event_id=e,attribute_path=k,old_value=Jsonb(a),new_value=Jsonb(b))
    if note:
        typ,text,*msg=note
        s.insert("incident_note",event_id=e,kind=typ,text=text,message_id=msg[0] if msg else None)
    return e


def move(s,i,actor,at,title,state,uid,team=None,**kw):
    team=team or i["team_id"]
    st=s.code("incident_status",state)
    s.execute("update incident set status_id=%s,assignee_id=%s,team_id=%s where id=%s",st,uid,team,i["id"])
    event(s,i,actor,at,title,{"status":(i["state"],state),"team":(i["team_id"],team),
                              "assignee":(i["assignee_id"],uid)},**kw)
    i.update(state=state,status_id=st,assignee_id=uid,team_id=team)


def period(s,i,at,code="counted",**basis):
    last=s.value("update sla_period set ended_at=%s where incident_id=%s and ended_at is null returning sequence",at,i["id"])
    p=s.insert("sla_period",incident_id=i["id"],sequence=(last or 0)+1,started_at=at,kind_id=s.code("sla_period_kind",code))
    if basis:
        s.insert("sla_period_basis",period_id=p["id"],**basis)


def rule(s,impact):
    r=s.one("""select r.* from mi_sla_rule r join impact_level l on l.id=r.impact_id
             where l.code=%s order by edition desc limit 1""",impact)
    require(r,"Не найден норматив МИ",422)
    return r


def register(s,f,u=None,client=None,cause=False,at=None):
    at=at or now()
    team=s.code("support_team",f["team"],True)
    product=s.code("product",f["product"],True)
    if u:
        engineer(u)
        require(team in u["teams"] or (cause or u["coord"]) and
                s.value("select purpose='support' from support_team where id=%s",team))
        r=rule(s,f["impact"])
        actor=u["actor"]
        started=datetime.fromisoformat(field(f,"started")).replace(tzinfo=UTC)
        require(f["ownership"] in ("own","supplier") and all(f[k] in ("yes","no") for k in ("sales","consumers")),
                "Проверьте параметры влияния",422)
    else:
        actor=s.value("select id from action_actor where client_id=%s",client)
        problem=s.code("problem_type",f["problem"],True)
        rid=s.value("select id from ei_sla_rule where product_id=%s and problem_id=%s order by edition desc limit 1",product,problem)
        require(rid,"Нет норматива для этой пары",422)
    i=s.insert("incident",kind="mi" if u else "ei",summary=field(f,"summary") if u else None,
               description=field(f,"description"),registered_at=at,team_id=team,product_id=product,
               status_id=s.code("incident_status","assigned"),urgency_id=None if u else s.code("urgency_level",f["urgency"]))
    pk=i["id"]
    if u:
        s.insert("mass_incident",incident_id=pk,product_ownership=f["ownership"],started_at=started,
                 affects_sales=f["sales"]=="yes",affects_consumers=f["consumers"]=="yes")
        s.insert("mi_sla_assignment",incident_id=pk,sequence=1,rule_id=r["id"],started_at=at,actor_id=actor)
    else:
        s.insert("single_incident",incident_id=pk,problem_id=problem,impact_id=s.code("impact_level",f["impact"]),
                 client_id=client,external_request_id=f["external_request_id"],operation_context=f.get("operation_context"))
        s.insert("ei_sla_assignment",incident_id=pk,rule_id=rid)
    period(s,i,at)
    event(s,i,actor,at,"Регистрация",{"team":(None,team),"status":(None,"assigned")})
    return i


def rights(u,i):
    member=i["team_id"] in u["teams"] and not u["admin"]
    mine=member and i["assignee_id"]==u["id"]
    return dict(take=member and i["assignee_id"] is None and i["state"] in ("assigned",WORK),
                mine=mine,edit=mine and i["state"]!=DONE)


def act(s,u,number,f):
    engineer(u)
    i=incident(s,number)
    require(str(i["version"])==f.get("version"),"Карточка изменилась. Обновите данные.",409)
    rights_here=rights(u,i)
    op=f["op"]
    at=now()
    if op=="take":
        require(rights_here["take"])
        move(s,i,u["actor"],at,"Принятие",WORK,u["id"])
    elif op in ("link","unlink","newcause","reopen"):
        from .links import change
        change(s,u,i,f,at,rights_here)
    elif op=="note":
        require(rights_here["edit"])
        event(s,i,u["actor"],at,"Диагностика",note=("diagnostic",field(f,"text")))
    else:
        from .workflow import workflow
        workflow(s,u,i,f,at,rights_here)
