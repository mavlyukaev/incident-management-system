"""Populate only an empty local preview."""
import os
from datetime import timedelta
import stand
from app.services import register,act,now
from app.storage import transaction,database
from app.access import profile
from app.integration import accept
from uuid import uuid4

stand.configure()
os.environ["PGDATABASE"]="ims_stage52_verify"
with database():
    with transaction(True) as s:
        if s.value("select count(*) from incident"):
            raise SystemExit("Preview already populated")
        u=profile(s,("demo","ivan"))
        for j,(summary,impact,product) in enumerate([
            ("Сбой активации eSIM","highest","esim"),
            ("Задержка подтверждения заказов SIM","high","sim"),
            ("Ошибка проверки номера при переносе","medium","number_porting")]):
            at=now()-timedelta(minutes=[26,420,130][j])
            i=register(s,dict(summary=summary,description="В нескольких обращениях повторяется ошибка на этапе подтверждения. Требуется проверка сервиса.",
                       started=at.strftime("%Y-%m-%dT%H:%M"),ownership="own",consumers="yes",sales="yes",team="support_a",
                       product=product,impact=impact),u,at=at)
            if j==0:
                act(s,u,i["number"],dict(op="take",version="1"))
            if j==2:
                act(s,u,i["number"],dict(op="take",version="1"))
                act(s,u,i["number"],dict(op="ask",team="support_b",version="2",text="Уточните состояние заявок на перенос"))
    for j,title in enumerate(["Заказ SIM не отображается в корзине","Не приходит QR-код для активации","Ошибка выбора пункта выдачи","Не открывается форма оформления eSIM"]):
        accept("registration",dict(message_id=str(uuid4()),external_request_id="A-"+str(301+j),description=title,
               product="esim" if j%2 else "sim",problem="esim_error" if j%2 else "order_error",
               team="support_b" if j==2 else "support_a",urgency="normal",impact="medium"),"Bearer "+os.environ["CC_IN"])
