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


def search(s,f,at=None):
    where=["true"]
    args=[at or now()]
    for k,cond in dict(number="i.number=",status="st.code=",person="i.assignee_id=",start="i.registered_at>=",end="i.registered_at<").items():
        if f.get(k):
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


def detail(s,number):
    i=s.one(QUERY+" where i.number=%s",now(),number)
    require(i,"Карточка не найдена",404)
    events=s.all("""select e.*,n.text,coalesce(u.display_name,c.name,'Система') author,
      (select jsonb_object_agg(attribute_path,jsonb_build_array(old_value,new_value))
       from incident_attribute_change where event_id=e.id) delta
      from incident_event e join action_actor a on a.id=e.actor_id left join app_user u on u.id=a.user_id
      left join integration_client c on c.id=a.client_id left join incident_note n on n.event_id=e.id
      where incident_id=%s order by sequence desc""",i["id"])
    return dict(i=i,events=events)
