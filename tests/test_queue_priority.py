from datetime import datetime, UTC

from app.main import templates


def test_queue_priority():
    row = dict(number="INC000000000001", registered_at=datetime.now(UTC),
               summary="Проверка", impact="Высокое", remaining=1, mode="counted")
    template = templates.env.get_template("queue.html")
    for kind, urgency in [("ei", "Срочная"), ("ei", "Обычная"), ("mi", None)]:
        html = template.render(rows=[dict(row, kind=kind, urgency=urgency)],
                               request={"url": {"query": ""}}, f={}, num=1)
        assert "Влияние · Высокое" in html
        if kind == "ei":
            assert f"Срочность · {urgency}" in html
        else:
            assert "Срочность" not in html
