from datetime import date,timedelta
from .storage import now, require

QUERY="""
select i.*,st.code state,st.name status,t.name team,t.purpose,u.display_name person,
p.name product,l.name impact,l.code level,l.sort_order rank,urg.sort_order priority,urg.name urgency,
pt.name problem,e.external_request_id,e.operation_context,m.started_at,m.product_ownership,
m.affects_sales,m.affects_consumers,coalesce(er.duration_seconds,mr.duration_seconds) norm,
coalesce(er.duration_seconds,mr.duration_seconds)-a.elapsed remaining,a.mode,
(select max(sequence) from incident_event where incident_id=i.id) version
from incident i join incident_status st on i.status_id=st.id
join support_team t on t.id=i.team_id join product p on p.id=i.product_id
left join app_user u on u.id=i.assignee_id left join urgency_level urg on urg.id=i.urgency_id
left join single_incident e on e.incident_id=i.id left join problem_type pt on pt.id=e.problem_id
left join mass_incident m on m.incident_id=i.id
left join ei_sla_assignment ea on ea.incident_id=i.id left join ei_sla_rule er on er.id=ea.rule_id
left join mi_sla_assignment ma on ma.incident_id=i.id and ma.ended_at is null
left join mi_sla_rule mr on mr.id=ma.rule_id join impact_level l on l.id=coalesce(e.impact_id,mr.impact_id)
join (select incident_id,sum(case when k.counted then greatest(0,extract(epoch from
(least(x.ended_at,%s)-x.started_at))) else 0 end) elapsed,
max(k.code) filter(where x.ended_at is null) mode from sla_period x join sla_period_kind k on k.id=x.kind_id
group by incident_id) a on a.incident_id=i.id
"""


def queue_errors(f, page, options):
    errors = {}
    if not (page.isascii() and page.isdecimal() and len(page) <= 18
            and 1 <= int(page) <= (2**63 - 1) // 25 + 1):
        errors["page"] = "Номер страницы должен быть целым положительным числом в допустимом диапазоне."
    for key, label in (("start", "Начальная"), ("end", "Конечная")):
        if f.get(key):
            try:
                if date.fromisoformat(f[key]).isoformat() != f[key]:
                    raise ValueError
            except ValueError:
                errors[key] = label + " дата неверна. Выберите дату в календаре."
    if (f.get("start") and f.get("end") and "start" not in errors
            and "end" not in errors and f["start"] > f["end"]):
        errors["end"] = "Начальная дата не может быть позже конечной."
    if f.get("status") and f["status"] not in {x["code"] for x in options["statuses"]}:
        errors["status"] = "Выберите статус из списка."
    if f.get("person") and f["person"] not in {str(x["id"]) for x in options["users"]}:
        errors["person"] = "Выберите исполнителя из списка."
    if f.get("late") not in (None, "", "on", "1"):
        errors["late"] = "Задайте отбор просроченных с помощью флажка."
    if "\x00" in f.get("number", ""):
        errors["number"] = "Номер содержит недопустимый символ."
    return errors


def search(s,f,at=None):
    where=["true"]
    args=[at or now()]
    for k,cond in dict(number="i.number=",status="st.code=",person="i.assignee_id=",start="i.registered_at>=",end="i.registered_at<").items():
        if f.get(k):
            # The last representable day has no next Python date.
            if k == "end" and f[k] == date.max.isoformat():
                continue
            where.append(cond+"%s")
            args.append(date.fromisoformat(f[k])+timedelta(days=k=="end") if k in ("start","end") else f[k])
    page=max(1,int(f.get("page",1)))
    return s.all("select * from ("+QUERY+" where "+" and ".join(where)+") q "+
                 ("where remaining<=0 " if f.get("late") else "")+
                 "order by kind desc,remaining,priority,rank,id limit 26 offset %s",*args,(page-1)*25)


def choices(s):
    return dict(teams=s.all("select * from support_team where active order by id"),
                products=s.all("select * from product where active order by id"),
                levels=s.all("select * from impact_level order by sort_order"),
                statuses=s.all("select * from incident_status order by id"),
                users=s.all("select * from app_user where access_category='engineer' order by display_name"))


def history_changes(s, events):
    """Resolve current directory labels once, retaining the original JSON deltas."""
    from .links import edges
    links = {edge[-1] for edge in edges.values()}
    ids = {key: set() for key in ("team", "assignee", "impact_id")}
    for event in events:
        for key, pair in (event["delta"] or {}).items():
            if key in ids:
                ids[key].update(value for value in pair if type(value) is int)

    rows = s.all("""
        select 'team' kind, id, name, active from support_team where id = any(%s)
        union all
        select 'assignee', id, display_name, active from app_user where id = any(%s)
        union all
        select 'impact_id', id, name, true from impact_level where id = any(%s)
    """, list(ids["team"]), list(ids["assignee"]), list(ids["impact_id"]))
    directory = {(row["kind"], row["id"]): row for row in rows}

    def display(key, value, number):
        if value is None:
            return "Без исполнителя" if key == "assignee" else "—"
        if key in ids:
            row = directory.get((key, value)) if type(value) is int else None
            if not row:
                return f"Нет в справочнике (ID {value})"
            suffix = "" if row["active"] else ", неактивно"
            return f"{row['name']} (ID {value}{suffix})"
        if key in links:
            return f"{number or 'Номер неизвестен'} (ID {value})"
        if key == "duration_seconds" and type(value) is int:
            hours, rest = divmod(value, 3600)
            minutes, seconds = divmod(rest, 60)
            return " ".join(f"{n} {unit}" for n, unit in
                            [(hours, "ч"), (minutes, "мин"), (seconds, "с")] if n) or "0 с"
        return value

    for event in events:
        delta = event["delta"] or {}
        numbers = delta.get("Номер", (None, None))
        event["changes"] = {
            key: [display(key, value, numbers[j]) for j, value in enumerate(pair)]
            for key, pair in delta.items()
            if key != "Номер" or not links.intersection(delta)
        }


def detail(s,number):
    i=s.one(QUERY+" where i.number=%s",now(),number)
    require(i,"Карточка не найдена",404)
    events=s.all("""select e.*,n.text,ic.solution,coalesce(u.display_name,c.name,'Система') author,
      (select jsonb_object_agg(attribute_path,jsonb_build_array(old_value,new_value))
       from incident_attribute_change where event_id=e.id) delta
      from incident_event e join action_actor a on a.id=e.actor_id left join app_user u on u.id=a.user_id
      left join integration_client c on c.id=a.client_id left join incident_note n on n.event_id=e.id left join incident_completion ic on ic.id=e.completion_id
      where e.incident_id=%s order by sequence desc""",i["id"])
    history_changes(s, events)
    from .workflow import returned,MANUAL
    pk=i["id"]
    requests=s.all("""select q.*,q.confirmed_at+interval '72 hours' deadline,m.processing_state sent
      from clarification_request q left join integration_message m on m.request_id=q.id and m.kind='request'
      where q.incident_id=%s order by q.id desc""",pk)
    messages=s.all("""select m.external_id,m.direction,m.kind,m.processing_state,m.accepted_at,a.ordinal,a.outcome,
      a.started_at,m.request_id from integration_message m left join delivery_attempt a on a.message_id=m.id
      left join incident_completion c on c.id=m.completion_id left join clarification_request q on q.id=m.request_id
      where coalesce(m.registered_ei_id,c.incident_id,q.incident_id)=%s order by m.id desc,a.ordinal desc""",pk)
    results=s.all("""select c.*,b.code,b.name substatus_name,r.name reason from incident_completion c join completion_substatus b on b.id=c.substatus_id
      join completion_reason r on r.id=c.reason_id where c.incident_id=%s order by ordinal desc""",pk)
    for result in results:
        result["label"]=("Закрыт как дубль" if result["code"] in ("mi_duplicate", "ei_duplicate")
                         else result["substatus_name"])
    codes={x["code"]:x["name"] for x in s.all("""select b.* from allowed_completion_result a join completion_reason r
        on r.id=a.reason_id join completion_substatus b on b.id=a.substatus_id where r.mode='manual'
        and b.available_for_new and a.incident_kind=%s""",i["kind"]) if x["code"] in MANUAL}
    from .links import related
    return dict(i=i,links=related(s,i),events=events,requests=requests,messages=messages,returned=returned(s,i),
                results=results,codes=codes,q=next((x for x in requests if not x["finished_at"]),None))
