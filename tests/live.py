"""Browser round trip on the functional stand. No connection to the preview."""
import os,time,re,subprocess,sys
from contextlib import ExitStack
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright
import stand


def launch(stack,target,port):
    p=subprocess.Popen([sys.executable,"-m","uvicorn",target+":app","--host","127.0.0.1",
                        "--port",str(port),"--log-level","warning"])
    stack.callback(p.wait,10)
    stack.callback(p.terminate)
    url=f"http://127.0.0.1:{port}"
    with httpx.Client(trust_env=False) as c:
        for _ in range(60):
            assert p.poll() is None
            try:
                if c.get(url+"/").status_code<400:
                    return url
            except httpx.ConnectError:
                time.sleep(.15)
    raise RuntimeError(target)


if __name__=="__main__":
    stand.configure()
    os.environ.update(IMS_HOME=str(stand.root/"tests"),IMS_APP_URL="http://127.0.0.1:8122",
                      IMS_CC_URL="http://127.0.0.1:8123",IMS_JOBS="on")
    with ExitStack() as stack:
        cc=launch(stack,"simulator",8123)
        url=launch(stack,"app.main",8122)
        pw=stack.enter_context(sync_playwright())
        browser=pw.chromium.launch(channel="chrome")
        operator=browser.new_page()
        page=browser.new_page()
        operator.goto(cc)
        operator.fill("textarea","Сквозная проверка SIM")
        operator.locator("form").first.locator("button").click()
        n=operator.locator("h2").first.inner_text()
        assert re.fullmatch("INC[0-9]{12}",n),n
        page.goto(url+"/login")
        page.fill("[name=login]","ivan")
        page.fill("[name=password]",os.environ["IMS_DEMO"])
        page.click("button")
        page.fill("[name=number]",n)
        page.click("text=Найти")
        page.click("text="+n)
        page.click("text=Принять в работу")
        internal="Внутренняя запись "+uuid4().hex
        page.fill('[placeholder="Внутренняя запись"]',internal)
        page.click("text=Сохранить запись")
        page.locator("#history p").first.wait_for(state="attached")
        text="Когда возникла ошибка "+uuid4().hex
        page.fill('[placeholder="Какие сведения нужны?"]',text)
        page.click("text=Подготовить запрос КЦ")
        page.click("text=Отправить в КЦ")
        def wait_for(p,fragment):
            for _ in range(30):
                time.sleep(.4)
                if p is operator:
                    p.goto(cc)
                else:
                    p.reload()
                if fragment in p.locator("body").inner_text():
                    return
            raise AssertionError(fragment)
        wait_for(operator,text)
        section=operator.locator("section").filter(has_text=text)
        section.locator("[name=text]").fill("Вчера в 14 часов")
        section.locator("button").click()
        assert "Ответ принят" in operator.locator("h2").first.inner_text()
        wait_for(page,"Принять в работу")
        page.click("text=Принять в работу")
        page.click("summary")
        page.fill('[placeholder="Решение для передачи"]',"Решение "+n)
        page.get_by_role("button",name="Завершить",exact=True).click()
        wait_for(operator,"Решение "+n)
        assert internal not in operator.content()
        page.reload()
        page.click("text=История")
        assert "Вчера в 14 часов" in page.locator("#history").inner_text()
        assert internal in page.locator("#history").inner_text()
        print("PASS",browser.version,n,"registration, assignment, private note, clarification, reply, acceptance, result, history")
        browser.close()
