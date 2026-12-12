import json,os,logging,re
from datetime import datetime
import httpx
from .storage import transaction,now
from .integration import dispatch,ordered,attempt,process
from .workflow import confirm,incident,timeout


def drain():
    with dispatch:
        with transaction() as s:
            ids=s.all("select id from integration_message where processing_state='received' order by accepted_at,id")
        for row in ids:
            process(row["id"])


def timers(at=None):
    with ordered() as admitted:
        run_due(at or admitted)


def run_due(at):
    drain()
    with transaction(True) as s:
        for q in s.all("""select q.*,i.number from clarification_request q join incident i on i.id=q.incident_id
          where finished_at is null and confirmed_at+interval '72 hours'<=%s and not exists
          (select from integration_message m where m.request_id=q.id and m.processing_state='received')
          order by i.id""",at):
            timeout(s,q,incident(s,q["number"]))


def deliver(client):
    with transaction(True) as s:
        m=s.one("""select m.* from integration_message m join integration_client c on m.client_id=c.id
         where processing_state='pending' and c.active and not exists
         (select from delivery_attempt a where a.message_id=m.id and a.started_at>now()-%s*interval '1 second')
         order by m.id limit 1""",int(os.getenv("IMS_RETRY","5")))
        if not m:
            return False
        aid=attempt(s,m["id"],"uncertain",now())
    status,confirmation,received="uncertain",None,None
    try:
        response=client.post("/api/v1/ims/"+m["kind"]+"s",json=json.loads(m["payload"]),
                             headers={"Authorization":"Bearer "+os.environ["CC_OUT"]})
        if response.status_code==200:
            ack=response.json()
            if isinstance(ack,dict) and ack.get("message_id")==m["external_id"] and re.fullmatch(
                    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)",str(ack.get("accepted_at"))):
                received=datetime.fromisoformat(ack["accepted_at"])
                status,confirmation="success",json.dumps(ack)
        elif 400<=response.status_code<500 and response.status_code not in (408,429):
            status="failure"
    except (httpx.HTTPError,ValueError):
        pass
    with dispatch,transaction(True) as s:
        s.execute("update delivery_attempt set finished_at=%s,outcome=%s,confirmation=%s,error=%s where id=%s",
                  now(),status,confirmation,None if confirmation else status,aid)
        if status!="uncertain":
            s.execute("update integration_message set processing_state=%s,accepted_at=%s where id=%s",
                      "sent" if received else "failed",received,m["id"])
            if m["request_id"]:
                if received:
                    confirm(s,m["request_id"],received)
                else:
                    s.execute("""update clarification_request set finished_at=%s,finish_reason='manual_stop'
                      where id=%s and finished_at is null""",now(),m["request_id"])
    return True


def worker(stop):
    with httpx.Client(base_url=os.getenv("IMS_CC_URL","http://127.0.0.1:8101"),timeout=4,trust_env=False) as client:
        while not stop.is_set():
            try:
                timers()
                if deliver(client):
                    continue
            except Exception as e:
                logging.error("Ошибка обработки очереди %s",type(e).__name__)
            stop.wait(1)
