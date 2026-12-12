import os
import secrets
from psycopg.types.json import Jsonb
from .storage import require, now, Refusal


def authenticate(login, password):
    if os.getenv("IMS_MODE") == "demo":
        require(secrets.compare_digest(password.encode(), os.environ["IMS_DEMO"].encode()), "Проверьте данные входа", 401)
        return "demo", login
    import ssl, re
    from ldap3 import Server, Tls, Connection
    from ldap3.core.exceptions import LDAPException
    require(password and re.fullmatch(r"[a-zA-Z0-9._-]+",login),"Проверьте данные входа",401)
    try:
        server=Server(os.environ["IMS_AD_HOST"],port=636,use_ssl=True,connect_timeout=5,
                      tls=Tls(validate=ssl.CERT_REQUIRED,ca_certs_file=os.getenv("IMS_AD_CA")))
        conn=Connection(server,user=login+"@"+os.environ["IMS_AD_DOMAIN"],password=password,
                        receive_timeout=5,auto_referrals=False)
        try:
            require(conn.bind(),"Проверьте данные входа",401)
        finally:
            conn.unbind()
    except (KeyError,LDAPException,OSError):
        raise Refusal("Каталог недоступен",503)
    return "ldap",login


def profile(s, subject, write=False):
    user = s.one("""select u.*,a.id actor from app_user u join action_actor a on a.user_id=u.id
        where u.active and identity_source=%s and external_subject=%s""" + (" for update of u" if write else ""), *subject)
    require(user, "Профиль отключён или не найден", 401)
    teams = s.all("""select t.* from support_team t join team_membership m on t.id=m.team_id
        where m.user_id=%s and m.ended_at is null and t.active order by t.id""" +
        (" for update of t" if write else ""), user["id"])
    user.update(teams={t["id"]: t["name"] for t in teams}, admin=user["access_category"]=="administrator",
                coord=any(t["purpose"]=="coordinators" for t in teams))
    return user


def engineer(user):
    require(not user["admin"], "Администратор может только читать карточки")


def field(data, key):
    value = data.get(key, "").strip()
    require(value, "Заполните обязательные поля", 422)
    return value


# table, audit target, label
catalog = {
    "user": ("app_user","Пользователи"),
    "team": ("support_team","Команды"),
    "product": ("product","Продукты"),
    "problem": ("problem_type","Проблемы"),
    "urgency": ("urgency_level","Срочность"),
    "impact": ("impact_level","Влияние"),
    "membership": ("team_membership","Членство"),
    "ei_rule": ("ei_sla_rule","Нормативы ЕИ"),
    "mi_rule": ("mi_sla_rule","Нормативы МИ"),
}


def administer(s, user, f):
    require(user["admin"])
    key = field(f, "kind")
    require(key in catalog)
    table = catalog[key][0]
    old = {}
    if f.get("id"):
        pk = int(f["id"])
        old = s.one(f"select * from {table} where id=%s for update", pk)
        require(old)
        if not f.get("toggle") and "name" in old:
            changes = {"name":field(f,"rename")}
        elif key == "membership":
            require(not old["ended_at"])
            changes = {"ended_at":now()}
        else:
            require("active" in old and not (key=="user" and pk==user["id"]) and old.get("purpose")!="coordinators")
            changes = {"active":not old["active"]}
        if changes.get("active") is False or "ended_at" in changes:
            uid = pk if key=="user" else old.get("user_id")
            tid = pk if key=="team" else old.get("team_id")
            if uid or tid:
                require(not s.value("""select 1 from incident i join incident_status st on st.id=i.status_id
                where st.code<>'completed' and (%s::bigint is null or assignee_id=%s)
                and (%s::bigint is null or team_id=%s) limit 1""",uid,uid,tid,tid),
                        "Сначала переназначьте открытые инциденты",409)
        col, value = next(iter(changes.items()))
        s.execute(f"update {table} set {col}=%s where id=%s",value,pk)
    else:
        if key == "membership":
            uid,tid = int(f["user_id"]),int(f["team_id"])
            require(s.value("select active and access_category='engineer' from app_user where id=%s",uid)
                    and s.value("select active from support_team where id=%s",tid))
            changes = dict(user_id=uid,team_id=tid,started_at=now())
        elif key == "user":
            login = field(f,"code")
            changes = dict(login=login,external_subject=login,identity_source="demo" if os.getenv("IMS_MODE")=="demo" else "ldap",
                           display_name=field(f,"name"),is_senior=f.get("category")=="senior",
                           access_category="administrator" if f.get("category")=="administrator" else "engineer",active=True)
        elif key.endswith("_rule"):
            cols = ["product_id","problem_id"] if key=="ei_rule" else ["impact_id"]
            changes = {c:int(f[c]) for c in cols}
            cond = " and ".join(c+"=%s" for c in cols)
            edition = s.value(f"select coalesce(max(edition),0)+1 from {table} where {cond}",*changes.values())
            changes.update(edition=edition,duration_seconds=int(f["duration_seconds"]))
        else:
            changes = dict(code=field(f,"code"),name=field(f,"name"))
            if key in ("urgency","impact"):
                changes.update(sort_order=int(f["sort_order"]))
            else:
                changes.update(active=True)
            if key=="team":
                changes.update(purpose="support")
        pk = s.insert(table,**changes)["id"]
        if key=="user":
            s.insert("action_actor",kind="user",user_id=pk)
    event = s.insert("admin_event",actor_id=user["actor"],occurred_at=now(),
                     action=("Изменение" if old else "Создание")+" · "+catalog[key][1]+" №"+str(pk),
                     **{"target_"+key+"_id":pk})
    for col,val in changes.items():
        s.insert("admin_attribute_change",event_id=event["id"],attribute_path=col,
                 old_value=Jsonb(old.get(col)),new_value=Jsonb(val if col not in ("started_at","ended_at") else str(val)))
