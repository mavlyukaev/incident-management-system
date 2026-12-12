from .services import incident,event,register,system,period,require,field,DONE
from .workflow import finish,subname,reopen

# Trusted identifiers for each direction of a relationship.
edges={
    "mass":("ei_mass_link","ei_id","mi_id","ei_mass_id","Массовый инцидент"),
    "cause":("mi_cause_link","effect_id","cause_id","cause_id","Причина"),
    "ei":("ei_duplicate_link","duplicate_id","master_id","ei_duplicate_id","Мастер ЕИ"),
    "mi":("mi_duplicate_link","duplicate_id","master_id","mi_duplicate_id","Мастер МИ"),
}


def related(s,i):
    rows=[]
    for key,(table,src,dst,_,title) in edges.items():
        rows.extend(s.all(f"""select l.*,a.number source,b.number target,%s::text title,%s::text category
          from {table} l join incident a on a.id=l.{src} join incident b on b.id=l.{dst}
          where l.{src}=%s or l.{dst}=%s order by l.id desc""",title,key,i["id"],i["id"]))
    return rows


def result(s,i):
    return s.one("""select c.*,b.code from incident_completion c join completion_substatus b on b.id=c.substatus_id
        where incident_id=%s order by ordinal desc limit 1""",i["id"])


def consequence(s,key,edge,i,target,at):
    c=result(s,target)
    number=target["number"]
    if key=="cause":
        text=number+" · "+subname(s,c["code"])+" · "+c["solution"]
        eid=event(s,i,system(s),at,"Результат причины",note=("comment",text),completion_id=c["id"],cause_id=edge)
        s.insert("cause_result_delivery",event_id=eid,cause_link_id=edge,completion_id=c["id"])
    elif i["state"]!=DONE:
        if key=="mass":
            finish(s,i,at,"by_mass",number+" · "+subname(s,c["code"])+" · "+c["solution"],
                   reason="BY_MASS",ei_mass_id=edge,source_completion_id=c["id"])
        else:
            finish(s,i,at,key+"_duplicate","Закрыт как дубль · "+number,reason=key.upper()+"_DUPLICATE",
                   **{key+"_duplicate_id":edge},source_completion_id=c and c["id"])


def cascade(s,i,at):
    for key in ("mass","cause","mi"):
        table,src,dst,*_=edges[key]
        for row in s.all(f"""select l.id,a.number from {table} l join incident a on a.id=l.{src}
          where l.{dst}=%s and l.ended_at is null order by a.id""",i["id"]):
            consequence(s,key,row["id"],incident(s,row["number"]),i,at)


def change(s,u,i,f,at,rights):
    op,pk=f["op"],i["id"]
    key=f["edge"]
    require(key in (i["kind"],"mass" if i["kind"]=="ei" else "cause"))
    table,src,dst,ref,title=edges[key]
    old=s.one(f"""select l.*,b.number from {table} l join incident b on b.id=l.{dst}
                   where {src}=%s and ended_at is null""",pk)
    if op=="reopen":
        require(key=="cause" and old and i["team_id"] in u["teams"])
        target=incident(s,old["number"])
        c=result(s,target)
        require(target["state"]==DONE and c and c["code"] in ("not_confirmed","insufficient_data"))
        reopen(s,target,c["id"],at,u["actor"],cause_link_id=old["id"],comment=field(f,"text"))
        event(s,i,u["actor"],at,"Возврат причины "+target["number"],cause_id=old["id"])
        return
    require(rights["mine"] or (u["coord"] and key=="mi" and op=="unlink"))
    if i["state"]==DONE:
        require(key=="mass" and result(s,i)["code"]!="ei_duplicate")
    if op=="unlink":
        require(old,"Связь уже снята",409)
        target=None
    else:
        if op=="newcause":
            require(key=="cause")
            number=register(s,f,u,cause=True,at=at)["number"]
        else:
            number=field(f,"target")
        target=incident(s,number)
        require(target["id"]!=pk and (not old or old["number"]!=number),"Проверьте номер",409)
        require(target["kind"]==("ei" if key=="ei" else "mi"),"Неверный тип",422)
        if key!="cause":
            require(i["team_id"]==target["team_id"],"Выберите карточку своей команды",409)
        if target["state"]==DONE and result(s,target)["code"] in ("mi_duplicate","ei_duplicate"):
            require(key=="mass" and i["state"]!=DONE)
        if key=="cause":
            require(not s.value("""with recursive chain(id) as (select %s::bigint union
            select l.cause_id from mi_cause_link l join chain c on l.effect_id=c.id
            where l.ended_at is null and l.effect_id<>%s) select 1 from chain where id=%s""",
                                target["id"],pk,pk),"Цикл причин",409)
        elif key in ("mi","ei"):
            require(not s.value(f"select 1 from {table} where ended_at is null and (duplicate_id=%s or master_id=%s)",
                                target["id"],pk),"Цепочка дублей запрещена",409)
    if old:
        s.execute(f"update {table} set ended_at=%s where id=%s",at,old["id"])
        if key=="mi" and not target:
            period(s,i,at)
    eid=old and old["id"]
    if target:
        eid=s.insert(table,created_by=u["actor"],created_at=at,**{src:pk,dst:target["id"]})["id"]
    action="Замена" if old and target else "Снятие" if old else "Создание"
    event(s,i,u["actor"],at,action+" · "+title,
          {title:(old and old[dst],target and target["id"]),"Номер":(old and old["number"],target and target["number"])},
          **{ref:eid})
    if target:
        if key=="ei" or target["state"]==DONE:
            consequence(s,key,eid,i,target,at)
        elif key=="mi":
            period(s,i,at,"mi_master_wait",mi_duplicate_id=eid)
